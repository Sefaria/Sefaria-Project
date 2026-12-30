// @feature VER-005 @feature TXD-064
import type { Meta, StoryObj } from "@storybook/react-vite";
import { expect, fn, within } from "storybook/test";
import { PanelHeader } from "./PanelHeader";
import { VersionLine } from "./VersionLine";

const meta = {
  title: "Reader/PanelHeader/VersionLine",
  component: VersionLine,
  tags: ["autodocs"],
  parameters: { docs: { description: { component: "The line under a text panel's title: the translation's name, cut with an ellipsis, and \"Change translation\" (\"Change\" in a narrow panel or on a phone)." } } },
  args: { version: "The Contemporary Torah, JPS, 2006", change: { onClick: fn(), book: "Genesis", versionTitle: "The Contemporary Torah, Jewish Publication Society, 2006", category: "Tanakh" } },
  render: (args) => <PanelHeader title="Genesis 1" category="Tanakh" subtitle={<VersionLine {...args} />} start={null} end={null} />,
} satisfies Meta<typeof VersionLine>;
export default meta;
type Story = StoryObj<typeof meta>;

const visible = (el: HTMLElement) => [...el.querySelectorAll("button span")].filter((s) => getComputedStyle(s).display !== "none")[0]!.textContent;

export const Default: Story = {};
export const NarrowPanel: Story = {
  decorators: [(S) => <div style={{ width: 420 }}><S /></div>],
  play: async ({ canvasElement }) => {
    const button = within(canvasElement).getByRole("button");
    await expect(["Change", "החלפה"]).toContain(visible(canvasElement));
    await expect(["Change translation", "החלפת תרגום"]).toContain(button.getAttribute("aria-label"));
  },
};
export const Attributed: Story = { args: { attribution: { text: "The William Davidson Talmud", lang: "en" }, version: "(Koren - Steinsaltz)" } };
export const LongName: Story = {
  args: { version: "H. Norman Strickman and Arthur M. Silver. Menorah Pub., 1988-2004, a very long version name" },
  decorators: [(S) => <div style={{ width: 420 }}><S /></div>],
  play: async ({ canvasElement }) => {
    // the name gives way, never the link, and the bar stays 60px
    const row = canvasElement.querySelector<HTMLElement>("[data-version-line]")!.getBoundingClientRect();
    const button = within(canvasElement).getByRole("button").getBoundingClientRect();
    await expect(button.right).toBeLessThanOrEqual(row.right + 0.5);
    await expect(button.left).toBeGreaterThanOrEqual(row.left - 0.5);
    await expect(Math.round(canvasElement.querySelector("header")!.getBoundingClientRect().height)).toBe(60);
  },
};
export const OneTranslation: Story = { args: { change: undefined } };
