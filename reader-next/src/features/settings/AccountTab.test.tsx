// @feature ACC-003
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { analyticsLog } from "~/lib/analytics";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { SETTINGS_UPDATED_EVENT } from "~/lib/integration/legacy-events";
import { server } from "../../../test/msw/server";
import { AccountTab, type AccountTabProps } from "./AccountTab";
import { account } from "./test-data";

const { reloadWithoutFollow } = vi.hoisted(() => ({ reloadWithoutFollow: vi.fn() }));
vi.mock("~/features/shell/reader-choice", async (original) => ({ ...(await original<object>()), reloadWithoutFollow }));

const posts: { path: string; json: Record<string, unknown>; csrf: string | null }[] = [];
const answer = (path: string, body: unknown, status = 200) =>
  server.use(
    http.post(`*${path}`, async ({ request }) => {
      posts.push({ path, json: JSON.parse(new URLSearchParams(await request.text()).get("json")!) as Record<string, unknown>, csrf: request.headers.get("X-CSRFToken") });
      return typeof body === "string" ? new HttpResponse(body, { status, headers: { "content-type": "text/html" } }) : HttpResponse.json(body as object, { status });
    }),
  );
const settingsSent = () => posts[0]!.json.settings as Record<string, unknown>;

function show(props: Partial<AccountTabProps> = {}, lang: "english" | "hebrew" = "english") {
  const spies = { onSaved: vi.fn(), onCancel: vi.fn(), onSessionEnded: vi.fn(), onUnsaved: vi.fn() };
  render(<InterfaceLangProvider lang={lang}><AccountTab account={account()} {...spies} {...props} /></InterfaceLangProvider>);
  return spies;
}
const choice = (group: string, name: string) => within(screen.getByRole("radiogroup", { name: group })).getByRole("radio", { name });
const save = () => userEvent.click(screen.getAllByRole("button", { name: "Save" })[0]!);

let events: unknown[] = [];
beforeEach(() => {
  posts.length = 0;
  events = [];
  analyticsLog.length = 0;
  reloadWithoutFollow.mockReset();
  document.cookie = "csrftoken=abc";
  document.cookie = "translation_language_preference=; max-age=0; path=/";
  document.addEventListener(SETTINGS_UPDATED_EVENT, (e) => events.push((e as CustomEvent).detail), { once: true });
});

describe("saving", () => {
  it("posts the profile settings with the CSRF token, says so, and tells the page's other listeners", async () => {
    answer("/api/profile", { slug: "reader-one" });
    const { onSaved, onUnsaved } = show();
    await userEvent.click(choice("Notification Frequency (Maximum)", "Weekly"));
    expect(onUnsaved).toHaveBeenLastCalledWith(true);
    await save();
    expect((await screen.findAllByText("Settings Saved"))[0]).toBeInTheDocument();
    expect(posts[0]!.csrf).toBe("abc");
    expect(settingsSent()).toEqual({
      email_notifications: "weekly",
      interface_language: "english",
      textual_custom: "sephardi",
      reading_history: true,
      translation_language_preference: null,
      translation_language_preference_suggested: true,
    });
    expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ emailNotifications: "weekly" }));
    expect(onUnsaved).toHaveBeenLastCalledWith(false);
    expect(events).toEqual([{ readingHistory: true, translationLanguagePreference: null }]);
  });

  it("keeps a chosen translation language in this browser, and names it to the listeners and analytics", async () => {
    answer("/api/profile", { slug: "x" });
    show();
    await userEvent.click(choice("Preferred Translation Language", "français"));
    await save();
    await waitFor(() => expect(events).toHaveLength(1));
    expect(document.cookie).toContain("translation_language_preference=fr");
    expect(events[0]).toMatchObject({ translationLanguagePreference: "fr" });
    expect(analyticsLog.some((e) => e.name.includes("Set Translation Language Preference") || JSON.stringify(e.params ?? {}).includes("Set Translation Language Preference"))).toBe(true);
  });

  it.each([null, "null"])("a stored translation language of %j is no choice", async (translationLanguagePreference) => {
    answer("/api/profile", { slug: "x" });
    show({ account: account({ translationLanguagePreference }) });
    await save();
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(settingsSent().translation_language_preference).toBeNull();
    expect(document.cookie).not.toMatch(/translation_language_preference=\w/);
  });

  it("names the custom and the diaspora only when the custom changed", async () => {
    answer("/api/profile", { slug: "x" });
    show({ account: account({ diaspora: false }) });
    await userEvent.click(choice("Preferred Custom (Weekly Haftarot)", "Ashkenazi"));
    await save();
    await waitFor(() => expect(events).toEqual([expect.objectContaining({ textualCustom: "ashkenazi", diaspora: "0" })]));
  });

  it("shows the server's reason, by both Save buttons, and keeps what was chosen", async () => {
    answer("/api/profile", { error: "Not allowed." });
    const { onSaved, onUnsaved } = show();
    await userEvent.click(choice("Notification Frequency (Maximum)", "Never"));
    await save();
    expect(await screen.findAllByText("Not allowed.")).toHaveLength(2);
    expect(choice("Notification Frequency (Maximum)", "Never")).toBeChecked();
    expect(onSaved).not.toHaveBeenCalled();
    expect(onUnsaved).toHaveBeenLastCalledWith(true);
    expect(events).toEqual([]);
  });

  it.each([500, 0])("a failed request (%i) is said, never passed over", async (status) => {
    if (status) answer("/api/profile", "oops", status);
    else server.use(http.post("*/api/profile", () => HttpResponse.error()));
    const { onSaved } = show();
    await save();
    expect(await screen.findByRole("alert")).not.toBeEmptyDOMElement();
    expect(screen.queryByText("Settings Saved")).toBeNull();
    expect(onSaved).not.toHaveBeenCalled();
  });

  it("the login page as an answer means the session ended", async () => {
    answer("/api/profile", "<html>log in</html>");
    const { onSessionEnded } = show();
    await save();
    await waitFor(() => expect(onSessionEnded).toHaveBeenCalled());
    expect(screen.queryByText("Settings Saved")).toBeNull();
  });

  it("a double click sends one save, and a choice made meanwhile stays unsaved", async () => {
    let release = () => {};
    const gate = new Promise<void>((r) => (release = r));
    let calls = 0;
    server.use(
      http.post("*/api/profile", async () => {
        calls += 1;
        await gate;
        return HttpResponse.json({ slug: "x" });
      }),
    );
    const { onSaved, onUnsaved } = show();
    await save();
    await save();
    await userEvent.click(choice("Notification Frequency (Maximum)", "Never"));
    release();
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(calls).toBe(1);
    expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ emailNotifications: "daily" }));
    expect(choice("Notification Frequency (Maximum)", "Never")).toBeChecked();
    expect(screen.queryByText("Settings Saved")).toBeNull();
    expect(onUnsaved).toHaveBeenLastCalledWith(true);
  });

  it("turning reading history off warns that it is deleted, not when it was off already", async () => {
    show();
    const warning = /permanently delete your reading history/;
    expect(screen.queryByText(warning)).toBeNull();
    await userEvent.click(choice("Reading History", "Off"));
    expect(screen.getByText(warning)).toBeInTheDocument();
    await userEvent.click(choice("Reading History", "On"));
    expect(screen.queryByText(warning)).toBeNull();
  });

  it("has no language, custom or history settings where the library is not a Torah library", async () => {
    answer("/api/profile", { slug: "x" });
    show({ account: account({ torahSpecific: false }) });
    expect(screen.queryByRole("radiogroup", { name: "Site Language" })).toBeNull();
    await save();
    await waitFor(() => expect(settingsSent()).toEqual({ email_notifications: "daily", translation_language_preference_suggested: true }));
  });

  it("Cancel leaves without saving", async () => {
    const { onCancel } = show();
    await userEvent.click(screen.getAllByRole("button", { name: "Cancel" })[0]!);
    expect(onCancel).toHaveBeenCalled();
  });
});

describe("the new reader choice", () => {
  it("is sent only when it changed, and then loads the page again", async () => {
    answer("/api/profile", { slug: "x" });
    show();
    expect(choice("New Reader (beta)", "On")).toBeChecked();
    await userEvent.click(choice("New Reader (beta)", "Off"));
    await save();
    await waitFor(() => expect(reloadWithoutFollow).toHaveBeenCalled());
    expect(settingsSent().reader_version).toBe("classic");
  });
  it("is absent where there is no choice, and says so while the new reader is paused", () => {
    show({ account: account({ readerChoiceAvailable: false, newReaderPaused: true }) });
    expect(screen.queryByRole("radiogroup", { name: "New Reader (beta)" })).toBeNull();
    expect(screen.getByText(/switched off for now/)).toBeInTheDocument();
  });
});

describe("the login email", () => {
  const open = async () => {
    await userEvent.click(screen.getByRole("button", { name: "Change Email" }));
    const fields = document.querySelectorAll<HTMLInputElement>("#username-change input");
    await userEvent.type(fields[0]!, "user2@example.com");
    await userEvent.type(fields[1]!, "user2@example.com");
    await userEvent.type(fields[2]!, "secret-word");
  };
  it("is posted to Django, then shown changed; typed text counts as unsaved until then", async () => {
    answer("/settings/account/user", { status: "ok" });
    const { onSaved, onUnsaved } = show();
    await open();
    expect(onUnsaved).toHaveBeenLastCalledWith(true);
    await userEvent.click(screen.getByRole("button", { name: "Update Email" }));
    expect(await screen.findByText("Email was successfully changed!")).toBeInTheDocument();
    expect(posts[0]!.json).toEqual({ email: "user2@example.com", confirmEmail: "user2@example.com", confirmPassword: "secret-word" });
    expect(onSaved).toHaveBeenCalledWith({ email: "user2@example.com" });
    expect(onUnsaved).toHaveBeenLastCalledWith(false);
  });
  it("keeps the form, and what was typed, with the server's reason", async () => {
    answer("/settings/account/user", { error: "Incorrect password." });
    show();
    await open();
    await userEvent.click(screen.getByRole("button", { name: "Update Email" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect password.");
    expect(document.querySelector<HTMLInputElement>("#username-change input")).toHaveValue("user2@example.com");
  });
  it("shows the provider, and no form, for an account that signs in with one", () => {
    show({ account: account({ socialProviders: ["google"] }) });
    expect(screen.getByText("Google Sign-In with")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Change Email" })).toBeNull();
  });
});

describe("Google Drive", () => {
  const connected = { account: account({ sheetsExport: { gauthEmail: "user3@example.com" } }) };
  const button = () => screen.getByRole("button", { name: /Disconnect/ });
  it("disconnects", async () => {
    server.use(http.get("*/unlink-gauth", () => HttpResponse.json({ status: "ok" })));
    const { onSaved } = show(connected);
    await userEvent.click(button());
    await waitFor(() => expect(onSaved).toHaveBeenCalledWith({ sheetsExport: { gauthEmail: null } }));
  });
  it("stays connected on show, with the reason, when it fails", async () => {
    server.use(http.get("*/unlink-gauth", () => HttpResponse.json({}, { status: 500 })));
    const { onSaved } = show(connected);
    await userEvent.click(button());
    expect(await screen.findByRole("alert")).not.toBeEmptyDOMElement();
    expect(onSaved).not.toHaveBeenCalled();
    expect(screen.getByText(/user3@example.com/)).toBeInTheDocument();
  });
});

it("is in Hebrew for a Hebrew interface", () => {
  show({}, "hebrew");
  expect(screen.getByRole("heading", { name: "הגדרות חשבון" })).toBeInTheDocument();
  expect(screen.getByRole("radiogroup", { name: "הקורא החדש (בטא)" })).toBeInTheDocument();
});
