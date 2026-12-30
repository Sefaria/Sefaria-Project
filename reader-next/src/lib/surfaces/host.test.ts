import { describe, expect, it, vi } from "vitest";
import { createMemoryHistory, createRootRoute, createRoute, createRouter } from "@tanstack/react-router";
import type { ReaderStateApi } from "~/lib/reader-state/core/types";
import type { WorkspaceCommands } from "~/lib/workspace/commands";
import { socialEnvFrom } from "~/lib/config";
import { closeBeside, createSurfaceHost, SURFACE_STATE_KEY, type SurfaceHostDeps, type SurfaceRouter, type UiState } from "./host";
import { besideCollapsed, besideOrigin, clearPanePages, closePlan, isBeside, setBesideCollapsed, setBesideOrigin } from "./beside";

function makeRouter(initial = "/social") {
  const root = createRootRoute();
  const splat = createRoute({ getParentRoute: () => root, path: "$" });
  return createRouter({ routeTree: root.addChildren([splat]), history: createMemoryHistory({ initialEntries: [initial] }) });
}

function hostWith(over: Partial<SurfaceHostDeps> = {}, initial?: string) {
  const router = makeRouter(initial);
  let ui: UiState = { interfaceLang: "english", theme: "light" };
  const uiSubs = new Set<() => void>();
  const deps: SurfaceHostDeps = {
    router: router as unknown as SurfaceRouter,
    state: { getSnapshot: vi.fn() } as unknown as ReaderStateApi,
    commands: { current: vi.fn() } as unknown as WorkspaceCommands,
    viewer: { get: () => ({ id: 7, name: "Reader One", imageUrl: "https://example.org/a.png", profileUrl: "/profile/x" }) as never, subscribe: () => () => {} },
    identityToken: async () => "tok",
    requestSignIn: vi.fn(),
    ui: { get: () => ui, subscribe: (cb) => (uiSubs.add(cb), () => void uiSubs.delete(cb)) },
    config: socialEnvFrom({ PUBLIC_SOCIAL_MANIFEST_URL: "https://s.example.org/m.json", PUBLIC_SOCIAL_API_ORIGIN: "https://api.s.example.org/", PUBLIC_SOCIAL_RELAY_ORIGIN: "wss://relay.s.example.org/x", PUBLIC_SOCIAL_ENVIRONMENT: "staging" }),
    version: "r9",
    leavesClient: (p) => p.startsWith("/sheets"),
    siteOrigin: "",
    load: vi.fn(),
    reportError: vi.fn(),
    event: vi.fn(),
    ...over,
  };
  const setUi = (next: UiState) => {
    ui = next;
    uiSubs.forEach((cb) => cb());
  };
  return { host: createSurfaceHost(deps), router, deps, setUi };
}

// @feature SHL-078
describe("the SurfaceHost", () => {
  it("is contract 1.4 and hands over the reader's own state API, and its commands seen as text panels only", () => {
    const { host, deps } = hostWith();
    expect(host.contract).toEqual({ major: 1, minor: 4 });
    expect(host.reader.state).toBe(deps.state);
    // asset panels are not part of contract 1.x (workspace-view.ts): the commands are a view of the reader's own
    expect(host.reader.commands.canonicalize).toBe(deps.commands.canonicalize);
    const ws = { panels: { p1: { id: "p1", kind: "text", ref: "Genesis 1", versions: {}, asides: [] }, p2: { id: "p2", kind: "asset", asset: "sample:x", asides: [] } }, layout: { type: "split", direction: "row", children: [{ type: "leaf", id: "p1" }, { type: "leaf", id: "p2" }] } };
    vi.mocked(deps.commands.current).mockReturnValue(ws as never);
    expect(Object.keys(host.reader.commands.current().panels)).toEqual(["p1"]);
    expect(host.config).toEqual({ apiOrigin: "https://api.s.example.org", relayOrigin: "wss://relay.s.example.org", environment: "staging" });
  });

  it("navigates through the router, keeping the surface's state apart from the reader's", async () => {
    const { host, router } = hostWith();
    await router.load();
    const seen = vi.fn();
    host.location.subscribe(seen);
    host.navigate("/social/r/abcdefgh?tab=chat", { state: { step: 2 } });
    await vi.waitFor(() => expect(host.location.get().pathname).toBe("/social/r/abcdefgh"));
    expect(host.location.get()).toMatchObject({ search: "?tab=chat", state: { step: 2 } });
    expect((router.history.location.state as unknown as Record<string, unknown>)[SURFACE_STATE_KEY]).toEqual({ step: 2 });
    expect(seen).toHaveBeenCalled();
    const length = router.history.length;
    host.navigate("/Genesis.1?lang=bi", { replace: true });
    await vi.waitFor(() => expect(host.location.get().pathname).toBe("/Genesis.1"));
    expect(router.history.length).toBe(length);
  });

  it("loads Django's pages in full and refuses anything off the site", () => {
    const { host, deps } = hostWith();
    host.navigate("/sheets/123");
    expect(deps.load).toHaveBeenCalledWith("/sheets/123", false);
    for (const bad of ["https://evil.example/", "//evil.example", "javascript:alert(1)", "/\\evil.example"]) host.navigate(bad);
    expect(deps.load).toHaveBeenCalledTimes(1);
    expect(deps.reportError).toHaveBeenCalledTimes(4);
    expect(host.href("/Genesis.1")).toBe("/Genesis.1");
    expect(host.href("/sheets/1")).toBe("/sheets/1");
    expect(host.href("https://evil.example/")).toBe("#");
  });

  it("reads the reserved ctx and tells only when it changes", async () => {
    const { host, router } = hostWith({}, "/Genesis.1?lang=bi&ctx=social.room.abcdefgh");
    await router.load();
    expect(host.reader.context.get()).toBe("social.room.abcdefgh");
    const cb = vi.fn();
    host.reader.context.subscribe(cb);
    host.navigate("/Genesis.2?lang=bi&ctx=social.room.abcdefgh");
    // the page mount shows the room's page beside the text (spec 066): the reader's own address is the router's
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/Genesis.2"));
    expect(cb).not.toHaveBeenCalled();
    host.navigate("/Genesis.2?lang=bi");
    await vi.waitFor(() => expect(host.reader.context.get()).toBeNull());
    expect(cb).toHaveBeenCalledTimes(1);
  });

  it("gives the viewer as the contract says, and the ui at access time", () => {
    const { host, setUi } = hostWith();
    expect(host.viewer.get()).toEqual({ id: 7, name: "Reader One", imageUrl: "https://example.org/a.png" });
    const cb = vi.fn();
    host.ui.subscribe(cb);
    setUi({ interfaceLang: "hebrew", theme: "light" });
    expect(host.ui.interfaceLang).toBe("hebrew");
    expect(cb).toHaveBeenCalledTimes(1);
  });

  it("reports errors to error reporting and events to analytics, tagged with the release", () => {
    const { host, deps } = hostWith();
    host.report({ kind: "error", name: "relay", data: { message: "closed", nested: { x: 1 } } });
    expect(deps.reportError).toHaveBeenCalledWith(expect.objectContaining({ message: "[surface social@r9] relay: closed" }), "surface:social@r9");
    host.report({ kind: "event", name: "joined", data: { room: "abc", n: 2, nested: { x: 1 } } });
    expect(deps.event).toHaveBeenCalledWith("social_joined", { room: "abc", n: 2, surface_version: "r9" });
  });
});

// @feature SHL-079
describe("a text beside the social page (openBeside, contract 1.1)", () => {
  it("opens a reader address with ctx=social.beside as a new entry; the page mount keeps the social page as its location", async () => {
    setBesideOrigin(null);
    const { host, router, deps } = hostWith({}, "/social/u/abc?tab=posts");
    await router.load();
    const persistent = createSurfaceHost({ ...deps, kind: "persistent" });
    const pageHeard = vi.fn();
    host.location.subscribe(pageHeard);
    const length = router.history.length;
    host.openBeside!("/Genesis.1.3?ctx=social.room.x");
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/Genesis.1.3"));
    expect(router.history.location.search).toBe("?ctx=social.beside");
    expect(router.history.length).toBe(length + 1);
    expect(host.location.get()).toMatchObject({ pathname: "/social/u/abc", search: "?tab=posts" });
    expect(persistent.location.get().pathname).toBe("/Genesis.1.3");
    expect(host.reader.context.get()).toBe("social.beside");
    // the reader's own moves beside the page (a scroll's replace, another text) say nothing to the page mount
    const heard = pageHeard.mock.calls.length;
    host.openBeside!("/Exodus.2");
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/Exodus.2"));
    expect(pageHeard.mock.calls.length).toBe(heard);
    expect(host.location.get().pathname).toBe("/social/u/abc");
    expect(besideOrigin()?.location.pathname).toBe("/social/u/abc");
  });

  it("refuses anything that is not a reader address", async () => {
    const { host, router, deps } = hostWith();
    await router.load();
    for (const bad of ["/social/u/x", "/texts", "https://evil.example/Genesis.1", "/sheets/1"]) host.openBeside!(bad);
    expect(deps.reportError).toHaveBeenCalledTimes(4);
    expect(router.history.location.pathname).toBe("/social");
  });

  it("a text opened beside the page comes in with the page's column open, whatever was collapsed before", async () => {
    setBesideCollapsed(true);
    const { host, router } = hostWith({}, "/social");
    await router.load();
    host.openBeside!("/Genesis.1");
    expect(besideCollapsed()).toBe(false);
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/Genesis.1"));
  });

  it("any reader page with the context stays beside the page (a followed shiur goes where its leader goes); social's own never", () => {
    expect(isBeside({ pathname: "/Genesis.1", search: "?ctx=social.beside" })).toBe(true);
    expect(isBeside({ pathname: "/texts", search: "?ctx=social.beside" })).toBe(true);
    expect(isBeside({ pathname: "/texts", search: "" })).toBe(false);
    expect(isBeside({ pathname: "/social", search: "?ctx=social.beside" })).toBe(false);
    // a live room's text is beside the page too (Sefaria Social spec 066)
    expect(isBeside({ pathname: "/Genesis.1", search: "?ctx=social.room.abc" })).toBe(true);
    expect(isBeside({ pathname: "/Genesis.1", search: "?ctx=social.shiur.abc" })).toBe(false);
  });

  it("a refresh beside a text shows the feed in the page mount", async () => {
    setBesideOrigin(null);
    const { host, router } = hostWith({}, "/Genesis.1?ctx=social.beside");
    await router.load();
    expect(host.location.get()).toMatchObject({ pathname: "/social", search: "" });
  });

  it("closes by going back to the page's entry when it is behind, else by opening the page", async () => {
    expect(closePlan({ index: 5 }, { location: { pathname: "/social", search: "", hash: "", state: undefined }, index: 3 })).toEqual({ back: 2 });
    expect(closePlan({ index: 0 }, null)).toEqual({ push: "/social" });
    expect(closePlan({ index: 4 }, { location: { pathname: "/social/u/a", search: "?t=1", hash: "", state: undefined }, index: null })).toEqual({ push: "/social/u/a?t=1" });
    setBesideOrigin(null);
    const { host, router } = hostWith({}, "/social");
    await router.load();
    host.openBeside!("/Genesis.1");
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/Genesis.1"));
    await closeBeside(router as unknown as SurfaceRouter);
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/social"));
  });
});

// @feature SHL-079
describe("a live room beside the social page (Sefaria Social spec 066)", () => {
  const ROOM = "?lang=bi&ctx=social.room.abcdefgh";

  it("shows the room's own page beside its text on a cold load, and Social's pages open in the column without leaving the room", async () => {
    setBesideOrigin(null);
    clearPanePages();
    const { host, router } = hostWith({}, `/Genesis.1${ROOM}`);
    await router.load();
    expect(host.location.get()).toMatchObject({ pathname: "/social/r/abcdefgh", search: "" });
    const heard = vi.fn();
    host.location.subscribe(heard);
    const length = router.history.length;
    host.navigate("/social?tab=following", { state: { __TSR_index: 1, __TSR_key: "feed" } });
    await vi.waitFor(() => expect(host.location.get()).toMatchObject({ pathname: "/social", search: "?tab=following" }));
    // the reader stays on the room's text, in the room, with one more entry to go back through
    expect(router.history.location.pathname).toBe("/Genesis.1");
    expect(host.reader.context.get()).toBe("social.room.abcdefgh");
    expect(router.history.length).toBe(length + 1);
    expect(heard).toHaveBeenCalled();
    // the reader's own move (another text) keeps the page Social shows
    host.navigate(`/Genesis.2${ROOM}`);
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/Genesis.2"));
    expect(host.location.get().pathname).toBe("/social");
    // Back steps through the entries: the text, then the room's page, still in the room
    router.history.go?.(-1);
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/Genesis.1"));
    expect(host.location.get().pathname).toBe("/social");
    router.history.go?.(-1);
    await vi.waitFor(() => expect(host.location.get().pathname).toBe("/social/r/abcdefgh"));
    expect(host.reader.context.get()).toBe("social.room.abcdefgh");
  });

  it("forgets a column page when a new entry takes its place", async () => {
    setBesideOrigin(null);
    clearPanePages();
    const { host, router } = hostWith({}, `/Genesis.1${ROOM}`);
    await router.load();
    host.navigate("/social/u/someone");
    await vi.waitFor(() => expect(host.location.get().pathname).toBe("/social/u/someone"));
    router.history.go?.(-1);
    await vi.waitFor(() => expect(host.location.get().pathname).toBe("/social/r/abcdefgh"));
    host.navigate(`/Exodus.1${ROOM}`);
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/Exodus.1"));
    expect(host.location.get().pathname).toBe("/social/r/abcdefgh");
  });

  it("opens a text from Social inside the room, keeping the column's page", async () => {
    setBesideOrigin(null);
    clearPanePages();
    const { host, router } = hostWith({}, `/Genesis.1${ROOM}`);
    await router.load();
    host.navigate("/social");
    await vi.waitFor(() => expect(host.location.get().pathname).toBe("/social"));
    host.openBeside!("/Psalms.23?a2=asset@v1&link=2-1");
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/Psalms.23"));
    expect(router.history.location.search).toBe("?a2=asset%40v1&link=2-1&ctx=social.room.abcdefgh");
    expect(host.location.get().pathname).toBe("/social");
  });

  it("leaves the room when Social takes the context off the reader's address; then Social's pages are pages again", async () => {
    setBesideOrigin(null);
    clearPanePages();
    const { host, router } = hostWith({}, `/Genesis.1${ROOM}`);
    await router.load();
    host.navigate("/Genesis.1?lang=bi", { replace: true });
    await vi.waitFor(() => expect(host.reader.context.get()).toBeNull());
    expect(isBeside(router.history.location)).toBe(false);
    host.navigate("/social/r/abcdefgh", { replace: true });
    await vi.waitFor(() => expect(router.history.location.pathname).toBe("/social/r/abcdefgh"));
  });
});

// @feature SHL-077
describe("socialEnvFrom", () => {
  it("is off without a manifest or a dev entry", () => {
    expect(socialEnvFrom({})).toBeUndefined();
    expect(socialEnvFrom({ PUBLIC_SOCIAL_MANIFEST_URL: "not a url" })).toBeUndefined();
  });
  it("reads the allowlist as origins, failing closed", () => {
    expect(socialEnvFrom({ PUBLIC_SOCIAL_MANIFEST_URL: "https://s.example.org/m.json" })!.allowedOrigins).toEqual([]);
    expect(socialEnvFrom({ PUBLIC_SOCIAL_MANIFEST_URL: "https://s.example.org/m.json", PUBLIC_SOCIAL_ORIGINS: "https://s.example.org/, junk, http://localhost:3200" })!.allowedOrigins).toEqual(["https://s.example.org", "http://localhost:3200"]);
  });
  it("takes a dev entry only outside production, and only on localhost", () => {
    expect(socialEnvFrom({ PUBLIC_SOCIAL_DEV_ENTRY: "http://localhost:3200/src/surface/entry.ts" })!.devEntry).toBe("http://localhost:3200/src/surface/entry.ts");
    expect(socialEnvFrom({ PUBLIC_SOCIAL_DEV_ENTRY: "http://localhost:3200/e.ts", NODE_ENV: "production" })).toBeUndefined();
    expect(socialEnvFrom({ PUBLIC_SOCIAL_DEV_ENTRY: "https://evil.example/e.ts" })).toBeUndefined();
  });
});

describe("SurfaceHost 1.2 ui.chrome", () => {
  // @feature SHL-081 SurfaceHost 1.2: the reader's chrome insets (rebuild)
  it("passes the reader's chrome insets through, and is absent when the reader gives none", () => {
    let insets = { top: 60, inlineStart: 0, inlineEnd: 420, bottom: 0 };
    const subs = new Set<() => void>();
    const chrome = { get: () => insets, subscribe: (cb: () => void) => (subs.add(cb), () => void subs.delete(cb)) };
    const { host } = hostWith({ chrome });
    expect(host.ui.chrome?.get()).toEqual({ top: 60, inlineStart: 0, inlineEnd: 420, bottom: 0 });
    const cb = vi.fn();
    const off = host.ui.chrome!.subscribe(cb);
    insets = { ...insets, inlineEnd: 0 };
    subs.forEach((s) => s());
    expect(cb).toHaveBeenCalledTimes(1);
    expect(host.ui.chrome?.get().inlineEnd).toBe(0);
    off();
    expect(hostWith().host.ui.chrome).toBeUndefined();
  });
});

describe("SurfaceHost 1.3 reader.segments", () => {
  // @feature SHL-095 SurfaceHost 1.3: decoration layers beside segments (rebuild)
  it("passes the reader's decoration layers through, and is absent when the reader gives none", () => {
    const layer = { set: vi.fn(), dispose: vi.fn() };
    const segments = { layer: vi.fn(() => layer) };
    const { host } = hostWith({ segments });
    const mount = () => () => {};
    expect(host.reader.segments?.layer("social.presence", { slot: "inline-end", mount })).toBe(layer);
    expect(segments.layer).toHaveBeenCalledWith("social.presence", { slot: "inline-end", mount });
    expect(hostWith().host.reader.segments).toBeUndefined();
  });
});

describe("SurfaceHost 1.4 reader.selection and reader.segments.ranges", () => {
  // @feature SHL-102 SurfaceHost 1.4: the selection, and marks on words (rebuild)
  it("passes both through, and leaves each out when the reader gives none", () => {
    const layer = { set: vi.fn(), status: vi.fn(() => []), subscribe: vi.fn(() => () => {}), dispose: vi.fn() };
    const ranges = vi.fn(() => layer);
    const parts = [{ ref: "Genesis 12:3", lang: "he", versionKey: "k", start: 0, end: 3 }];
    const off = vi.fn();
    const selection = { get: vi.fn(() => parts), subscribe: vi.fn(() => off) };
    const { host } = hostWith({ segments: { layer: vi.fn(), ranges }, selection });
    expect(host.reader.segments?.ranges?.("social.highlights")).toBe(layer);
    expect(ranges).toHaveBeenCalledWith("social.highlights");
    expect(host.reader.selection?.get()).toBe(parts);
    const cb = () => {};
    expect(host.reader.selection?.subscribe(cb)).toBe(off);
    expect(selection.subscribe).toHaveBeenCalledWith(cb);
    expect(hostWith({ segments: { layer: vi.fn() } }).host.reader.segments).not.toHaveProperty("ranges");
    expect(hostWith().host.reader).not.toHaveProperty("selection");
  });
});
