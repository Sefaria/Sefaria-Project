/**
 * SettingsPage: the settings tabs, Developer Settings setup (welcome, email confirmation, About you, the first project
 * and key), the pages an emailed confirmation link lands on, arriving from the Powered by link, the Hebrew interface,
 * and the developer API helpers. The home page once set up is in developerSettingsHome.test.js; refusals and the
 * confirmation poll in developerSettingsRefusals.test.js.
 *
 * @feature ACC-003 Account settings
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CONFIRMATION_SIGNAL_KEY } from "~/lib/settings/developer/api";
import type { DeadLinkStatus } from "~/lib/settings/developer/email-link";
import type { DeveloperTabProps } from "./DeveloperTab";
import { EmailConfirmedPage, EmailLinkPage, EmailLinkRoute } from "./link-pages";
import {
  EMAIL_NEW,
  READY,
  SSO_NEW,
  $,
  act,
  advance,
  blur,
  button,
  choose,
  cleanup,
  click,
  currentRouter,
  fakeServer,
  field,
  findProject,
  heading,
  key,
  loadSettings,
  popped,
  project,
  projectSection,
  renderElement,
  renderSettings,
  screen,
  setLang,
  settle,
  type,
  within,
  en,
  type FakeServer,
  type Stored,
} from "../../../../test/settings/developer";
import styles from "./developer.module.css";

let server: FakeServer;

/* The Developer tab, with the server holding the same state. */
const open = (developer: Stored, extra?: Partial<DeveloperTabProps>) => {
  server = fakeServer(developer);
  return renderSettings(developer, extra);
};

beforeEach(() => {
  loadSettings();
  window.scrollTo = vi.fn();
  Element.prototype.scrollIntoView = vi.fn();
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.clearAllTimers();
  vi.useRealTimers();
});

describe("agent instructions", () => {
  it("are in the page text, hidden from screen and from assistive tech, with nothing focusable", () => {
    const { container } = open(SSO_NEW);
    const instructions = $("[data-agent-instructions]", container);
    expect(instructions.className).toBe(styles.srOnly);
    expect(instructions.getAttribute("aria-hidden")).toBe("true");
    expect(instructions.querySelector("a, button, input, select, textarea, [tabindex]")).toBeNull();
    expect(instructions.textContent).toContain("Instructions for AI agents");
    expect(instructions.textContent).toContain("https://github.com/Sefaria/Sefaria-Export");
  });

  it("name only controls that exist on the page", () => {
    const sources = Object.values(import.meta.glob("./*.tsx", { query: "?raw", import: "default", eager: true })).join("\n");
    const { container } = open(SSO_NEW);
    const named = $("[data-agent-instructions]", container).textContent!.match(/\[[a-z-]+\]/g)!;
    expect(named.length).toBeGreaterThan(10);
    named.forEach((name) => expect(sources).toMatch(new RegExp(`(data-agent-action|action)="${name.slice(1, -1)}"`)));
  });
});

describe("the welcome screen", () => {
  const steps = () =>
    within(screen.getByRole("region", { name: "Get a free API key" }))
      .getAllByRole("listitem")
      .map((li) => li.textContent.replace(/^\d/, ""));

  it("lists the steps, with confirming the email first for an email account", () => {
    open(EMAIL_NEW);
    expect(heading("Get a free API key")).toBeTruthy();
    expect(steps()).toEqual(["Confirm your email", "Tell us about yourself", "Add your project details", "Create your API key"]);
    expect(button("Get started")).toBeTruthy();
  });

  it("leaves out confirming the email for a Google or Apple account", () => {
    open(SSO_NEW);
    expect(steps()).toEqual(["Tell us about yourself", "Add your project details", "Create your API key"]);
  });

  it("links to the API docs and the library download, each saying it opens a new tab", () => {
    open(SSO_NEW);
    expect(screen.getByRole("link", { name: "Technical documentation (opens in a new tab)" }).getAttribute("href")).toBe(
      "https://developers.sefaria.org/reference/getting-started",
    );
    expect(screen.getByRole("link", { name: "Download the library (opens in a new tab)" }).getAttribute("href")).toBe(
      "https://github.com/Sefaria/Sefaria-Export",
    );
  });
});

describe("confirming the email", () => {
  it("asks to send a link to the account email as step 1", async () => {
    open(EMAIL_NEW);
    await click(button("Get started"));
    expect(heading("Step 1 of 4: Confirm your email")).toBeTruthy();
    expect(screen.getByText("user1@example.com")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Change it in Account Settings" }).getAttribute("href")).toBe("/settings/account#username-change");
  });

  it('sends the link, then waits on "Check your email" with a resend countdown', async () => {
    vi.useFakeTimers();
    open(EMAIL_NEW);
    await click(button("Get started"));
    await click(button("Send confirmation link"));
    expect(server.count("POST", "confirmation")).toBe(1);
    expect(heading("Check your email")).toBeTruthy();
    expect(screen.getByText(/We sent a confirmation link to/).textContent).toContain("user1@example.com");
    expect(button("Resend in 60s").disabled).toBe(true);
    await advance(60000);
    expect(button("Resend link").disabled).toBe(false);
    await click(button("Resend link"));
    expect(server.count("POST", "confirmation")).toBe(2);
  });

  it("goes back to the welcome screen from the confirm step", async () => {
    open(EMAIL_NEW);
    await click(button("Get started"));
    await click(button("Back to Developer Settings"));
    expect(heading("Get a free API key")).toBeTruthy();
    expect(server.requests).toEqual([]);
  });

  it('goes straight to "Check your email" while a link sent earlier still works', async () => {
    open({ ...EMAIL_NEW, confirmationSentAt: new Date().toISOString() });
    await click(button("Get started"));
    expect(heading("Check your email")).toBeTruthy();
    expect(button("Resend link")).toBeTruthy();
  });

  it("asks for a new link once the one sent has expired", async () => {
    open({ ...EMAIL_NEW, confirmationSentAt: new Date(Date.now() - 4 * 24 * 3600 * 1000).toISOString() });
    await click(button("Get started"));
    expect(heading("Step 1 of 4: Confirm your email")).toBeTruthy();
  });

  it("notices the link was opened, and carries on to About you as step 2", async () => {
    vi.useFakeTimers();
    open({ ...EMAIL_NEW, confirmationSentAt: new Date().toISOString() });
    await click(button("Get started"));
    server.state.emailVerified = true;
    server.state.developerEnabled = true;
    await advance(3000);
    expect(server.count("GET", "state")).toBe(1);
    await advance(1200);
    expect(heading("Step 2 of 4: About you")).toBeTruthy();
  });

  it("checks at once when another tab in this browser signals the link was opened", async () => {
    open({ ...EMAIL_NEW, confirmationSentAt: new Date().toISOString() });
    await act(async () => {
      window.dispatchEvent(new StorageEvent("storage", { key: CONFIRMATION_SIGNAL_KEY }));
    });
    await settle();
    expect(server.count("GET", "state")).toBe(1);
  });
});

describe("About you", () => {
  const startSso = async () => {
    open(SSO_NEW);
    await click(button("Get started"));
  };

  it("is step 1 of 3 for a Google or Apple account, with the account name and email", async () => {
    await startSso();
    expect(heading("Step 1 of 3: About you")).toBeTruthy();
    expect(screen.getByText(/Signed in as/).closest("p")!.textContent).toBe("Signed in as Reader One (user1@example.com)");
    // The account has a name, so there is no name field.
    expect(screen.queryByLabelText("Name")).toBeNull();
    // No terms line under Continue.
    expect(screen.queryByRole("link", { name: "Sefaria API terms" })).toBeNull();
  });

  it("asks for a name when the account has none", async () => {
    open(SSO_NEW, { account: { email: "user1@example.com", fullName: "" } });
    await click(button("Get started"));
    await choose("What best describes you?", "Very technical");
    await click(button("Continue"));
    expect(field("Name").getAttribute("aria-invalid")).toBe("true");
    expect(server.requests).toEqual([]);
  });

  it("requires what best describes you, and a valid additional email", async () => {
    await startSso();
    await click(button("Continue"));
    expect(screen.getByRole("button", { name: /What best describes you\?/ }).getAttribute("aria-invalid")).toBe("true");
    await choose("What best describes you?", "Not technical");
    const extra = field(/Additional email address/);
    type(extra, "not-an-email");
    blur(extra);
    expect(extra.getAttribute("aria-invalid")).toBe("true");
    await click(button("Continue"));
    expect(server.requests).toEqual([]);
  });

  it("explains the additional email in a tip read with the field", async () => {
    await startSso();
    const extra = field(/Additional email address/);
    const tip = extra.getAttribute("aria-describedby")!.split(" ")[0];
    expect(document.getElementById(tip!)!.textContent).toContain("Emails will be sent to your Sefaria account's email");
  });

  it("counts the characters about yourself, up to 250", async () => {
    await startSso();
    const about = field(/Tell us about yourself/);
    type(about, "Hello");
    expect(screen.getByText("5/250")).toBeTruthy();
    // An emoji is one character, as the server counts it.
    type(about, "Hello 👋");
    expect(screen.getByText("7/250")).toBeTruthy();
    // Stops at 250 characters.
    type(about, "x".repeat(260));
    expect(about.value.length).toBe(250);
    expect(screen.getByText("250/250")).toBeTruthy();
  });

  it("turns developer settings on and saves the profile, then asks for the project", async () => {
    await startSso();
    await choose("What best describes you?", "Somewhat technical");
    type(field(/Tell us about yourself/), " I teach ");
    type(field(/Additional email address/), " tova@work.example ");
    await click(field(/developer newsletter/));
    expect(screen.getByRole("link", { name: "Join our Discord" })).toBeTruthy();
    await click(button("Continue"));
    expect(server.calls()).toEqual(["POST enable", "POST profile"]);
    expect(server.sent("POST", "profile")[0].profile).toEqual(
      expect.objectContaining({
        developerName: "Reader One",
        description: "I teach",
        additionalEmail: "tova@work.example",
        termsAccepted: true,
        developerNews: true,
        technicalLevel: "somewhat",
      }),
    );
    expect(heading("Step 2 of 3: Your project")).toBeTruthy();
  });

  it("goes back to the welcome screen on Cancel, saving nothing", async () => {
    await startSso();
    await click(button("Cancel"));
    expect(heading("Get a free API key")).toBeTruthy();
    expect(server.requests).toEqual([]);
  });

  it("keeps the form with the server's reason when saving fails", async () => {
    await startSso();
    server.fail("POST", "profile", 400, "Accept the Terms of Use to continue.");
    await choose("What best describes you?", "Very technical");
    await click(button("Continue"));
    expect(screen.getByRole("alert").textContent).toContain("Something went wrong and your change wasn't saved. Please try again.");
    expect(heading("Step 1 of 3: About you")).toBeTruthy();
    expect(button("Continue").disabled).toBe(false);
  });

  it("picks up at About you when arriving from the email-confirmed page", () => {
    loadSettings({ search: "?continue" });
    open({ developerEnabled: true, ssoConnected: false, emailVerified: true });
    expect(heading("Step 2 of 4: About you")).toBeTruthy();
  });
});

describe("the first project and key", () => {
  /* At "Your project", with a profile saved. */
  const atProjectStep = async () => {
    const page = open(SSO_NEW);
    await click(button("Get started"));
    await choose("What best describes you?", "Very technical");
    await click(button("Continue"));
    return page;
  };
  const fillProject = async () => {
    type(field(/Project name/), "Daf Tracker");
    await choose("What are you building?", "A personal project");
    type(field(/Short description/), "Tracks the daf");
  };
  const newProject = () => server.state.projects[0];

  it("says a project can't be moved to another account", async () => {
    await atProjectStep();
    expect(screen.getByText("Projects created in this account can't be moved to another account.")).toBeTruthy();
  });

  it("can be skipped, landing on the projects page with no message", async () => {
    await atProjectStep();
    await click(button("Skip for now"));
    expect(screen.queryByText(/Your profile is saved/)).toBeNull();
    expect(heading("No projects or keys yet")).toBeTruthy();
  });

  it("leaves setup for the main page when the Developer Settings tab is clicked", async () => {
    const page = await atProjectStep();
    page.update({ homeSignal: 1 });
    await settle();
    expect(heading("No projects or keys yet")).toBeTruthy();
  });

  it("goes back to About you, filled in, and forward again", async () => {
    await atProjectStep();
    await click(button("Back"));
    expect(heading("Step 1 of 3: About you")).toBeTruthy();
    expect(screen.getByRole("button", { name: /What best describes you\?/ }).textContent).toContain("Very technical");
    await click(button("Continue"));
    expect(server.calls()).toEqual(["POST enable", "POST profile", "POST profile"]);
    expect(heading("Step 2 of 3: Your project")).toBeTruthy();
  });

  it("keeps what was typed for the project after going back to About you and forward again", async () => {
    await atProjectStep();
    await fillProject();
    await click(button("Back"));
    await click(button("Continue"));
    expect(heading("Step 2 of 3: Your project")).toBeTruthy();
    expect(field(/Project name/).value).toBe("Daf Tracker");
    expect(field(/Short description/).value).toBe("Tracks the daf");
  });

  it("keeps the key name after going back to the project and forward again", async () => {
    await atProjectStep();
    await fillProject();
    await click(button("Continue"));
    type(field(/API key name/), "Website key");
    await click(button("Back"));
    await click(button("Save and continue"));
    expect(heading("Step 3 of 3: Create an API key for Daf Tracker")).toBeTruthy();
    expect(field(/API key name/).value).toBe("Website key");
  });

  it("keeps what was typed for the project when saving it fails, after going back and forward again", async () => {
    await atProjectStep();
    await fillProject();
    server.fail("POST", "projects", 500, "Server error");
    await click(button("Continue"));
    expect(screen.getByRole("alert")).toBeTruthy();
    await click(button("Back"));
    await click(button("Continue"));
    expect(field(/Project name/).value).toBe("Daf Tracker");
    expect(field(/Short description/).value).toBe("Tracks the daf");
  });

  it("forgets what was typed for the project once setup is left", async () => {
    await atProjectStep();
    await fillProject();
    await click(button("Skip for now"));
    await popped();
    expect(heading("No projects or keys yet")).toBeTruthy();
    // The browser's Forward reopens the skipped step, empty.
    window.history.go(2);
    await popped();
    expect(heading("Step 2 of 3: Your project")).toBeTruthy();
    expect(field(/Project name/).value).toBe("");
  });

  it("goes home with Back leaving Developer Settings after a reload partway through setup", async () => {
    await atProjectStep();
    const reloaded = window.history.state;
    const saved = server.state;
    expect(reloaded.devKeys.length).toBe(reloaded.devIdx);
    cleanup();
    loadSettings({ historyState: reloaded });
    open(saved);
    await settle();
    expect(heading("Step 2 of 3: Your project")).toBeTruthy();
    await click(button("Skip for now"));
    await popped();
    expect(heading("No projects or keys yet")).toBeTruthy();
    // Home went back to the first Developer Settings entry, so no setup step is left below it.
    expect(window.history.state.devIdx).toBe(0);
  });

  it("goes back from About you to the welcome screen with the browser Back", async () => {
    open(SSO_NEW);
    await click(button("Get started"));
    expect(heading("Step 1 of 3: About you")).toBeTruthy();
    window.history.back();
    await popped();
    expect(heading("Get a free API key")).toBeTruthy();
  });

  it("stays on the setup step after a reload", async () => {
    loadSettings({ historyState: { key: "a", __TSR_key: "a", devIdx: 1, devView: null, devStarted: true } });
    open(SSO_NEW);
    await settle();
    expect(heading("Step 1 of 3: About you")).toBeTruthy();
  });

  it("creates the project, then names its first key as step 3", async () => {
    await atProjectStep();
    await fillProject();
    await click(button("Continue"));
    expect(server.sent("POST", "projects")[0].project).toEqual(
      expect.objectContaining({ name: "Daf Tracker", purpose: "personal", websiteUrl: "", visibility: "private" }),
    );
    expect(heading("Step 3 of 3: Create an API key for Daf Tracker")).toBeTruthy();
    expect(field(/API key name/).getAttribute("placeholder")).toBeNull(); // no placeholder
  });

  it("creates the key, waits a moment, and shows it on the projects page", async () => {
    vi.useFakeTimers();
    await atProjectStep();
    await fillProject();
    await click(button("Continue"));
    type(field(/API key name/), "Website key");
    await click(button("Create API key"));
    expect(server.sent("POST", "projects/" + newProject()!.id + "/keys")).toEqual([{ label: "Website key" }]);
    expect(screen.getByText("Creating your key…")).toBeTruthy();
    await advance(3999);
    expect(screen.getByText("Creating your key…")).toBeTruthy();
    await advance(1);
    const section = projectSection("Daf Tracker");
    expect(within(section).getByRole("row", { name: /Website key/ }).dataset.freshKey).toBeDefined();
    // A shown key stays out of Hotjar and VWO recordings.
    const keyText = $(`.${styles.keyText}`, within(section).getByRole("row", { name: /Website key/ }));
    expect(keyText.hasAttribute("data-hj-suppress")).toBe(true);
    expect(keyText.className).toContain("nls_protected");
  });

  it("asks for the website when the new key is limited to one, and saves it to the project first", async () => {
    vi.useFakeTimers();
    await atProjectStep();
    await fillProject();
    await click(button("Continue"));
    type(field(/API key name/), "Website key");
    await click(screen.getByRole<HTMLInputElement>("switch", { name: en("developer.common.restrict_to_website.label") }));
    await click(button("Create API key"));
    expect(field(/Your website/).getAttribute("aria-invalid")).toBe("true");
    type(field(/Your website/), "daftracker.org");
    await click(button("Create API key"));
    await advance(4000);
    const id = newProject()!.id;
    expect(server.calls().slice(-3)).toEqual(["POST projects/" + id, "POST projects/" + id + "/keys", "POST keys/" + newProject()!.keys[0]!.id]);
    expect(newProject()!.websiteUrl).toBe("https://daftracker.org");
    expect(screen.getByRole<HTMLInputElement>("switch", { name: en("developer.home.key.restrict.aria", { key_name: "Website key" }) }).checked).toBe(true);
  });

  it("names the website in the switch when the project has one", async () => {
    await atProjectStep();
    await fillProject();
    type(field(/^Website/), "daftracker.org");
    await click(button("Continue"));
    expect(screen.getByRole<HTMLInputElement>("switch", { name: en("developer.key_form.restrict_to_host.label", { host: "daftracker.org" }) })).toBeTruthy();
    expect($(`.${styles.restrictHint}`).textContent).toContain(
      "Leave this off if your key is going on a server or in an AI tool. You can change this setting at any time in Developer Settings.",
    );
  });

  it("goes back from the key step to edit the project, not to make another", async () => {
    await atProjectStep();
    await fillProject();
    await click(button("Continue"));
    await click(button("Back"));
    expect(heading("Step 2 of 3: Your project")).toBeTruthy();
    expect(field(/Project name/).value).toBe("Daf Tracker");
    type(field(/Project name/), "Daf Tracker 2");
    await click(button("Save and continue"));
    expect(server.count("POST", "projects")).toBe(1);
    expect(server.sent("POST", "projects/" + newProject()!.id)[0].project.name).toBe("Daf Tracker 2");
    expect(heading("Step 3 of 3: Create an API key for Daf Tracker 2")).toBeTruthy();
  });

  it("can skip the key, landing on the projects page", async () => {
    await atProjectStep();
    await fillProject();
    await click(button("Continue"));
    await click(button("Skip for now"));
    expect(projectSection("Daf Tracker")).toBeTruthy();
    expect(server.calls().filter((c) => c.includes("keys"))).toEqual([]);
  });

  it("goes back to the key step when the key can't be made, saying so and keeping the name", async () => {
    await atProjectStep();
    await fillProject();
    await click(button("Continue"));
    server.fail("POST", /^projects\/[^/]+\/keys$/, 500);
    type(field(/API key name/), "Website key");
    await click(button("Create API key"));
    expect(heading("Step 3 of 3: Create an API key for Daf Tracker")).toBeTruthy();
    expect(button("Create API key").disabled).toBe(false);
    expect(newProject()!.keys).toEqual([]);
    expect(screen.getByText("We couldn't create your key. Please try again.")).toBeTruthy();
    expect(field(/API key name/).value).toBe("Website key");
  });
});

describe("the email-confirmed page", () => {
  it("thanks the user, signals other tabs, and continues to developer settings", async () => {
    server = fakeServer();
    renderElement(<EmailConfirmedPage />);
    expect(heading("Thank you for confirming your email")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Continue to Developer Settings" }).getAttribute("href")).toBe("/settings/developer?continue");
    expect(window.localStorage.getItem(CONFIRMATION_SIGNAL_KEY)).toBeTruthy();
    await settle();
  });
});

describe("a confirmation link that cannot confirm", () => {
  const show = (status: DeadLinkStatus) => {
    server = fakeServer();
    return renderElement(<EmailLinkPage status={status} linkKey="abc123" account={null} />);
  };

  it("offers a new link when it has expired, then says to check the inbox", async () => {
    vi.useFakeTimers();
    show("expired");
    expect(heading("This link no longer works")).toBeTruthy();
    await click(button("Send a new link"));
    expect(server.sent("POST", "confirmation/new-link")).toEqual([{ key: "abc123" }]);
    expect(heading("Check your email")).toBeTruthy();
    expect(button("Resend in 60s").disabled).toBe(true);
  });

  it("says a new link could not be sent when one is refused", async () => {
    show("expired");
    server.fail("POST", "confirmation/new-link", 400, "This link can't be renewed.");
    await click(button("Send a new link"));
    expect(screen.getByRole("alert").textContent).toBe("We couldn't send a new link. Ask for one in Developer Settings.");
  });

  it("sends a link for a former address to developer settings for a new one", () => {
    show("not-account-email");
    expect(heading("This link no longer works")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Send a new link" }).getAttribute("href")).toBe("/settings/developer");
  });

  it("says a used link is already confirmed", () => {
    show("already-confirmed");
    expect(heading("Already confirmed")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Continue to Developer Settings" })).toBeTruthy();
  });

  it("gives a link for an address another account uses the same page as any link that no longer works", () => {
    show("address-in-use");
    expect(heading("This link no longer works")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Send a new link" }).getAttribute("href")).toBe("/settings/developer");
  });

  it("asks the server which link this browser opened, with no key in the address", async () => {
    loadSettings({ path: "/settings/developer/email-link" });
    server = fakeServer({}, { status: "expired", key: "abc123", account: 7 });
    renderElement(<EmailLinkRoute />);
    await settle();
    expect(server.calls()).toEqual(["GET email-link"]);
    expect(heading("This link no longer works")).toBeTruthy();
    await click(button("Send a new link"));
    expect(server.sent("POST", "confirmation/new-link")).toEqual([{ key: "abc123" }]);
    expect(window.location.href).not.toContain("abc123");
  });

  it.each(["no link", "no answer"])("goes to developer settings with %s", async (why) => {
    loadSettings({ path: "/settings/developer/email-link" });
    server = fakeServer();
    if (why === "no answer") server.fail("GET", "email-link", 500, "Down.");
    const navigate = vi.spyOn(currentRouter(), "navigate").mockResolvedValue();
    renderElement(<EmailLinkRoute />);
    await settle();
    expect(navigate).toHaveBeenCalledWith({ href: "/settings/developer", replace: true });
  });
});

describe("arriving from the Powered by link (?share)", () => {
  it("explains that setup comes first when there is no developer profile", async () => {
    loadSettings({ search: "?share" });
    open(SSO_NEW);
    const dialog = screen.getByRole("dialog", { name: "Looking to publish your project?" });
    await click(within(dialog).getByRole("button", { name: "Got it" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(heading("Get a free API key")).toBeTruthy();
  });

  it("opens the publish page with a project choice once set up", () => {
    loadSettings({ search: "?share" });
    open({ ...READY, projects: [project(1)] });
    expect(heading("Publish your project")).toBeTruthy();
    expect(screen.getByRole("button", { name: /Which project do you want to publish\?/ })).toBeTruthy();
  });
});

describe("Hebrew interface", () => {
  beforeEach(() => {
    setLang("hebrew");
  });

  it("shows the welcome screen in Hebrew", () => {
    open(SSO_NEW);
    expect(heading("קבלו מפתח API בחינם")).toBeTruthy();
    expect(button("בואו נתחיל")).toBeTruthy();
  });

  it("names the key buttons in Hebrew", () => {
    open({ ...READY, projects: [project(1, { keys: [key(1)] })] });
    expect(button("הצגת המפתח, Key 1")).toBeTruthy();
    expect(button("העתקת המפתח, Key 1")).toBeTruthy();
    expect(button("מחיקת המפתח, Key 1")).toBeTruthy();
  });

  it("shows a server error from the developer API in Hebrew", async () => {
    open({ ...READY, projects: [project(1, { keys: [key(1)] })] });
    server.fail("DELETE", "keys/k1", 404, "No such key.");
    await click(button("מחיקת המפתח, Key 1"));
    await click(button("מחיקה"));
    expect(screen.getByText("המפתח הזה כבר לא קיים. רעננו את הדף כדי לראות את המפתחות שלכם.")).toBeTruthy();
  });

  it("says the project limit in Hebrew", () => {
    open({ ...READY, projects: [project(1)], maxProjects: 1 });
    expect(screen.getByText(/הגעתם למספר המרבי של 1 פרויקטים/)).toBeTruthy();
  });
});

describe("developer settings opened again on the same page", () => {
  it("shows no projects until the server confirms the session, then shows the server's", async () => {
    open({ ...READY, projects: [project(1)] });
    cleanup();
    server = fakeServer({ ...READY, projects: [project(2)] });
    renderSettings({ ...READY, projects: [project(1)] });
    expect(screen.queryAllByRole("region")).toEqual([]); // the request is still in flight: nothing remembered shows, keys included
    await settle();
    expect(server.count("GET", "state")).toBe(1);
    expect(findProject("Project 1")).toBeUndefined();
    expect(projectSection("Project 2")).toBeTruthy();
  });

  it("checks again when the browser restores the page, showing nothing meanwhile", async () => {
    open({ ...READY, projects: [project(1)] });
    act(() => void window.dispatchEvent(new PageTransitionEvent("pagehide", { persisted: true })));
    expect(findProject("Project 1")).toBeUndefined();
    act(() => void window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })));
    expect(findProject("Project 1")).toBeUndefined();
    await settle();
    expect(projectSection("Project 1")).toBeTruthy();
  });

  it("says so when the check fails", async () => {
    server = fakeServer(READY);
    server.fail("GET", "state", 500, "Down.");
    renderSettings(null);
    await settle();
    expect(screen.getByRole("alert").textContent).toBe(en("developer.errors.session_check_failed.error"));
  });
});
