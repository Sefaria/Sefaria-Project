// Small text helpers shared by the converter, the server renderer and the editor.
export type Dir = 'rtl' | 'ltr';

const RTL = /[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]/;
const LETTER = /\p{L}/u;

/**
 * Direction by majority of the first 200 letters, the same rule as Sefaria.hebrew.isHebrew. Majority beats the
 * browser's first-letter rule (dir="auto") for lines like "Rashi: ..." followed by Hebrew.
 * Returns null when there are no letters, so the text inherits from its surroundings.
 */
export function textDir(text: string): Dir | null {
  let rtl = 0, all = 0;
  for (const ch of text) {
    if (!LETTER.test(ch)) continue;
    all++;
    if (RTL.test(ch)) rtl++;
    if (all === 200) break;
  }
  return all === 0 ? null : rtl * 2 > all ? 'rtl' : 'ltr';
}

export const esc = (s: unknown) => String(s ?? '').replace(/[&<>"\u0001]/g, (c) => ({ '\u0001': '', '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!);

/** Returns a link that is safe to put in an href, or null. Bare domains typed by authors get https://. */
export function safeHref(raw: unknown): string | null {
  if (typeof raw !== 'string') return null;
  // Browsers ignore control characters and whitespace inside a scheme, so strip them before looking at it.
  const v = raw.trim().replace(/[\u0000-\u001f]/g, '');
  if (!v) return null;
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(v.replace(/\s/g, ''));
  if (!scheme) return v;
  return /^(https?|mailto|tel|ftp)$/i.test(scheme[1]) ? v : /^[a-z0-9-]+(\.[a-z0-9-]+)+$/i.test(scheme[1]) ? 'https://' + v : null;
}

/**
 * The colour formats today's reader lets through (Util.cleanHTML); anything else is not shown today either.
 * Always returned as #rrggbb, because browsers rewrite #ff0 as rgb(255, 255, 0) and the same colour must compare equal.
 */
export function safeColor(raw: unknown): string | null {
  const v = typeof raw === 'string' ? raw.trim().toLowerCase() : '';
  const rgb = /^rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)$/.exec(v);
  if (rgb) return '#' + rgb.slice(1).map((n) => Math.min(255, Number(n)).toString(16).padStart(2, '0')).join('');
  if (/^#[0-9a-f]{3}$/.test(v)) return '#' + [...v.slice(1)].map((c) => c + c).join('');
  return /^#([0-9a-f]{6}|[0-9a-f]{8}|[0-9a-f]{4})$/.test(v) ? v : null;
}

/** "Rashi on Genesis 1:1" -> "/Rashi_on_Genesis.1.1", as Sefaria.normRef does. */
export const refPath = (ref: string) => {
  const m = /^(.*?)(?: ([\d:abד\-–, ]+))?$/.exec(ref.trim())!;
  return '/' + encodeURI((m[1] + (m[2] ? '.' + m[2].replace(/:/g, '.') : '')).replace(/ /g, '_')).replace(/[?,]/g, encodeURIComponent);
};

export type MediaKind = 'image' | 'audio' | 'video' | 'soundcloud' | 'spotify' | 'unknown';
/** Same categories as SheetMedia in today's reader, but matched on the parsed host so no other site can be framed. */
export function mediaInfo(src: unknown): { kind: MediaKind; url: string; height?: number } {
  let u: URL;
  try { u = new URL(String(src).startsWith('//') ? 'https:' + src : String(src)); } catch { return { kind: 'unknown', url: '' }; }
  if (!/^https?:$/.test(u.protocol)) return { kind: 'unknown', url: '' };
  const host = u.hostname.replace(/^www\./, ''), url = u.href;
  if (/\.(jpe?g|gif|png)$/i.test(u.pathname)) return { kind: 'image', url };
  if (/\.mp3$/i.test(u.pathname)) return { kind: 'audio', url };
  if (/^youtube(-nocookie)?\.com$/.test(host) && u.pathname.startsWith('/embed/')) return { kind: 'video', url };
  if (host === 'player.vimeo.com') return { kind: 'video', url };
  if (host === 'w.soundcloud.com') return { kind: 'soundcloud', url, height: 166 };
  if (host === 'open.spotify.com' && u.pathname.startsWith('/embed/')) return { kind: 'spotify', url, height: u.pathname.split('/')[2] === 'episode' ? 152 : 80 };
  return { kind: 'unknown', url };
}
