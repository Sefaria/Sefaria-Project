/**
 * The active experiment of this browser: the cookie `reader_exp=<slug>`. Three readers: nginx (a page request carrying it goes to this
 * client, helm-chart/sefaria/conf/nginx.template.conf.tpl `$reader_page`), the server render (the bar in the first paint) and the
 * client (the module). Modelled on Social's routing cookie (src/features/shell/social-optin.ts): host-only, `path=/`, `samesite=lax`,
 * `secure` on https; 30 days, refreshed on each page load while active. One slug only. Routing, not access: holding it grants nothing
 * the server would refuse (experiments/access.py decides who may enter).
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 */
import { parseSlug } from "./slug";

export const EXPERIMENT_COOKIE = "reader_exp";
export const EXPERIMENT_COOKIE_MAX_AGE_S = 30 * 24 * 60 * 60;

function maybeDocument(): Document | null {
  return typeof document === "undefined" ? null : document;
}

/** The well-formed slug the cookie string names, else null (a malformed value counts as none). */
export function activeExperiment(cookie: string): string | null {
  for (const part of cookie.split(/;\s*/)) {
    const i = part.indexOf("=");
    if (i > 0 && part.slice(0, i) === EXPERIMENT_COOKIE) {
      let v = part.slice(i + 1);
      try {
        v = decodeURIComponent(v);
      } catch {
        /* kept as written */
      }
      return parseSlug(v) ?? null;
    }
  }
  return null;
}

/** Does the cookie string carry `reader_exp` at all (well-formed or not)? A malformed one still routes here, so it must be cleared. */
export function hasExperimentCookie(cookie: string): boolean {
  return cookie.split(/;\s*/).some((p) => p.startsWith(`${EXPERIMENT_COOKIE}=`) && p.length > EXPERIMENT_COOKIE.length + 1);
}

function cookieTail(doc: Document): string {
  const secure = doc.location?.protocol === "https:" ? "; secure" : "";
  return `; path=/; samesite=lax${secure}`;
}

/** Make `slug` this browser's active experiment (replacing any other), or refresh its 30 days. A malformed slug sets nothing. */
export function setExperimentCookie(slug: string, doc: Document | null = maybeDocument()): boolean {
  if (!doc || !parseSlug(slug)) return false;
  try {
    doc.cookie = `${EXPERIMENT_COOKIE}=${slug}; max-age=${EXPERIMENT_COOKIE_MAX_AGE_S}${cookieTail(doc)}`;
    return true;
  } catch {
    return false; // cookies blocked: the experiment cannot be entered in this browser
  }
}

export function clearExperimentCookie(doc: Document | null = maybeDocument()): void {
  if (!doc || !hasExperimentCookie(doc.cookie)) return;
  try {
    doc.cookie = `${EXPERIMENT_COOKIE}=; max-age=0${cookieTail(doc)}`;
  } catch {
    /* blocked */
  }
}
