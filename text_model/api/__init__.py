"""Read APIs written directly on the relational text model (`/api/tm/...`), for clients that do not need MongoDB's
document shapes (reader-next). Contract: docs/text-data-model/new-apis.md. One module per domain; each exports
`urlpatterns`, joined in `text_model/api/urls.py`."""
