/**
 * Events of reader experiments (new controls, so new names, in the reader's snake_case). `via` says where an entry came from
 * (`page`, `link`) or why an exit happened (`bar`, `switch`, `paused`, `kill`). Exits reload the page right after: beacon transport.
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 */
import { gtagEvent } from "./core";

export type EntryVia = "page" | "link";
export type ExitVia = "bar" | "switch" | "paused" | "kill";

export const experimentAnalytics = {
  catalogueViewed: () => gtagEvent("experiment_catalogue_viewed"),
  confirmationShown: (slug: string, via: EntryVia) => gtagEvent("experiment_confirmation_shown", { slug, via }),
  entered: (slug: string, via: EntryVia, signedIn: boolean) => gtagEvent("experiment_entered", { slug, via, signed_in: signedIn }),
  exited: (slug: string, secondsActive: number | null, via: ExitVia) => gtagEvent("experiment_exited", { slug, seconds_active: secondsActive, via, transport_type: "beacon" }),
  feedbackSent: (slug: string, hasRating: boolean) => gtagEvent("experiment_feedback_sent", { slug, has_rating: hasRating }),
  voteChanged: (slug: string, voted: boolean) => gtagEvent("experiment_vote_changed", { slug, voted }),
  error: (slug: string, slot: string) => gtagEvent("experiment_error", { slug, slot }),
};
