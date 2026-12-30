import type { Meta, StoryObj } from "@storybook/react-vite";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { expect, fn, userEvent, within } from "storybook/test";
import type { SettingsTab } from "~/lib/settings/pages";
import { SettingsPage, type SettingsPageProps } from "./SettingsPage";
import { account, personalization, settingsState } from "./test-data";

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
/** Answers the page's calls in the story, so nothing goes to the network. `service`: the assistant's own server's answer. */
const answers = (service: () => Response | Promise<Response>, profile: () => Response = () => json({ slug: "reader-one" })) => () => {
  const real = window.fetch;
  window.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url, window.location.href);
    if (url.pathname.endsWith("/v2/personalization/settings")) return service();
    if (url.pathname === "/api/library-assistant") return json({ enabled: true, userToken: "story" });
    if (url.pathname === "/api/profile") return profile();
    if (url.pathname === "/api/settings/state") return json(settingsState());
    return real(input, init);
  }) as typeof fetch;
  return () => {
    window.fetch = real;
  };
};

function Page(props: SettingsPageProps) {
  const [client] = useState(() => new QueryClient());
  const [tab, setTab] = useState<SettingsTab>(props.tab);
  return (
    <QueryClientProvider client={client}>
      <SettingsPage {...props} tab={tab} onTab={setTab} />
    </QueryClientProvider>
  );
}

const meta = {
  title: "Settings/SettingsPage",
  component: Page,
  tags: ["autodocs"],
  parameters: { layout: "fullscreen", docs: { description: { component: "The settings pages: the account's settings and the Library Assistant's, with a menu between them. Atlas: ACC-003." } } },
  args: { tab: "account", projectId: null, initial: settingsState(), uid: 7, linkSource: null, onTab: fn(), onProject: fn(), onCancel: fn(), onUnsaved: fn() },
  beforeEach: answers(() => json(personalization())),
} satisfies Meta<typeof Page>;
export default meta;
type Story = StoryObj<typeof meta>;

const phone = { viewport: { value: "mobile" } };

export const Account: Story = {};
export const AccountPhone: Story = { globals: phone };
export const AccountWithProviderAndDrive: Story = {
  args: { initial: settingsState({ account: account({ socialProviders: ["google"], sheetsExport: { gauthEmail: "user1@example.com" }, readerChoiceAvailable: false, newReaderPaused: true }) }) },
};
export const AccountSaveRefused: Story = {
  globals: { interfaceLang: "english" }, // the play function finds controls by their English labels
  beforeEach: answers(() => json(personalization()), () => json({ error: "The settings could not be saved." })),
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await userEvent.click(c.getAllByRole("button", { name: "Save" })[0]!);
    await expect(await c.findByRole("alert", {}, { timeout: 5000 })).toHaveTextContent("The settings could not be saved.");
  },
};
export const ChangeEmail: Story = {
  globals: { interfaceLang: "english" },
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await userEvent.click(c.getByRole("button", { name: "Change Email" }));
    await expect(c.getByRole("button", { name: "Update Email" })).toBeInTheDocument();
  },
};
export const HistoryOffWarning: Story = {
  globals: { interfaceLang: "english" },
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await userEvent.click(within(c.getByRole("radiogroup", { name: "Reading History" })).getByRole("radio", { name: "Off" }));
    await expect(c.getByText(/permanently delete/)).toBeVisible();
  },
};

const settled: Story["play"] = async ({ canvasElement }) => {
  await expect(await within(canvasElement).findByDisplayValue("Keep answers short.")).toBeVisible();
};
export const LibraryAssistant: Story = { args: { tab: "library-assistant" }, play: settled };
export const LibraryAssistantPhone: Story = { args: { tab: "library-assistant" }, globals: phone, play: settled };
export const LibraryAssistantOff: Story = { args: { tab: "library-assistant", initial: settingsState({ account: account({ libraryAssistantEnabled: false }) }) }, play: settled };
export const LibraryAssistantEmptyProfile: Story = {
  args: { tab: "library-assistant" },
  beforeEach: answers(() => json(personalization({ profile: { text: "", updatedAt: null }, instructions: { text: "", updatedAt: null } }))),
};
export const LibraryAssistantLoading: Story = { args: { tab: "library-assistant" }, beforeEach: answers(() => new Promise<Response>(() => {})) };
export const LibraryAssistantUnreachable: Story = {
  args: { tab: "library-assistant" },
  beforeEach: answers(() => json({}, 500)),
  play: async ({ canvasElement }) => {
    await expect(await within(canvasElement).findByRole("alert")).toBeVisible();
  },
};
export const ClearProfile: Story = {
  args: { tab: "library-assistant" },
  globals: { interfaceLang: "english" },
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await userEvent.click(await c.findByRole("button", { name: "Clear profile" }));
    await expect(c.getByRole("alertdialog", { name: "Clear your profile?" })).toBeVisible();
    await expect(c.getByRole("button", { name: "Cancel" })).toHaveFocus();
  },
};
export const InstructionsTooLong: Story = {
  args: { tab: "library-assistant" },
  globals: { interfaceLang: "english" },
  play: async ({ canvasElement }) => {
    const box = await within(canvasElement).findByRole("textbox", { name: "Your instructions" });
    await userEvent.click(box);
    await userEvent.paste("Please cite sources. ".repeat(16));
    await expect(within(canvasElement).getByText(/Longer instructions aren’t saved/)).toBeVisible();
  },
};
