// @feature SHL-074 @feature USL-011
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, waitFor, within } from "storybook/test";
import { SaveTextButton } from "./ReaderControls";

const meta = {
  title: "Reader/ReaderControls/SaveTextButton",
  component: SaveTextButton,
  tags: ["autodocs"],
  parameters: { docs: { description: { component: "The Save button of a text panel's bar and of each item on the Saved and History pages: an outline star, filled once the passage is saved. Hovering it shows its name in the white tooltip card." } } },
  args: { label: 'Save "Genesis 1"', saved: false },
  decorators: [(Story) => <div style={{ padding: "0 80px 70px" }}><Story /></div>],
} satisfies Meta<typeof SaveTextButton>;
export default meta;
type Story = StoryObj<typeof meta>;

export const NotSaved: Story = {
  play: async ({ canvasElement }) => {
    const button = within(canvasElement).getByRole("button", { name: 'Save "Genesis 1"', pressed: false });
    await expect(button.querySelector("img")).toHaveAttribute("src", "/icons/lucide_star.svg");
  },
};
export const Saved: Story = {
  args: { label: 'Remove "Genesis 1"', saved: true },
  play: async ({ canvasElement }) => {
    const button = within(canvasElement).getByRole("button", { name: 'Remove "Genesis 1"', pressed: true });
    const star = button.querySelector("img")!;
    await expect(star).toHaveAttribute("src", "/icons/lucide_star_filled.svg");
    // the image is served and 18px, as the bar draws it
    await waitFor(() => expect(star.naturalWidth).toBeGreaterThan(0));
    await expect(Math.round(star.getBoundingClientRect().width)).toBe(18);
  },
};
