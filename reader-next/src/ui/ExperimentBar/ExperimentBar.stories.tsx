import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, within } from "storybook/test";
import { ExperimentBar } from "./ExperimentBar";

// @feature SHL-097
const NOW = Date.parse("2026-12-03T12:00:00Z");
const meta = {
  title: "Shell/ExperimentBar",
  component: ExperimentBar,
  tags: ["autodocs"],
  args: { title: { en: "Reading time", he: "זמן קריאה" }, now: NOW, onExit: fn(), onFeedback: fn(), onExpand: fn() },
  parameters: {
    layout: "fullscreen",
    docs: {
      description: {
        component:
          "While a reader experiment is active: a strip under the site header on every page, naming it, with Feedback and Exit (first in the tab order). Labs night colours, a fixed height reserved in the first paint. On a phone it floats as a pill after the first scroll and expands on tap. Atlas: SHL-097.",
      },
    },
  },
} satisfies Meta<typeof ExperimentBar>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Desktop: Story = {
  play: async ({ canvasElement, args }) => {
    const c = within(canvasElement);
    await expect(c.getByRole("region", { name: /experiment|ניסוי/i })).toBeVisible();
    // Exit comes first when tabbing into the bar
    await userEvent.tab();
    await expect(c.getByRole("button", { name: /^(Exit|יציאה)$/ })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await expect(args.onExit).toHaveBeenCalled();
  },
};
export const Loading: Story = { args: { title: null } };
export const EndingSoon: Story = {
  args: { endsAt: "2026-12-10T00:00:00Z" },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByText(/Ends|יסתיים/)).toBeVisible();
  },
};
export const EndingLater: Story = {
  args: { endsAt: "2027-03-01T00:00:00Z" },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).queryByText(/Ends|יסתיים/)).toBeNull();
  },
};
export const Failed: Story = {
  args: { failed: true },
  play: async ({ canvasElement }) => {
    await expect(within(canvasElement).getByRole("alert")).toHaveTextContent(/Something went wrong|משהו השתבש/);
  },
};
export const Leaving: Story = { args: { leaving: true } };
export const PhonePill: Story = {
  args: { float: "pill" },
  parameters: { viewport: { defaultViewport: "mobile" } },
  decorators: [(Story) => <div style={{ height: 400 }}><Story /></div>],
  play: async ({ canvasElement, args }) => {
    const pill = within(canvasElement).getByTestId("experiment-pill");
    await expect(pill).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(pill);
    await expect(args.onExpand).toHaveBeenCalled();
  },
};
export const PhoneExpanded: Story = { args: { float: "bar" }, parameters: { viewport: { defaultViewport: "mobile" } } };
export const Hebrew: Story = { args: { endsAt: "2026-12-10T00:00:00Z" }, globals: { interfaceLang: "hebrew" } };
