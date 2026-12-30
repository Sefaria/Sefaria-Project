import type { Meta, StoryObj } from "@storybook/react-vite";
import { createMemoryHistory, createRootRoute, createRouter, RouterContextProvider } from "@tanstack/react-router";
import { useMemo } from "react";
import { expect, fn, userEvent, within } from "storybook/test";
import { createFakeApi, EMAIL_NEW, key, listed, project, READY, SSO_NEW, type Stored } from "./fake-api";
import { DeveloperSettings } from "./DeveloperSettings";

// @feature ACC-019
/** Answers the developer API from memory, starting from `stored`. Nothing leaves the story. */
const withApi = (stored: Stored) => () => {
  const real = window.fetch;
  const api = createFakeApi(stored);
  window.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    return new URL(url, window.location.href).pathname.startsWith("/api/developer/") ? api.fetch(url, init) : real(input, init);
  }) as typeof fetch;
  return () => void (window.fetch = real);
};

const SITE = "https://daftracker.org";
const HOME: Stored = {
  ...READY,
  projects: [
    project(1, { name: "Daf Tracker", description: "Tracks the daf", websiteUrl: SITE, keys: [key(1, { label: "Website key", restrictToWebsite: true }), key(2, { label: "Server key" })] }),
    project(2, { name: "Parashah newsletter", description: "A weekly email" }),
  ],
};
const EMPTY: Stored = { ...READY, projects: [] };
const WAITING: Stored = { ...EMAIL_NEW, confirmationSentAt: new Date().toISOString() };

const meta = {
  title: "Settings/Developer",
  component: DeveloperSettings,
  parameters: {
    layout: "fullscreen",
    docs: { description: { component: "Developer Settings, ported from the classic settings page: setup in steps, then projects with their API keys, and publishing a project. Atlas: ACC-003." } },
  },
  decorators: [
    function Page(Story) {
      const router = useMemo(() => createRouter({ routeTree: createRootRoute(), history: createMemoryHistory({ initialEntries: ["/settings/developer"] }) }), []);
      return (
        <RouterContextProvider router={router as never}>
          <main style={{ minHeight: 900, padding: 24, background: "var(--sefaria-color-page)" }}><Story /></main>
        </RouterContextProvider>
      );
    },
  ],
  args: { projectId: null, account: { email: "user1@example.com", fullName: "Reader One" }, onProjectChange: fn(), onSessionEnded: fn(), homeSignal: 0, initial: listed(HOME) },
  beforeEach: withApi(HOME),
} satisfies Meta<typeof DeveloperSettings>;
export default meta;
type Story = StoryObj<typeof meta>;

const from = (stored: Stored): Pick<Story, "args" | "beforeEach"> => ({ args: { initial: listed(stored) }, beforeEach: withApi(stored) });
const english = { interfaceLang: "english" }; // the play function finds controls by their English labels
const phone = { viewport: { value: "mobile" } };
type Play = NonNullable<Story["play"]>;
/** Clicks buttons in turn, each found by its name; the first match, since every project has its own. */
const clicking = (...names: (string | RegExp)[]): Play => async ({ canvasElement }) => {
  for (const name of names) await userEvent.click((await within(canvasElement).findAllByRole("button", { name }))[0]!);
};

export const Welcome: Story = from(SSO_NEW);
export const ConfirmEmail: Story = { ...from(EMAIL_NEW), globals: english, play: clicking("Get started") };
export const CheckYourEmail: Story = { ...from(WAITING), globals: english, play: clicking("Get started") };
export const AboutYou: Story = { ...from(SSO_NEW), globals: english, play: clicking("Get started") };
export const Home: Story = {};
export const HomeEmpty: Story = from(EMPTY);
export const HomeAtTheLimit: Story = from({ ...HOME, maxProjects: 2 });
export const HomeReconfirmEmail: Story = from({ ...HOME, ssoConnected: false, emailVerified: false });
export const HomePhone: Story = { globals: phone };
export const HomeHebrew: Story = { globals: { interfaceLang: "hebrew" } };
export const HomeHebrewPhone: Story = { globals: { interfaceLang: "hebrew", ...phone } };
export const HomeDark: Story = { globals: { theme: "dark" } };
export const NewProject: Story = { globals: english, play: clicking("New project") };
export const EditProfile: Story = { globals: english, play: clicking("Edit profile") };
export const AddKey: Story = { globals: english, play: clicking("Add key") };
export const DeleteKey: Story = { globals: english, play: clicking(/^Delete key/) };
export const LimitKeyWithoutWebsite: Story = {
  ...from({ ...READY, projects: [project(1, { keys: [key(1)] })] }),
  globals: english,
  play: async ({ canvasElement }) => {
    await userEvent.click(await within(canvasElement).findByRole("switch"));
    await expect(await within(document.body).findByRole("dialog")).toBeInTheDocument();
  },
};
export const EditProject: Story = { globals: english, play: clicking("Edit project details") };
export const DeleteProject: Story = {
  globals: english,
  play: async (context) => {
    await clicking("Edit project details", "Delete this project")(context);
    await expect(await within(document.body).findByRole("alertdialog")).toBeInTheDocument();
  },
};
export const PublishProject: Story = { globals: english, play: clicking("Publish project") };
export const PublishProjectPhoneDark: Story = { globals: { ...english, theme: "dark", ...phone }, play: clicking("Publish a project") };
export const ProjectMenuPhone: Story = {
  globals: { ...english, ...phone },
  play: async ({ canvasElement }) => {
    const menu = canvasElement.querySelector<HTMLButtonElement>("button[data-project-menu]")!;
    await userEvent.click(menu);
    await expect(menu).toHaveAttribute("aria-expanded", "true");
  },
};
