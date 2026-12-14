/**
 * The leaderboard's sort names (`?sort=` on /experiments), apart from the leaderboard (./leaderboard.ts) so the route's search
 * validation, which the route tree holds up front, does not pull the leaderboard into every page's first load.
 *
 * @feature SHL-099 Reader experiments: the leaderboard and votes
 */
export const SORTS = ["trending", "loved", "newest"] as const;
export type Sort = (typeof SORTS)[number];
export const parseSort = (v: unknown): Sort => (SORTS.includes(v as Sort) ? (v as Sort) : "trending");
