// The colour bar beside a source. In production this comes from the library's own index; here from a saved title list.
import { existsSync, readFileSync } from 'node:fs';
const FILE = new URL('../../data/categories.json', import.meta.url);
const byTitle: Record<string, string> = existsSync(FILE) ? JSON.parse(readFileSync(FILE, 'utf8')) : {};
const COLOURS: Record<string, string> = {
  Tanakh: '#004e5f', Mishnah: '#5a99b7', Talmud: '#ccb479', Midrash: '#5d956f', Halakhah: '#802f3e', Kabbalah: '#594176', 'Jewish Thought': '#7f85a9', Liturgy: '#ab4e66',
  Tosefta: '#00827f', Chasidut: '#97b386', Musar: '#7c406f', Responsa: '#cb6158', 'Second Temple': '#c7a7b4', Commentary: '#4871bf', Targum: '#6b844a', Reference: '#d4896c',
};
export function colourOf(ref: string): string {
  // "Rashi on Genesis 1:1" -> drop words from the end until a known title is left.
  for (let t = ref; t; t = t.replace(/[\s,]*[^\s,]+$/, '')) if (byTitle[t]) return COLOURS[byTitle[t]] ?? '#18345d';
  return '#18345d';
}
