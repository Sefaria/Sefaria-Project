import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, userEvent, waitFor, within } from "storybook/test";
import { MySiddurMenuNote } from "./MySiddurMenuNote";

// @feature SHL-101
const meta = {
  title: "Shell/MySiddurMenuNote",
  component: MySiddurMenuNote,
  tags: ["autodocs"],
  parameters: {
    layout: "padded",
    docs: {
      description: {
        component:
          "“Your siddur is saved”: hung under the phone's menu button after the first save, once per browser. Its caret points at the button; it fades by itself after eight seconds, and closes on its × or a tap on the menu button. Atlas: SHL-101.",
      },
    },
  },
  args: { onDone: fn(), showForMs: 3_600_000, anchorSelector: "[data-menu-button]" },
  decorators: [
    (Story) => (
      <div style={{ position: "relative", height: 160 }}>
        <button type="button" data-menu-button aria-label="Menu" style={{ width: 40, height: 40 }}>☰</button>
        <Story />
      </div>
    ),
  ],
} satisfies Meta<typeof MySiddurMenuNote>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Default: Story = {
  play: async ({ canvasElement, args }) => {
    const canvas = within(canvasElement);
    await waitFor(() => expect(canvas.getByRole("status")).toBeVisible()); // it fades in
    await userEvent.click(canvas.getByTestId("my-siddur-menu-note-close"));
    await expect(args.onDone).toHaveBeenCalled();
  },
};
export const HebrewInterface: Story = { globals: { interfaceLang: "hebrew" } };
