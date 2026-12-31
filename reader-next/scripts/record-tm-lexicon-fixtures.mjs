#!/usr/bin/env node
/**
 * Records answers of the text model's lexicon endpoint (`/api/tm/words/<word>`; Django `text_model/api/lexicon.py`) into
 * fixtures/api-tm/lexicon/, for the unit tests of the adapter that reads them (src/lib/lexicon/tm-words.test.ts). The answers
 * are real ones, from a Django running on the Postgres text model:
 *
 *   node scripts/record-tm-lexicon-fixtures.mjs [origin]      # default http://localhost:8000
 *
 * `requests.json` maps each request (path and query, as the adapter sends it) to its file. Files are written minified, as
 * scripts/fixtures/scrub.mjs --check wants them; the answers hold dictionary entries only (no user data).
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ORIGIN = (process.argv[2] ?? process.env.TM_LIVE ?? "http://localhost:8000").replace(/\/$/, "");
const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "fixtures", "api-tm", "lexicon");

/** As src/lib/lexicon/tm-words.ts asks: the NFC word percent-encoded, `ref` when the word was selected in a text. */
const words = (file, word, ref) => [file, `/api/tm/words/${encodeURIComponent(word.normalize("NFC"))}${ref ? `?${new URLSearchParams({ ref })}` : ""}`];

const CASES = [
  // as selected in Genesis 1:1: BDB Augmented Strong, Jastrow, BDB (the old path's fixture: api/genesis-1/words-bereshit.json)
  words("words-bereshit-genesis-1-1.json", "בְּרֵאשִׁ֖ית", "Genesis 1:1"),
  // typed into the dictionary box (no ref): Jastrow and Klein, several entries each
  words("words-abba.json", "אבא"),
  // a form that marks its primary entry, which comes first
  words("words-amar.json", "אמר"),
  // BDB: alternative headwords, ordinals, "all cited" (stored only on some entries)
  words("words-hametz.json", "חמץ"),
  // no entry
  words("words-none.json", "קקקקקק"),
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
writeFileSync(join(OUT, "requests.json"), JSON.stringify(requests) + "\n");
