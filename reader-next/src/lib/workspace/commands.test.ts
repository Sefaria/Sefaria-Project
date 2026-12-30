import { describe, expect, it, vi } from "vitest";
import { createWorkspaceCommands, withPanelKeys, type NavState, type WorkspaceRouter } from "./commands";
import { close } from "./ops";
import { decodeWorkspace } from "./url";
import type { TextPanelState } from "./types";

const fakeRouter = (pathname: string, search: Record<string, string>, state: unknown = {}, routeId = "/$") => {
  const navigate = vi.fn(async (_opts: Record<string, unknown>) => undefined);
  const router: WorkspaceRouter = { state: { location: { pathname, search, state }, matches: [{ routeId: "__root__" }, { routeId }] }, navigate };
  return { router, navigate };
};
const defaults = () => ({ lang: "bi" as const, aliyot: 0 as const });

// @feature SHL-066 @feature RTE-043
describe("workspace commands (outside React)", () => {
  it("current() reads the workspace from the router's location", () => {
    const { router } = fakeRouter("/Genesis.1", { lang: "en", p2: "Exodus.1" });
    const ws = createWorkspaceCommands(router, defaults).current();
    expect(Object.keys(ws.panels)).toEqual(["p1", "p2"]);
  });

  it("go() navigates through the router with the values themselves (no string re-parsing)", async () => {
    const { router, navigate } = fakeRouter("/Genesis.1", { lang: "bi" });
    const ws = decodeWorkspace("Genesis 1:1", { lang: "bi", with: "SidebarSearch", sbsq: "100% & p2=x" });
    await createWorkspaceCommands(router, defaults).go(ws, { state: { nav: "stay" } });
    const opts = navigate.mock.calls[0]![0] as { search: Record<string, string>; state: unknown; to: string };
    expect(opts.to).toBe("/Genesis.1.1"); // the path as written (a splat param would be encoded again)
    expect(opts.search.sbsq).toBe("100% & p2=x");
    expect(opts.search.p2).toBeUndefined();
    expect(opts.state).toMatchObject({ nav: "stay", panelKeys: [expect.stringMatching(/^k/)] }); // a panel with no key yet gets a fresh one
  });

  it("canonicalize() completes a short address by a replace that keeps the entry's own state", async () => {
    const { router, navigate } = fakeRouter("/Genesis.1", {}, { nav: "go", panel: "p1", __TSR_key: "k1", __TSR_index: 3 });
    expect(await createWorkspaceCommands(router, defaults).canonicalize()).toBe(true);
    const opts = navigate.mock.calls[0]![0] as { replace: boolean; search: Record<string, string>; state: Record<string, unknown> };
    expect(opts.replace).toBe(true);
    expect(opts.search).toEqual({ lang: "bi", aliyot: "0" });
    expect(opts.state).toEqual({ nav: "go", panel: "p1", canonical: true }); // the router's own key is not copied; marked as completion
  });

  it("canonicalize() does nothing when the address is already full, or off the reader route", async () => {
    const full = fakeRouter("/Genesis.1", { lang: "bi", aliyot: "0" });
    expect(await createWorkspaceCommands(full.router, defaults).canonicalize()).toBe(false);
    expect(full.navigate).not.toHaveBeenCalled();
    const elsewhere = fakeRouter("/texts/Tanakh", {}, {}, "/texts/$");
    expect(await createWorkspaceCommands(elsewhere.router, defaults).canonicalize()).toBe(false);
    expect(elsewhere.navigate).not.toHaveBeenCalled();
  });

  // Regression: closing panel 1 must not hand its component (scroll, selection) to the panel that takes its place
  it("panels keep their key through operations; closing the first one leaves the second its own", async () => {
    const { router, navigate } = fakeRouter("/Genesis.1", { lang: "bi", p2: "Exodus.1" }, { panelKeys: ["kA", "kB"] });
    const cmd = createWorkspaceCommands(router, defaults);
    const ws = cmd.current();
    expect([ws.panels.p1!.key, ws.panels.p2!.key]).toEqual(["kA", "kB"]);
    const after = close(ws, "p1");
    expect((after.panels.p1 as TextPanelState).ref).toBe("Exodus 1");
    expect(after.panels.p1!.key).toBe("kB");
    await cmd.go(after);
    expect((navigate.mock.calls[0]![0] as { state: { panelKeys: string[] } }).state.panelKeys).toEqual(["kB"]);
  });

  it("without keys in history state a panel is known by its position; a new panel gets a fresh key", () => {
    const ws = withPanelKeys(decodeWorkspace("Genesis 1", { p2: "Exodus.1" }), undefined);
    expect([ws.panels.p1!.key, ws.panels.p2!.key]).toEqual(["p1", "p2"]);
    expect(withPanelKeys(ws, ["a"]).panels.p1!.key).toBe("p1"); // a key list of the wrong length is ignored
  });
});

// a reading position that settled after the panel closed (the page is now "/") reopened it with default settings
describe("off the reader", () => {
  it("there is no workspace: '/' is not one panel with no ref", () => {
    const { router } = fakeRouter("/", {});
    (router.state as { matches?: { routeId: string }[] }).matches = [{ routeId: "__root__" }, { routeId: "/" }];
    expect(createWorkspaceCommands(router, defaults).current().panels).toEqual({});
  });
});

// closing the last panel: a canonicalize that ran while the router still listed the reader route turned "/texts" into "/texts?lang=bi"
describe("on a library address", () => {
  it("canonicalize leaves /texts alone even while the reader route is still matched", async () => {
    const { router, navigate } = fakeRouter("/texts", {});
    (router.state as { matches?: { routeId: string }[] }).matches = [{ routeId: "__root__" }, { routeId: "/$" }];
    expect(await createWorkspaceCommands(router, defaults).canonicalize()).toBe(false);
    expect(navigate).not.toHaveBeenCalled();
  });
});

// a link from the reader to the book's page: the reader's match is still listed while the address is already "/Exodus" (the book page
// then showed "/Exodus?lang=bi&aliyot=0", and Back was a different entry from the one the reader had left)
describe("on a book's address", () => {
  it("canonicalize leaves /Exodus alone while the reader's match is another address's", async () => {
    const { router, navigate } = fakeRouter("/Exodus", {});
    (router.state as { matches?: unknown[] }).matches = [{ routeId: "__root__" }, { routeId: "/$", pathname: "/Exodus.2", loaderData: { kind: "text" } }];
    expect(await createWorkspaceCommands(router, defaults).canonicalize()).toBe(false);
    expect(navigate).not.toHaveBeenCalled();
  });
  it("and when the route has made it the book's page", async () => {
    const { router, navigate } = fakeRouter("/Exodus", {});
    (router.state as { matches?: unknown[] }).matches = [{ routeId: "__root__" }, { routeId: "/$", pathname: "/Exodus", loaderData: { kind: "book" } }];
    expect(await createWorkspaceCommands(router, defaults).canonicalize()).toBe(false);
    expect(navigate).not.toHaveBeenCalled();
  });
  it("but completes a bare title the route loaded as a text (a book's node)", async () => {
    const { router, navigate } = fakeRouter("/Pesach_Haggadah,_Kadesh", {});
    (router.state as { matches?: unknown[] }).matches = [{ routeId: "__root__" }, { routeId: "/$", pathname: "/Pesach_Haggadah,_Kadesh", loaderData: { kind: "text" } }];
    expect(await createWorkspaceCommands(router, defaults).canonicalize()).toBe(true);
    expect(navigate).toHaveBeenCalledTimes(1);
  });
});

// @feature SHL-096 Assets on a phone
describe("a chosen verse on a phone", () => {
  const ws = () => decodeWorkspace("Genesis 1:3", { with: "all", a3: "sample:seven-days", link: "2-1", sheet: "asset" });
  it("brings the sidebar to the front: sheet=asset is dropped on a verse the reader chose", async () => {
    const { router, navigate } = fakeRouter("/Genesis.1.3", {});
    await createWorkspaceCommands(router, defaults).go(ws(), { state: { nav: "select", panel: "p1", ref: "Genesis 1:4" } });
    expect((navigate.mock.calls[0]![0] as { search: Record<string, string> }).search.sheet).toBeUndefined();
  });
  it("keeps it on any other navigation, and on one a panel link made (the asset moving its text)", async () => {
    for (const state of [{ nav: "stay" }, { nav: "scroll" }, { nav: "select", link: true }] satisfies NavState[]) {
      const { router, navigate } = fakeRouter("/Genesis.1.3", {});
      await createWorkspaceCommands(router, defaults).go(ws(), { state });
      expect((navigate.mock.calls[0]![0] as { search: Record<string, string> }).search.sheet).toBe("asset");
    }
  });
});
