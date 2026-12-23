"""
A small Salesforce REST client for powered_by/salesforce_sync.py: timeouts, one re-login on 401, retries on 429, 5xx
and network errors, and a SalesforceError for everything else.

An error carries the HTTP status, Salesforce's error codes and field names, never its message text, which can quote
the value it refused. Every write but `insert` is a PATCH, so repeating one after a timeout is safe.
"""

import re
import time
from collections import Counter
from urllib.parse import quote

import requests
from django.conf import settings

API_VERSION = "v56.0"
TIMEOUT = (5, 30)  # connect, read
FAIL_FAST_TIMEOUT = (5, 10)
MAX_WAIT = 60
RECORD_ID_RE = re.compile(r"^[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?$")
# The org's daily API quota: every further call fails too.
LIMIT_CODES = {"REQUEST_LIMIT_EXCEEDED"}
# Another write holds a related record; Salesforce answers 400 for it.
BUSY_CODES = {"UNABLE_TO_LOCK_ROW"}
NOT_FOUND_CODES = {"NOT_FOUND", "ENTITY_IS_DELETED"}
# About the record's own id, unless Salesforce names another field: then it is about a value we sent.
BAD_ID_CODES = {"MALFORMED_ID", "INVALID_CROSS_REFERENCE_KEY"}


class SalesforceError(Exception):
    """
    retryable: a later attempt may work. stop: nothing else will work now either (login or API quota). not_found: the
    record addressed by id doesn't exist in this org.
    """

    def __init__(self, message, status=None, retryable=False, stop=False, not_found=False):
        super().__init__(message)
        self.status = status
        self.not_found = not_found
        self.retryable = retryable
        self.stop = stop


def soql_quote(value):
    """The value as a SOQL string literal."""
    escaped = str(value).replace("\\", "\\\\").replace("'", "\\'")
    escaped = escaped.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return f"'{escaped}'"


def _errors(body):
    """(error code, field names) of each error in a Salesforce error body."""
    return [
        (
            str(error.get("errorCode") or error.get("statusCode") or error.get("error") or "unknown"),
            [str(field) for field in error.get("fields") or []],
        )
        for error in (body if isinstance(body, list) else [body])
        if isinstance(error, dict)
    ]


def _error_summary(body):
    return ", ".join(" ".join([code, *fields]) for code, fields in _errors(body))


class SalesforceClient:
    """
    With dry_run it only reads: writes are counted, not sent. `writes` counts (action, object) and `fields` counts
    (object, field name), in both modes. `notes` counts what the sync wants to tell the operator.

    With fail_fast every call is tried once with a short timeout, for a caller that does its own retrying.
    """

    def __init__(self, dry_run=False, fail_fast=False):
        self.base_url = settings.SALESFORCE_BASE_URL.rstrip("/")
        self.dry_run = dry_run
        self.fail_fast = fail_fast
        self.max_attempts = 1 if fail_fast else 4
        self.timeout = FAIL_FAST_TIMEOUT if fail_fast else TIMEOUT
        self.writes = Counter()
        self.fields = Counter()
        self.notes = Counter()
        self._session = requests.Session()
        self._logged_in = False
        self._describes = {}

    # --- HTTP ---------------------------------------------------------------

    def _login(self):
        try:
            response = self._session.post(
                f"{self.base_url}/services/oauth2/token",
                data={"grant_type": "client_credentials"},
                headers={"Authorization": None},
                auth=(settings.SALESFORCE_CLIENT_ID, settings.SALESFORCE_CLIENT_SECRET),
                timeout=self.timeout,
                allow_redirects=False,
            )
            body = response.json() if response.content else {}
        except (requests.RequestException, ValueError) as e:
            message = f"login failed: {type(e).__name__}"
            raise SalesforceError(message, retryable=True, stop=True) from None
        token = body.get("access_token") if isinstance(body, dict) else None
        if not token:
            message = f"login failed: HTTP {response.status_code} {_error_summary(body)}"
            retryable = response.status_code == 429 or response.status_code >= 500
            raise SalesforceError(message, response.status_code, retryable=retryable, stop=True)
        self._session.headers["Authorization"] = f"Bearer {token}"
        self._logged_in = True

    def _request(self, method, path, max_attempts=None, **kwargs):
        max_attempts = max_attempts or self.max_attempts
        relogged = False
        attempt = 1
        while True:
            if not self._logged_in:
                self._login()
            wait = min(2**attempt, MAX_WAIT)
            try:
                response = self._session.request(
                    method,
                    f"{self.base_url}/services/data/{API_VERSION}/{path}",
                    timeout=self.timeout,
                    allow_redirects=False,
                    **kwargs,
                )
                body = response.json() if response.content else None
            except (requests.RequestException, ValueError) as e:
                error = SalesforceError(type(e).__name__, retryable=True)
            else:
                if 200 <= response.status_code < 300:
                    return body
                if response.status_code == 401 and not relogged:
                    relogged = True
                    self._logged_in = False
                    continue
                error = self._error(response.status_code, body)
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isdigit():
                    wait = min(int(retry_after), MAX_WAIT)
            if not error.retryable or attempt >= max_attempts:
                raise error
            time.sleep(wait)
            attempt += 1

    @staticmethod
    def _error(status, body):
        errors = _errors(body)
        codes = {code for code, _ in errors}
        bad_id = any(code in BAD_ID_CODES and set(fields) <= {"Id"} for code, fields in errors)
        return SalesforceError(
            f"HTTP {status} {_error_summary(body)}".strip(),
            status,
            retryable=status == 429 or status >= 500 or bool(codes & BUSY_CODES),
            stop=bool(codes & LIMIT_CODES) or status == 401,
            not_found=status == 404 or bad_id or bool(codes & NOT_FOUND_CODES),
        )

    # --- Reads --------------------------------------------------------------

    def describe(self, object_name):
        """field name -> its describe entry, read once per client."""
        if object_name not in self._describes:
            body = self._request("GET", f"sobjects/{object_name}/describe")
            self._describes[object_name] = {field["name"]: field for field in body["fields"]}
        return self._describes[object_name]

    def get(self, object_name, record_id, fields):
        """The record, or None if it doesn't exist."""
        try:
            return self._request("GET", f"sobjects/{object_name}/{record_id}", params={"fields": ",".join(fields)})
        except SalesforceError as e:
            if e.not_found:
                return None
            raise

    def query(self, soql):
        """
        The matching records. The query goes in a request body, through the batch resource, because it can hold an
        email address and URLs are recorded in logs and traces.
        """
        url = f"{API_VERSION}/query?q={quote(soql, safe='')}"
        body = self._request("POST", "composite/batch", json={"batchRequests": [{"method": "GET", "url": url}]})
        result = body["results"][0]
        if result["statusCode"] != 200:
            raise self._error(result["statusCode"], result["result"])
        return result["result"]["records"]

    # --- Writes -------------------------------------------------------------

    def _count(self, action, object_name, values):
        self.writes[(action, object_name)] += 1
        self.fields.update((object_name, name) for name in values)

    def update(self, object_name, record_id, values, action="update"):
        if not self.dry_run:
            self._request("PATCH", f"sobjects/{object_name}/{record_id}", json=values)
        self._count(action, object_name, values)

    def insert(self, object_name, values):
        """
        Creates a record that has no external id, and returns its id ("" in a dry run). Tried once: after a timeout
        it may exist, so the caller has to look for it before trying again.
        """
        record_id = ""
        if not self.dry_run:
            record_id = self._request("POST", f"sobjects/{object_name}", json=values, max_attempts=1)["id"]
        self._count("create", object_name, values)
        return record_id

    def create(self, object_name, id_field, external_id, values):
        """
        Creates the record with this external id, or updates it if another process just created it. Returns its id
        ("" in a dry run).
        """
        record_id = ""
        if not self.dry_run:
            body = self._request(
                "PATCH", f"sobjects/{object_name}/{id_field}/{quote(str(external_id), safe='')}", json=values
            )
            record_id = body["id"]
        self._count("create", object_name, [id_field, *values])
        return record_id
