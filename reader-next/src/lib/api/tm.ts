/**
 * Access to the relational text model's read APIs (`/api/tm/...`, Django `text_model/api`; contract:
 * docs/text-data-model/new-apis.md in the repository root).
 *
 * An adapter of a moved domain asks {@link textModelApi} and, when it is on, builds its model from a `/api/tm/` answer instead of
 * the old endpoint's. Both paths give the same reader types, so nothing above `src/lib` knows which one answered.
 */
import { API_ORIGIN, PUBLIC_CONFIG } from "~/lib/config";
import { apiJson } from "~/lib/api/client";

/** Whether reads of the moved domains use the text model's APIs (PUBLIC_TEXT_MODEL_API=1). A function, so a test can turn it on. */
let override: boolean | undefined;
export const textModelApi = (): boolean => override ?? Boolean(PUBLIC_CONFIG.textModelApi);
/** Tests only: force the switch (undefined = back to the configuration). */
export const setTextModelApiForTest = (on: boolean | undefined): void => {
  override = on;
};

type Param = string | number | boolean | undefined | null;

/** The URL of a text model read: `path` under `/api/tm/` (its segments already encoded by the caller), with the given parameters. */
export function tmUrl(path: string, params: Record<string, Param | Param[]> = {}): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    for (const one of Array.isArray(v) ? v : [v]) {
      if (one === undefined || one === null || one === false) continue;
      q.append(k, one === true ? "1" : String(one));
    }
  }
  const qs = q.toString();
  return `${API_ORIGIN}/api/tm/${path.replace(/^\/+/, "")}${qs ? `?${qs}` : ""}`;
}

/** GET a text model read. Errors follow the client's model (`SefariaApiError`: a 404 has `status` 404 and the body as `payload`). */
export async function tmGet<T>(path: string, params: Record<string, Param | Param[]> = {}, init?: RequestInit): Promise<T> {
  const r = await globalThis.fetch(tmUrl(path, params), init);
  return apiJson<T>(r, `text model ${path}`);
}

/** A ref as a URL path segment of `/api/tm/`: spaces as underscores (as the old API accepts), the rest percent-encoded. */
export const tmRef = (ref: string): string => encodeURIComponent(ref.replace(/ /g, "_"));
