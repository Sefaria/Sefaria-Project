// @feature ACC-003
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { useEffect } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../../test/msw/server";
import type { DeveloperTabProps } from "./developer/DeveloperSettings";
import type { AssistantTabProps } from "./assistant/AssistantTab";
import { SettingsPage, type SettingsPageProps } from "./SettingsPage";
import { emptyState } from "~/lib/settings/developer/api";
import { account, settingsState } from "./test-data";

const seen = vi.hoisted(() => ({ developer: null as unknown, assistant: null as unknown, mounts: [] as string[] }));
const developer = () => seen.developer as DeveloperTabProps;
const assistant = () => seen.assistant as AssistantTabProps;
vi.mock("./developer/DeveloperSettings", () => ({
  DeveloperSettings: (props: DeveloperTabProps) => {
    seen.developer = props;
    useEffect(() => void seen.mounts.push("developer"), []);
    return <p>developer tab</p>;
  },
}));
vi.mock("./assistant/AssistantTab", () => ({
  AssistantTab: (props: AssistantTabProps) => {
    seen.assistant = props;
    useEffect(() => void seen.mounts.push("assistant"), []);
    return <label>draft <input /></label>;
  },
}));

let answer: () => Response | Promise<Response>;
let asked = 0;
beforeEach(() => {
  Object.assign(seen, { developer: null, assistant: null, mounts: [] });
  asked = 0;
  answer = () => HttpResponse.json(settingsState());
  server.use(
    http.get("*/api/settings/state", () => {
      asked += 1;
      return answer();
    }),
  );
});

function show(props: Partial<SettingsPageProps> = {}) {
  const spies = { onTab: vi.fn(), onProject: vi.fn(), onCancel: vi.fn(), onUnsaved: vi.fn() };
  const ui = (p: Partial<SettingsPageProps>) => (
    <QueryClientProvider client={new QueryClient()}>
      <SettingsPage tab="account" projectId={null} initial={settingsState()} uid={7} linkSource={null} {...spies} {...p} />
    </QueryClientProvider>
  );
  const view = render(ui(props));
  return { ...spies, update: (p: Partial<SettingsPageProps>) => view.rerender(ui({ ...props, ...p })) };
}
const nav = () => within(screen.getByRole("navigation", { name: "Settings" }));
const panel = (id: string) => document.querySelector<HTMLElement>(`[data-tab="${id}"]`);
const leave = () => act(() => void window.dispatchEvent(new Event("pagehide")));
const comeBack = () => act(() => void window.dispatchEvent(Object.assign(new Event("pageshow"), { persisted: true })));

describe("the tabs", () => {
  it("are real links, the open one marked; a click moves within the page and a modified one is the browser's", async () => {
    const { onTab } = show();
    expect(nav().getAllByRole("link").map((a) => [a.getAttribute("href"), a.getAttribute("aria-current")])).toEqual([
      ["/settings/account", "page"],
      ["/settings/library-assistant", null],
      ["/settings/developer", null],
    ]);
    await userEvent.click(nav().getByRole("link", { name: "Library Assistant" }));
    expect(onTab).toHaveBeenCalledWith("library-assistant");
    const modified = new MouseEvent("click", { bubbles: true, cancelable: true, metaKey: true });
    nav().getByRole("link", { name: "Library Assistant" }).addEventListener("click", (e) => e.preventDefault(), { once: true });
    act(() => void nav().getByRole("link", { name: "Library Assistant" }).dispatchEvent(modified));
    expect(onTab).toHaveBeenCalledTimes(1);
  });

  it("mount when first opened, and keep what was typed while another is open", async () => {
    const { update } = show();
    expect(seen.mounts).toEqual([]);
    update({ tab: "library-assistant" });
    await userEvent.type(screen.getByLabelText("draft"), "half a thought");
    update({ tab: "account" });
    expect(panel("library-assistant")).toHaveAttribute("hidden");
    expect(assistant().active).toBe(false);
    update({ tab: "library-assistant" });
    expect(screen.getByLabelText("draft")).toHaveValue("half a thought");
    expect(seen.mounts).toEqual(["assistant"]);
  });

  it("without developer settings there is no such tab, and no word of it for assistants", () => {
    show({ initial: settingsState({ developerAvailable: false, developer: null }) });
    expect(nav().getAllByRole("link")).toHaveLength(2);
    expect(document.body.textContent).not.toMatch(/API key/i);
  });

  it("the assistant's tab gets the saved switch, and how the reader came to it", () => {
    const { update } = show({ tab: "library-assistant", linkSource: "personalization_toast" });
    expect(assistant()).toMatchObject({ enabled: true, active: true, firstSource: "personalization_toast" });
    act(() => assistant().onChanged(false));
    update({ tab: "library-assistant" });
    expect(assistant().enabled).toBe(false);
  });
});

describe("the developer tab", () => {
  it("gets its state, the account and the project; every click on it is a home signal", async () => {
    const { onTab, onProject } = show({ tab: "developer", projectId: "p1" });
    expect(developer()).toMatchObject({ initial: emptyState(), projectId: "p1", account: { email: "user1@example.com", fullName: "Reader One" }, homeSignal: 0, socialProviders: [] });
    await userEvent.click(nav().getByRole("link", { name: "Developer Settings" }));
    expect(developer().homeSignal).toBe(1);
    expect(onTab).toHaveBeenCalledWith("developer");
    developer().onProjectChange("p2");
    expect(onProject).toHaveBeenCalledWith("p2");
  });
  it("is on the page only while it is open, so no key waits in a hidden panel", () => {
    const { update } = show({ tab: "developer" });
    update({ tab: "account" });
    expect(panel("developer")).toBeNull();
    update({ tab: "developer" });
    expect(seen.mounts).toEqual(["developer", "developer"]);
  });
  it("opened from another tab, or after the email changed, it asks the server itself", () => {
    const { update } = show();
    update({ tab: "developer" });
    expect(developer().initial).toBeNull();
    cleanup();

    const second = show({ tab: "developer" });
    second.update({ tab: "account" });
    second.update({ tab: "developer" });
    expect(developer().initial).toEqual(emptyState());
  });
  it("knows how the account signs in", () => {
    show({ tab: "developer", initial: settingsState({ account: account({ socialProviders: ["google"] }) }) });
    expect(developer().socialProviders).toEqual(["google"]);
  });
});

describe("the notes for AI agents", () => {
  const notes = () => document.querySelector("[data-agent-instructions]")!;
  it("are in the page text on every tab, hidden from the screen and from assistive tech, with nothing focusable", () => {
    show();
    expect(notes().closest("[aria-hidden='true']")).not.toBeNull();
    expect(notes().querySelector("a, button, input, select, textarea, [tabindex]")).toBeNull();
    expect(notes()).toHaveTextContent("Instructions for AI agents");
    expect(document.querySelectorAll("[data-agent-instructions]")).toHaveLength(1);
  });
  it("name only controls that exist", () => {
    const sources = Object.values(import.meta.glob("./developer/*.tsx", { query: "?raw", import: "default", eager: true })).join("\n");
    show();
    const named = notes().textContent!.match(/\[[a-z-]+\]/g)!;
    expect(named.length).toBeGreaterThan(10);
    for (const name of named) expect(sources).toMatch(new RegExp(`(data-agent-action|action)="${name.slice(1, -1)}"`));
  });
});

describe("the browser's back/forward cache", () => {
  it("never holds the account on screen: it is hidden on leaving, and shown once the session is confirmed", async () => {
    let release!: (r: Response) => void;
    answer = () => new Promise((r) => (release = r));
    show();
    const heading = screen.getByRole("heading", { name: "Account Settings" });
    leave();
    expect(heading).not.toBeVisible();
    comeBack();
    await waitFor(() => expect(asked).toBe(1));
    expect(heading).not.toBeVisible();
    release(HttpResponse.json(settingsState()));
    await waitFor(() => expect(heading).toBeVisible());
  });
  it("a check that fails says so and can be tried again", async () => {
    answer = () => HttpResponse.json({}, { status: 500 });
    show();
    leave();
    comeBack();
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(panel("account")).not.toBeVisible();
    answer = () => HttpResponse.json(settingsState());
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(panel("account")).toBeVisible());
  });
  it("an ended session takes the account off the page", async () => {
    answer = () => HttpResponse.json({ error: "login" }, { status: 401 });
    const { onUnsaved } = show();
    leave();
    comeBack();
    await waitFor(() => expect(panel("account")).toBeNull());
    expect(onUnsaved).toHaveBeenLastCalledWith({ account: false });
  });
});
