import type { Meta, StoryObj } from "@storybook/react-vite";
import { EmailConfirmedPage, EmailLinkPage } from "./link-pages";

// @feature ACC-021
const meta = {
  title: "Settings/EmailLinkPages",
  component: EmailLinkPage,
  parameters: { layout: "fullscreen", docs: { description: { component: "The pages the emailed confirmation link opens. Atlas: ACC-003." } } },
  decorators: [(Story) => <main style={{ minHeight: 600, background: "var(--sefaria-color-page)" }}><Story /></main>],
  args: { status: "expired", linkKey: "example", account: null },
} satisfies Meta<typeof EmailLinkPage>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Confirmed: Story = {
  render: () => <EmailConfirmedPage />,
  beforeEach: () => {
    const real = window.fetch;
    window.fetch = () => Promise.resolve(Response.json({ link: { status: "confirmed", account: null } }));
    return () => void (window.fetch = real);
  },
};
export const Expired: Story = {};
export const AlreadyConfirmed: Story = { args: { status: "already-confirmed" } };
export const WrongAddress: Story = { args: { status: "not-account-email" } };
export const ExpiredHebrewPhone: Story = { globals: { interfaceLang: "hebrew", viewport: { value: "mobile" } } };
