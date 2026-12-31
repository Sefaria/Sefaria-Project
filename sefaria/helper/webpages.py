from urllib.parse import urlparse

import regex as re

from sefaria.system.cache import gen_cache


def domain_for_url(url):
    return urlparse(url).netloc


def _refresh_website_cache():
    from sefaria.model.webpage import WebSite

    sites = []
    # the websites the WebSite class reads (MongoDB, or the Postgres face when its domain is served by Postgres)
    for site in WebSite._collection().find({}):
        site.pop("_id", None)
        sites.append(site)
    return sites


gen_cache.register("websites_data", _refresh_website_cache)


def get_website_cache():
    return gen_cache.get("websites_data")


def site_data_for_domain(domain):
    sites = get_website_cache()
    for site in sites:
        for site_domain in site.get("domains", []):
            if site_domain == domain or domain.endswith("." + site_domain):
                return site
    return None


# MediaWiki params whose page shows different text from the current page: an old revision, a diff,
# an edit/history view or a search. URLs with them are left alone so `bad_urls` can exclude them.
# `amp;` catches params escaped as `&amp;`.
_MEDIAWIKI_OTHER_CONTENT_PARAMS = re.compile(r"[?&](amp;)?(oldid|diff|action|search)=")
_MEDIAWIKI_TITLE_PARAM = re.compile(r"[?&](amp;)?title=([^&#]+)")


def mediawiki_title_only(url):
    """
    Reduces a MediaWiki `index.php?title=X&...` URL to `index.php?title=X`, so mobile, printable and
    tracking-param views of a page are one record. URLs for revisions, diffs, edit/history views and
    searches are returned unchanged, since their text differs from the current page.
    """
    if "?" not in url or _MEDIAWIKI_OTHER_CONTENT_PARAMS.search(url):
        return url
    title_match = _MEDIAWIKI_TITLE_PARAM.search(url)
    if not title_match:
        return url
    base = url.split("?", 1)[0]
    return f"{base}?title={title_match.group(2)}"


def normalize_url(url):
    rewrite_rules = {
        "use https": lambda u: re.sub(r"^http://", "https://", u),
        "remove hash": lambda u: re.sub(r"#.*", "", u),
        "remove url params": lambda u: re.sub(r"\?.+", "", u),
        "remove utm params": lambda u: re.sub(r"\?utm_.+", "", u),
        "remove fbclid param": lambda u: re.sub(r"\?fbclid=.+", "", u),
        "remove www": lambda u: re.sub(r"^(https?://)?www\.", r"\1", u),
        "remove mediawiki params": lambda u: re.sub(r"&amp;.+", "", u),
        "remove sort param": lambda u: re.sub(r"\?sort=.+", "", u),
        "remove all params after id": lambda u: re.sub(r"(\?id=\d+).+$", r"\1", u),
        "mediawiki title only": mediawiki_title_only,
    }
    global_rules = ["remove hash", "remove utm params", "remove fbclid param", "remove www", "use https"]
    domain = domain_for_url(url)
    site_rules = global_rules
    site_data = site_data_for_domain(domain)
    if site_data and site_data.get("is_whitelisted"):
        site_rules += [x for x in site_data.get("normalization_rules", []) if x not in global_rules]
    for rule in site_rules:
        url = rewrite_rules[rule](url)
    return url
