import pytest
from django.test import RequestFactory

from sefaria.utils.views_utils import NO_APPLINK_PARAM, mark_no_applink, safe_next_url


class TestMarkNoApplink:
    def test_does_not_duplicate_if_already_marked(self):
        once = mark_no_applink("/next")
        twice = mark_no_applink(once)

        assert twice == once
        assert twice.count(NO_APPLINK_PARAM) == 1

    def test_marks_with_a_non_empty_value(self):
        # The AASA rule matches no_applink with "?*" (at least one character).
        assert mark_no_applink("/next") == f"/next?{NO_APPLINK_PARAM}=1"

    def test_preserves_other_query_params(self):
        assert mark_no_applink("/next?a=1&b=2") == f"/next?a=1&b=2&{NO_APPLINK_PARAM}=1"

    def test_bare_no_applink_with_no_value_gets_a_value(self):
        marked = mark_no_applink(f"/next?{NO_APPLINK_PARAM}")
        assert marked.count(NO_APPLINK_PARAM) == 1
        assert f"{NO_APPLINK_PARAM}=1" in marked

    def test_blank_no_applink_gets_a_value(self):
        marked = mark_no_applink(f"/next?a=1&{NO_APPLINK_PARAM}=")
        assert marked.count(NO_APPLINK_PARAM) == 1
        assert marked == f"/next?a=1&{NO_APPLINK_PARAM}=1"


class TestSafeNextUrl:
    @pytest.fixture
    def request_(self):
        return RequestFactory().get("/", secure=True, HTTP_HOST="testserver")

    @pytest.mark.parametrize("url", ["/Siddur_Sefard,_Weekday_Mincha?lang=he", "https://testserver/texts"])
    def test_same_host_is_kept(self, request_, url):
        assert safe_next_url(request_, url) == url

    @pytest.mark.parametrize(
        "url",
        ["https://evil.example.com/x", "//evil.example.com/x", "http://testserver/x", "javascript:alert(1)", "", None],
    )
    def test_anything_else_becomes_the_default(self, request_, url):
        assert safe_next_url(request_, url) == "/"
        assert safe_next_url(request_, url, default=None) is None
