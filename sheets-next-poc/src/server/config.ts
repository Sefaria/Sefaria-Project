import { get } from 'node:http';

// Where the prototype runs. With no settings it is a local tool on 127.0.0.1; on a cauldron the chart sets these.
/** Path the site serves it under, for example /sheets-next. nginx strips it before the request arrives. */
export const BASE = (process.env.SHEETS_BASE_PATH ?? '').replace(/\/$/, '');
/** The environment's own Django: supplies sheets and library texts, and says who is staff. */
export const DJANGO = process.env.SHEETS_DJANGO_URL?.replace(/\/$/, '') ?? null;
export const LIBRARY = process.env.LIBRARY_URL ?? 'https://www.sefaria.org';
export const HOST = process.env.SHEETS_HOST ?? '127.0.0.1';
export const PORT = Number(process.env.PORT ?? 4747);
const LOCAL = HOST === '127.0.0.1' && !DJANGO;

export class Unavailable extends Error {}
export interface Caller { host: string; cookie: string }

/** Calls Django inside the cluster, under the host name the visitor used. (fetch would not let us set Host.) */
export function django(path: string, who: Caller): Promise<{ status: number; type: string; body: string }> {
  return new Promise((ok, no) => {
    const down = () => no(new Unavailable('The site is still starting. Try again in a minute.'));
    const headers = { host: who.host, 'x-forwarded-proto': 'https', 'x-internal-proxy': '1', ...(who.cookie ? { cookie: who.cookie } : {}) };
    const req = get(DJANGO + path, { headers, timeout: 20000 }, (res) => {
      const parts: Buffer[] = [];
      res.on('data', (c) => parts.push(c)).on('error', down).on('end', () => (res.statusCode! >= 500 ? down() : ok({ status: res.statusCode!, type: String(res.headers['content-type']), body: Buffer.concat(parts).toString() })));
    });
    req.on('timeout', () => req.destroy()).on('error', down);
  });
}

/**
 * Only staff may edit. This staff-only API answers 200 to staff and 401 or 403 to everybody else, on every host, so any
 * other answer is a no. (Django's admin site is no use here: each environment keeps it at its own private path.)
 */
export async function mayEdit(who: Caller): Promise<boolean> {
  if (LOCAL) return true;
  if (!DJANGO || !/(^|;\s*)sessionid=/.test(who.cookie)) return false;
  return (await django('/api/admin/topic-prompts?limit=1', { ...who, cookie: /(?:^|;\s*)(sessionid=[^;]*)/.exec(who.cookie)![1] })).status === 200;
}
