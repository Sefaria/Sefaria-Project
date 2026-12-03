/**
 * An experiment's per-user data store (`host.data`, ./types.ts), over its data routes in Django (experiments/views.py):
 * `GET /api/experiments/<slug>/data` lists the keys, `GET|PUT|DELETE …/data/<key>` reads, writes or removes one value. Signed in,
 * enrolled, and only for an experiment that stores data; the server enforces all of it, this client only refuses what the server
 * would refuse anyway (a bad key, a value over the size limit) without a request. Every call rejects with an ExperimentDataError
 * whose `code` is the server's error code (`signin_required`, `not_enrolled`, `no_data`, `too_large`, `too_many_keys`, …).
 *
 * @feature SHL-100 Reader experiments: saving (the data store)
 */
import { deleteRequest, putJson, sameOrigin, type PostResult } from "~/lib/auth/http";
import { dataRoute } from "./api";
import type { ExperimentHost } from "./types";

/** Keys the server accepts. */
export const DATA_KEY = /^[A-Za-z0-9_.-]{1,64}$/;
/** Largest value the server keeps, as JSON bytes (settings EXPERIMENTS_DATA_MAX_VALUE_BYTES). */
export const DATA_MAX_VALUE_BYTES = 65_536;

export class ExperimentDataError extends Error {
  constructor(
    readonly code: string,
    readonly status: number,
  ) {
    super(`experiment data: ${code}${status ? ` (HTTP ${status})` : ""}`);
    this.name = "ExperimentDataError";
  }
}

const codeOf = (r: { status: number; data: Record<string, unknown>; networkError?: boolean }) =>
  r.networkError ? "network" : typeof r.data?.error === "string" ? r.data.error : `http_${r.status}`;

function checkKey(key: string) {
  if (typeof key !== "string" || !DATA_KEY.test(key)) throw new ExperimentDataError("bad_key", 0);
}

async function getJson(url: string, fetchImpl: typeof fetch): Promise<PostResult> {
  try {
    const r = await fetchImpl(sameOrigin(url), {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    const data = (await r.json().catch(() => ({}))) as Record<string, unknown>;
    return { ok: r.ok, status: r.status, data: data ?? {}, networkError: false };
  } catch {
    return { ok: false, status: 0, data: {}, networkError: true };
  }
}

export interface DataDeps {
  fetchImpl?: typeof fetch;
  put?: typeof putJson;
  del?: typeof deleteRequest;
}

export function createDataStore(slug: string, deps: DataDeps = {}): ExperimentHost["data"] {
  const fetchImpl = deps.fetchImpl ?? ((...a: Parameters<typeof fetch>) => globalThis.fetch(...a));
  const put = deps.put ?? putJson;
  const del = deps.del ?? deleteRequest;
  return {
    async get(key) {
      checkKey(key);
      const r = await getJson(dataRoute(slug, key), fetchImpl);
      if (r.status === 404 && r.data?.error === "not_found") return undefined;
      if (!r.ok) throw new ExperimentDataError(codeOf(r), r.status);
      return r.data.value;
    },
    async set(key, value) {
      checkKey(key);
      if (value === undefined) throw new ExperimentDataError("bad_value", 0);
      let body: string;
      try {
        body = JSON.stringify(value);
      } catch {
        throw new ExperimentDataError("bad_value", 0);
      }
      if (new TextEncoder().encode(body).length > DATA_MAX_VALUE_BYTES) throw new ExperimentDataError("too_large", 0);
      const r = await put(dataRoute(slug, key), { value });
      if (!r.ok) throw new ExperimentDataError(codeOf(r), r.status);
    },
    async delete(key) {
      checkKey(key);
      const r = await del(dataRoute(slug, key));
      if (!r.ok) throw new ExperimentDataError(codeOf(r), r.status);
    },
    async list() {
      const r = await getJson(dataRoute(slug), fetchImpl);
      if (!r.ok) throw new ExperimentDataError(codeOf(r), r.status);
      return Array.isArray(r.data.keys) ? r.data.keys.filter((k): k is string => typeof k === "string") : [];
    },
  };
}
