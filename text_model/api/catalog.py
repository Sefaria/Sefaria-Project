"""Catalog endpoints of `/api/tm/` (contract: docs/text-data-model/new-apis.md, "Book, catalog, names").

* `terms`: the Hebrew name of every term of the library, by its English name. The reader's server read it out of the
  9 MB `/data.js` page; this is the same dictionary (`library.get_simple_term_mapping()`, kept in memory) with only
  the half that is read.

The library's table of contents tree stays on `/api/index`: it is served from memory, as fast on Postgres as on
MongoDB, and reader-next reads all but two fields of it (new-apis.md gives the numbers).
"""

from django.urls import path

from text_model.api.common import tm_json, tm_view


@tm_view
def terms(request):
    from sefaria.model import library

    mapping = library.get_simple_term_mapping()
    return tm_json({"terms": {name: names["he"] for name, names in mapping.items() if names.get("he")}})


urlpatterns = [
    path("terms", terms),
]
