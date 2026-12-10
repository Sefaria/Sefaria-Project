# Semantic search: table version and rollback

`SEMANTIC_SEARCH_TABLE_VERSION` selects the backend for `/api/knn-search`: `new`
(chunk_metadata + vectors, the default) or `legacy` (the single-table library_chunks store).
All legacy code and tables remain.

Successful responses carry `X-Sefaria-Semantic-Backend`, naming the backend selected by the
responding worker (also when no results exist), and `Cache-Control: no-store`. The header is
not a SQL trace, a database identity, or proof that every worker in the deployment updated.

## Check which backend answers

`/api/knn-search` requires a Sefaria API key (`sfr_...`) in the `x-api-key` header:

```bash
curl -si -X POST https://www.sefaria.org/api/knn-search \
  -H "x-api-key: $SEFARIA_API_KEY" -H "Content-Type: application/json" \
  -d '{"query": "Resting on the Sabbath", "result_limit": 1}' | grep -i x-sefaria-semantic-backend
```

## Deployment and rollback

Tracked defaults in `sefaria/settings.py`, `sefaria/local_settings_example.py`, and the Helm
`local-settings-file` ConfigMap select `new`. The search helper also defaults to `new`
when the setting is absent. An explicit environment/configuration override can still select
`legacy`. A custom local_settings.py can override the shared default; check the response
header rather than assuming a code deployment changed the effective setting.

For rollback, set `SEMANTIC_SEARCH_TABLE_VERSION=legacy` in the deployment's effective
configuration and restart/roll out the web workers, then check that the header says `legacy`.

Application routing/header regression tests are in
`semantic_search/tests/semantic_search_test.py` and `reader/tests/test_knn_backend_header.py`.
