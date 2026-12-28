"""
Parallel passages: where else in the library a text's wording appears.

Our own search runs as a separate service (PARALLELS_SEARCH_URL). Dicta's public parallels tool is asked only by the comparison page.
Both are returned in one shape, so the page can line them up.
"""

import json

import requests
from django.conf import settings

from sefaria.model import Ref
from sefaria.system.exceptions import InputError
from sefaria.utils.hebrew import hebrew_term

DICTA_URL = "https://parallels-3-0a.loadbalancer.dicta.org.il/parallels/api/findincorpus"
DICTA_PARAMS = {"minthreshold": 5, "maxdistance": 10}
DICTA_HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Origin": "https://parallels.dicta.org.il",
    "Referer": "https://parallels.dicta.org.il/",
}
TIMEOUT = 180  # seconds: thousands of words take a while. Under gunicorn's own limit
CONTEXT_CHARS = 90


class ParallelsError(Exception):
    """The search service refused the question or could not answer. `status` is what to tell the client."""

    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def _names(ref_id):
    """What to call a ref in URL form ("Berakhot.2a.1"), in English and Hebrew, with its URL, book and categories"""
    try:
        oref = Ref(ref_id)
        index = oref.index
        return {
            "ref": oref.normal(),
            "heRef": oref.he_normal(),
            "url": oref.url(),
            "indexTitle": index.title,
            "heIndexTitle": index.get_title("he"),
            "categories": index.categories,
            "heCategories": [hebrew_term(c) or c for c in index.categories],
        }
    except (InputError, AttributeError, KeyError):
        # A book this database doesn't have
        return _names_of_unknown(ref_id.replace("_", " "), None)


def _names_of_unknown(ref, he_ref, title=None, he_title=None):
    return {
        "ref": ref,
        "heRef": he_ref,
        "url": None,
        "indexTitle": title or ref,
        "heIndexTitle": he_title or he_ref,
        "categories": [],
        "heCategories": [],
    }


def _result(ref_id, names, score, start, end, passage):
    return {
        "id": ref_id,
        **names,
        "score": score,
        "query": {"start": start, "end": end},
        "passage": passage,
    }


def find_parallels(text, limit):
    """Our search -> {build, complete, total, results}, best first"""
    try:
        response = requests.post(
            f"{settings.PARALLELS_SEARCH_URL.rstrip('/')}/find", json={"text": text, "texts": True}, timeout=TIMEOUT
        )
        data = response.json()
    except (requests.RequestException, ValueError) as e:
        raise ParallelsError("The parallels search is not available right now") from e
    if response.status_code != 200:
        # 400, 413 and 429 are about the question; the rest is our problem
        status = response.status_code if response.status_code in (400, 413, 429) else 502
        raise ParallelsError(data.get("error", "The parallels search failed"), status)
    results = []
    for hit in data["hits"][:limit]:
        passage = hit["passage"]
        ref_id = passage["ref"] if passage else hit["id"]
        passage = {k: passage[k] for k in ("before", "match", "after", "marks")} if passage else None
        results.append(_result(hit["id"], _names(ref_id), hit["score"], *hit["qchars"], passage))
    return {"build": data["build"], "complete": data["complete"], "total": len(data["hits"]), "results": results}


def find_dicta_parallels(text, limit):
    """Dicta's search, in the same shape. Results from books that Sefaria doesn't have get `in_sefaria: false`"""
    try:
        response = requests.post(
            DICTA_URL, params=DICTA_PARAMS, data={"text": text}, headers=DICTA_HEADERS, timeout=TIMEOUT
        )
        response.raise_for_status()
        data = json.loads(response.content.decode("utf-8-sig"))
        del response  # tens of MB for a long text
    except (requests.RequestException, ValueError) as e:
        raise ParallelsError("Dicta did not answer") from e
    # Every hit repeats the text around it: only what is used is kept
    keys = ("score", "url", "compName", "compNameHe", "compMatchedText", "compStartChar", "compTextLength")
    keys += ("baseStartChar", "baseTextLength")
    hits = [
        {k: hit.get(k) for k in keys} for chunk in data.pop("results", None) or [] for hit in chunk.get("data") or []
    ]
    hits.sort(key=lambda hit: -float(hit["score"] or 0))
    results = []
    for hit in hits[:limit]:
        url = hit.get("url") or ""
        in_sefaria = "sefaria.org/" in url
        if in_sefaria:
            ref_id = requests.utils.unquote(url.split("sefaria.org/", 1)[1])
            names = _names(ref_id)
        else:
            ref_id = url
            # "Dicta OCR Library, Sifrei Chasidut, <author>, <title>, page 2"
            ref, he_ref = hit["compName"], hit["compNameHe"]
            title, he_title = ([x.strip() for x in name.split(",")][-2:][0] for name in (ref, he_ref))
            names = _names_of_unknown(ref, he_ref, title, he_title)
        full, start, length = hit["compMatchedText"], hit["compStartChar"], hit["compTextLength"]
        match = full[start : start + length]
        before, after = full[max(0, start - CONTEXT_CHARS) : start], full[start + length :][:CONTEXT_CHARS]
        passage = {"before": before, "match": match, "after": after, "marks": [[0, len(match)]]}
        q_start = hit["baseStartChar"]
        result = _result(ref_id, names, float(hit["score"]), q_start, q_start + hit["baseTextLength"], passage)
        results.append({**result, "in_sefaria": in_sefaria})
    return {"complete": True, "total": len(hits), "results": results}
