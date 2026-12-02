"""
Copy an Index (with the Terms and Categories it needs), its Versions and optionally its Links
from the local DB to another Sefaria environment, through that environment's API.

Run from anywhere:
    python scripts/move_draft_text.py "Title" -d https://www.sefaria.org -v all -l 2

The API key (-k, or SEFARIA_BOT_API_KEY in local_settings) must belong to a staff user on the
destination: the Term and Category APIs only accept staff keys.

Version and link POSTs are queued as Celery tasks on the destination, so a successful response
here means "queued", not "saved".
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")

import django

django.setup()

import argparse
import json
import re
import time
import urllib.parse

import requests

from sefaria.constants.http import SEFARIA_USER_AGENT
from sefaria.model import *

try:
    from sefaria.local_settings import SEFARIA_BOT_API_KEY
except ImportError:
    SEFARIA_BOT_API_KEY = None

HEADERS = {"User-Agent": SEFARIA_USER_AGENT}
# A peer web pod can lag a few seconds behind a new index (GenCache check interval), so a
# version POST right after the index POST may hit a pod that doesn't know the index yet.
NO_INDEX_RETRIES = 5
NO_INDEX_RETRY_SECONDS = 3


class CopyError(Exception):
    pass


class ServerTextCopier:
    def __init__(
        self,
        dest_server,
        apikey,
        title,
        post_index=True,
        versions=None,
        post_links=0,
        step=0,
        overwrite_index=False,
    ):
        self._dest_server = dest_server.rstrip("/")
        self._apikey = apikey
        self._title_to_retrieve = title
        self._versions_to_retrieve = versions
        self._post_index = post_index
        self._post_links = post_links
        self._post_links_step = step
        self._overwrite_index = overwrite_index
        self._checked_terms = set()

    def load_objects(self):
        self._index_obj = library.get_index(self._title_to_retrieve)
        if not self._index_obj:
            raise CopyError(f"No record found for {self._title_to_retrieve}")
        self._version_objs = []
        if self._versions_to_retrieve:
            if self._versions_to_retrieve == "all":
                self._version_objs = VersionSet({"title": self._index_obj.title}).array()
            else:
                for version in self._versions_to_retrieve:
                    version["title"] = self._index_obj.title
                    vs = Version().load(version)
                    if not vs:
                        print(
                            "Warning: No version object found for lang: {} version title: {}. Skipping.".format(
                                version["language"], version["versionTitle"]
                            )
                        )
                    else:
                        self._version_objs.append(vs)
        self._linkset = []
        if self._post_links:
            regex = Ref(self._index_obj.title).regex()
            if self._post_links == 1:  # only manual
                query = {
                    "$and": [
                        {"refs": {"$regex": regex}},
                        {"$or": [{"auto": False}, {"auto": 0}, {"auto": {"$exists": False}}]},
                    ]
                }
            else:
                query = {"refs": {"$regex": regex}}
            self._linkset = LinkSet(query).array()

    def do_copy(self):
        self.load_objects()
        if self._post_index:
            self._check_index_overwrite()
            self.post_terms_from_schema()
            self._handle_categories()
            idx_title = self._index_obj.title
            print(f"Index: {idx_title}")
            self._post(self._prepare_index_api_call(idx_title), self._index_obj.contents(raw=True))

        for ver in self._version_objs:
            print(f"Version: {ver.language} / {ver.versionTitle}")
            self._post_version(ver)

        if self._linkset:
            links = [l.contents() for l in self._linkset if not getattr(l, "source_text_oid", None)]
            step = self._post_links_step
            if step <= 0 or step > len(links):
                step = len(links) or 1
            print(f"Links: {len(links)} in batches of {step}")
            for i in range(0, len(links), step):
                self._post("api/links/", links[i : i + step])

    # --- index ---

    def _check_index_overwrite(self):
        response = self._get(self._prepare_index_api_call(self._index_obj.title))
        if "error" in response:
            return
        if not self._overwrite_index:
            raise CopyError(
                f'Index "{self._index_obj.title}" already exists on {self._dest_server}. '
                "Use --noindex to copy only versions/links, or --overwrite-index to replace it."
            )
        print(f'Warning: overwriting the existing index "{self._index_obj.title}" on the destination.')

    # --- terms ---

    def post_terms_from_schema(self):
        terms = set()

        def collect(node):
            if getattr(node, "sharedTitle", None):
                terms.add(node.sharedTitle)
            for child in getattr(node, "children", []):
                collect(child)

        collect(self._index_obj.nodes)
        for struct in self._index_obj.get_alt_structures().values():
            collect(struct)
        terms.update(self._index_obj.categories)
        if getattr(self._index_obj, "collective_title", None):
            terms.add(self._index_obj.collective_title)

        for name in sorted(terms):
            self._ensure_term(name, required=False)

    def _ensure_term(self, name, required=True):
        """
        Make sure the Term exists on the destination, uploading it from here if needed.
        `required=False` is for names that may not be Terms at all (e.g. category names whose
        sharedTitle differs), which are skipped when the local DB has no such Term either.
        """
        if name in self._checked_terms:
            return
        self._checked_terms.add(name)
        response = self._get(f"api/terms/{urllib.parse.quote(name)}")
        if response.get("error") != "Term does not exist.":
            return
        t = Term().load({"name": name}) or Term().load_by_title(name)
        if t is None:
            if required:
                raise CopyError(f"Necessary Term {name} not present on this environment")
            return
        print(f"Term: {t.name}")
        self._post(f"api/terms/{urllib.parse.quote(t.name)}", t.contents())

    # --- categories ---

    def _handle_categories(self):
        categories = self._index_obj.categories
        dest_category = self._get("api/category/{}".format("/".join(urllib.parse.quote(c) for c in categories)))
        if dest_category.get("error") != "Category not found":
            return
        if dest_category.get("closest_parent"):
            cat_index = len(dest_category["closest_parent"]["path"])
        else:
            cat_index = 0

        for i in range(cat_index + 1, len(categories) + 1):
            c = Category().load({"path": categories[:i]})
            if c is None:
                raise CopyError(f"Necessary category for this index is missing. Path {categories[:i]} was not found")
            if getattr(c, "sharedTitle", None):
                self._ensure_term(c.sharedTitle)
            print(f"Category: {'/'.join(c.path)}")
            self._post("api/category", c.contents())

    # --- versions ---

    def _post_version(self, ver):
        for attempt in range(NO_INDEX_RETRIES + 1):
            try:
                return self._post("api/versions/", ver.contents(), extra={"count_after": 1})
            except CopyError as e:
                if "No index named" not in str(e) or attempt == NO_INDEX_RETRIES:
                    raise
                print(f"Destination doesn't know the index yet; retrying in {NO_INDEX_RETRY_SECONDS}s")
                time.sleep(NO_INDEX_RETRY_SECONDS)

    # --- http ---

    @staticmethod
    def _prepare_index_api_call(index_title):
        return "api/v2/raw/index/{}".format(urllib.parse.quote(index_title.replace(" ", "_")))

    def _get(self, url):
        response = requests.get(f"{self._dest_server}/{url}", headers=HEADERS)
        try:
            return response.json()
        except ValueError:
            raise CopyError(f"GET {url}: HTTP {response.status_code}, non-JSON response")

    def _post(self, url, payload, extra=None):
        data = {"json": json.dumps(payload), "apikey": self._apikey, **(extra or {})}
        response = requests.post(f"{self._dest_server}/{url}", data=data, headers=HEADERS)
        try:
            body = response.json()
        except ValueError:
            body = None
        if not response.ok or body is None or (isinstance(body, dict) and "error" in body):
            if isinstance(body, dict):
                detail = body.get("error")
            else:
                # An HTML error page: its <title> names the exception (e.g. "DoesNotExist at /api/terms/X").
                title = re.search(r"<title>(.*?)</title>", response.text, re.S)
                detail = " ".join(title.group(1).split()) if title else response.text[:300]
            raise CopyError(f"POST {url}: HTTP {response.status_code}: {detail}")
        if isinstance(body, list):
            errors = [r["error"] for r in body if isinstance(r, dict) and "error" in r]
            if errors:
                raise CopyError(f"POST {url}: {len(errors)} error(s), first: {errors[0]}")
        if isinstance(body, dict) and "task_id" in body:
            print(f"  queued (task {body['task_id']})")
        else:
            print("  ok")
        return body


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("title", help="title of the index to copy")
    parser.add_argument(
        "--noindex",
        dest="post_index",
        action="store_false",
        help="don't post the Index (nor its Terms and Categories); only versions and links",
    )
    parser.add_argument(
        "--overwrite-index",
        action="store_true",
        help="replace the Index on the destination if it already exists (refused by default)",
    )
    parser.add_argument(
        "-v",
        "--versionlist",
        help="pipe separated version list: lang:versionTitle. To copy all versions, simply input 'all'",
    )
    parser.add_argument("-k", "--apikey", help="non default api key", default=SEFARIA_BOT_API_KEY)
    parser.add_argument(
        "-d", "--destination_server", required=True, help="destination server, e.g. https://www.sefaria.org"
    )
    parser.add_argument(
        "-l",
        "--links",
        default=0,
        type=int,
        help="Enter '1' to move only manual links, '2' to move auto links on this text as well",
    )
    parser.add_argument(
        "-s",
        "--step",
        default=-1,
        type=int,
        help="Enter step size for link posting.  Size of 400 means links are posted 400 at a time.",
    )
    args = parser.parse_args()
    if not args.apikey:
        parser.error("The API key must be supplied or be present by default on the server")
    if args.versionlist and args.versionlist != "all":
        version_arr = []
        for versionstr in args.versionlist.split("|"):
            lang_vtitle = versionstr.split(":", 1)
            version_arr.append({"language": lang_vtitle[0], "versionTitle": lang_vtitle[1]})
        args.versionlist = version_arr

    copier = ServerTextCopier(
        args.destination_server,
        args.apikey,
        args.title,
        post_index=args.post_index,
        versions=args.versionlist,
        post_links=args.links,
        step=args.step,
        overwrite_index=args.overwrite_index,
    )
    try:
        copier.do_copy()
    except CopyError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
