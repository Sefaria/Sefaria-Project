#!/usr/bin/env node
/**
 * Records answers of the text model's topics APIs (`/api/tm/topic`, `/api/tm/topics`, `/api/tm/texts`; docs/text-data-model/new-apis.md)
 * into fixtures/api-tm/topics/, for the unit tests beside src/lib/topics. The answers are a server's, never written by hand:
 *
 *   node scripts/record-tm-topics.mjs [origin]      (default http://localhost:8000: a Django on the Postgres text model)
 *
 * The topics TOC (1.7 MB) is not recorded: its adapter passes the tree through, and the live test compares it.
 */
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const origin = process.argv[2] ?? "http://localhost:8000";
const out = join(dirname(fileURLToPath(import.meta.url)), "..", "fixtures", "api-tm", "topics");

/** file -> path and query under /api/tm/ (as the client builds it: URLSearchParams) */
const REQUESTS = {
  "topic-parashat-bereshit-en.json": "topic/parashat-bereshit?lang=en&text=70",
  "topic-rashi-he.json": "topic/rashi?lang=he&text=70",
  "topic-torah-portions-en-fr.json": "topic/torah-portions?lang=en&text=70&translation=fr",
  "brief-moses.json": "topic/moses/brief",
  "brief-rav-adda.json": "topic/rav-adda-(ambiguous)/brief",
  "texts.json": `texts?${new URLSearchParams([["ref", "Genesis 1:1"], ["ref", "Berakhot 2a:1-3"], ["ref", "Psalms 23"], ["ref", "Not A Book 3:4"]])}`,
  "topics.json": "topics",
  "pool-general-en.json": "topics/pool/general_en?n=50",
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
