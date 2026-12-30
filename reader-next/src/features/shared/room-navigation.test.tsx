/**
 * Inside a Sefaria Social room (`ctx=social.room.<id>`), every navigation the app makes itself stays in the room; outside one, none
 * writes a context. Each page is driven through what it gives its UI (captured below), on a real router and the browser's history.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { http, HttpResponse } from "msw";
import { QueryClient } from "@tanstack/react-query";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { server } from "../../../test/msw/server";
import { ROOM, addressAfter, showAt } from "../../../test/room-router";
import { indexDetailsQueryOptions } from "~/lib/catalog/index-details";
import { compareSetupQueryOptions } from "~/lib/compare/queries";
import { calendarsQueryOptions } from "~/lib/library/calendars";
import { WORKS_TAB } from "~/lib/topics/topic-page";
import { textQueryOptions } from "~/lib/text/queries";
import { topicPageQueryOptions } from "~/lib/topics/topic-page-source";
import { segmentHistoryQueryOptions, type SegmentHistoryAddress } from "~/lib/activity/segment-history";
import { AuthRoute } from "../auth/AuthRoute";
import { RevisionHistoryRoute } from "../activity/RevisionHistoryRoute";
import { BookRoute } from "../book/BookRoute";
import { CalendarsRoute } from "../calendars/CalendarsRoute";
import { ComparePage } from "../compare/ComparePage";
import { CurrentlyLearningPrompts } from "../currently-learning/CurrentlyLearningPrompts";
import { useInAppLinkClicks } from "../notifications/in-app-links";
import { SearchRoute } from "../search/SearchRoute";
import { StaticPageFrame } from "../static-page/StaticPage";
import { TopicPageRoute } from "../topics/TopicPageRoute";
import { TopicsLandingRoute } from "../topics/TopicsLandingRoute";

// what each page last gave the component named
const { given, capture, withCaptured } = vi.hoisted(() => {
  const given: Record<string, Record<string, (...a: unknown[]) => unknown>> = {};
  const capture = (name: string, show?: (p: Record<string, unknown>) => unknown) => (p: Record<string, unknown>) => {
    given[name] = p as never;
    return (show ? show(p) : null) as ReactNode;
  };
  const withCaptured = async (original: () => Promise<unknown>, parts: Record<string, unknown>) => ({ ...((await original()) as object), ...parts });
  return { given, capture, withCaptured };
});
vi.mock("~/ui/SearchPage/SearchPage", (o) => withCaptured(o, { SearchBar: capture("SearchBar"), SearchTabs: capture("SearchTabs"), SearchResultCard: capture("SearchResultCard") }));
vi.mock("~/ui/BookPage/BookPage", (o) => withCaptured(o, { BookPage: capture("BookPage", (p) => p.contents) }));
vi.mock("~/ui/DictionarySearch/DictionarySearch", (o) => withCaptured(o, { DictionarySearch: capture("DictionarySearch") }));
vi.mock("~/ui/TopicPage/TopicPage", (o) => withCaptured(o, { TopicPageLayout: capture("TopicPageLayout", (p) => p.main), TopicHeader: capture("TopicHeader"), TopicTabs: capture("TopicTabs") }));
vi.mock("~/ui/TopicsNav/TopicsPages", (o) => withCaptured(o, { TopicsLandingPage: capture("TopicsLandingPage", (p) => p.search) }));
vi.mock("~/ui/TopicsNav/TopicLanding", (o) => withCaptured(o, { TopicLandingSearch: capture("TopicLandingSearch") }));
vi.mock("~/ui/VersionDiff/VersionDiff", (o) => withCaptured(o, { CompareForm: capture("CompareForm"), NextChapterButton: capture("NextChapterButton") }));
vi.mock("~/ui/CurrentlyLearning/Prompts", (o) => withCaptured(o, { WelcomeBackCard: capture("WelcomeBackCard") }));
vi.mock("~/ui/RevisionHistory/RevisionHistory", (o) => withCaptured(o, { RevisionHistory: capture("RevisionHistory") }));
vi.mock("~/ui/CalendarsPage/CalendarsPage", (o) => withCaptured(o, { CalendarsPage: capture("CalendarsPage") }));
vi.mock("../auth/AuthPage", (o) => withCaptured(o, { AuthPage: capture("AuthPage") }));
vi.mock("~/lib/user/currently-learning-prompts", (o) =>
  withCaptured(o, {
    lastSavedPlace: (async () => ({ ref: "Temurah 10a:1", book: "Temurah", time_stamp: 1 })),
    isNearPlace: (async () => false) as never,
    welcomeBackAllowed: (() => true) as never,
  }),
);

const client = (seed: [readonly unknown[], unknown][] = []) => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  qc.setQueryData(["user", "viewer"], null);
  for (const [key, data] of seed) qc.setQueryData(key, data);
  return qc;
};
const inRoom = (path: string) => `${path}${path.includes("?") ? "&" : "?"}ctx=${ROOM}`;

beforeEach(() => {
  for (const k of Object.keys(given)) delete given[k];
  window.matchMedia = ((media: string) => ({ matches: false, media, addEventListener() {}, removeEventListener() {} })) as never;
  vi.stubGlobal("IntersectionObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("scrollTo", () => {});
  server.use(
    http.get("*/api/entity-search", () => HttpResponse.json({ total: 0, hits: [] })),
    http.get("*/api/topics/trending", () => HttpResponse.json([])),
    http.all("*", () => HttpResponse.json({})),
  );
});
afterEach(() => vi.unstubAllGlobals());

const SEARCH = "/search?q=love&tab=text";
const topicPage = (slug: string) => ({
  kind: "page",
  page: {
    slug, primaryTitle: { en: "Love", he: "אהבה" }, learnMore: [], links: [], refs: [], siblings: [], panelCategory: "", indexes: {}, noindex: false,
    works: [{ url: "/Genesis", title: { en: "Genesis", he: "בראשית" } }],
  },
});
const historyAddress = { ref: "Genesis.1.1", lang: "en", version: "A", page: 1 } as unknown as SegmentHistoryAddress;

interface Case {
  name: string;
  at: string;
  page: ReactNode;
  qc?: () => QueryClient;
  ready: string;
  move: () => unknown;
  to: string;
}
const cases: Case[] = [
  { name: "the search page: a new query", at: SEARCH, page: <SearchRoute />, ready: "SearchBar", move: () => given.SearchBar!.onSubmit!("peace"), to: "/search" },
  { name: "the search page: a tab", at: SEARCH, page: <SearchRoute />, ready: "SearchTabs", move: () => given.SearchTabs!.onTab!("books"), to: "/search" },
  { name: "a book's page: a tab", at: "/Genesis", page: <BookRoute title="Genesis" />, qc: () => client([[indexDetailsQueryOptions("Genesis").queryKey, { title: "Genesis", heTitle: "בראשית", categories: ["Tanakh", "Torah"] }]]), ready: "BookPage", move: () => given.BookPage!.onTab!("versions"), to: "/Genesis" },
  { name: "a dictionary's page: an entry", at: "/Jastrow", page: <BookRoute title="Jastrow" />, qc: () => client([[indexDetailsQueryOptions("Jastrow").queryKey, { title: "Jastrow", heTitle: "יסטרוב", categories: ["Reference"], lexiconName: "Jastrow Dictionary" }], [textQueryOptions("Jastrow, אור").queryKey, {}]]), ready: "DictionarySearch", move: async () => { given.DictionarySearch!.onSubmit!("אור"); await new Promise((r) => setTimeout(r, 50)); }, to: "/Jastrow,_אור" },
  { name: "a topic's page: a tab", at: `/topics/love?sort=Relevance&tab=${WORKS_TAB}`, page: <TopicPageRoute slug="love" prefix="" search={{ sort: "Relevance", tab: WORKS_TAB }} />, qc: () => client([[topicPageQueryOptions("love", "en").queryKey, topicPage("love")]]), ready: "TopicTabs", move: () => given.TopicTabs!.onSelect!("sources"), to: "/topics/love" },
  { name: "the topics page: a topic chosen in its search", at: "/topics", page: <TopicsLandingRoute />, ready: "TopicLandingSearch", move: () => given.TopicLandingSearch!.onChoose!("love"), to: "/topics/love" },
  { name: "the version comparison: the next chapter", at: "/compare/Genesis.1", page: <ComparePage address={{ compRef: "Genesis.1", lang: null, v1: null, v2: null } as never} />, qc: () => client([[compareSetupQueryOptions("Genesis.1").queryKey, { secRef: "Genesis 1", refArray: null, nextChapter: "Genesis 2" }]]), ready: "NextChapterButton", move: () => given.NextChapterButton!.onClick!(), to: "/compare/Genesis_2/" },
  { name: "a text's revision history: a filter", at: "/activity/Genesis.1.1/en/A", page: <RevisionHistoryRoute address={historyAddress} type={undefined} />, qc: () => client([[segmentHistoryQueryOptions(historyAddress, undefined).queryKey, { ref: "Genesis 1:1", url: "/Genesis.1.1", lang: "en", version: "A", items: [], page: 1 }]]), ready: "RevisionHistory", move: () => given.RevisionHistory!.onFilter!("translate"), to: "/activity/Genesis.1.1/en/A" },
  { name: "sign-in: the link to sign-up", at: "/login?next=%2FGenesis.1", page: <AuthRoute />, ready: "AuthPage", move: () => given.AuthPage!.onNavigate!("/register?next=%2FGenesis.1", "login_crosslink"), to: "/register" },
];

// @feature SHL-079
describe("navigations the app makes inside a Sefaria Social room", () => {
  it.each(cases)("$name", async ({ at, page, qc, ready, move, to }) => {
    await showAt(inRoom(at), page, { qc: qc?.() ?? client() });
    await waitFor(() => expect(given[ready]).toBeDefined());
    expect(await addressAfter(move)).toMatchObject({ path: to, ctx: ROOM });
  });

  it.each(cases)("outside a room: $name", async ({ at, page, qc, ready, move, to }) => {
    await showAt(at, page, { qc: qc?.() ?? client() });
    await waitFor(() => expect(given[ready]).toBeDefined());
    expect(await addressAfter(move)).toMatchObject({ path: to, ctx: null });
  });

  it("a search result opens in the room, with the words it matched", async () => {
    const hit = { _id: "1", _source: { ref: "Temurah 10a:1", heRef: "", version: "V", lang: "en", languageFamilyName: "english", isPrimary: false, categories: ["Talmud"], path: "Talmud/Temurah" }, highlight: { naive_lemmatizer: ["<b>love</b>"] } };
    server.use(http.post("*/api/search-wrapper/es8", () => HttpResponse.json({ hits: { total: { value: 1, relation: "eq" }, hits: [hit] }, aggregations: {} })));
    const { router } = await showAt(inRoom(SEARCH), <SearchRoute />, { qc: client() });
    await waitFor(() => expect(given.SearchResultCard).toBeDefined(), { timeout: 3_000 });
    expect(await addressAfter(() => given.SearchResultCard!.onOpen!(hit))).toMatchObject({ path: "/Temurah.10a.1", ctx: ROOM });
    expect(router.history.location.state).toMatchObject({ nav: "go" });
  });

  it("the welcome back card's Take me there", async () => {
    await showAt(inRoom("/Temurah.2a"), <CurrentlyLearningPrompts book="Temurah" landedRef="Temurah 2a" landed={{ sectionRef: "Temurah 2a", length: 20 } as never} versions={{} as never} />, { qc: client() });
    await waitFor(() => expect(given.WelcomeBackCard).toBeDefined(), { timeout: 4_500 });
    expect(await addressAfter(() => given.WelcomeBackCard!.onGo!())).toMatchObject({ path: "/Temurah.10a.1", ctx: ROOM });
  });

  const Announcement = () => <div onClick={useInAppLinkClicks()}><a href="/Temurah.10">Temurah 10</a></div>;
  const About = () => <StaticPageFrame model={{ page: "about", lang: "en" } as never} html='<a href="/Temurah.10">Temurah 10</a>' />;
  it.each([["an announcement", <Announcement key="a" />], ["a static page", <About key="s" />]])("a link in the HTML of %s", async (_name, page) => {
    await showAt(inRoom("/about"), page, { qc: client() });
    const link = await screen.findByRole("link", { name: "Temurah 10" });
    expect(await addressAfter(() => fireEvent.click(link))).toMatchObject({ path: "/Temurah.10", ctx: ROOM });
  });

  it("a link in a topic's description", async () => {
    await showAt(inRoom(`/topics/love?sort=Relevance&tab=${WORKS_TAB}`), <TopicPageRoute slug="love" prefix="" search={{ sort: "Relevance", tab: WORKS_TAB }} />, { qc: client([[topicPageQueryOptions("love", "en").queryKey, topicPage("love")]]) });
    await waitFor(() => expect(given.TopicHeader).toBeDefined());
    const a = Object.assign(document.createElement("a"), { href: "/Temurah.10" });
    const click = { target: a, button: 0, preventDefault() {} };
    expect(await addressAfter(() => given.TopicHeader!.onDescriptionClick!(click))).toMatchObject({ path: "/Temurah.10", ctx: ROOM });
  });
});

// @feature SHL-079
describe("a page that completes its own address keeps the room", () => {
  it("a topic's page writes its sort and tab, once", async () => {
    const { router } = await showAt(inRoom("/topics/love"), <TopicPageRoute slug="love" prefix="" search={{}} />, { qc: client([[topicPageQueryOptions("love", "en").queryKey, topicPage("love")]]) });
    const moves = vi.fn();
    router.history.subscribe(moves);
    await waitFor(() => expect(new URLSearchParams(window.location.search).get("tab")).toBe(WORKS_TAB));
    expect(await addressAfter(() => new Promise((r) => setTimeout(r, 50)))).toMatchObject({ path: "/topics/love", ctx: ROOM });
    expect(moves.mock.calls.length).toBeLessThanOrEqual(1);
  });

  it("the calendars page drops its query, not the room; outside a room the address is /calendars", async () => {
    const seeded = () => client([[calendarsQueryOptions(true).queryKey, []]]);
    await showAt(inRoom("/calendars?x=1"), <CalendarsRoute />, { qc: seeded() });
    await waitFor(() => expect(window.location.search).not.toContain("x=1"));
    expect(`${window.location.pathname}${window.location.search}`).toBe(`/calendars?ctx=${ROOM}`);
  });
  it("the calendars page outside a room", async () => {
    await showAt("/calendars?x=1#daily", <CalendarsRoute />, { qc: client([[calendarsQueryOptions(true).queryKey, []]]) });
    await waitFor(() => expect(`${window.location.pathname}${window.location.search}${window.location.hash}`).toBe("/calendars#daily"));
  });
});
