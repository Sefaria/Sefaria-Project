import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "../../../test/msw/server";
import { fetchNewsletterLists, fetchSubscriptions, NewsletterError, saveLearningLevel, subscribe, updatePreferences } from "./api";

const URLS = { lists: "*/api/newsletter/lists", own: "*/api/newsletter/subscriptions", subscribe: "*/api/newsletter/subscribe", preferences: "*/api/newsletter/preferences", level: "*/api/newsletter/learning-level" };
const shown = async (p: Promise<unknown>) => {
  const e = await p.then(() => null, (e: unknown) => e);
  expect(e).toBeInstanceOf(NewsletterError);
  return (e as NewsletterError).shown;
};
const GENERIC = { key: "newsletter_sign_up_page.generic_error" };
const form = { firstName: "Reader", lastName: "One", email: "user1@example.com", newsletters: { news: true } };

// @feature STA-012 @feature PRM-016
describe("the newsletter endpoints", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=token-1; path=/";
  });

  it("the lists, in the page's shape", async () => {
    server.use(http.get(URLS.lists, () => HttpResponse.json({ newsletters: [{ id: "1", stringid: "news", displayName: { en: "News", he: null }, icon: "news-and-resources.svg", language: "english", primary: true }] })));
    expect(await fetchNewsletterLists()).toEqual([{ key: "news", displayName: { en: "News", he: null }, icon: "news-and-resources.svg", primary: true }]);
  });

  it("the reader's own: a list outranks a stale opt-out, an unset preference is yes", async () => {
    const answer = (body: object) => server.use(http.get(URLS.own, () => HttpResponse.json({ success: true, email: "user1@example.com", learningLevel: 3, ...body })));
    answer({ subscribedNewsletters: ["news"], wantsMarketingEmails: false });
    expect(await fetchSubscriptions()).toEqual({ email: "user1@example.com", selected: { news: true }, wantsMarketingEmails: true, learningLevel: 3 });
    answer({ subscribedNewsletters: [], wantsMarketingEmails: false });
    expect((await fetchSubscriptions()).wantsMarketingEmails).toBe(false);
    answer({ subscribedNewsletters: [] });
    expect((await fetchSubscriptions()).wantsMarketingEmails).toBe(true);
  });

  it("an answer that does not say what the reader is subscribed to is a failure, never an empty list", async () => {
    server.use(http.get(URLS.own, () => HttpResponse.json({ success: true })));
    expect(await shown(fetchSubscriptions())).toEqual(GENERIC);
  });

  it("the writes: the CSRF token, the address in the body only, and the learning-level token instead of an address", async () => {
    const sent: { url: string; body: unknown; csrf: string | null }[] = [];
    const record = async ({ request }: { request: Request }) => {
      sent.push({ url: request.url, body: await request.json(), csrf: request.headers.get("X-CSRFToken") });
      return HttpResponse.json({ success: true, learningLevelToken: "signed" });
    };
    server.use(http.post(URLS.subscribe, record), http.post(URLS.preferences, record), http.post(URLS.level, record));
    expect(await subscribe(form)).toEqual({ learningLevelToken: "signed" });
    await updatePreferences({ news: false }, true);
    await saveLearningLevel(2, "signed");
    await saveLearningLevel(2);
    expect(sent.map((s) => s.body)).toEqual([form, { newsletters: { news: false }, marketingOptOut: true }, { learningLevel: 2, token: "signed" }, { learningLevel: 2 }]);
    for (const s of sent) {
      expect(s.csrf).toBe("token-1");
      expect(s.url).not.toContain("example.com");
    }
  });

  it.each([
    ["learning_level_token_invalid", "learning_level_expired"],
    ["invalid_email", "valid_email"],
    ["authentication_required", "session_ended"],
    ["preferences_update_incomplete", "preferences_update_incomplete"],
  ])("the server's code %s has its own translated message", async (code, key) => {
    server.use(http.post(URLS.subscribe, () => HttpResponse.json({ error: "server words", code }, { status: 400 })));
    expect(await shown(subscribe(form))).toEqual({ key: `newsletter_sign_up_page.${key}` });
  });

  it("any other error is the server's own words, or what was being done when it has none", async () => {
    server.use(http.post(URLS.subscribe, () => HttpResponse.json({ error: "ActiveCampaign is down", code: "constructor" }, { status: 500 })));
    expect(await shown(subscribe(form))).toEqual({ text: "ActiveCampaign is down" });
    server.use(http.post(URLS.subscribe, () => HttpResponse.json({ status: 500 }, { status: 500 })));
    expect(await shown(subscribe(form))).toEqual({ text: "Failed to subscribe" });
  });

  it("no answer, or one that is not JSON (even with a 200), is the general message: nothing was saved", async () => {
    server.use(http.post(URLS.subscribe, () => HttpResponse.error()));
    expect(await shown(subscribe(form))).toEqual(GENERIC);
    for (const status of [200, 502]) {
      server.use(http.post(URLS.subscribe, () => HttpResponse.html("<h1>proxy</h1>", { status })), http.get(URLS.lists, () => HttpResponse.html("<h1>proxy</h1>", { status })));
      expect(await shown(subscribe(form))).toEqual(GENERIC);
      expect(await shown(fetchNewsletterLists())).toEqual(GENERIC);
    }
  });
});
