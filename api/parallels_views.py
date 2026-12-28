import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as StillSearching

from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.gzip import gzip_page

from sefaria.client.util import jsonResponse
from sefaria.helper.parallels import TIMEOUT, ParallelsError, find_dicta_parallels, find_parallels
from sefaria.system.cache import get_shared_cache_elem, set_shared_cache_elem

# A long text can take over a minute, and the gateway ends a request after 15 seconds, waiting for a free
# server thread included. So a search that isn't done after WAIT seconds
# goes on in its thread, and the client gets an id to ask for the answer with.
WAIT = 2
KEEP = 600  # seconds an answer is kept
searches = ThreadPoolExecutor(16, thread_name_prefix="parallels")


def _key(search_id):
    return f"parallels_search_{search_id}"


def _answer(search, text, limit):
    """-> (status, body)"""
    try:
        return 200, search(text, limit)
    except ParallelsError as e:
        return e.status, {"error": str(e)}


def _finished(future):
    if future.exception():
        return 500, {"error": "The parallels search failed"}
    return future.result()


class ParallelsEnabledMixin:
    """404 wherever the search service isn't set up"""

    def dispatch(self, request, *args, **kwargs):
        if not settings.PARALLELS_SEARCH_URL:
            raise Http404
        return super().dispatch(request, *args, **kwargs)


@method_decorator(csrf_exempt, name="dispatch")
@method_decorator(gzip_page, name="dispatch")
class Parallels(ParallelsEnabledMixin, View):
    """POST api/parallels: passages in the library that share wording with a text. Documented in docs/openAPI.json"""

    DEFAULT_LIMIT = 100
    MAX_LIMIT = 10000
    MAX_CHARS = 100000  # the service limits the number of words

    search = staticmethod(find_parallels)

    def post(self, request):
        try:
            body = json.loads(request.body)
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return jsonResponse({"error": "The request body must be a JSON object"}, status=400)
        text, limit = body.get("text"), body.get("limit", self.DEFAULT_LIMIT)
        if not isinstance(text, str) or not text.strip():
            return jsonResponse({"error": "Missing or empty 'text'"}, status=400)
        if len(text) > self.MAX_CHARS:
            return jsonResponse({"error": f"'text' can have at most {self.MAX_CHARS} characters"}, status=413)
        if not isinstance(limit, int) or isinstance(limit, bool):
            return jsonResponse({"error": "'limit' must be an integer"}, status=400)
        future = searches.submit(_answer, self.search, text, max(1, min(limit, self.MAX_LIMIT)))
        try:
            status, answer = future.result(timeout=WAIT)
        except StillSearching:
            status, answer = 202, {"id": str(uuid.uuid4()), "status": "searching"}
            key = _key(answer["id"])
            set_shared_cache_elem(key, (202, answer), timeout=TIMEOUT + KEEP)
            future.add_done_callback(lambda f: set_shared_cache_elem(key, _finished(f), timeout=KEEP))
        return jsonResponse(answer, status=status)


@method_decorator(never_cache, name="dispatch")
@method_decorator(
    gzip_page, name="dispatch"
)  # megabytes for a long text, and the gateway's 15 seconds include sending them
class ParallelsAnswer(ParallelsEnabledMixin, View):
    """GET api/parallels/<id>: the answer of a search that took long, or 202 while it is still searching"""

    def get(self, request, search_id):
        found = get_shared_cache_elem(_key(search_id))
        if not found:
            return jsonResponse({"error": "No such search, or its answer is no longer kept"}, status=404)
        status, answer = found
        return jsonResponse(answer, status=status)


class DictaParallels(Parallels):
    """POST api/parallels/dicta: the same question put to Dicta's tool, for the comparison page only. Not documented publicly"""

    search = staticmethod(find_dicta_parallels)


class ParallelsPage(ParallelsEnabledMixin, View):
    def get(self, request):
        return render(request, "parallels.html")
