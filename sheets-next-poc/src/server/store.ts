// File store for the prototype. Saves name the revision they are based on; a stale save is refused, never merged silently.
// Every accepted revision is kept.
import { existsSync, mkdirSync, readFileSync, readdirSync, renameSync, writeFileSync } from 'node:fs';
import { convertSheet } from '../shared/convert.ts';
import type { Json, Sheet } from '../shared/types.ts';
import { DJANGO, django, type Caller } from './config.ts';
import { parseDoc, renderDoc } from './render.ts';

const DATA = process.env.SHEETS_DATA ? new URL('file://' + process.env.SHEETS_DATA.replace(/\/?$/, '/')) : new URL('../../data/', import.meta.url);
const legacy = (id: number) => new URL(`legacy/${id}.json`, DATA);
const file = (id: number, name = 'current') => new URL(`sheets/${id}/${name}.json`, DATA);
const write = (at: URL, v: unknown) => { mkdirSync(new URL('.', at), { recursive: true }); const tmp = new URL(at.href + '.tmp'); writeFileSync(tmp, JSON.stringify(v)); renameSync(tmp, at); };

export const listIds = () => (existsSync(new URL('legacy/', DATA)) ? readdirSync(new URL('legacy/', DATA)).map((f) => parseInt(f)).filter(Boolean).sort((a, b) => a - b) : []);
/** Sheets somebody has edited here. */
export const editedIds = () => (existsSync(new URL('sheets/', DATA)) ? readdirSync(new URL('sheets/', DATA)).map(Number).filter(Boolean).sort((a, b) => b - a) : []);
const stored = (id: number): Sheet | null => (existsSync(file(id)) ? JSON.parse(readFileSync(file(id), 'utf8')) : null);

/** Reading never writes: an unconverted sheet is converted in memory and stored only when somebody edits it. */
export async function open(id: number, who: Caller): Promise<Sheet | null> {
  if (!DJANGO) return load(id);
  const mine = stored(id); if (mine) return mine;
  const r = await django(`/api/sheets/${id}?more_data=1`, who);
  if (r.status !== 200 || !/json/.test(r.type)) return null;
  const s = JSON.parse(r.body);
  return s.error && s.error !== 'Sheet updated.' ? null : convertSheet(s);
}
export function load(id: number): Sheet | null {
  const mine = stored(id); if (mine) return mine;
  return existsSync(legacy(id)) ? convertSheet(JSON.parse(readFileSync(legacy(id), 'utf8'))) : null;
}
export const addLegacy = (s: any) => write(legacy(Number(s.id)), s);

export class Conflict extends Error { current: number; constructor(current: number) { super('This sheet was changed somewhere else.'); this.current = current; } }

export async function save(id: number, body: { base: number; title: string; summary: string; doc: Json }, who: Caller): Promise<number> {
  const first = await open(id, who);
  // Look again after waiting: from here to the write nothing else can run, so two saves cannot both win.
  const cur = stored(id) ?? first;
  if (!cur) throw new Error('No such sheet');
  if (body.base !== cur.revision) throw new Conflict(cur.revision);
  const doc = parseDoc(body.doc);
  // Node numbers are public addresses, so the server owns them: every block has one, and none is ever reused.
  const used = new Set<number>();
  let next = cur.nextNode;
  doc.forEach((b) => { if (!Number.isInteger(b.attrs.node) || used.has(b.attrs.node)) throw new Error('Every block needs its own number'); used.add(b.attrs.node); next = Math.max(next, b.attrs.node + 1); });
  if (cur.revision === 1) write(file(id, 'r1'), cur);
  const out: Sheet = { ...cur, revision: cur.revision + 1, title: String(body.title).trim() || 'Untitled', summary: String(body.summary ?? ''), dateModified: new Date().toISOString(), nextNode: next, doc: doc.toJSON() };
  renderDoc(doc, out.contributors); // a document that cannot be shown must not replace one that can
  write(file(id, 'r' + out.revision), out); write(file(id), out);
  return out.revision;
}
