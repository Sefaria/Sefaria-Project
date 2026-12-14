/**
 * The leaderboard's three orders over the catalogue (READER_EXPERIMENTS_ARCHITECTURE.md, "Leaderboard"). The server returns the list
 * in trending order with every field; the page re-sorts for the other two tabs, since the list is short. Counts below 10 arrive as
 * null (hidden at the source), and sorting treats a hidden count as 0. Most loved uses the server's `loved_rank` (the raw Wilson
 * bound would give away hidden vote counts, so only staff receive it).
 *
 * @feature SHL-099 Reader experiments: the leaderboard and votes
 */
import type { Experiment } from "./catalogue";
import type { Sort } from "./sort";

export { parseSort, SORTS, type Sort } from "./sort";

/** An experiment is New while it went live within this many days. */
export const NEW_DAYS = 14;
export const isNew = (e: Pick<Experiment, "liveAt">, now: number): boolean => {
  const t = e.liveAt ? Date.parse(e.liveAt) : NaN;
  return Number.isFinite(t) && now - t < NEW_DAYS * 86_400_000 && now >= t;
};

/** Rank numerals are shown only with this many live experiments or more. */
export const RANK_MIN_LIVE = 3;

const liveAt = (e: Experiment) => (e.liveAt ? Date.parse(e.liveAt) || 0 : 0);
const n = (v: number | null | undefined) => v ?? 0;
const newestFirst = (a: Experiment, b: Experiment) => liveAt(b) - liveAt(a);

const ORDERS: Record<Sort, (a: Experiment, b: Experiment) => number> = {
  trending: (a, b) => n(b.stats?.votes14d) - n(a.stats?.votes14d) || n(b.stats?.tried14d) - n(a.stats?.tried14d) || newestFirst(a, b),
  // the server's rank by the Wilson lower bound (1 first); unranked (too few tried) last, in newest order
  loved: (a, b) => {
    const ra = a.stats?.lovedRank ?? null;
    const rb = b.stats?.lovedRank ?? null;
    if (ra === null || rb === null) return ra === rb ? newestFirst(a, b) : ra === null ? 1 : -1;
    return ra - rb || newestFirst(a, b);
  },
  newest: newestFirst,
};

/** `list` in `sort` order (a new array; stable for ties beyond the rules). Trending keeps the server's order. */
export function sortExperiments(list: readonly Experiment[], sort: Sort): Experiment[] {
  return sort === "trending" ? [...list] : [...list].sort(ORDERS[sort]);
}

/** Trending order computed on the client (tests; the server's order is used on the page). */
export const trendingOrder = (list: readonly Experiment[]) => [...list].sort(ORDERS.trending);
