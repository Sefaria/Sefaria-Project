"""`/api/tm/...`: every domain module of `text_model.api` that exists contributes its `urlpatterns`."""

import importlib

DOMAIN_MODULES = ["text", "links", "related", "book", "catalog", "topics", "lexicon", "notes"]

urlpatterns = []
for _name in DOMAIN_MODULES:
    try:
        _module = importlib.import_module(f"text_model.api.{_name}")
    except ModuleNotFoundError as error:
        if error.name != f"text_model.api.{_name}":
            raise
        continue
    urlpatterns += _module.urlpatterns
