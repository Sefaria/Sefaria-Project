#!/usr/bin/env node
/**
 * Records answers of the text model's text endpoints (`/api/tm/passage`, `/api/tm/versions`; Django `text_model/api/text.py`) into
 * fixtures/api-tm/text/, for the unit tests of the adapters that read them (src/lib/text/tm-passage.test.ts,
 * src/lib/versions/tm-versions.test.ts). The answers are real ones, from a Django running on the Postgres text model:
 *
 *   node scripts/record-tm-text-fixtures.mjs [origin]      # default http://localhost:8000
 *
 * `requests.json` maps each request (path and query, as the adapters send it) to its file. Files are written minified, as
 * scripts/fixtures/scrub.mjs --check wants them; the answers hold library text and version credits only (no user data).
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ORIGIN = (process.argv[2] ?? process.env.TM_LIVE ?? "http://localhost:8000").replace(/\/$/, "");
const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "fixtures", "api-tm", "text");

/** As src/lib/api/tm.ts tmRef: spaces as underscores, the rest percent-encoded. */
const tmRef = (ref) => encodeURIComponent(ref.replace(/ /g, "_"));
const query = (params) => {
  const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined)).toString();
  return q ? `?${q}` : "";
};
const passage = (file, ref, params = {}) => [file, `/api/tm/passage/${tmRef(ref)}${query(params)}`];
const versions = (file, ref, params = {}) => [file, `/api/tm/versions/${tmRef(ref)}${query(params)}`];

const CASES = [
  passage("passage-genesis-1.json", "Genesis 1"),
  passage("passage-genesis-2.json", "Genesis 2"),
  passage("passage-genesis-1-koren.json", "Genesis 1", { translation: "english|The Koren Jerusalem Bible" }),
  // a ref above section level: answered with its first section (`asked`)
  passage("passage-genesis.json", "Genesis"),
  passage("passage-arukh-hashulchan-oc.json", "Arukh HaShulchan, Orach Chaim"),
  // an address with no text (`empty`), and the section the reader opens instead
  passage("passage-rashi-on-genesis-1-3.json", "Rashi on Genesis 1:3"),
  passage("passage-rashi-on-genesis-1-4.json", "Rashi on Genesis 1:4"),
  passage("passage-genesis-1-35.json", "Genesis 1:35"),
  // a daf without its amud: a span of two sections
  passage("passage-berakhot-2.json", "Berakhot 2"),
  passage("passage-berakhot-2a.json", "Berakhot 2a"),
  passage("passage-berakhot-2b.json", "Berakhot 2b"),
  // numbering continued from the section before, a complex text's node
  passage("passage-zohar-bereshit-2.json", "Zohar, Bereshit 2"),
  passage("passage-pesach-haggadah-kadesh.json", "Pesach Haggadah, Kadesh"),
  versions("versions-genesis-1-1.json", "Genesis 1:1"),
  versions("versions-berakhot.json", "Berakhot"),
  versions("translations-genesis-1-1.json", "Genesis 1:1", { role: "translation", text: "1" }),
];

mkdirSync(OUT, { recursive: true });
const requests = {};
for (const [file, path] of CASES) {
  const r = await fetch(ORIGIN + path);
  if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
  writeFileSync(join(OUT, file), JSON.stringify(await r.json()) + "\n");
  requests[path] = file;
  console.log(`${r.status} ${path} -> ${file}`);
}
writeFileSync(join(OUT, "requests.json"), JSON.stringify(requests) + "\n");
