import type { Meta, StoryObj } from "@storybook/react-vite";
import { Icon, ICON_NAMES } from "./Icon";

const meta = {
  title: "Primitives/Icon",
  component: Icon,
  tags: ["autodocs"],
  args: { name: "search" },
  argTypes: { name: { options: ICON_NAMES, control: "select" } },
  parameters: { docs: { description: { component: "The design system's icons, at its three sizes and in its icon colours (muted unless a design says otherwise). Decorative by default; pass `label` to make one meaningful. Find an icon by meaning in the design system's icons.json and import its file in Icon.tsx; never inline SVG in features." } } },
} satisfies Meta<typeof Icon>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Single: Story = {};
export const Labelled: Story = { args: { label: "Search" } };
export const Sizes: Story = { render: () => <><Icon name="star" size="small" /> <Icon name="star" /> <Icon name="star" size="large" /></> };
export const Gallery: Story = {
  render: () => (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(96px, 1fr))", gap: 16, width: 520 }}>
      {ICON_NAMES.map((n) => (
        <div key={n} style={{ display: "grid", justifyItems: "center", gap: 6, fontSize: 12 }}>
          <Icon name={n} size="large" />
          {n}
        </div>
      ))}
    </div>
  ),
};
