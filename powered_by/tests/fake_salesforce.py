"""An in-memory Salesforce org behind requests.Session: the objects, restrictions and flows the sync depends on."""

import json
import re
from collections import defaultdict
from urllib.parse import parse_qs, unquote, urlsplit

import requests

URL = "https://sefaria--test.sandbox.my.salesforce.com"
APP_USER = "Sefaria_App_User__c"
PROJECT = "Powered_by_Sefaria_Project__c"
KEYS = {APP_USER: "Sefaria_App_User_Id__c", PROJECT: "Sefaria_Project_ID__c"}

PURPOSES = ("Personal", "School", "Research", "Community", "Commercial", "Other")
TYPES = (
    "Learning & Study Tools",
    "Extensions & API Integrations",
    "Visualization & Data Analysis",
    "Community, Interaction, & Social",
    "AI Projects, Apps, & Other Tools",
    "Other",
)
TOOLS = (
    "Sefaria-Export",
    "Sefaria Embedded code",
    "Documentation",
    "Sefaria API",
    "Sefaria MCP",
    "Sefaria-Project code",
    "Other",
    "Sefaria ai-chatbot code",
    "ML models on HuggingFace",
    "Tutorials",
    "Patot",
)
STATUSES = ("Under Review", "Published", "Private", "Deleted")


def text(length=255):
    return {"length": length, "updateable": True, "restrictedPicklist": False, "picklistValues": []}


def picklist(values):
    options = [{"value": v, "active": True} for v in values]
    return {"length": 255, "updateable": True, "restrictedPicklist": True, "picklistValues": options}


OBJECTS = {
    APP_USER: {
        name: text()
        for name in (
            "Sefaria_App_User_Id__c",
            "Contact__c",
            "Sefaria_App_Email__c",
            "First_Name__c",
            "Last_Name__c",
            "Hebrew_English__c",
        )
    },
    "Contact": {
        name: text()
        for name in (
            "Email",
            "Has_API_Key__c",
            "Technology_Developer_Updates__c",
            "Technology_Developer_Updates_Status__c",
        )
    },
    PROJECT: {
        **{
            name: text()
            for name in (
                "Sefaria_Project_ID__c",
                "Project_Name__c",
                "Project_Description__c",
                "Source_Code__c",
                "Website__c",
                "AI_Assisted__c",
                "Technical_Level__c",
                "Users_per_Month__c",
                "Email__c",
                "OrganizationCompany__c",
                "Role__c",
                "Contact__c",
                "Needs_Manual_Review__c",
                "Submission_Date__c",
            )
        },
        "Inspiration__c": text(32768),
        "Further_Information__c": text(32768),
        "Non_Sefaria_Tools__c": text(2000),
        "Personal_Description__c": text(300),
        "Project_Purpose__c": picklist(PURPOSES),
        "Project_Type__c": picklist(TYPES),
        "Sefaria_Tools__c": picklist(TOOLS),
        "Listing_Status__c": picklist(STATUSES),
    },
}


class FakeSalesforce:
    def __init__(self):
        self.objects = {name: dict(fields) for name, fields in OBJECTS.items()}
        self.records = defaultdict(dict)
        self.calls = []  # (method, path, JSON body), logins left out
        self.logins = 0
        self.failures = []  # responses to give before answering normally
        self._next = 0

    # --- Test helpers ---

    def add(self, object_name, **fields):
        self._next += 1
        record_id = f"a{self._next:017d}"
        self.records[object_name][record_id] = {"Id": record_id, **fields}
        return record_id

    def only(self, object_name):
        (record,) = self.records[object_name].values()
        return record

    @property
    def writes(self):
        return [(path, body) for method, path, body in self.calls if method == "PATCH"]

    def written(self):
        """Everything ever sent in a write, as text."""
        return json.dumps(self.writes)

    # --- requests.Session ---

    def post(self, url, **kwargs):
        assert url == f"{URL}/services/oauth2/token"
        assert kwargs["timeout"]
        self.logins += 1
        return response(200, {"access_token": f"token-{self.logins}"})

    def request(self, method, url, timeout=None, allow_redirects=True, params=None, json=None):
        assert timeout
        assert not allow_redirects
        path = url.removeprefix(f"{URL}/services/data/v56.0/")
        assert path != url
        self.calls.append((method, path, json))
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return failure
        if path == "composite/batch":
            return self._batch(json)
        parts = [unquote(part) for part in path.split("/")]
        assert parts.pop(0) == "sobjects"
        if parts[0] not in self.objects:
            return error(404, "NOT_FOUND")
        if parts[-1] == "describe":
            return response(200, {"fields": [{"name": n, **f} for n, f in self.objects[parts[0]].items()]})
        if method == "GET":
            record = self.records[parts[0]].get(parts[1])
            return response(200, record) if record else error(404, "NOT_FOUND")
        assert method == "PATCH"
        return self._patch(parts[0], parts[1:], json)

    def _batch(self, body):
        ((request),) = body["batchRequests"]
        soql = parse_qs(urlsplit(request["url"]).query)["q"][0]
        object_name, where = re.fullmatch(r"SELECT .+? FROM (\w+) WHERE (.+)", soql, re.DOTALL).groups()
        found = list(self.records[object_name].values())
        for condition in re.split(r" AND (?=\w+ = )", where):
            field, literal = condition.split(" = ", 1)
            if literal == "null":
                found = [r for r in found if not r.get(field)]
            else:
                assert re.fullmatch(r"'(?:[^'\\]|\\.)*'", literal), literal
                value = re.sub(r"\\(.)", r"\1", literal[1:-1])
                found = [r for r in found if str(r.get(field) or "").lower() == value.lower()]
        result = {"statusCode": 200, "result": {"records": found}}
        return response(200, {"hasErrors": False, "results": [result]})

    def _patch(self, object_name, key, values):
        for name, value in values.items():
            field = self.objects[object_name].get(name)
            if field is None:
                return error(400, "INVALID_FIELD", name)
            if isinstance(value, str) and field["restrictedPicklist"]:
                allowed = {option["value"] for option in field["picklistValues"]}
                if not set(value.split(";")) <= allowed:
                    return error(400, "INVALID_OR_NULL_FOR_RESTRICTED_PICKLIST", name)
            elif isinstance(value, str) and len(value) > field["length"]:
                return error(400, "STRING_TOO_LONG", name)
        records = self.records[object_name]
        created = False
        if len(key) == 2:
            field, external_id = key
            assert field == KEYS[object_name]
            assert field not in values
            record = next((r for r in records.values() if r.get(field) == external_id), None)
            created = record is None
            if created:
                record = records[self.add(object_name, **{field: external_id})]
        else:
            record = records.get(key[0])
            if record is None:
                return error(404, "NOT_FOUND")
        record.update(values)
        if object_name == APP_USER and not record.get("Contact__c"):
            record["Contact__c"] = self._contact(record.get("Sefaria_App_Email__c")) or self.add(
                "Contact", Email=record.get("Sefaria_App_Email__c")
            )
        if object_name == PROJECT and created:
            record["Contact__c"] = self._contact(record.get("Email__c"))
            record["Needs_Manual_Review__c"] = not record["Contact__c"]
        body = {"id": record["Id"], "success": True, "created": created}
        return response(201 if created else 200, body) if len(key) == 2 else response(204)

    def _contact(self, email):
        return next((r["Id"] for r in self.records["Contact"].values() if email and r.get("Email") == email), None)


def response(status, body=None, headers=None):
    result = requests.Response()
    result.status_code = status
    result._content = b"" if body is None else json.dumps(body).encode()
    result.headers.update(headers or {})
    return result


def error(status, code, *fields):
    return response(status, [{"errorCode": code, "message": "quotes owner@example.com", "fields": list(fields)}])
