/**
 * An experiment's slug: its id everywhere (the catalogue row, the `reader_exp` cookie, the `exp` parameter, its module folder and its
 * data). The same grammar is checked by Django (experiments/models.py), so a slug the client accepts is one the server can hold.
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 */
export const EXPERIMENT_SLUG_RE = /^[a-z][a-z0-9_]{1,31}$/;

/** The value when it is a well-formed slug, else undefined. */
export function parseSlug(v: unknown): string | undefined {
  return typeof v === "string" && EXPERIMENT_SLUG_RE.test(v) ? v : undefined;
}
