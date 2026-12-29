// The colour bar beside a source. In production this comes from the library's own index; here from a saved title list.
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { LIBRARY } from './config.ts';
const FILE = new URL('../../data/categories.json', import.meta.url);
let byTitle: Record<string, string> = existsSync(FILE) ? JSON.parse(readFileSync(FILE, 'utf8')) : {};
/** Fetches the title list once if it is missing. Colours are decoration, so a failure only leaves the bars blue. */
export async function loadCategories() {
  if (existsSync(FILE)) return;
  const out: Record<string, string> = {};
  const walk = (nodes: any[], path: string[]) => { for (const n of nodes) { if (n.title) out[n.title] = path.includes('Commentary') ? 'Commentary' : path[0]; if (n.contents) walk(n.contents, [...path, n.category]); } };
  walk(await (await fetch(LIBRARY + '/api/index', { signal: AbortSignal.timeout(60000) })).json() as any[], []);
  byTitle = out;
  try { mkdirSync(new URL('.', FILE), { recursive: true }); writeFileSync(FILE, JSON.stringify(out)); } catch { /* read-only disk: keep it in memory */ }
}
const COLOURS: Record<string, string> = {
  Tanakh: '#004e5f', Mishnah: '#5a99b7', Talmud: '#ccb479', Midrash: '#5d956f', Halakhah: '#802f3e', Kabbalah: '#594176', 'Jewish Thought': '#7f85a9', Liturgy: '#ab4e66',
  Tosefta: '#00827f', Chasidut: '#97b386', Musar: '#7c406f', Responsa: '#cb6158', 'Second Temple': '#c7a7b4', Commentary: '#4871bf', Targum: '#6b844a', Reference: '#d4896c',
};
export function colourOf(ref: string): string {
  // "Rashi on Genesis 1:1" -> drop words from the end until a known title is left.
  // Some old citations end in spaces or a comma: every step must remove something, or this never ends.
  for (let t = ref; t; t = t.replace(/[\s,]+$|[\s,]*[^\s,]+$/, '')) if (byTitle[t]) return COLOURS[byTitle[t]] ?? '#18345d';
  return '#18345d';
}
