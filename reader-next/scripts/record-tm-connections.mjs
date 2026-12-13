#!/usr/bin/env node
/**
 * Records answers of the text model's connections APIs (`/api/tm/links`, `/api/tm/related`; docs/text-data-model/new-apis.md) into
 * fixtures/api-tm/connections/, for the unit tests beside src/lib/connections. The answers are a server's, never written by hand:
 *
 *   node scripts/record-tm-connections.mjs [origin]      (default http://localhost:8000: a Django on the Postgres text model)
 */
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const origin = process.argv[2] ?? "http://localhost:8000";
const out = join(dirname(fileURLToPath(import.meta.url)), "..", "fixtures", "api-tm", "connections");

/** file -> path and query under /api/tm/ */
const REQUESTS = {
  "links-summary-berakhot-2a.json": "links/Berakhot_2a/summary",
  "links-summary-berakhot-2a-1-3.json": "links/Berakhot_2a%3A1-3/summary",
  "links-summary-psalms-23.json": "links/Psalms_23/summary",
  "links-list-berakhot-2a-1-rashi.json": "links/Berakhot_2a%3A1?name=Rashi&category=Commentary&limit=20&text=1",
  "links-list-psalms-23-1-midrash-he.json": "links/Psalms_23%3A1?name=Midrash&sort=he&limit=5&text=1",
  "links-list-berakhot-2a-into-rashi.json": "links/Berakhot_2a?index=Rashi+on+Berakhot&limit=1000",
  "related-genesis-1.json": "related/Genesis_1",
  "related-berakhot-2a.json": "related/Berakhot_2a",
  "related-pirkei-avot-1-1.json": "related/Pirkei_Avot_1%3A1",
  "websites-psalms-23-1.json": "related/Psalms_23%3A1/websites?limit=1000",
  "websites-mishnah-sanhedrin-4-5-page-1.json": "related/Mishnah_Sanhedrin_4%3A5/websites?limit=10",
  "websites-mishnah-sanhedrin-4-5-page-2.json": "related/Mishnah_Sanhedrin_4%3A5/websites?offset=10&limit=10",
};

await mkdir(out, { recursive: true });
const requests = {};
for (const [file, path] of Object.entries(REQUESTS)) {
  const r = await fetch(`${origin}/api/tm/${path}`);
  if (!r.ok) {
    console.error(`${r.status} ${path}`);
    process.exitCode = 1;
    continue;
  }
  const text = await r.text();
  JSON.parse(text);
  await writeFile(join(out, file), text + "\n");
  requests[`/api/tm/${path}`] = file;
  console.log(`${file}  ${text.length} bytes`);
}
await writeFile(join(out, "requests.json"), JSON.stringify(requests) + "\n");
