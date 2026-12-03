/**
 * The catalogue of experiments as the reader sees it: GET /api/experiments (Django, experiments/views.py) adapted to the reader's
 * types. The server decides what this viewer may enter (`can_enter`, `reason`); the client shows that and never repeats the rules.
 * The answer depends on the session (staff see drafts; enrolment, votes), so it is fetched on the page's own origin with the session
 * cookie and never persisted. The signed-out list may be cached for a minute by HTTP caches; the active experiment's check (`?slug=`)
 * is `no-store`, so a pause reaches the reader within the server's own 15-second cache.
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 */
import { queryOptions } from "@tanstack/react-query";
import { sameOrigin } from "~/lib/auth/http";
import { withPolicy } from "~/lib/cache/query-options";
import { parseSlug } from "./slug";

export const CATALOGUE_URL = "/api/experiments";
/**
 * While an experiment is active its own row is asked again this often (and on focus), with `?slug=`, which the server answers
 * `no-store`: with the server's 15-second cache a pause ejects within 45 seconds, never from a shared cache.
 */
export const CATALOGUE_REFETCH_MS = 30_000;
export { ACTIVE_EXPERIMENT_KEY } from "./cookie";

export type ExperimentStatus = "draft" | "live" | "paused" | "graduated" | "retired";
/** Why an experiment cannot be entered (experiments/access.py may_enter). */
export type EntryRefusal = "reader_off" | "experiments_off" | "not_live" | "signin";

export interface Bilingual {
  en: string;
  he: string;
}

/** The leaderboard numbers as the server shows them: every count below 10 is null (hidden at the source). */
export interface ExperimentStats {
  tried: number | null;
  votes: number | null;
  cameBack: number | null;
  /** came back / tried (0..1), null unless both counts are shown. */
  cameBackShare: number | null;
  votes14d: number | null;
  tried14d: number | null;
  /** Rank by "loved" among the live experiments (1 is most loved), null while too few tried. The raw value goes to staff only. */
  lovedRank: number | null;
  /** Staff only. */
  loved?: number | null;
  up?: number | null;
  down?: number | null;
}

export interface Experiment {
  slug: string;
  title: Bilingual;
  pitch: Bilingual;
  description: Bilingual;
  dataNotice: Bilingual;
  imageUrl: string | null;
  ownerName: string;
  status: ExperimentStatus;
  requiresSignIn: boolean;
  storesData: boolean;
  startPath: string | null;
  kind: "builtin" | "surface";
  liveAt: string | null;
  endsAt: string | null;
  canEnter: boolean;
  reason: EntryRefusal | null;
  enrolled: boolean;
  voted: boolean;
  stats: ExperimentStats | null;
  /** Shown on the Experiments page; false for a row the reader asked for by slug that this viewer may not see listed. */
  listed: boolean;
}

export interface Catalogue {
  experiments: Experiment[];
  /** Experiments are switched off for everyone (or the new reader is). */
  disabled: boolean;
}

// ── the API's shape (only this module sees it) ──────────────────────────────────────────────────────────────────────────────

interface RawBilingual {
  en?: unknown;
  he?: unknown;
}
interface RawExperiment {
  slug?: unknown;
  title?: RawBilingual;
  pitch?: RawBilingual;
  description?: RawBilingual;
  data_notice?: RawBilingual;
  image_url?: unknown;
  owner?: { name?: unknown };
  status?: unknown;
  requires_signin?: unknown;
  stores_data?: unknown;
  start_path?: unknown;
  kind?: unknown;
  live_at?: unknown;
  ends_at?: unknown;
  can_enter?: unknown;
  reason?: unknown;
  enrolled?: unknown;
  voted?: unknown;
  stats?: Record<string, unknown> | null;
  listed?: unknown;
}

const str = (v: unknown): string => (typeof v === "string" ? v : "");
const strOrNull = (v: unknown): string | null => (typeof v === "string" && v ? v : null);
const count = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);
const bi = (v: RawBilingual | undefined): Bilingual => ({ en: str(v?.en), he: str(v?.he) || str(v?.en) });
const STATUSES: readonly ExperimentStatus[] = ["draft", "live", "paused", "graduated", "retired"];
const REASONS: readonly EntryRefusal[] = ["reader_off", "experiments_off", "not_live", "signin"];
/** A start path is a same-site path ("/Genesis.1"), never another origin. */
const samePath = (v: unknown): string | null => (typeof v === "string" && v.startsWith("/") && !v.startsWith("//") && !v.includes("\\") ? v : null);

function adaptStats(s: Record<string, unknown> | null | undefined): ExperimentStats | null {
  if (!s || typeof s !== "object") return null;
  return {
    tried: count(s.tried),
    votes: count(s.votes),
    cameBack: count(s.came_back),
    cameBackShare: count(s.came_back_share),
    votes14d: count(s.votes_14d),
    tried14d: count(s.tried_14d),
    lovedRank: count(s.loved_rank),
    ...("loved" in s ? { loved: count(s.loved) } : {}),
    ...("up" in s ? { up: count(s.up) } : {}),
    ...("down" in s ? { down: count(s.down) } : {}),
  };
}

/** One catalogue row in the reader's terms; null for a row with no valid slug (dropped, never trusted). */
export function adaptExperiment(r: RawExperiment): Experiment | null {
  const slug = parseSlug(r?.slug);
  if (!slug) return null;
  const status = STATUSES.includes(r.status as ExperimentStatus) ? (r.status as ExperimentStatus) : "paused";
  const canEnter = r.can_enter === true;
  return {
    slug,
    title: bi(r.title),
    pitch: bi(r.pitch),
    description: bi(r.description),
    dataNotice: bi(r.data_notice),
    imageUrl: strOrNull(r.image_url),
    ownerName: str(r.owner?.name),
    status,
    requiresSignIn: r.requires_signin === true,
    storesData: r.stores_data === true,
    startPath: samePath(r.start_path),
    kind: r.kind === "surface" ? "surface" : "builtin",
    liveAt: strOrNull(r.live_at),
    endsAt: strOrNull(r.ends_at),
    canEnter,
    reason: canEnter ? null : REASONS.includes(r.reason as EntryRefusal) ? (r.reason as EntryRefusal) : "not_live",
    enrolled: r.enrolled === true,
    voted: r.voted === true,
    stats: adaptStats(r.stats),
    listed: r.listed !== false,
  };
}

export function adaptCatalogue(raw: unknown): Catalogue {
  const r = (raw && typeof raw === "object" ? raw : {}) as { experiments?: unknown; disabled?: unknown };
  const list = Array.isArray(r.experiments) ? r.experiments : [];
  return { experiments: list.map((e) => adaptExperiment(e as RawExperiment)).filter((e): e is Experiment => !!e), disabled: r.disabled === true };
}

/** The row for `slug`, or undefined. */
export const findExperiment = (c: Catalogue | undefined, slug: string | null | undefined): Experiment | undefined => (slug ? c?.experiments.find((e) => e.slug === slug) : undefined);

/** May this browser stay in (or enter) `slug`, by the catalogue? */
export const enterable = (c: Catalogue, slug: string): boolean => !c.disabled && !!findExperiment(c, slug)?.canEnter;

export async function fetchCatalogue(slug?: string | null, signal?: AbortSignal, fetchImpl: typeof fetch = globalThis.fetch): Promise<Catalogue> {
  const s = parseSlug(slug);
  const r = await fetchImpl(sameOrigin(`${CATALOGUE_URL}${s ? `?slug=${s}` : ""}`), { credentials: "same-origin", signal, headers: { Accept: "application/json" }, cache: "no-cache" });
  if (!r.ok) throw new Error(`experiments catalogue: HTTP ${r.status}`);
  return adaptCatalogue(await r.json());
}

/**
 * The catalogue as this viewer sees it. `slug` also asks for that experiment when it is not listed (a draft for a non-staff viewer,
 * a paused one), so the reader learns it cannot be entered and why.
 */
export const catalogueQueryOptions = (slug?: string | null) =>
  queryOptions<Catalogue>({
    ...withPolicy("user", {
      queryKey: ["experiments", "catalogue", parseSlug(slug) ?? null] as const,
      queryFn: ({ signal }: { signal: AbortSignal }) => fetchCatalogue(slug, signal),
    }),
    staleTime: 30_000,
    retry: 1,
  });
