# Linked panels and Claude assets: what is left for a human

Companion to `LINKED_PANELS_AND_ASSETS_PLAN.md`. Each step says where to run it. Repos and worktrees:

| Piece | Local checkout | PR |
|---|---|---|
| Reader (reader-next) | `~/Sefaria/dev/rn-linked-panels/reader-next` (branch `feat/reader-linked-panels`) | Sefaria/Sefaria-Project#4168 |
| Django | `~/Sefaria/dev/sp-linked-assets-api` (branch `feat/linked-assets-api`) | Sefaria/Sefaria-Project#4167 |
| MCP | `~/Sefaria/ai-chatbot/.claude/worktrees/linked-assets` (branch `feat/mcp-linked-assets`) | Sefaria/ai-chatbot#340, stacked on #336 |
| Social specs and code | `~/Sefaria/dev/sefaria-social` (branches `m/claude-assets-specs`, `m/claude-assets`) | Sefaria/sefaria-social#42, #43 |

Order: 1 → 2 → 3 can happen now. 4 needs 1. 5–8 are for staging and production. 9 is before real users.

---

## 1. Approve Social specs 060–064 (only you can)

First read the specs and `docs/decisions/0015-claude-assets.md` on #42. Then, on the spec branch:

```bash
cd ~/Sefaria/dev/sefaria-social && git fetch origin && git switch m/claude-assets-specs && git pull
```

```bash
for n in 060 061 062 063 064; do npm run factory -- approve $n --by akiva@sefaria.org && npm run factory -- compile $n; done
```

```bash
git add specs/approvals.json specs/ factory/ && git commit -m "factory: approve specs 060-064 (Claude assets)" && git push
```

Then rebase the code PR on it so `spec-gate` passes:

```bash
git switch m/claude-assets && git rebase m/claude-assets-specs && npm run factory -- gate --base origin/main && git push --force-with-lease
```

If you change a spec instead, the code PR's work orders must be recompiled before the gate passes.

## 2. Record the reader's new e2e recordings

The new specs `linked-panels`, `asset-panel` and `assets-sidebar` have no recorded API answers, so CI's replay reports misses.

```bash
cd ~/Sefaria/dev/rn-linked-panels/reader-next
```

Run the three specs in `auto` mode (records whatever is missing from the live API):

```bash
E2E_API_MODE=auto npx playwright test e2e/linked-panels.spec.ts e2e/asset-panel.spec.ts e2e/assets-sidebar.spec.ts
```

Pack (scrubs personal data, writes the bundle, updates `e2e/cassette.lock`):

```bash
node scripts/cassette/bundle.mjs pack --out /tmp/cassette
```

Upload the asset it prints **before** pushing the lock (maintainers only), then commit the lock:

```bash
gh release upload reader-next-e2e-cassette /tmp/cassette/reader-next-e2e-cassette-<hash>.tar.gz --repo Sefaria/Sefaria-Project
```

```bash
node scripts/cassette/bundle.mjs verify && git add e2e/cassette.lock && git commit -m "test(e2e): recordings for linked panels and assets" && git push
```

If someone else publishes a bundle in between, re-run the suite on top of theirs and pack again; a bundle is never replaced.

## 3. Resolve the overlap with the findings PR (#4159)

Both touch `ResourcesView`, `SIDEBAR_MODES` (`src/lib/connections/url.ts`) and `LABS` (`src/lib/labs.ts`). Whichever merges second:

```bash
cd ~/Sefaria/dev/rn-linked-panels && git fetch origin && git rebase origin/master
```

Keep both sides: both labs in `LABS`, both modes in `SIDEBAR_MODES`, both rows in `ResourcesView`. Then:

```bash
cd reader-next && npx tsc --noEmit && npm test && git push --force-with-lease
```

## 4. Run the whole chain on your machine

**Done on 2026-11-29, and it worked**: `save_asset` through the MCP, Django's token trade and ref expansion, Social's save, verify, publish,
the sidebar read, and the reader (row, verified badge, open beside the text, linked both ways, Claude's reader link). The commands
below are the ones that run; the scratch copies are in this session's `scratchpad/e2e/`. Four processes, four terminals.

**a. Django** (the #4167 worktree, Python from `Sefaria-Project/.venv312`). The worktree has no `local_settings.py`; make one that loads
the main checkout's and adds the Social and MCP keys (gitignored). An older main `local_settings.py` also lacks `SENTINEL_MASTER_SET`
and the GenCache DB numbers the branch needs, so define those first:

```python
# ~/Sefaria/dev/sp-linked-assets-api/sefaria/local_settings.py
SENTINEL_MASTER_SET = "mymaster"; DEFAULT_CACHE_DB_NUM = 4; SHARED_CACHE_DB_NUM = 5; GENCACHE_REDIS_DB_NUM = 6
GENCACHE_CHECK_INTERVAL_SECONDS = 2; GENCACHE_JITTER_MAX_SECONDS = 3; DEPLOY_ENV = ""
exec(open("/Users/akiva/Sefaria/dev/Sefaria-Project/sefaria/local_settings.py").read())
SOCIAL_TOKEN_PRIVATE_KEYS = [{"kid": "dev", "pem": open("/path/to/social-dev.pem").read()}]  # openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out social-dev.pem
SOCIAL_TOKEN_ISSUER = "http://localhost:8000"
```

```bash
cd ~/Sefaria/dev/sp-linked-assets-api && MCP_TOKEN_SECRET=<a random string> ../Sefaria-Project/.venv312/bin/python manage.py runserver 8000 --noreload
```

The library takes a minute or two to load. Then check the new route:

```bash
curl -s -X POST localhost:8000/api/refs/expand -H 'content-type: application/json' -d '{"refs":["Genesis 1:1-5","Genesis 1:99"]}'
```

**b. Social** (#43), in its own worktree and database so your `main` checkout and dev data are untouched:

```bash
cd ~/Sefaria/dev/sefaria-social && git fetch origin && git worktree add ../sefaria-social-assets origin/m/claude-assets --detach && cd ../sefaria-social-assets && npm ci && createdb sefaria_social_assets_e2e
```

```bash
export DATABASE_URL=postgres://localhost:5432/sefaria_social_assets_e2e SOCIAL_JWKS_URL=http://localhost:8000/.well-known/sefaria-social-jwks.json SOCIAL_TOKEN_ISSUER=http://localhost:8000 SEFARIA_API_ORIGIN=http://localhost:8000 SOCIAL_ALLOWED_ORIGINS=http://localhost:3130 USER_DELETED_WEBHOOK_SECRET=dev-only-secret ASSET_CONTENT_SECRET=dev-only-content-secret && npm run db:migrate && npm run dev
```

Asset files are served from `http://127.0.0.1:3200`, the dev content address (on a Mac this needs #43's `ae00751`, which makes the
dev server answer on 127.0.0.1 as well as `[::1]`).

**c. MCP** (#340). The MCP is its own process, `python -m mcp_server` on 8088, not the Django `runserver`:

```bash
cd ~/Sefaria/ai-chatbot/.claude/worktrees/linked-assets/server && MCP_TOKEN_SECRET=<same as Django> MCP_OAUTH_SIGNING_KEY=<a random string> MCP_OAUTH_ISSUER=http://localhost:8088 SEFARIA_MCP_PUBLIC_URL=http://localhost:8088 SEFARIA_MCP_PORT=8088 SEFARIA_API_BASE_URL=http://localhost:8000 SOCIAL_API_BASE_URL=http://localhost:3200 SEFARIA_WEB_URL=http://localhost:3130 .venv/bin/python -m mcp_server
```

Signing in from Claude also needs the chatbot's Django (`python manage.py runserver 8001`, the OAuth server) with the same
`MCP_OAUTH_SIGNING_KEY`, and Django's `/api/mcp/authorize`. The 2026-11-29 run skipped that sign-in: it minted a `sheets assets` access
token for a local test user with `mcp_auth.access_tokens.issue` and called `save_asset` with the fastmcp client (`scratchpad/e2e/save.py`).

**d. Reader**. The sidebar row needs a Social surface configured, not just the API address. Use the launch config `reader-linked-social`, or:

```bash
cd ~/Sefaria/dev/rn-linked-panels/reader-next && PORT=3130 PUBLIC_LABS=linked_panels,social PUBLIC_SOCIAL_DEV_ENTRY=http://localhost:3200/src/surface/entry.ts PUBLIC_SOCIAL_ORIGINS=http://localhost:3200 PUBLIC_SOCIAL_API_ORIGIN=http://localhost:3200 npm run dev
```

**The test.** Save an asset with `save_asset` and check that it returns a reader link (`/Genesis.1.1-5?a2=<id>@<version>&link=2-1`).
Publishing first answers 403 `asset.not_verified`. Verify the profile (step 8) and publish
(`POST /api/v1/claude-assets/<id>/publish` with the user's Social token). Then open `localhost:3130/Genesis.1.3?with=all` at desktop
width: **Interactive Pages (1)** is under Resources. Close the Library Assistant first, because it opens over the sidebar.

## 5. Asset content domain

A separate registrable domain, not under `sefaria.org` and not Social's API host, with TLS, pointed at the Social server.
This is what isolates asset scripts from Sefaria cookies. For each environment set on Social:

- `ASSET_CONTENT_ORIGIN=https://<the domain>`
- `SOCIAL_ALLOWED_ORIGINS=<the reader's origins, comma-separated>` (also the content's `frame-ancestors`)

Generate the secret once per environment and put it in that environment's SOPS secret:

```bash
openssl rand -base64 32
```

→ `ASSET_CONTENT_SECRET`. Without it, shiurim get no open-network URL; public URLs still work.

Social checks the content origin against `request.url`; behind a proxy that rewrites `Host`, confirm it sees the public host.

## 6. Trusted CDN list and the bucket

- **CDN list.** Default `ASSET_TRUSTED_CDNS`: cdnjs.cloudflare.com, cdn.jsdelivr.net, unpkg.com, fonts.googleapis.com, fonts.gstatic.com.
  Edit it if needed and decide `ASSET_TRUSTED_CDNS_ENABLED=true|false` (off by default). The same list is in the reader
  (`TRUSTED_CDNS` in `src/features/assets/source.ts`) for local files; keep them equal.
- **Bucket.** Asset files use the same `ObjectStore` as recordings (`assets/<assetId>/<sha256>.html`). No bucket adapter exists
  yet; files are on local disk. The recordings bucket task covers both.
- Limits, if you want to change them: `ASSET_MAX_BYTES` (5 MB), `ASSET_DAILY_LIMIT` (20), `ASSET_MAX_SEGMENTS` (2000).

All of these go in `deploy/helm/values.yaml` (defaults) or the environment's secret (secrets).

## 7. Deploy and wire up

1. **Django #4167** first: Social answers every save with 503 `asset.refs_unavailable` until `POST /api/refs/expand` exists.
   If Social should call a host other than `https://www.sefaria.org`, set `SEFARIA_API_ORIGIN` on Social.
2. **Social #43** with the settings from steps 5–6.
3. **MCP #340** (after #336) with `SOCIAL_API_BASE_URL=https://<Social API host>` on the MCP process. Unset, `save_asset` says saving is not set up.
4. **Reader #4168**: set `PUBLIC_SOCIAL_API_ORIGIN` to Social's API host so the sidebar row appears. The row only exists where the
   Social surface is configured too (`PUBLIC_SOCIAL_MANIFEST_URL` and `PUBLIC_SOCIAL_ORIGINS`), as it already is wherever Social runs. Turn the lab on with
   `PUBLIC_LABS` or remote config `feature.reader.labs.linked_panels`.

To try a branch on a dev cauldron before staging, use the cauldrons repo's `create-cauldron.sh --name <name> --branch <slug>`.

## 8. Verify the first authors, and take-downs

Against the environment's Social database:

```bash
DATABASE_URL=<env db url> npm run verify-profile -- @handle --by "Akiva Berger"
```

Undo with `--off`. Take an asset down, or restore it:

```bash
DATABASE_URL=<env db url> npm run asset-takedown -- <assetId>
```

```bash
DATABASE_URL=<env db url> npm run asset-takedown -- <assetId> --restore
```

## 9. Before real users

- **MCP users reconnect.** Existing grants are `sheets` only; `save_asset` appears after they disconnect and reconnect the connector.
- **Security review** of the sandbox, content origin, CSP, the shiur grant's residual risk (decision 0015 point 6) and import's address checks.
- **Not yet tested:** a recorded shiur replaying an asset; Storybook for `ResourcesView` and `DisplaySettingsMenu`. Run Storybook:

```bash
cd ~/Sefaria/dev/rn-linked-panels/reader-next && npm run storybook
```

## Found by the 2026-11-29 run

- **Fixed on #4168** (`fc8390e1d9`): the Interactive Pages row waited for Sefaria's `/api/related` counts, so it never showed when
  `/api/related` failed. The live `/api/related/Genesis 1` answered 504 after 15 seconds during the run.
- **Fixed on #43** (`ae00751`): content URLs default to `http://127.0.0.1:3200`, but `vite dev` listened only on `[::1]` on a Mac,
  so local asset links refused to connect. A serve-only plugin now also answers on 127.0.0.1. `.data/` is now ignored at any depth
  (the dev object store writes `app/.data`).
