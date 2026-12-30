/**
 * The settings pages' strings, copied from the site's Weblate files (static/js/sefaria/i18n/interface/{en,he}.json), which are outside
 * this package's build. `node scripts/gen-settings-strings.mjs` writes src/lib/settings/strings.gen.json; `--check` fails when it is stale.
 */
import { readFileSync, writeFileSync } from "node:fs";

const read = (lang) => JSON.parse(readFileSync(new URL(`../../static/js/sefaria/i18n/interface/${lang}.json`, import.meta.url), "utf8"));
const out = new URL("../src/lib/settings/strings.gen.json", import.meta.url);
const en = read("en");
const he = read("he");
const PREFIXES = ["developer.", "assistant_settings.", "account_settings."];
const EXTRA = [];
const keys = Object.keys(en).filter((k) => PREFIXES.some((p) => k.startsWith(p)) || EXTRA.includes(k)).sort();
const text = `${JSON.stringify(Object.fromEntries(keys.map((k) => [k, { en: en[k], he: he[k] || en[k] }])), null, 2)}\n`;
if (process.argv.includes("--check")) {
  if (readFileSync(out, "utf8") !== text) {
    console.error("src/lib/settings/strings.gen.json is stale: run node scripts/gen-settings-strings.mjs");
    process.exit(1);
  }
} else writeFileSync(out, text);
console.log(`${keys.length} strings`);
