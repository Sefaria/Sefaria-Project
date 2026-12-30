// @feature ACC-003
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createBrowserHistory, createRootRoute, createRoute, createRouter, isNotFound, isRedirect, Outlet, RouterProvider } from "@tanstack/react-router";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { viewerQuery } from "~/features/auth/viewer";
import { server } from "../../../test/msw/server";
import { ROOM } from "../../../test/room-router";
import { openSettings, settingsStateQuery } from "./data";
import { SettingsRoute } from "./SettingsRoute";
import { settingsState } from "./test-data";

vi.mock("./assistant/AssistantTab", () => ({ AssistantTab: () => <p>assistant tab</p> }));
vi.mock("./developer/DeveloperSettings", () => ({ DeveloperSettings: ({ projectId }: { projectId: string | null }) => <p>project {projectId ?? "none"}</p> }));

let client: QueryClient;
let confirm: ReturnType<typeof vi.spyOn>;
beforeEach(() => {
  client = new QueryClient();
  client.setQueryData(viewerQuery.queryKey, { id: 7, name: "Reader One" } as never);
  client.setQueryData(settingsStateQuery.queryKey, settingsState());
  server.use(http.get("*/api/settings/state", () => HttpResponse.json(settingsState()))); // read again on opening the developer tab
  confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

async function open(...addresses: string[]) {
  const root = createRootRoute({ component: Outlet });
  const layout = createRoute({ getParentRoute: () => root, id: "_settings", component: SettingsRoute });
  const child = (path: string) => createRoute({ getParentRoute: () => layout, path });
  const page = (path: string) => createRoute({ getParentRoute: () => root, path, component: () => <p>page {path}</p> });
  const router = createRouter({
    routeTree: root.addChildren([page("/texts"), page("/before"), layout.addChildren(["/settings/account", "/settings/library-assistant", "/settings/developer", "/settings/developer/projects/$projectId"].map(child))]),
    history: createBrowserHistory(),
  });
  await router.navigate({ href: addresses[0]! });
  render(<QueryClientProvider client={client}><RouterProvider router={router as never} /></QueryClientProvider>);
  for (const a of addresses.slice(1)) await act(() => router.navigate({ href: a }));
  return router;
}
const tab = (name: string) => within(screen.getByRole("navigation", { name: "Settings" })).getByRole("link", { name });
const pickNever = async () => userEvent.click(await screen.findByRole("radio", { name: "Never" }));

describe("moving in the settings", () => {
  // @feature SHL-079
  it("inside a Social room, tabs and signing in keep the room", async () => {
    const router = await open(`/settings/account?ctx=${ROOM}`);
    await userEvent.click(await screen.findByRole("link", { name: "Library Assistant" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/settings/library-assistant"));
    expect(new URLSearchParams(window.location.search).get("ctx")).toBe(ROOM);

    server.use(http.get("*/api/settings/state", () => HttpResponse.json({ error: "login" }, { status: 401 })));
    const signedOut = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    signedOut.setQueryData(viewerQuery.queryKey, null as never);
    const sent = await openSettings(signedOut, "account", `/settings/account?ctx=${ROOM}`).catch((e: unknown) => e);
    const to = new URL((sent as { options: { href: string } }).options.href, window.location.origin);
    expect([to.pathname, to.searchParams.get("ctx"), to.searchParams.get("next")]).toEqual(["/login", ROOM, `/settings/account?ctx=${ROOM}`]);
  });

  it("each tab and project has its address and title, and unsaved choices survive the moves without a question", async () => {
    const router = await open("/settings/account");
    await pickNever();
    await userEvent.click(tab("Library Assistant"));
    await waitFor(() => expect(router.state.location.pathname).toBe("/settings/library-assistant"));
    expect(document.title).toBe("Library Assistant Settings | Sefaria Library");
    await act(() => router.navigate({ href: "/settings/developer/projects/p%201" }));
    expect(await screen.findByText("project p 1")).toBeInTheDocument();
    await userEvent.click(tab("Account Settings"));
    expect(await screen.findByRole("radio", { name: "Never" })).toBeChecked();
    expect(confirm).not.toHaveBeenCalled();
  });
});

describe("leaving with something unsaved", () => {
  it("asks first, and stays when the reader says so", async () => {
    const router = await open("/settings/account");
    await pickNever();
    await act(async () => void router.navigate({ href: "/texts" }));
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(router.state.location.pathname).toBe("/settings/account");
    expect(screen.getByRole("radio", { name: "Never" })).toBeChecked();
    confirm.mockReturnValue(true);
    await act(() => router.navigate({ href: "/texts" }));
    expect(await screen.findByText("page /texts")).toBeInTheDocument();
    expect(client.getQueryData(settingsStateQuery.queryKey)).toBeUndefined();
  });
  it("asks before the browser leaves the site too, and only then", async () => {
    await open("/settings/account");
    const unload = () => {
      const e = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(e);
      return e.defaultPrevented;
    };
    await screen.findByRole("radio", { name: "Never" });
    expect(unload()).toBe(false);
    await pickNever();
    expect(unload()).toBe(true);
  });
  it("Cancel is the reader's word: back to the page before the settings, over the tabs visited, with no question", async () => {
    const router = await open("/before", "/settings/account", "/settings/library-assistant", "/settings/account");
    await pickNever();
    await userEvent.click(screen.getAllByRole("button", { name: "Cancel" })[0]!);
    await waitFor(() => expect(router.state.location.pathname).toBe("/before"));
    expect(confirm).not.toHaveBeenCalled();
  });
});

describe("who may open a settings page", () => {
  const thrown = async (tab: "account" | "developer") => openSettings(new QueryClient(), tab, `/settings/${tab}?x=1`).then(() => null, (e: unknown) => e);
  const answer = (body: object, status = 200) => server.use(http.get("*/api/settings/state", () => HttpResponse.json(body as Record<string, unknown>, { status })));
  it("signed out: to log in and back; the developer pages are Django's to answer", async () => {
    answer({ error: "x" }, 401);
    const e = await thrown("account");
    expect(isRedirect(e)).toBe(true);
    expect((e as { options: { href: string } }).options.href).toBe(`/login?next=${encodeURIComponent("/settings/account?x=1")}`);
    expect(isNotFound(await thrown("developer"))).toBe(true);
  });
  it("signed in: the page; the developer pages only where there are developer settings", async () => {
    answer(settingsState({ developerAvailable: false, developer: null }));
    expect(await thrown("account")).toBeNull();
    expect(isNotFound(await thrown("developer"))).toBe(true);
    answer(settingsState());
    expect(await thrown("developer")).toBeNull();
  });
  it("a server that fails is an error, not a login page", async () => {
    answer({}, 500);
    const e = await thrown("account");
    expect(isRedirect(e) || isNotFound(e)).toBe(false);
    expect(e).toBeInstanceOf(Error);
  });
});
