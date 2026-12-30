/**
 * The newsletter sign-up page's strings, copied from the site's Weblate files (static/js/sefaria/i18n/interface/{en,he}.json), which are
 * outside this package's build. `node scripts/gen-newsletter-strings.mjs` writes src/lib/newsletter/strings.gen.json; `--check` fails
 * when it is stale.
 */
import { readFileSync, writeFileSync } from "node:fs";

const read = (lang) => JSON.parse(readFileSync(new URL(`../../static/js/sefaria/i18n/interface/${lang}.json`, import.meta.url), "utf8"));
const out = new URL("../src/lib/newsletter/strings.gen.json", import.meta.url);
const en = read("en");
const he = read("he");
const PREFIX = "newsletter_sign_up_page.";
/** Shared strings the form uses too. */
const EXTRA = ["common.email_address", "common.first_name", "common.last_name", "common.loading"];
const missing = EXTRA.filter((k) => !(k in en));
if (missing.length) {
  console.error(`not in the site's strings any more: ${missing.join(", ")}`);
  process.exit(1);
}
const keys = Object.keys(en).filter((k) => k.startsWith(PREFIX) || EXTRA.includes(k)).sort();
const text = `${JSON.stringify(Object.fromEntries(keys.map((k) => [k, { en: en[k], he: he[k] || en[k] }])), null, 2)}\n`;
if (process.argv.includes("--check")) {
  if (readFileSync(out, "utf8") !== text) {
    console.error("src/lib/newsletter/strings.gen.json is stale: run node scripts/gen-newsletter-strings.mjs");
    process.exit(1);
  }
} else writeFileSync(out, text);
console.log(`${keys.length} strings`);
