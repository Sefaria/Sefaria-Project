#!/usr/bin/env node
/**
 * Records answers of the text model's book endpoints (`/api/tm/book`, `/api/tm/book-meta`, `/api/tm/terms`; Django
 * `text_model/api/book.py`, `catalog.py`) into fixtures/api-tm/book/, for the unit tests of the adapters that read them
 * (src/lib/toc/tm-toc.test.ts, src/lib/book/tm-book.test.ts, src/lib/translations/terms.test.ts). The answers are real ones, from a
 * Django running on the Postgres text model:
 *
 *   node scripts/record-tm-book-fixtures.mjs [origin]      # default http://localhost:8000
 *
 * `requests.json` maps each request (path and query, as the adapters send it) to its file. Files are written minified, as
 * scripts/fixtures/scrub.mjs --check wants them; the answers hold library metadata only (no user data).
 */
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ORIGIN = (process.argv[2] ?? process.env.TM_LIVE ?? "http://localhost:8000").replace(/\/$/, "");
const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "fixtures", "api-tm", "book");

/** As src/lib/api/tm.ts tmRef: spaces as underscores, the rest percent-encoded. */
const tmRef = (ref) => encodeURIComponent(ref.replace(/ /g, "_"));
const book = (file, title) => [file, `/api/tm/book/${tmRef(title)}`];
const meta = (file, title) => [file, `/api/tm/book-meta/${tmRef(title)}`];

const CASES = [
  // the books whose old index records are kept (fixtures/api/<book>/index-contracted.json): the two models are compared in unit tests
  book("book-genesis.json", "Genesis"),
  book("book-berakhot.json", "Berakhot"),
  book("book-rashi-on-genesis.json", "Rashi on Genesis"),
  book("book-pesach-haggadah.json", "Pesach Haggadah"),
  book("book-jastrow.json", "Jastrow"),
  book("book-mishneh-torah-foundations.json", "Mishneh Torah, Foundations of the Torah"),
  // three levels deep over dafs, with an alternate structure that lists sections
  book("book-rashi-on-berakhot.json", "Rashi on Berakhot"),
  meta("meta-genesis.json", "Genesis"),
  meta("meta-rashi-on-genesis.json", "Rashi on Genesis"),
  ["terms.json", "/api/tm/terms"],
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
