/**
 * The newsletter sign-up page's endpoints (api/newsletter_views.py), as the old page's newsletterApi.js called them:
 *
 *  - GET  /api/newsletter/lists           the lists to choose from
 *  - GET  /api/newsletter/subscriptions   a signed-in reader's own lists
 *  - POST /api/newsletter/subscribe       a signed-out visitor's sign-up
 *  - POST /api/newsletter/preferences     a signed-in reader's changed choices (replaces the whole list)
 *  - POST /api/newsletter/learning-level  the optional survey after either
 *
 * The answers hold the reader's email address, so they are plain fetches and never go through the query cache (which can be written
 * to disk). An address is only ever sent in a request's body.
 *
 * @feature STA-012 Educators, Word-by-Word, newsletter and sponsorship pages
 */
import { postJson, sameOrigin } from "~/lib/auth/http";
import type { NewsletterStringKey } from "./strings";

/** What the page tells the reader: one of its own strings, or the server's own words, shown as they are in both languages. */
export type Message = { key: NewsletterStringKey } | { text: string };

export class NewsletterError extends Error {
  readonly shown: Message;
  constructor(shown: Message) {
    super("key" in shown ? shown.key : shown.text);
    this.name = "NewsletterError";
    this.shown = shown;
  }
}

export interface NewsletterList {
  key: string;
  displayName: { en: string | null; he: string | null };
  icon: string | null;
  /** The general list: ActiveCampaign sends a confirmation email for a new subscription to this one only. */
  primary: boolean;
}

export interface Subscriptions {
  email: string | null;
  selected: Record<string, boolean>;
  wantsMarketingEmails: boolean;
  learningLevel: number | null;
}

const GENERIC: Message = { key: "newsletter_sign_up_page.generic_error" };

/**
 * The errors a reader can do something about have a code and a translated message. Any other keeps the server's own English text, in the
 * Hebrew interface too, as on the old page: it helps when someone reports it.
 */
const BY_CODE = new Map<unknown, NewsletterStringKey>([
  ["learning_level_token_invalid", "newsletter_sign_up_page.learning_level_expired"],
  // the page's own check accepts some addresses the server does not (Hebrew letters before the @)
  ["invalid_email", "newsletter_sign_up_page.valid_email"],
  // the session ended while the page was open
  ["authentication_required", "newsletter_sign_up_page.session_ended"],
  // some of the changes failed: the form keeps the choices, so sending it again finishes the update
  ["preferences_update_incomplete", "newsletter_sign_up_page.preferences_update_incomplete"],
]);

function errorFrom(data: Record<string, unknown>, fallback: string): NewsletterError {
  // an answer that was not JSON (a proxy's error page) has nothing to show
  if (!Object.keys(data).length) return new NewsletterError(GENERIC);
  const key = BY_CODE.get(data.code);
  if (key) return new NewsletterError({ key });
  return new NewsletterError({ text: typeof data.error === "string" && data.error ? data.error : fallback });
}

async function get(path: string, fallback: string): Promise<Record<string, unknown>> {
  let ok: boolean;
  let data: Record<string, unknown>;
  try {
    const res = await fetch(sameOrigin(path), { credentials: "same-origin", headers: { Accept: "application/json" } });
    ok = res.ok;
    data = ((await res.json()) ?? {}) as Record<string, unknown>;
  } catch {
    throw new NewsletterError(GENERIC); // no answer, or not JSON
  }
  if (!ok) throw errorFrom(data, fallback);
  return data;
}

async function post(path: string, body: unknown, fallback: string): Promise<Record<string, unknown>> {
  const { ok, data, networkError } = await postJson(path, body);
  if (networkError) throw new NewsletterError(GENERIC);
  // every one of these answers has a body when it is Django's: an empty one is something else answering, and nothing was saved
  if (!ok || !Object.keys(data).length) throw errorFrom(data, fallback);
  return data;
}

export async function fetchNewsletterLists(): Promise<NewsletterList[]> {
  const data = await get("/api/newsletter/lists", "Failed to fetch newsletter lists");
  type Row = { stringid: string; displayName?: { en?: string | null; he?: string | null }; icon?: string | null; primary?: boolean };
  return ((data.newsletters as Row[] | undefined) ?? []).map((n) => ({
    key: n.stringid,
    displayName: { en: n.displayName?.en ?? null, he: n.displayName?.he ?? null },
    icon: n.icon ?? null,
    primary: !!n.primary,
  }));
}

/**
 * The signed-in reader's lists. Rejects unless the server really said what they are: saving replaces the whole list, so a form that
 * started empty by mistake would unsubscribe the reader from everything they did not tick again.
 */
export async function fetchSubscriptions(): Promise<Subscriptions> {
  const data = await get("/api/newsletter/subscriptions", "Failed to fetch subscriptions");
  if (!data.success || !Array.isArray(data.subscribedNewsletters)) throw new NewsletterError(GENERIC);
  const keys = data.subscribedNewsletters as string[];
  return {
    email: typeof data.email === "string" ? data.email : null,
    selected: Object.fromEntries(keys.map((k) => [k, true])),
    // someone on a list does get marketing emails, whatever a stale opt-out flag says
    wantsMarketingEmails: ((data.wantsMarketingEmails as boolean | null | undefined) ?? true) || keys.length > 0,
    learningLevel: typeof data.learningLevel === "number" ? data.learningLevel : null,
  };
}

/** Sign a visitor up. The token answered proves, when they then save a learning level, that it follows their own sign-up. */
export async function subscribe(form: { firstName: string; lastName: string; email: string; newsletters: Record<string, boolean> }): Promise<{ learningLevelToken: string | null }> {
  const data = await post("/api/newsletter/subscribe", form, "Failed to subscribe");
  return { learningLevelToken: typeof data.learningLevelToken === "string" ? data.learningLevelToken : null };
}

export async function updatePreferences(newsletters: Record<string, boolean>, marketingOptOut: boolean): Promise<void> {
  await post("/api/newsletter/preferences", { newsletters, marketingOptOut }, "Failed to update preferences");
}

/** `token` for a signed-out visitor (it stands for their address); a signed-in reader is known by the session. */
export async function saveLearningLevel(learningLevel: number, token?: string | null): Promise<void> {
  await post("/api/newsletter/learning-level", token ? { learningLevel, token } : { learningLevel }, "Failed to update learning level");
}
