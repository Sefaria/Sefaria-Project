import json

from django.conf import settings
from django.http import Http404
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from sefaria.client.util import jsonResponse
from sefaria.helper.parallels import ParallelsError, find_dicta_parallels, find_parallels


class ParallelsEnabledMixin:
    """404 wherever the search service isn't set up"""

    def dispatch(self, request, *args, **kwargs):
        if not settings.PARALLELS_SEARCH_URL:
            raise Http404
        return super().dispatch(request, *args, **kwargs)


@method_decorator(csrf_exempt, name="dispatch")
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
        try:
            return jsonResponse(self.search(text, max(1, min(limit, self.MAX_LIMIT))))
        except ParallelsError as e:
            return jsonResponse({"error": str(e)}, status=e.status)


class DictaParallels(Parallels):
    """POST api/parallels/dicta: the same question put to Dicta's tool, for the comparison page only. Not documented publicly"""

    search = staticmethod(find_dicta_parallels)


class ParallelsPage(ParallelsEnabledMixin, View):
    def get(self, request):
        return render(request, "parallels.html")
