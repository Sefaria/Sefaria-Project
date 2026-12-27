import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";
import { SIDDUR_BOOKS } from "~/lib/siddur/fixture";
import { MySiddurSheet } from "./MySiddurSheet";

// @feature SHL-097
const meta = {
  title: "Reader/MySiddurSheet",
  component: MySiddurSheet,
  tags: ["autodocs"],
  parameters: {
    layout: "fullscreen",
    docs: {
      story: { inline: false, iframeHeight: 640 },
      description: {
        component:
          "My Siddur's sheet (phones only, behind the remote-config switch `siddur_personalization`): choose a nusach, and a siddur where the nusach has several, then save the choice to the account or continue without saving. A bottom sheet at 540px and under, a centred dialog above. Atlas: SHL-097–099.",
      },
    },
  },
  args: { books: SIDDUR_BOOKS, currentBook: "Siddur Sefard", loggedIn: false, onSave: fn(), onLogin: fn(), onContinue: fn(), onClose: fn() },
} satisfies Meta<typeof MySiddurSheet>;
export default meta;
type Story = StoryObj<typeof meta>;

const inBody = () => within(document.body);

export const SignedOut: Story = {
  play: async ({ args }) => {
    const sheet = inBody();
    await expect(sheet.getByRole("dialog")).toHaveAccessibleName(/My Siddur|הסידור שלי/);
    await userEvent.click(sheet.getByTestId("nusach-ashkenaz"));
    await userEvent.click(sheet.getByTestId("my-siddur-save"));
    await expect(args.onLogin).toHaveBeenCalledWith("The Koren Shalem Siddur; Ashkenaz");
  },
};
export const SignedIn: Story = {
  args: { loggedIn: true },
  play: async ({ args }) => {
    await userEvent.click(inBody().getByTestId("my-siddur-save"));
    await expect(args.onSave).toHaveBeenCalledWith("Siddur Sefard");
  },
};
export const OneSiddurNusach: Story = { args: { currentBook: "Weekday Siddur Chabad" }, parameters: { docs: { description: { story: "A nusach with one siddur shows no list under it." } } } };
export const LeavingForLogin: Story = { args: { leaving: true }, parameters: { docs: { description: { story: "On the way to login every control is off and nothing closes the sheet." } } } };
export const Phone: Story = { globals: { viewport: { value: "mobile" } }, parameters: { docs: { description: { story: "A bottom sheet with 44px tap targets." } } } };
export const HebrewInterface: Story = { globals: { interfaceLang: "hebrew" } };
