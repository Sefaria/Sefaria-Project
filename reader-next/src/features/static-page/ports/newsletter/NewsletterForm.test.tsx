import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse, type JsonBodyType } from "msw";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../../../../test/msw/server";
import { viewerQuery } from "~/features/auth/viewer";
import { analyticsLog } from "~/lib/analytics";
import { attachDeclarativeAnalytics } from "~/lib/analytics/declarative";
import type { Viewer } from "~/lib/auth/session";
import { InterfaceLangProvider, type InterfaceLang } from "~/lib/i18n/interface-lang";
import { NewsletterForm, type Stage } from "./NewsletterForm";

const LISTS = [
  { id: "3", stringid: "edu", displayName: { en: "Educator Resources", he: null }, icon: "educator-resources.svg", language: "english", primary: false },
  { id: "1", stringid: "news", displayName: { en: "News & Resources", he: "חדשות" }, icon: "news-and-resources.svg", language: "english", primary: true },
];
const READER: Viewer = { id: 1, name: "Reader One", email: "user1@example.com" };
type Call = { path: string; body: unknown };
let calls: Call[];
let answers: Record<string, { body: JsonBodyType; status?: number }>;

beforeEach(() => {
  document.cookie = "csrftoken=token-1; path=/";
  analyticsLog.length = 0;
  calls = [];
  answers = {
    lists: { body: { newsletters: LISTS } },
    subscriptions: { body: { success: true, email: "user1@example.com", subscribedNewsletters: ["edu"], wantsMarketingEmails: true, learningLevel: null } },
    subscribe: { body: { success: true, learningLevelToken: "signed" } },
    preferences: { body: { success: true } },
    "learning-level": { body: { success: true } },
  };
  const answer = (name: string) => HttpResponse.json(answers[name]!.body, { status: answers[name]!.status ?? 200 });
  server.use(
    http.get("*/api/newsletter/:name", ({ params }) => answer(String(params.name))),
    http.post("*/api/newsletter/:name", async ({ params, request }) => {
      calls.push({ path: String(params.name), body: await request.json() });
      return answer(String(params.name));
    }),
  );
});
afterEach(cleanup);

const goHome = vi.fn();
function Page() {
  const [stage, setStage] = useState<Stage>("form");
  return <NewsletterForm stage={stage} onStage={setStage} goHome={goHome} />;
}
function show({ viewer = null, lang = "english" }: { viewer?: Viewer | null; lang?: InterfaceLang } = {}) {
  goHome.mockReset();
  const client = new QueryClient();
  client.setQueryData(viewerQuery.queryKey, viewer);
  const r = render(
    <QueryClientProvider client={client}>
      <InterfaceLangProvider lang={lang}>
        <Page />
      </InterfaceLangProvider>
    </QueryClientProvider>,
  );
  return { ...r, client };
}
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = (role: "button" | "checkbox" | "radio", name: string | RegExp) => fireEvent.click(screen.getByRole(role, { name }));
async function fill() {
  await screen.findByLabelText("First Name");
  type("First Name", "Reader");
  type("Last Name", "One");
  type("Email Address", " user1@example.com ");
  type("Confirm Email Address", "user1@example.com");
  click("checkbox", "News & Resources");
}

// @feature STA-012 @feature PRM-016
describe("signing up, signed out", () => {
  it("shows that it is loading, then the form; the signed-in parts are not there", async () => {
    show();
    expect(screen.getByRole("status").textContent).toContain("Loading...");
    await screen.findByRole("heading", { name: "Sign up for Emails" });
    expect(screen.getAllByRole("checkbox")).toHaveLength(2);
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });

  it("the whole way: sign-up, learning level with the token, thanks", async () => {
    show();
    await fill();
    click("button", "Submit");
    await screen.findByRole("heading", { name: "Thank you!" });
    expect(calls).toEqual([{ path: "subscribe", body: { firstName: "Reader", lastName: "One", email: "user1@example.com", newsletters: { news: true } } }]);
    expect(screen.getByText("user1@example.com").parentElement!.textContent).toContain("We've sent a confirmation to user1@example.com.");
    expect(screen.getByText("News & Resources")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Submit" }) as HTMLButtonElement).disabled).toBe(true);
    click("radio", /I need translation and contextual/);
    click("button", "Submit");
    await screen.findByRole("heading", { name: "All set!" });
    expect(calls[1]).toEqual({ path: "learning-level", body: { learningLevel: 2, token: "signed" } });
    expect(screen.getByRole("link", { name: "Return to Sefaria" }).getAttribute("href")).toBe("/");
  });

  it("no word of a confirmation email when the general list was not chosen; the survey can be skipped", async () => {
    show();
    await fill();
    click("checkbox", "News & Resources");
    click("checkbox", "Educator Resources");
    click("button", "Submit");
    await screen.findByText(/We've received your submission/);
    expect(screen.queryByText(/sent a confirmation/)).toBeNull();
    click("button", "skip this step");
    expect(goHome).toHaveBeenCalledTimes(1);
    expect(calls).toHaveLength(1);
  });

  it("nothing is wrong until the form is sent; then every error is listed and marked, and nothing is sent", async () => {
    show();
    fireEvent.blur(await screen.findByLabelText("First Name"));
    expect(screen.queryByRole("alert")).toBeNull();
    click("button", "Submit");
    const summary = screen.getByRole("heading", { name: /Please fix the following errors/ }).parentElement!;
    expect(within(summary).getAllByRole("link").map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["Please enter your first name.", "#firstName-error"],
      ["Please enter your last name.", "#lastName-error"],
      ["Please enter your email address.", "#email-error"],
      ["Please select at least one newsletter.", "#newsletters-error"],
    ]);
    const first = screen.getByLabelText("First Name");
    expect([first.getAttribute("aria-invalid"), first.getAttribute("aria-describedby")]).toEqual(["true", "firstName-error"]);
    expect(document.getElementById("newsletters-error")).not.toBeNull();
    expect(calls).toEqual([]);
  });

  it("after that, an error goes when its field is left (not while typing) or a list is ticked", async () => {
    show();
    await screen.findByLabelText("First Name");
    click("button", "Submit");
    type("First Name", "Reader");
    expect(document.getElementById("firstName-error")).not.toBeNull();
    fireEvent.blur(screen.getByLabelText("First Name"));
    expect(document.getElementById("firstName-error")).toBeNull();
    click("checkbox", "Educator Resources");
    expect(document.getElementById("newsletters-error")).toBeNull();
    click("checkbox", "Educator Resources");
    expect(document.getElementById("newsletters-error")).not.toBeNull();
    type("Confirm Email Address", "user2@example.com");
    type("Email Address", "user1@example.com");
    fireEvent.blur(screen.getByLabelText("Email Address"));
    expect(document.getElementById("confirmEmail-error")?.textContent).toBe("Email addresses do not match.");
  });

  it("a failed sign-up says why and keeps everything typed; sending it again works; an invalid form replaces the old failure", async () => {
    answers.subscribe = { body: { error: "ActiveCampaign is down" }, status: 500 };
    show();
    await fill();
    click("button", "Submit");
    expect((await screen.findByRole("alert")).textContent).toContain("ActiveCampaign is down");
    expect((screen.getByLabelText("First Name") as HTMLInputElement).value).toBe("Reader");
    expect((screen.getByLabelText("Email Address") as HTMLInputElement).value).toContain("user1@example.com");
    expect((screen.getByRole("checkbox", { name: "News & Resources" }) as HTMLInputElement).checked).toBe(true);
    type("Last Name", "");
    click("button", "Submit");
    expect(screen.queryByText("ActiveCampaign is down")).toBeNull();
    type("Last Name", "One");
    answers.subscribe = { body: { success: true } };
    click("button", "Submit");
    await screen.findByRole("heading", { name: "Thank you!" });
  });

  it("an expired learning-level token is said so, in the interface's language, and the token is kept for another try", async () => {
    answers["learning-level"] = { body: { error: "Invalid token", code: "learning_level_token_invalid" }, status: 400 };
    show();
    await fill();
    click("button", "Submit");
    await screen.findByRole("heading", { name: "Thank you!" });
    click("radio", /independently in their original language/);
    for (const n of [2, 3]) {
      click("button", "Submit");
      await waitFor(() => expect(calls).toHaveLength(n));
      expect((await screen.findByRole("alert")).textContent).toContain("This page has expired.");
      expect(calls[n - 1]!.body).toEqual({ learningLevel: 5, token: "signed" });
    }
  });

  it("while it is being sent everything is off, and a second submit sends nothing", async () => {
    let release!: () => void;
    const held = new Promise<void>((r) => (release = r));
    server.use(
      http.post("*/api/newsletter/subscribe", async () => {
        calls.push({ path: "subscribe", body: null });
        await held;
        return HttpResponse.json({ success: true });
      }),
    );
    const { container } = show();
    await fill();
    click("button", "Submit");
    const button = (await screen.findByRole("button", { name: "Submitting..." })) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect((screen.getByLabelText("First Name") as HTMLInputElement).disabled).toBe(true);
    fireEvent.submit(container.querySelector("form")!);
    await act(async () => release());
    await screen.findByRole("heading", { name: "Thank you!" });
    expect(calls).toHaveLength(1);
  });

  it("without the lists there is no form", async () => {
    answers.lists = { body: { error: "newsletter_service_not_configured" }, status: 503 };
    show();
    await screen.findByText("Newsletter sign-up is not available right now.");
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("Hebrew: the page's Hebrew words, a list's own name or its English one, and a server's error as it is", async () => {
    answers.subscribe = { body: { error: "Server words" }, status: 500 };
    show({ lang: "hebrew" });
    const boxes = await screen.findAllByRole("checkbox");
    expect(boxes.map((b) => b.closest("label")!.textContent)).toEqual(["Educator Resources", "חדשות"]);
    expect(screen.queryByText("Sign up for Emails")).toBeNull();
    const [first, last, email, confirm] = screen.getAllByRole("textbox");
    for (const [el, value] of [[first, "א"], [last, "ב"], [email, "user1@example.com"], [confirm, "user1@example.com"]] as const) fireEvent.change(el!, { target: { value } });
    fireEvent.click(boxes[0]!);
    fireEvent.submit(first!.closest("form")!);
    expect((await screen.findByRole("alert")).textContent).toContain("Server words");
  });
});

// @feature STA-012
describe("managing preferences, signed in", () => {
  it("starts from the reader's own lists, with no name or address to fill in; what changed is saved and summed up", async () => {
    show({ viewer: READER });
    await screen.findByRole("heading", { name: "Manage Your Subscriptions" });
    expect(screen.getByText("user1@example.com")).toBeTruthy();
    expect(screen.queryByRole("textbox")).toBeNull();
    expect((screen.getByRole("checkbox", { name: "Educator Resources" }) as HTMLInputElement).checked).toBe(true);
    click("checkbox", "Educator Resources");
    click("checkbox", "News & Resources");
    click("button", "Update Preferences");
    await screen.findByText("You've unsubscribed from:");
    expect(calls).toEqual([{ path: "preferences", body: { newsletters: { edu: false, news: true }, marketingOptOut: false } }]);
    expect(screen.getByText("You've subscribed to:").nextSibling!.textContent).toBe("News & Resources");
    expect(screen.getByText("You've unsubscribed from:").nextSibling!.textContent).toBe("Educator Resources");
    expect(screen.getByText(/sent a confirmation to/)).toBeTruthy();
    click("radio", /I can easily navigate/);
    click("button", "Submit");
    await screen.findByRole("heading", { name: "All set!" });
    expect(calls[1]).toEqual({ path: "learning-level", body: { learningLevel: 4 } }); // the session says who
  });

  it("nothing changed: nothing is sent, and the page says so", async () => {
    show({ viewer: READER });
    await screen.findAllByRole("checkbox");
    click("button", "Update Preferences");
    await screen.findByText("Your preferences are up to date.");
    expect(calls).toEqual([]);
  });

  it("no marketing emails: the lists are off, the opt-out is sent, and only it is said", async () => {
    show({ viewer: READER });
    await screen.findAllByRole("checkbox");
    click("radio", "No");
    for (const box of screen.getAllByRole("checkbox")) expect((box as HTMLInputElement).disabled).toBe(true);
    click("button", "Update Preferences");
    await screen.findByText("You've opted out of marketing emails.");
    expect(calls[0]!.body).toEqual({ newsletters: { edu: true }, marketingOptOut: true });
    expect(screen.queryByText("Thank you!")).toBeNull();
    expect(screen.queryByText("You've subscribed to:")).toBeNull();
  });

  it("the answer to the learning level given before is chosen already", async () => {
    answers.subscriptions = { body: { success: true, email: "user1@example.com", subscribedNewsletters: [], wantsMarketingEmails: true, learningLevel: 3 } };
    show({ viewer: READER });
    await screen.findAllByRole("checkbox");
    click("button", "Update Preferences");
    await screen.findByText("Your preferences are up to date.");
    expect((screen.getByRole("radio", { name: /I can navigate the library/ }) as HTMLInputElement).checked).toBe(true);
  });

  it.each([
    ["fails", { body: { error: "down" }, status: 500 }],
    ["does not say what they are", { body: { success: true } }],
    ["says the session is over", { body: { error: "Authentication required", code: "authentication_required" }, status: 401 }],
  ])("never a form that starts empty (saving it would leave every list): when asking for the reader's lists %s", async (_, answer) => {
    answers.subscriptions = answer;
    show({ viewer: READER });
    await screen.findByText(/Your newsletter preferences can't be updated right now/);
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("a session that ended meanwhile, and an update that half worked: said, with the choices kept", async () => {
    show({ viewer: READER });
    await screen.findAllByRole("checkbox");
    click("checkbox", "News & Resources");
    for (const [code, words] of [["authentication_required", "You've been logged out."], ["preferences_update_incomplete", "Not all of your changes were saved."]] as const) {
      answers.preferences = { body: { error: "x", code }, status: 401 };
      click("button", "Update Preferences");
      await waitFor(() => expect(screen.getByRole("alert").textContent).toContain(words));
      expect((screen.getByRole("checkbox", { name: "News & Resources" }) as HTMLInputElement).checked).toBe(true);
    }
  });
});

// @feature ANL-015 @feature STA-012
describe("what is told to analytics", () => {
  const events = () => analyticsLog.filter((e) => e.channel === "gtag").map((e) => [e.name, e.params]);

  it("the old page's events, and never the reader's name or address", async () => {
    const { container, client } = show();
    const detach = attachDeclarativeAnalytics(container);
    await fill();
    // jsdom's fireEvent.change sends no `input` event of its own
    for (const label of ["First Name", "Email Address"]) fireEvent.input(screen.getByLabelText(label), { target: { value: "user1@example.com" } });
    fireEvent.input(screen.getByRole("checkbox", { name: "News & Resources" }));
    type("First Name", "Reader");
    const form = { form_name: "newsletter_signup", form_destination: "new_subscription" };
    expect(events()).toContainEqual(["form_interaction", { ...form, item_id: "firstName" }]);
    expect(events()).toContainEqual(["newsletter_selected", expect.objectContaining(form)]);
    click("button", "Submit");
    expect(events()).toContainEqual(["newsletter_action", { ...form, action: "submit" }]);
    await screen.findByRole("heading", { name: "Thank you!" });
    fireEvent.click(screen.getByRole("button", { name: "skip this step" }));
    expect(events()).toContainEqual(["learning_level_action", expect.objectContaining({ action: "skip_learning_level", form_name: "learning_level_survey", engagement_type: "optional_profile_data" })]);
    detach();
    const told = JSON.stringify(analyticsLog);
    for (const secret of ["example.com", "Reader"]) expect(told).not.toContain(secret);
    // nor is the address in the query cache, which can be written to disk
    expect(JSON.stringify(client.getQueryCache().getAll().map((q) => [q.queryKey, q.state.data]))).not.toContain("example.com");
  });

  it("the marketing choice", async () => {
    const { container } = show({ viewer: READER });
    const detach = attachDeclarativeAnalytics(container);
    await screen.findAllByRole("checkbox");
    click("radio", "No");
    expect(events()).toEqual([["marketing_email_preference", { text: "no", form_name: "newsletter_signup", form_destination: "manage_preferences" }]]);
    detach();
  });
});
