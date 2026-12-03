import type { Meta, StoryObj } from "@storybook/react-vite";
import { ExperimentFeedback } from "./ExperimentFeedback";

// @feature SHL-098
const meta: Meta<typeof ExperimentFeedback> = {
  title: "UI/ExperimentFeedback",
  component: ExperimentFeedback,
  args: { mode: "feedback", title: "Reading time", onSubmit: () => {}, onCancel: () => {}, onSkip: () => {} },
};
export default meta;
type Story = StoryObj<typeof ExperimentFeedback>;

export const Feedback: Story = {};
export const ExitPrompt: Story = { args: { mode: "exit" } };
export const Sending: Story = { args: { sending: true } };
export const Failed: Story = { args: { error: true } };
export const Sent: Story = { args: { sent: true } };
