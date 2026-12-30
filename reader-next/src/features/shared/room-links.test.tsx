/**
 * Plain links and redirects inside a Sefaria Social room (`ctx=social.room.<id>`), and the ways out of it: a move to an address
 * without the room (what the surface does to leave), after which nothing puts the room back.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { QueryClient } from "@tanstack/react-query";
import { fireEvent, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { ROOM, addressAfter, showAt } from "../../../test/room-router";
import { BOOTSTRAP_URL_EVENT, installLegacyEvents } from "~/lib/integration/legacy-events";
import { keepSocialCtx } from "~/lib/reader/ctx";
import { loadPage, navigateInApp } from "~/lib/routing/in-app";
import { parseSegmentHistoryPath, segmentHistoryQueryOptions } from "~/lib/activity/segment-history";
import { Route as activityRoute } from "~/routes/activity.$";
import { Route as authRoute } from "~/routes/_auth";
import { Route as homeRoute } from "~/routes/index";
import { Route as textsRoute } from "~/routes/texts.$";
import { loadTopicCategory } from "../topics/TopicCategoryRoute";
import { topicTocPageQueryOptions } from "~/lib/topics/toc-source";
import { trendingTopicsQueryOptions } from "~/lib/topics/topics-api";
import { requireSignIn } from "../user-history/UserHistoryRoute";
import { useSocialLinkClicks } from "./useSocialLinkClicks";

const Frame = ({ children }: { children: ReactNode }) => <div onClick={useSocialLinkClicks()}>{children}</div>;
const show = (at: string, page: ReactNode) => showAt(at, page, { frame: (outlet) => <Frame>{outlet}</Frame> });
const at = (path: string) => `${path}${path.includes("?") ? "&" : "?"}ctx=${ROOM}`;

let open: ReturnType<typeof vi.fn>;
/** Clicks the browser was left to follow (jsdom follows none). */
let left: string[];
const onLeft = (e: MouseEvent) => {
  if (!e.defaultPrevented) left.push((e.target as HTMLElement).closest("a")!.getAttribute("href")!);
  e.preventDefault();
};
beforeEach(() => {
  open = vi.fn();
  left = [];
  vi.stubGlobal("open", open);
  vi.stubGlobal("scrollTo", () => {});
  window.addEventListener("click", onLeft);
});
afterEach(() => {
  window.removeEventListener("click", onLeft);
  vi.unstubAllGlobals();
});

// @feature SHL-079
describe("a plain link inside a room", () => {
  it.each([["/texts", "/texts"], ["/calendars", "/calendars"], [`${window.location.origin}/Temurah.10?lang=he`, "/Temurah.10"]])("%s stays in the room", async (href, path) => {
    await show(at("/Genesis.1"), <a href={href}><b>go</b></a>);
    expect(await addressAfter(() => fireEvent.click(screen.getByText("go")))).toMatchObject({ path, ctx: ROOM });
    expect(left).toEqual([]);
  });

  it("to a page this client does not serve opens in a new tab: the session goes on", async () => {
    await show(at("/Genesis.1"), <a href="/word-by-word">go</a>);
    expect(await addressAfter(() => fireEvent.click(screen.getByText("go")))).toMatchObject({ path: "/Genesis.1", ctx: ROOM });
    expect(open).toHaveBeenCalledWith(`${window.location.origin}/word-by-word`, "_blank", "noopener");
  });

  it("Social's own page, and a link with a context of its own, go where they say", async () => {
    await show(at("/Genesis.1"), <><a href="/social/u/someone">social</a><a href="/Exodus.1?ctx=social.beside">beside</a></>);
    expect(await addressAfter(() => fireEvent.click(screen.getByText("beside")))).toMatchObject({ path: "/Exodus.1", ctx: "social.beside" });
    expect(await addressAfter(() => fireEvent.click(screen.getByText("social")))).toMatchObject({ path: "/social/u/someone", ctx: null });
  });

  it.each([
    ["the surface's own link", <div key="1" data-surface-mount="persistent"><a href="/texts">go</a></div>, {}],
    ["another site", <a key="2" href="https://example.org/">go</a>, {}],
    ["a new tab", <a key="3" href="/texts" target="_blank">go</a>, {}],
    ["a download", <a key="4" href="/texts" download>go</a>, {}],
    ["this page's anchor", <a key="5" href="#daily">go</a>, {}],
    ["a link the server answers and brings back", <a key="6" href="/logout?next=/texts">go</a>, {}],
    ["a click with a modifier", <a key="7" href="/texts">go</a>, { metaKey: true }],
  ])("%s is left to the browser", async (_name, link, init) => {
    await show(at("/Genesis.1"), link);
    expect(await addressAfter(() => fireEvent.click(screen.getByText("go"), init))).toMatchObject({ path: "/Genesis.1", ctx: ROOM });
    expect(left).toHaveLength(1);
    expect(open).not.toHaveBeenCalled();
  });

  it("outside a room every plain link is left to the browser", async () => {
    await show("/Genesis.1", <a href="/texts">go</a>);
    expect(await addressAfter(() => fireEvent.click(screen.getByText("go")))).toMatchObject({ path: "/Genesis.1", ctx: null });
    expect(left).toEqual(["/texts"]);
  });
});

// @feature SHL-079
describe("leaving a room", () => {
  it("a move to an address without the room leaves it, and what the reader does next does not go back in", async () => {
    const { router } = await show(at("/Genesis.1"), <a href="/calendars">go</a>);
    // what a surface's host.navigate does (lib/surfaces/host.ts)
    expect(await addressAfter(() => router.navigate({ href: "/Genesis.1?lang=bi" }))).toMatchObject({ path: "/Genesis.1", ctx: null });
    expect(await addressAfter(() => navigateInApp(router, { href: "/Temurah.10" }))).toMatchObject({ path: "/Temurah.10", ctx: null });
  });
});

// @feature SHL-079 @feature AI-011
describe("the Library Assistant's links inside a room", () => {
  it("a text opens in the room; a page of another Sefaria site opens in a new tab", async () => {
    const { router } = await show(at("/Genesis.1"), <p />);
    const stop = installLegacyEvents(document, { navigate: (to, { replace }) => navigateInApp(router, { href: `${to.pathname}${to.search}${to.hash}`, replace }), load: loadPage, refreshReader() {}, launcherVisibility() {} });
    const send = (url: string) => document.dispatchEvent(new CustomEvent(BOOTSTRAP_URL_EVENT, { detail: { url, replaceHistory: true } }));
    expect(await addressAfter(() => send("/Temurah.10?lang=he"))).toMatchObject({ path: "/Temurah.10", ctx: ROOM });
    expect(await addressAfter(() => send("https://voices.sefaria.org/sheets/1"))).toMatchObject({ path: "/Temurah.10", ctx: ROOM });
    expect(open).toHaveBeenCalledWith("https://voices.sefaria.org/sheets/1", "_blank", "noopener");
    stop();
  });
});

// @feature SHL-079
describe("a redirect keeps the room of the address it answers", () => {
  const thrown = async (run: () => unknown): Promise<string> => {
    const e = await Promise.resolve().then(run).then(() => null, (x: unknown) => x);
    const o = (e as { options: { href?: string; search?: Record<string, string> } }).options;
    return o.href ?? new URLSearchParams(o.search).toString();
  };
  const signedInAs = (viewer: unknown) => {
    const queryClient = new QueryClient();
    queryClient.setQueryData(["user", "viewer"], viewer);
    return queryClient;
  };
  const before = (route: unknown) => (route as { options: { beforeLoad: (a: unknown) => unknown } }).options.beforeLoad;
  const loader = (route: unknown) => (route as { options: { loader: (a: unknown) => unknown } }).options.loader;
  const IN = `?ctx=${ROOM}`;

  it.each([[IN, `/texts${IN}`], ["", "/texts"], ["?x=1", "/texts"]])("/ to the library: %s", async (searchStr, to) => {
    expect(await thrown(() => before(homeRoute)({ location: { searchStr } }))).toBe(to);
  });
  it.each([[IN, `/${IN}`], ["", "/"]])("a signed-in reader's /login: %s", async (searchStr, to) => {
    expect(await thrown(() => before(authRoute)({ context: { queryClient: signedInAs({ id: 1 }) }, location: { pathname: "/login", searchStr } }))).toBe(to);
  });
  it.each([[IN, `ctx=${ROOM}`], ["", ""]])("the old spelling /texts/Tanach: %s", async (searchStr, search) => {
    expect(await thrown(() => loader(textsRoute)({ params: { _splat: "Tanach" }, location: { searchStr }, context: {} }))).toBe(search);
  });
  it.each([[IN, `/topics/love${IN}`], ["", "/topics/love"]])("a topic under /topics/category: %s", async (searchStr, to) => {
    const qc = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
    qc.setQueryData(topicTocPageQueryOptions("love").queryKey, null as never);
    qc.setQueryData(trendingTopicsQueryOptions("en").queryKey, [] as never);
    expect(await thrown(() => loadTopicCategory(qc, "love", "en", searchStr))).toBe(to);
  });
  it("a page that needs an account, signed out: the login page is in the room, and so is the way back", async () => {
    const to = new URL(await thrown(() => requireSignIn(signedInAs(null), `/saved${IN}`)), "http://x");
    expect(to.pathname).toBe("/login");
    expect(to.searchParams.get("ctx")).toBe(ROOM);
    expect(to.searchParams.get("next")).toContain(ROOM);
    expect(await thrown(() => requireSignIn(signedInAs(null), "/saved"))).not.toContain("ctx");
  });
  it.each([[IN, ROOM], ["", null]])("a text's revision history, signed out: %s", async (searchStr, ctx) => {
    const qc = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
    qc.setQueryData(segmentHistoryQueryOptions(parseSegmentHistoryPath("Genesis.1.1/en/A")!, undefined).queryKey, { signedOut: true } as never);
    const to = await thrown(() => loader(activityRoute)({ context: { queryClient: qc }, params: { _splat: "Genesis.1.1/en/A" }, deps: {}, location: { href: `/activity/Genesis.1.1/en/A${searchStr}`, searchStr } }));
    expect(new URL(to, "http://x").pathname).toBe("/login");
    expect(new URL(to, "http://x").searchParams.get("ctx")).toBe(ctx);
  });
});

// @feature SHL-079
describe("keepSocialCtx", () => {
  it("adds only a Social context, once, and never to Social's own pages", () => {
    expect(keepSocialCtx("/Genesis.2?lang=bi#x", `?ctx=${ROOM}`)).toBe(`/Genesis.2?lang=bi&ctx=${ROOM}#x`);
    expect(keepSocialCtx("/Genesis.2?ctx=social.beside", `?ctx=${ROOM}`)).toBe("/Genesis.2?ctx=social.beside");
    expect(keepSocialCtx("/social/r/x", `?ctx=${ROOM}`)).toBe("/social/r/x");
    expect(keepSocialCtx("/socialism", `?ctx=${ROOM}`)).toBe(`/socialism?ctx=${ROOM}`);
    expect(keepSocialCtx("/Genesis.2", "?ctx=other.x")).toBe("/Genesis.2");
    expect(keepSocialCtx("/Genesis.2", "")).toBe("/Genesis.2");
  });
});
