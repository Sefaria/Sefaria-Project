import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { ShareView } from "./ShareView";
import type { FollowMeSource, FollowMeState } from "./follow-me";

/** A follow-me source frozen in one state (the real one is the follow controller, src/features/reader-state/follow). */
const followMe = (state: FollowMeState): FollowMeSource => ({
  getState: () => state,
  subscribe: () => () => {},
  start: () => {},
  stop: () => {},
  linkFor: (u) => (state.status === "sharing" ? `${u}&follow=7f3Kq9LmZ2xYbN4vW8cR1dT6hJ0sP5aE3gU9iO2kQwX` : null),
});

const meta = {
  title: "Connections/ShareView",
  component: ShareView,
  tags: ["autodocs"],
  decorators: [(Story) => <div style={{ maxWidth: 420, padding: 16 }}><Story /></div>],
  args: { url: "https://www.sefaria.org/Genesis.1.1?lang=en&with=all" },
} satisfies Meta<typeof ShareView>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Default: Story = {};
export const HebrewInterface: Story = { decorators: [(Story) => <InterfaceLangProvider lang="hebrew"><div dir="rtl"><Story /></div></InterfaceLangProvider>] };
export const FollowMe: Story = { args: { followMe: followMe({ status: "idle", following: 0 }) } };
export const FollowMeSharing: Story = { args: { followMe: followMe({ status: "sharing", following: 3 }) } };
export const FollowMeWhileFollowing: Story = { args: { followMe: followMe({ status: "busy", following: 0 }) } };

/** Replaces the browser's two copy functions for one story; the returned function puts them back. */
function replaceCopy(writeText: () => Promise<void>, execCommand: () => boolean) {
  const restore = ([[navigator, "clipboard", { writeText }], [document, "execCommand", execCommand]] as const).map(([target, name, value]) => {
    const own = Object.getOwnPropertyDescriptor(target, name);
    Object.defineProperty(target, name, { value, configurable: true });
    return () => {
      if (own) Object.defineProperty(target, name, own);
      else Reflect.deleteProperty(target, name);
    };
  });
  return () => restore.forEach((put) => put());
}

export const Copied: Story = {
  globals: { interfaceLang: "english" },
  beforeEach: () => replaceCopy(fn(async () => {}), fn(() => false)),
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await userEvent.click(c.getByRole("button", { name: "Copy link" }));
    await waitFor(() => expect(c.getByRole("status")).toHaveTextContent("Link copied"));
  },
};
export const CopiedHebrew: Story = {
  globals: { interfaceLang: "hebrew" },
  beforeEach: () => replaceCopy(fn(async () => {}), fn(() => false)),
  play: async ({ canvasElement }) => {
    const c = within(canvasElement);
    await userEvent.click(c.getByRole("button", { name: "העתקת הקישור" }));
    await waitFor(() => expect(c.getByRole("status")).toHaveTextContent("הקישור הועתק"));
  },
};
/** Both ways to copy refuse: no note, and the link stays selected, to copy by hand. */
export const CopyFailed: Story = {
  beforeEach: () => replaceCopy(fn(() => Promise.reject(new Error("refused"))), fn(() => false)),
  play: async ({ canvasElement, globals, args }) => {
    const c = within(canvasElement);
    const he = globals.interfaceLang === "hebrew";
    await userEvent.click(c.getByRole("button", { name: he ? "העתקת הקישור" : "Copy link" }));
    await waitFor(() => expect(document.execCommand).toHaveBeenCalledWith("copy"));
    await expect(c.getByRole("status")).toBeEmptyDOMElement();
    const link = c.getByRole<HTMLInputElement>("textbox");
    await expect([link.selectionStart, link.selectionEnd]).toEqual([0, args.url.length]);
  },
};
