import pytest

from sefaria.helper.webpages import mediawiki_title_only

BASE = "https://halachipedia.com/index.php"


@pytest.mark.parametrize(
    "url,expected",
    [
        (f"{BASE}?title=Bosis", f"{BASE}?title=Bosis"),
        (f"{BASE}?title=Bosis&mobileaction=toggle_view_desktop", f"{BASE}?title=Bosis"),
        (f"{BASE}?mobileaction=toggle_view_mobile&title=Bosis", f"{BASE}?title=Bosis"),
        (f"{BASE}?title=Bosis&printable=yes", f"{BASE}?title=Bosis"),
        (f"{BASE}?title=Bosis&fbclid=abc", f"{BASE}?title=Bosis"),
        (f"{BASE}?title=Bosis&old_id=3", f"{BASE}?title=Bosis"),
        (f"{BASE}?title=When_Is_the_Earliest_Time%3F&utm_source=x", f"{BASE}?title=When_Is_the_Earliest_Time%3F"),
        (f"{BASE}?title=Special:Log&limit=250&offset=20", f"{BASE}?title=Special:Log"),
    ],
)
def test_mediawiki_title_only_collapses_views_of_the_current_page(url, expected):
    assert mediawiki_title_only(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        f"{BASE}?title=Bosis&oldid=14568",
        f"{BASE}?oldid=25427&printable=yes",
        f"{BASE}?title=Bosis&diff=next&oldid=6072",
        f"{BASE}?diff-type=inline&diff=next&oldid=1&title=Bosis",
        f"{BASE}?title=Bosis&amp;oldid=1",
        f"{BASE}?title=Bosis&action=history",
        f"{BASE}?title=Special:Search&search=bosis",
        f"{BASE}/Bosis",
        f"{BASE}?curid=12",
    ],
)
def test_mediawiki_title_only_leaves_other_content_unchanged(url):
    assert mediawiki_title_only(url) == url
