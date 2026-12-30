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


def text(length=255, kind="string"):
    return {"type": kind, "length": length, "updateable": True, "restrictedPicklist": False, "picklistValues": []}


def picklist(values):
    options = [{"value": v, "active": True} for v in values]
    return {
        "type": "picklist",
        "length": 255,
        "updateable": True,
        "restrictedPicklist": True,
        "picklistValues": options,
    }


OBJECTS = {
    APP_USER: {
        name: text()
        for name in (
            "Sefaria_App_User_Id__c",
            "Contact__c",
            "First_Name__c",
            "Last_Name__c",
            "Hebrew_English__c",
            "Manual_Review_Required__c",
        )
    }
    | {"Sefaria_App_Email__c": text(80, "email")},
    "Contact": {
        "Email": text(80, "email"),
        "npe01__AlternateEmail__c": text(80, "email"),
        "FirstName": text(40),
        "LastName": text(80),
        "Has_API_Key__c": text(),
        "Technology_Developer_Updates__c": text(),
        "Technology_Developer_Updates_Status__c": text(),
        "Master_List__c": text(),
    },
    PROJECT: {
        **{
            name: text()
            for name in (
                "Sefaria_Project_ID__c",
                "Project_Name__c",
                "Project_Description__c",
                "AI_Assisted__c",
                "Technical_Level__c",
                "Users_per_Month__c",
                "OrganizationCompany__c",
                "Role__c",
                "Contact__c",
                "Needs_Manual_Review__c",
                "Submission_Date__c",
            )
        },
        "Source_Code__c": text(kind="url"),
        "Website__c": text(kind="url"),
        "Email__c": text(80, "email"),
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
        self.records[object_name][record_id] = {"Id": record_id, "CreatedDate": f"{self._next:09d}", **fields}
        return record_id

    def only(self, object_name):
        (record,) = self.records[object_name].values()
        return record

    @property
    def writes(self):
        return [(path, body) for method, path, body in self.calls if method != "GET" and path != "composite/batch"]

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
        return self._write(method, parts[0], parts[1:], json)

    def _batch(self, body):
        ((request),) = body["batchRequests"]
        soql = parse_qs(urlsplit(request["url"]).query)["q"][0]
        object_name, where = re.fullmatch(r"SELECT .+? FROM (\w+) WHERE (.+)", soql, re.DOTALL).groups()
        found = list(self.records[object_name].values())
        for condition in re.split(r" AND (?=\w+ = )", where):
            tests = [option.split(" = ", 1) for option in re.split(r" OR (?=\w+ = )", condition)]
            found = [r for r in found if any(self._matches(r, field, literal) for field, literal in tests)]
        result = {"statusCode": 200, "result": {"records": found}}
        return response(200, {"hasErrors": False, "results": [result]})

    @staticmethod
    def _matches(record, field, literal):
        if literal == "null":
            return not record.get(field)
        assert re.fullmatch(r"'(?:[^'\\]|\\.)*'", literal), literal
        value = re.sub(r"\\(.)", r"\1", literal[1:-1])
        return str(record.get(field) or "").lower() == value.lower()

    def _write(self, method, object_name, key, values):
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
        if method == "POST":
            assert object_name == "Contact"
            assert key == []
            if not values.get("LastName"):
                return error(400, "REQUIRED_FIELD_MISSING", "LastName")
            return response(201, {"id": self.add(object_name, **values), "success": True})
        assert method == "PATCH"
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
                return error(404, "INVALID_CROSS_REFERENCE_KEY")
        record.update(values)
        if object_name == APP_USER and created:
            record["Contact__c"] = self._contact(record.get("Sefaria_App_Email__c"))
            record["Manual_Review_Required__c"] = bool(record["Contact__c"])
            if not record["Contact__c"]:
                names = {"FirstName": record.get("First_Name__c"), "LastName": record.get("Last_Name__c")}
                record["Contact__c"] = self.add(
                    "Contact", Email=record.get("Sefaria_App_Email__c"), Master_List__c=True, **names
                )
        if object_name == PROJECT and created:
            email = record.get("Email__c")
            # Without an email the flow's lookup matches any Contact that has none.
            unrelated = (r["Id"] for r in self.records["Contact"].values() if not r.get("Email"))
            record["Contact__c"] = self._contact(email) if email else next(unrelated, None)
            record["Needs_Manual_Review__c"] = not record["Contact__c"]
        body = {"id": record["Id"], "success": True, "created": created}
        return response(201 if created else 200, body) if len(key) == 2 else response(204)

    def _contact(self, email):
        fields = ("Email", "npe01__AlternateEmail__c")
        contacts = self.records["Contact"].values()
        return next((r["Id"] for r in contacts if email and email in [r.get(f) for f in fields]), None)


def response(status, body=None, headers=None):
    result = requests.Response()
    result.status_code = status
    result._content = b"" if body is None else json.dumps(body).encode()
    result.headers.update(headers or {})
    return result


def error(status, code, *fields):
    return response(status, [{"errorCode": code, "message": "quotes owner@example.com", "fields": list(fields)}])
