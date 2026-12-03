import type { Meta, StoryObj } from "@storybook/react-vite";
import { ExperimentCard } from "./ExperimentCard";
import { Button } from "~/ui/Button/Button";

// @feature SHL-098
const meta: Meta<typeof ExperimentCard> = {
  title: "UI/ExperimentCard",
  component: ExperimentCard,
  decorators: [(S) => <ol style={{ padding: 0, maxWidth: 720 }}><S /></ol>],
  args: {
    title: { en: "Reading time", he: "זמן קריאה" },
    pitch: { en: "How long the section you are reading takes, in the source and in translation.", he: "כמה זמן לוקח לקרוא את הפרק, במקור ובתרגום." },
    ownerName: "Sefaria Labs",
    actions: <Button variant="primary">Try it</Button>,
  },
};
export default meta;
type Story = StoryObj<typeof ExperimentCard>;

export const Default: Story = {};
export const NewAndRanked: Story = { args: { rank: 1, isNew: true } };
export const Active: Story = { args: { active: true, actions: <Button variant="primary">Exit</Button> } };
export const NeedsAccount: Story = { args: { note: "Sign in to try this one: it saves your work." } };
export const Phone: Story = { parameters: { viewport: { defaultViewport: "mobile" } } };
