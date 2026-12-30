// @feature ACC-017
// @feature AI-003
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { analyticsLog } from "~/lib/analytics";
import type { PersonalizationState } from "~/lib/assistant/personalization";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { server } from "../../../../test/msw/server";
import { personalization, PROFILE } from "../test-data";
import { AssistantTab, type AssistantTabProps } from "./AssistantTab";
import { LOAD_TIMEOUT_MS } from "./Personalization";
import { PROFILE_HEIGHT_KEY } from "./parts";

type Call = { action: string; userId: string } & Record<string, unknown>;
type Answer = (call: Call) => object | number | Promise<object | number>;
/** The assistant's service: what it holds, what it was asked, and how it answers a call (a status, or a body). */
const service = { state: personalization(), calls: [] as Call[], answer: null as Answer | null };
const profilePosts: unknown[] = [];
let profileAnswer: () => object | number | Promise<object | number> = () => ({ slug: "x" });
let access: object | number = { enabled: true, userToken: "tok" };

const reply = (x: object | number) => (typeof x === "number" ? HttpResponse.json({}, { status: x }) : HttpResponse.json(x as Record<string, unknown>));
/** The service's own behaviour: applies the write and answers with the whole state. */
function apply(call: Call): PersonalizationState {
  const s = structuredClone(service.state);
  const at = "2026-11-03T10:00:00Z";
  if (call.action === "toggle") s[call.target as "profile" | "instructions"].enabled = call.enabled as boolean;
  if (call.action === "set_instructions") Object.assign(s.instructions, { text: call.text, updatedAt: at });
  if (call.action === "clear_profile") Object.assign(s.profile, { text: "", updatedAt: null });
  if (call.action === "edit_profile") Object.assign(s.profile, { text: `${PROFILE}\nAlso Rashi.`, updatedAt: at, updatedBy: "you_la" });
  return (service.state = s);
}

beforeEach(() => {
  Object.assign(service, { state: personalization(), calls: [], answer: null });
  profilePosts.length = 0;
  analyticsLog.length = 0;
  profileAnswer = () => ({ slug: "x" });
  access = { enabled: true, userToken: "tok" };
  localStorage.clear();
  document.cookie = "csrftoken=abc";
  server.use(
    http.get("*/api/library-assistant", () => reply(access)),
    http.post("*/api/profile", async ({ request }) => {
      profilePosts.push((JSON.parse(new URLSearchParams(await request.text()).get("json")!) as { settings: unknown }).settings);
      return reply(await profileAnswer());
    }),
    http.post("*/v2/personalization/settings", async ({ request }) => {
      const call = (await request.json()) as Call;
      service.calls.push(call);
      return reply(service.answer ? await service.answer(call) : apply(call));
    }),
  );
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  window.location.hash = "";
});

function show(props: Partial<AssistantTabProps> = {}, lang: "english" | "hebrew" = "english") {
  const client = new QueryClient();
  const spies = { onChanged: vi.fn(), onUnsaved: vi.fn() };
  const ui = (p: Partial<AssistantTabProps>) => (
    <QueryClientProvider client={client}>
      <InterfaceLangProvider lang={lang}><AssistantTab uid={7} enabled active firstSource="direct" {...spies} {...p} /></InterfaceLangProvider>
    </QueryClientProvider>
  );
  const view = render(ui(props));
  return { ...spies, client, unmount: view.unmount, update: (p: Partial<AssistantTabProps>) => view.rerender(ui({ ...props, ...p })) };
}
const instructions = () => screen.findByRole("textbox", { name: "Your instructions" });
const header = () => within(screen.getByRole("heading", { level: 1 }).parentElement!).getByRole("status");
const button = (name: string) => screen.getByRole("button", { name });
const writes = () => service.calls.filter((c) => c.action !== "get");
const actions = () => analyticsLog.filter((e) => e.name === "action_completed").map((e) => [e.params?.action, e.params?.status, e.params?.error].filter(Boolean).join(" "));
const deferred = <T,>() => {
  let resolve!: (v: T) => void;
  const promise = new Promise<T>((r) => (resolve = r));
  return { promise, resolve };
};
/** The browser tab becomes visible again, which makes an open page look for a newer profile. */
const comeBack = () => act(() => void document.dispatchEvent(new Event("visibilitychange")));

describe("the assistant's switch", () => {
  it("saves the profile setting at once, says so, and tells the page only then", async () => {
    const { onChanged } = show();
    await instructions();
    expect(header()).toBeEmptyDOMElement();
    await userEvent.click(screen.getByRole("switch", { name: "Library Assistant" }));
    await waitFor(() => expect(header()).toHaveTextContent("Changes saved"));
    expect(profilePosts).toEqual([{ library_assistant: false }]);
    expect(onChanged).toHaveBeenCalledWith(false);
    expect(actions()).toEqual(["assistant_disabled success"]);
    // still on the page, but not usable
    expect(document.getElementById("personalization")).toHaveAttribute("inert");
  });

  it.each([[{ error: "no" }, "server_error"], [500, "http_500"], [{}, "logged_out"]] as const)("a refused save (%j) puts it back and says so", async (answer, code) => {
    profileAnswer = () => answer;
    const { onChanged } = show();
    const sw = screen.getByRole("switch", { name: "Library Assistant" });
    await userEvent.click(sw);
    expect(await screen.findByText("Could not save the setting. Try again.")).toBeInTheDocument();
    expect(sw).toBeChecked();
    expect(header()).toHaveTextContent("Changes not saved");
    expect(onChanged).not.toHaveBeenCalled();
    expect(actions()).toEqual([`assistant_disabled failure ${code}`]);
  });

  it("a click during a save is sent after it; back at the server's value nothing more is, and a failure no longer counts", async () => {
    const first = deferred<object | number>();
    profileAnswer = () => first.promise;
    show();
    const sw = screen.getByRole("switch", { name: "Library Assistant" });
    await userEvent.click(sw);
    await waitFor(() => expect(profilePosts).toHaveLength(1));
    await userEvent.click(sw);
    expect(sw).toBeChecked();
    first.resolve(500);
    await waitFor(() => expect(header()).toBeEmptyDOMElement());
    expect(screen.queryByText("Could not save the setting. Try again.")).toBeNull();
    expect(profilePosts).toHaveLength(1);

    const second = deferred<object | number>();
    profileAnswer = () => second.promise;
    await userEvent.click(sw);
    await waitFor(() => expect(profilePosts).toHaveLength(2));
    await userEvent.click(sw);
    profileAnswer = () => ({ slug: "x" });
    second.resolve({ slug: "x" });
    await waitFor(() => expect(profilePosts).toEqual([{ library_assistant: false }, { library_assistant: false }, { library_assistant: true }]));
  });

  it("turned on without a token, it asks for one, and the settings appear", async () => {
    access = { enabled: false, userToken: null };
    show({ enabled: false });
    expect(screen.getByText("Turn on the Library Assistant to activate personalized answers.")).toBeInTheDocument();
    expect(screen.queryByText("Personalized Answers")).toBeNull();
    access = { enabled: true, userToken: "new" };
    await userEvent.click(screen.getByRole("switch", { name: "Library Assistant" }));
    await instructions();
    expect(service.calls).toEqual([{ action: "get", userId: "new" }]);
  });
});

describe("reading what the service has", () => {
  it("shows both cards and a loading status first, the profile's at its last height, then the real ones", async () => {
    localStorage.setItem(PROFILE_HEIGHT_KEY, "321");
    const first = deferred<object>();
    service.answer = () => first.promise;
    show();
    expect(screen.getByRole("region", { name: "Profile" })).toHaveStyle({ minHeight: "321px" });
    expect(screen.getByText("Loading…")).toBeInTheDocument();
    await waitFor(() => expect(service.calls).toHaveLength(1));
    first.resolve(service.state);
    expect(await instructions()).toHaveValue("Keep answers short.");
    expect(screen.queryByText("Loading…")).toBeNull();
    expect(screen.getByRole("region", { name: "Profile" }).nextElementSibling).toBe(screen.getByRole("region", { name: "Your instructions" }));
  });

  it("shows the profile as text, never as markup", async () => {
    service.state = personalization({ profile: { text: "# <b>Bold</b>\n<img src=x onerror=alert(1)>" } });
    show();
    expect(await screen.findByRole("heading", { name: "<b>Bold</b>" })).toBeInTheDocument();
    expect(document.querySelector("#profile img")).toBeNull();
  });

  it("an empty profile has nothing to date, clear or change", async () => {
    service.state = personalization({ profile: { text: "", updatedAt: null }, instructions: { text: "", updatedAt: null } });
    show();
    expect(await screen.findByText(/it will start to remember things about you/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Clear profile" })).toBeNull();
    expect(screen.getByText("Never updated")).toBeInTheDocument();
  });

  it("a service without personalization leaves only the switch", async () => {
    service.answer = () => 404;
    show();
    await waitFor(() => expect(screen.queryByText("Personalized Answers")).toBeNull());
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("switch", { name: "Library Assistant" })).toBeInTheDocument();
  });

  it.each([[500, "Could not reach the Library Assistant. Try again."], [401, "Reload the page to sign in again."]])("an error (%i) is shown, and Try again asks again", async (status, message) => {
    service.answer = () => status;
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    service.answer = null;
    await userEvent.click(button("Try again"));
    await instructions();
  });

  it("no token because Django could not be asked is an error with Try again, not silence", async () => {
    access = 500;
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not reach the Library Assistant.");
    access = { enabled: true, userToken: "tok" };
    await userEvent.click(button("Try again"));
    await instructions();
  });

  it("a first read that never answers ends in the error", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    service.answer = () => new Promise<never>(() => {});
    show();
    await waitFor(() => expect(service.calls).toHaveLength(1));
    await act(() => vi.advanceTimersByTimeAsync(LOAD_TIMEOUT_MS));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});

describe("instructions", () => {
  it("are sent by Update only, once on a double click, and said saved", async () => {
    const { onUnsaved } = show();
    const box = await instructions();
    expect(button("Update instructions")).toHaveAttribute("aria-disabled", "true");
    await userEvent.type(box, " Cite sources.");
    expect(onUnsaved).toHaveBeenLastCalledWith(true);
    expect(header()).toBeEmptyDOMElement();
    expect(writes()).toEqual([]);
    await userEvent.dblClick(button("Update instructions"));
    await waitFor(() => expect(header()).toHaveTextContent("Changes saved"));
    expect(writes()).toEqual([{ action: "set_instructions", text: "Keep answers short. Cite sources.", userId: "tok" }]);
    expect(onUnsaved).toHaveBeenLastCalledWith(false);
    expect(actions()).toEqual(["instructions_saved success"]);
    expect(JSON.stringify(analyticsLog)).not.toContain("Cite sources");
  });

  it("that failed stay typed, count as unsaved, and can be sent again; back at the saved text the failure is gone", async () => {
    service.answer = (c) => (c.action === "get" ? service.state : 500);
    const { onUnsaved } = show();
    const box = await instructions();
    await userEvent.type(box, "!");
    await userEvent.click(button("Update instructions"));
    await waitFor(() => expect(header()).toHaveTextContent("Changes not saved"));
    expect(box).toHaveValue("Keep answers short.!");
    expect(onUnsaved).toHaveBeenLastCalledWith(true);
    await userEvent.type(box, "{Backspace}");
    expect(header()).toBeEmptyDOMElement();
    await userEvent.type(box, "?");
    service.answer = null;
    await userEvent.click(button("Update instructions"));
    await waitFor(() => expect(header()).toHaveTextContent("Changes saved"));
  });

  it("over the limit are not saved, and say so", async () => {
    show();
    const box = await instructions();
    fireEvent.change(box, { target: { value: "x".repeat(301) } });
    expect(box).toBeInvalid();
    expect(box).toHaveAccessibleDescription(/300/);
    expect(header()).toHaveTextContent("Changes not saved");
    await userEvent.click(button("Update instructions"));
    expect(writes()).toEqual([]);
  });

  it("the service finds too long are explained even when it names no limit", async () => {
    server.use(http.post("*/v2/personalization/settings", async ({ request }) => (((await request.json()) as Call).action === "get" ? reply(service.state) : HttpResponse.json({ error: "too_long" }, { status: 400 }))));
    show();
    await userEvent.type(await instructions(), "!");
    await userEvent.click(button("Update instructions"));
    expect(await screen.findByText("Keep it to 300 characters.")).toBeInTheDocument();
    expect(actions()).toEqual(["instructions_saved failure instructions_too_long"]);
  });

  it("are cleared after a question; text only typed just empties", async () => {
    show();
    const box = await instructions();
    await userEvent.click(button("Clear instructions"));
    const dialog = screen.getByRole("alertdialog", { name: "Clear your instructions?" });
    expect(within(dialog).getByRole("button", { name: "Cancel" })).toHaveFocus();
    await userEvent.click(within(dialog).getByRole("button", { name: "Clear instructions" }));
    await waitFor(() => expect(writes()).toEqual([{ action: "set_instructions", text: "", userId: "tok" }]));
    expect(box).toHaveValue("");
    await waitFor(() => expect(actions()).toEqual(["instructions_cleared success"]));
    await userEvent.type(box, "typed");
    await userEvent.click(button("Clear instructions"));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(box).toHaveValue("");
    expect(writes()).toHaveLength(1);
  });

  it("queued behind a running write are still sent after the page is gone", async () => {
    const slow = deferred<object>();
    service.answer = (c) => (c.action === "toggle" ? slow.promise : apply(c));
    const { unmount } = show();
    const box = await instructions();
    await userEvent.click(screen.getByRole("switch", { name: "Profile" }));
    await userEvent.type(box, "!");
    await userEvent.click(button("Update instructions"));
    expect(writes()).toHaveLength(1);
    unmount();
    slow.resolve(service.state);
    await waitFor(() => expect(writes().map((w) => w.action)).toEqual(["toggle", "set_instructions"]));
  });
});

describe("the profile", () => {
  it("is changed in the reader's words; the part that changed is marked", async () => {
    show();
    const box = await screen.findByRole("textbox", { name: /Want to make changes/ });
    await userEvent.type(box, "Add Rashi{Enter}");
    expect(await screen.findByText("Just updated")).toBeInTheDocument();
    expect(screen.getByText("Just updated").closest("li")).toHaveTextContent("Also Rashi.");
    expect(writes()).toEqual([{ action: "edit_profile", request: "Add Rashi", userId: "tok" }]);
    expect(box).toHaveValue("");
    expect(screen.getByText(/at your request/)).toBeInTheDocument();
  });

  it("a refused change is explained in our words, and is neither saved nor failed", async () => {
    service.answer = (c) => (c.action === "edit_profile" ? { edit: { status: "refused", reason: "model words" } } : service.state);
    show();
    const box = await screen.findByRole("textbox", { name: /Want to make changes/ });
    await userEvent.type(box, "Be rude{Enter}");
    expect(await screen.findByText(/couldn’t make that change/)).toBeInTheDocument();
    expect(screen.queryByText(/model words/)).toBeNull();
    expect(box).toHaveValue("Be rude");
    expect(header()).toBeEmptyDOMElement();
    expect(actions()).toEqual(["profile_updated failure refused"]);
  });

  it("the Enter that ends an input method's composition sends nothing", async () => {
    show();
    const box = await screen.findByRole("textbox", { name: /Want to make changes/ });
    await userEvent.type(box, "רשי");
    fireEvent.keyDown(box, { key: "Enter", keyCode: 229 });
    expect(writes()).toEqual([]);
  });

  it("is cleared after a question, which Escape's cancel closes", async () => {
    show();
    await instructions();
    await userEvent.click(button("Clear profile"));
    fireEvent(screen.getByRole("alertdialog"), new Event("cancel", { cancelable: true }));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(writes()).toEqual([]);
    await userEvent.click(button("Clear profile"));
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Clear profile" }));
    await screen.findByText(/it will start to remember things about you/);
    expect(analyticsLog.filter((e) => e.name === "element_clicked").map((e) => e.params?.element_value)).toEqual(["clear_profile", "cancel_clear_profile", "clear_profile"]);
  });

  it("switches save one after another and fail apart from each other", async () => {
    service.answer = (c) => (c.action === "toggle" && c.target === "profile" ? 500 : apply(c));
    show();
    await instructions();
    await userEvent.click(screen.getByRole("switch", { name: "Profile" }));
    await userEvent.click(screen.getByRole("switch", { name: "Your instructions" }));
    await waitFor(() => expect(writes()).toHaveLength(2));
    await waitFor(() => expect(screen.getByRole("switch", { name: "Your instructions" })).not.toBeChecked());
    expect(screen.getByRole("switch", { name: "Profile" })).toBeChecked();
    expect(header()).toHaveTextContent("Changes not saved");
    expect(await instructions()).toBeDisabled();
  });
});

describe("a profile the assistant rewrote meanwhile", () => {
  const rewritten = () => (service.state = personalization({ profile: { text: "# New\nLearned today.", updatedAt: "2026-11-04T08:00:00Z" }, instructions: { text: "From another device." } }));

  it("is looked for after a reply until it is there", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    show();
    await instructions();
    act(() => void document.dispatchEvent(new Event("chatbot:message_sent")));
    await act(() => vi.advanceTimersByTimeAsync(5_000));
    await waitFor(() => expect(service.calls).toHaveLength(2));
    rewritten();
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(await screen.findByText("Learned today.")).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(service.calls).toHaveLength(3);
  });

  it("does not replace text that was not sent", async () => {
    show();
    const box = await instructions();
    await userEvent.type(box, " Mine");
    rewritten();
    comeBack();
    expect(await screen.findByText("Learned today.")).toBeInTheDocument();
    expect(box).toHaveValue("Keep answers short. Mine");
  });

  it("is not applied over a write that started after the look", async () => {
    show();
    const box = await instructions();
    const slow = deferred<object>();
    service.answer = (c) => (c.action === "get" ? slow.promise : apply(c));
    comeBack();
    await waitFor(() => expect(service.calls).toHaveLength(2));
    await userEvent.type(box, "!");
    await userEvent.click(button("Update instructions"));
    await waitFor(() => expect(header()).toHaveTextContent("Changes saved"));
    slow.resolve(personalization({ instructions: { text: "Old." } }));
    await act(async () => void (await new Promise((r) => setTimeout(r, 20))));
    expect(box).toHaveValue("Keep answers short.!");
  });

  it("is not looked for while the tab is hidden, and is on opening it again", async () => {
    const { update } = show();
    await instructions();
    update({ active: false });
    comeBack();
    expect(service.calls).toHaveLength(1);
    update({ active: true });
    await waitFor(() => expect(service.calls).toHaveLength(2));
  });
});

it("the assistant's links open the tab at the profile, or at the explanation", async () => {
  const seen: string[] = [];
  Element.prototype.scrollIntoView = function () { seen.push(this.id); };
  window.location.hash = "#personalization";
  const { update } = show();
  await waitFor(() => expect(seen).toContain("profile"));
  update({ active: false });
  window.location.hash = "#about-personalization";
  update({ active: true });
  expect(seen.at(-1)).toBe("about-personalization");
});

it("one flow per visit to the tab", async () => {
  const { update, unmount } = show({ firstSource: "personalization_toast" });
  update({ active: false });
  update({ active: true });
  unmount();
  expect(analyticsLog.filter((e) => e.name.startsWith("flow_")).map((e) => [e.name, e.params?.source ?? e.params?.exit])).toEqual([
    ["flow_started", "personalization_toast"],
    ["flow_ended", "settings_tab"],
    ["flow_started", "settings_tab"],
    ["flow_ended", "navigated"],
  ]);
});

it("is in Hebrew for a Hebrew interface", async () => {
  show({}, "hebrew");
  expect(await screen.findByRole("textbox", { name: "ההוראות שלכם" })).toHaveAttribute("dir", "auto");
});
