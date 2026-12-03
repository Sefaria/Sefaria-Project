import type { Meta, StoryObj } from "@storybook/react-vite";
import { ExperimentCard, ExperimentStatsLine, VoteButton } from "./ExperimentCard";
import { Button } from "~/ui/Button/Button";

// @feature SHL-098
// @feature SHL-099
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

const voteActions = (voted: boolean, count: number | null, extra?: { disabled?: boolean; pending?: boolean; hint?: string }) => (
  <>
    <VoteButton voted={voted} count={count} onToggle={() => undefined} {...extra} />
    <Button variant="primary">Try it</Button>
  </>
);
export const Leaderboard: Story = {
  args: { rank: 2, stats: <ExperimentStatsLine tried={1240} cameBackShare={0.25} votes={86} />, actions: voteActions(false, 86) },
};
export const Voted: Story = { args: { rank: 1, stats: <ExperimentStatsLine tried={1240} cameBackShare={0.25} votes={87} />, actions: voteActions(true, 87) } };
export const SmallCountsHidden: Story = { args: { isNew: true, stats: <ExperimentStatsLine tried={42} cameBackShare={null} votes={null} />, actions: voteActions(false, null) } };
export const AllCountsHidden: Story = { args: { stats: <ExperimentStatsLine tried={null} cameBackShare={null} votes={null} />, actions: voteActions(false, null) } };
export const StaffRatings: Story = {
  args: { rank: 2, stats: <ExperimentStatsLine tried={1240} cameBackShare={0.25} votes={86} up={14} down={3} />, actions: voteActions(false, 86) },
};
export const VoteNeedsTry: Story = { args: { actions: voteActions(false, 12, { disabled: true, hint: "Try it to vote" }) } };
export const VotePending: Story = { args: { actions: voteActions(false, 12, { pending: true }) } };
export const LeaderboardPhone: Story = { ...Leaderboard, parameters: { viewport: { defaultViewport: "mobile" } } };
