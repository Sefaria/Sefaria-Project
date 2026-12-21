# Sefaria-Project docs

Index of the docs in this folder. For the agent entry point and conventions, start at [`AGENTS.md`](../AGENTS.md).

## Code areas (what each folder covers)

- [`model/`](./model/README.md): the MongoDB ORM and domain models (Ref, Index, Version, links, topics, linker).
- [`sefaria/`](./sefaria/README.md): the backend package: views and routing, helpers, search, sheets, tracker and history, system (DB, cache, Varnish).
- [`reader/`](./reader/README.md): the Reader Django app, the main web views.
- [`frontend/`](./frontend/README.md): React components and the `Sefaria` JS singleton.
- [`apps/`](./apps/README.md): the smaller Django apps (api, sourcesheets, chatbot, guides and others).
- [`scripts.md`](./scripts.md): the top-level `scripts/` directory.

## Other docs

- [`arch_docs/`](./arch_docs/): architecture write-ups for specific systems.
- [`runbooks/`](./runbooks/): operational procedures (performance triage, linting rollout, semantic-search cutover).
- [`decisions/`](./decisions/): decision records. ADRs will live in `docs/adr/`.
- [`linting.md`](./linting.md): linting and formatting guide.
- [`openAPI.json`](./openAPI.json): the public API reference source.

## Freshness

[`.stamp`](./.stamp) records the commit at which the code-area docs were last audited; the procedure is in `AGENTS.md`.
