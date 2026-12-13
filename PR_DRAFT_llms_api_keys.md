# PR draft: llms.txt API key summary

**Base:** `master`
**Title:** docs(llms.txt): add API key summary and where to get one

## Body

## What
Adds a short **API Keys** paragraph to `static/llms.txt` (next to the Base URL / Key Endpoints block) so agents know:
- most endpoints work without a key; semantic search (`/api/knn-search`) requires one
- keys are free and created at [Developer Settings](https://www.sefaria.org/settings/developer)
- keys go in the `x-api-key` header

Also updates the "Getting Started" line, which said "no auth required".

## Timing
Developer Settings is staff-only on prod until the public launch. This should merge/deploy with or after that launch so the link works for everyone.

---

## Change to `static/llms.txt`

```diff
diff --git a/static/llms.txt b/static/llms.txt
index 357b15b8eb..b45baabf23 100644
--- a/static/llms.txt
+++ b/static/llms.txt
@@ -41,6 +41,8 @@ If you have questions about appropriate use, email developers@sefaria.org.
 
 **Base URL:** `https://www.sefaria.org`
 
+**API Keys:** Most endpoints work without a key. Semantic search (`/api/knn-search`) requires one. Keys are free: sign in and create one at [Developer Settings](https://www.sefaria.org/settings/developer) (confirm your email, create a project, then add a key). Send it on every call in the `x-api-key` header, e.g. `curl -H "x-api-key: sfr_..." https://www.sefaria.org/api/...`. A key on other endpoints is optional but accepted.
+
 **Key Endpoints:**
 - `GET /api/v3/texts/{ref}` - Retrieve source text (e.g., `/api/v3/texts/Genesis.1.1`)
 - `GET /api/related/{ref}` - Commentaries and cross-references
@@ -82,7 +84,7 @@ Classical texts are Public Domain. Sefaria translations are CC-BY-SA. Some moder
 - [Manuscripts](https://developers.sefaria.org/reference/get-manuscripts.md): Manuscript data for a Ref
 - [Find Refs](https://developers.sefaria.org/reference/post-find-refs.md): Identify text references in arbitrary text
 - [Name](https://developers.sefaria.org/reference/get-name.md): Autocomplete for Refs, titles, authors, topics
-- [Getting Started](https://developers.sefaria.org/reference/getting-started.md): API introduction (no auth required)
+- [Getting Started](https://developers.sefaria.org/reference/getting-started.md): API introduction (most endpoints need no auth; see API Keys above)
 
 ## Key Concepts
 
```
