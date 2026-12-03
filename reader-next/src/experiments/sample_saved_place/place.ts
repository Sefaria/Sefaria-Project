/**
 * The one value the sample "Mark my place" experiment saves: where the reader marked, as the section's ref and the reader's own address
 * at that moment. Parsing is strict (a value the experiment did not write is ignored).
 *
 * @feature SHL-100 Reader experiments: saving (the data store)
 */
export const PLACE_KEY = "place";

export interface Place {
  ref: string;
  /** A same-site path to go back to ("/Genesis.1.3?lang=bi"). */
  path: string;
  /** When it was marked (ISO). */
  at: string;
}

export function parsePlace(v: unknown): Place | null {
  if (!v || typeof v !== "object") return null;
  const { ref, path, at } = v as Record<string, unknown>;
  if (typeof ref !== "string" || !ref || ref.length > 300) return null;
  if (typeof path !== "string" || !path.startsWith("/") || path.startsWith("//") || path.length > 1000) return null;
  return { ref, path, at: typeof at === "string" ? at : "" };
}

/** The reader's address without the reserved `exp` parameter (the try-link is not part of a place). */
export function placePath(loc: { pathname: string; search: string }): string {
  const q = new URLSearchParams(loc.search);
  q.delete("exp");
  const s = q.toString();
  return `${loc.pathname}${s ? `?${s}` : ""}`;
}
