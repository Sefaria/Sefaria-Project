#!/usr/bin/env node
/**
 * Records answers of the text model's page endpoints of the text domain (`/api/tm/translations/<lang>`, `/api/tm/random`;
 * Django `text_model/api/text.py`) into fixtures/api-tm/text/, for the unit tests of the adapters that read them
 * (src/lib/translations/tm-translations.test.ts, src/lib/text/tm-random.test.ts). The answers are real ones, from a Django running on
 * the Postgres text model:
 *
 *   node scripts/record-tm-text-pages.mjs [origin]      # default http://localhost:8000
 *
 * `requests-pages.json` maps each request (path and query, as the adapters send it) to its file (the passages' `requests.json`
 * is record-tm-text-fixtures.mjs's). Files are written minified, as scripts/fixtures/scrub.mjs --check wants them; the answers
 * hold titles, links and refs of the library only (no user data).
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ORIGIN = (process.argv[2] ?? process.env.TM_LIVE ?? "http://localhost:8000").replace(/\/$/, "");
const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "fixtures", "api-tm", "text");

const CASES = [
  // English bundles a commentator's commentaries under its category page; German lists every text with its version
  ["translations-en.json", "/api/tm/translations/en"],
  ["translations-de.json", "/api/tm/translations/de"],
  ["translations-yi.json", "/api/tm/translations/yi"],
  // one random segment (its ref is whatever the server picked when recorded)
  ["random.json", "/api/tm/random"],
];

mkdirSync(OUT, { recursive: true });
const requests = {};
for (const [file, path] of CASES) {
  const r = await fetch(ORIGIN + path);
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  writeFileSync(join(OUT, file), JSON.stringify(await r.json()) + "\n");
  requests[path] = file;
  console.log(`${r.status} ${decodeURIComponent(path)} -> ${file}`);
}
writeFileSync(join(OUT, "requests-pages.json"), JSON.stringify(requests) + "\n");
