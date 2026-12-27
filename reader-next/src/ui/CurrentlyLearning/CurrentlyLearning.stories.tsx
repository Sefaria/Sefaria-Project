// @feature USL-014 @feature USL-016
import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { expect, userEvent, within } from "storybook/test";
import type { RecentBooks } from "~/lib/user/recent-books";
import { HistoryDropdown, HistoryListBody } from "./HistoryList";
import { HomeSection } from "./HomeSection";
import { WelcomeBackCard } from "./Prompts";
import { HistoryIconButton } from "./parts";

const day = 24 * 60 * 60;
const now = Math.floor(Date.now() / 1000);
const BOOKS: RecentBooks = {
  total: 12,
  items: [
    { book: "Genesis", title: { en: "Genesis", he: "בראשית" }, category: "Tanakh", ref: "Genesis 6:3", he_ref: "בראשית ו׳:ג׳", time_stamp: now },
    { book: "Berakhot", title: { en: "Berakhot", he: "ברכות" }, category: "Talmud", ref: "Berakhot 2a:4", he_ref: "ברכות ב׳ א:ד׳", time_stamp: now - 3 * day },
    { book: "Zohar", title: { en: "Zohar", he: "זוהר" }, category: "Kabbalah", ref: "Zohar, Bereshit 102:448", he_ref: "זוהר, בראשית ק״ב:תמ״ח", time_stamp: now - 40 * day },
    { book: "Mishneh Torah, Repentance", title: { en: "Mishneh Torah, Repentance", he: "משנה תורה, הלכות תשובה" }, category: "Halakhah", ref: "Mishneh Torah, Repentance 3:4", he_ref: "משנה תורה, הלכות תשובה ג׳:ד׳", time_stamp: now - 60 * day },
  ],
};
const ONE: RecentBooks = { total: 1, items: BOOKS.items.slice(0, 1) };

const meta = {
  title: "Features/Currently Learning",
  component: HomeSection,
  parameters: { docs: { description: { component: "The reader's last texts: the library home's section, the history icon's list and the prompts that hang from the icon. Atlas: USL-014, USL-016." } } },
  args: { books: BOOKS, signedIn: true, next: "/texts" },
} satisfies Meta<typeof HomeSection>;
export default meta;
type Story = StoryObj<typeof meta>;

export const Home: Story = {
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await expect(canvas.getByRole("heading", { level: 2 })).toBeVisible();
    await expect(canvas.getAllByRole("listitem")).toHaveLength(3);
    await expect(canvasElement.querySelector('a[href="/history"]')).toHaveTextContent("(12)");
  },
};
export const HomeHebrew: Story = { globals: { interfaceLang: "hebrew" } };
export const HomeOneText: Story = { args: { books: ONE } };
export const HomeSignedOut: Story = {
  args: { books: ONE, signedIn: false },
  play: async ({ canvasElement }) => {
    await expect(canvasElement.querySelector('a[data-signup-source="currently_learning_home"]')).toHaveAttribute("href", expect.stringContaining("/register"));
    await expect(canvasElement.querySelector('a[href="/history"]')).toBeNull();
  },
};
export const HomePhone: Story = { args: { phone: true }, globals: { viewport: { value: "mobile1" } }, decorators: [(Story) => <div style={{ padding: "0 16px" }}><Story /></div>] };

const Panel = ({ children }: { children: React.ReactNode }) => <div style={{ width: 448 }}>{children}</div>;
const list = { onRetry: () => undefined, signedIn: true, historyOn: true, next: "/texts" };

export const List: Story = { render: () => <Panel><HistoryListBody {...list} books={BOOKS} /></Panel> };
export const ListEmpty: Story = { render: () => <Panel><HistoryListBody {...list} books={{ items: [], total: 0 }} /></Panel> };
export const ListSignedOut: Story = { render: () => <Panel><HistoryListBody {...list} signedIn={false} books={ONE} /></Panel> };
export const ListHistoryOff: Story = { render: () => <Panel><HistoryListBody {...list} historyOn={false} /></Panel> };
export const ListLoadFailed: Story = { render: () => <Panel><HistoryListBody {...list} failed /></Panel> };

function Menu() {
  const [open, setOpen] = useState(false);
  return (
    <div style={{ display: "flex", justifyContent: "flex-end", minHeight: 420 }}>
      <HistoryDropdown open={open} onOpenChange={setOpen}>
        <HistoryListBody {...list} books={BOOKS} />
      </HistoryDropdown>
    </div>
  );
}
export const Dropdown: Story = {
  render: () => <Menu />,
  play: async ({ canvasElement }) => {
    const canvas = within(canvasElement);
    await userEvent.click(canvas.getByTestId("history-menu"));
    await expect(canvas.getByRole("dialog")).toBeVisible();
    // five texts at most, then All history
    await expect(within(canvas.getByRole("dialog")).getAllByRole("listitem")).toHaveLength(4);
  },
};

export const WelcomeBack: Story = {
  render: () => (
    <div style={{ display: "flex", justifyContent: "flex-end", minHeight: 320 }}>
      <HistoryIconButton open={false} place="site" active />
      <WelcomeBackCard place={BOOKS.items[0]!} signedIn next="/Genesis.1" onGo={() => undefined} onClose={() => undefined} />
    </div>
  ),
  play: async ({ canvasElement }) => {
    const card = await within(canvasElement.ownerDocument.body).findByTestId("cl-prompt-welcome_back");
    await expect(within(card).getByTestId("cl-take-me-there")).toBeVisible();
  },
};
