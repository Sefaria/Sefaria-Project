/**
 * The experiments app's write routes (experiments/views.py), through the reader's one write path (src/lib/auth/http.ts: session and
 * CSRF). Each returns the PostResult; a refusal carries {"error": code}.
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 * @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
 * @feature SHL-099 Reader experiments: the leaderboard and votes
 */
import { deleteRequest, postJson, type PostResult } from "~/lib/auth/http";
import { parseSlug } from "./slug";

export type Rating = 1 | -1 | null;
export interface FeedbackBody {
  text?: string;
  rating?: Rating;
  /** The page it was sent from (same-site path). */
  path?: string;
}

/** Longest comment the server keeps. */
export const FEEDBACK_MAX = 2000;

const route = (slug: string, what: string) => {
  const s = parseSlug(slug);
  if (!s) throw new Error(`experiments: bad slug ${JSON.stringify(slug)}`);
  return `/api/experiments/${s}/${what}`;
};

/** Signed in: runs may_enter on the server and records the enrolment. 403 {"error": reason} when refused. */
export const enterExperiment = (slug: string): Promise<PostResult> => postJson(route(slug, "enter"), {});

/** Signed in: counts the exit; a rating or comment from the exit prompt is kept as feedback. */
export const exitExperiment = (slug: string, body: FeedbackBody = {}): Promise<PostResult> => postJson(route(slug, "exit"), clip(body));

/** Anyone: a comment (rate-limited on the server). */
export const sendExperimentFeedback = (slug: string, body: FeedbackBody): Promise<PostResult> => postJson(route(slug, "feedback"), clip(body));

/** Signed in and enrolled: adds (POST) or removes (DELETE) this user's vote. Idempotent; 200 {"voted": bool}. */
export const voteExperiment = (slug: string, on: boolean): Promise<PostResult> => (on ? postJson(route(slug, "vote"), {}) : deleteRequest(route(slug, "vote")));

/** The data route of `slug` (and `key`): exported for the data store (./data.ts). */
export const dataRoute = (slug: string, key?: string) => route(slug, key === undefined ? "data" : `data/${encodeURIComponent(key)}`);

function clip(b: FeedbackBody): FeedbackBody {
  const out: FeedbackBody = {};
  const text = b.text?.trim();
  if (text) out.text = text.slice(0, FEEDBACK_MAX);
  if (b.rating === 1 || b.rating === -1) out.rating = b.rating;
  if (b.path && b.path.startsWith("/") && !b.path.startsWith("//")) out.path = b.path.slice(0, 500);
  return out;
}
