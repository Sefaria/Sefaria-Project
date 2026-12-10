from django.utils.cache import cc_delim_re

from .views import SHARED_RESPONSE_ATTR

PER_VISITOR_VARY = {"cookie", "accept-language"}


class SharedResponseMiddleware:
    """Keep the public site_content responses shared-cacheable.

    Session, CSRF and locale middleware add `Vary: Cookie, Accept-Language` and may set or clear
    cookies on any response, though these bodies are the same for every visitor. It sits above
    them in MIDDLEWARE so it sees the response last, and only touches responses the site_content
    views mark.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not getattr(response, SHARED_RESPONSE_ATTR, False):
            return response
        if response.has_header("Vary"):
            kept = [v for v in cc_delim_re.split(response["Vary"]) if v and v.lower() not in PER_VISITOR_VARY]
            if kept:
                response["Vary"] = ", ".join(kept)
            else:
                del response["Vary"]
        response.cookies.clear()
        return response
