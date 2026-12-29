// @feature USL-008 @feature USL-003 @feature USL-004
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { NoteListing, NotesList, TextPassageItem, UserHistoryList, UserHistoryPage } from "./UserHistoryPage";

const hrefs = { saved: "/saved", history: "/history", notes: "/texts/notes" };

describe("UserHistoryPage (the old UserHistoryPanel)", () => {
  it("shows the three tabs, the current one marked", () => {
    render(<UserHistoryPage tab="history" hrefs={hrefs}><p>list</p></UserHistoryPage>);
    expect(screen.getByRole("link", { name: "Saved" })).toHaveAttribute("href", "/saved");
    expect(screen.getByRole("link", { name: "Notes" })).toHaveAttribute("href", "/texts/notes");
    expect(screen.getByRole("link", { name: "History" })).toHaveAttribute("aria-current", "page");
  });
  it("the old empty and disabled messages", () => {
    const { rerender } = render(<UserHistoryList tab="saved" items={[]} settingsHref="/settings/account" />);
    expect(screen.getByText("Click the star icon on texts or sheets to save them here.")).toBeInTheDocument();
    rerender(<UserHistoryList tab="history" items={[]} settingsHref="/settings/account" />);
    expect(screen.getByText("Texts and sheets that you read will be available for you to see here.")).toBeInTheDocument();
    rerender(<UserHistoryList tab="history" items={undefined} disabled settingsHref="/settings/account" />);
    expect(screen.getByRole("link", { name: "account settings" })).toHaveAttribute("href", "/settings/account");
  });
  it("a text: its citation and text link to it, with the time since", () => {
    render(<TextPassageItem href="/Genesis.1.1" citation={{ en: "Genesis 1:1", he: "בראשית א:א" }} text={{ en: "In the beginning", he: "בראשית" }} color="red" timeStamp="5m" />);
    expect(screen.getByRole("link", { name: "Genesis 1:1" })).toHaveAttribute("href", "/Genesis.1.1");
    expect(screen.getByText("5m")).toBeInTheDocument();
    expect(screen.getByText("In the beginning")).toBeInTheDocument();
  });
  it("an item's Save button sits between the title and the time stamp (the old SaveLine)", () => {
    const { container } = render(<TextPassageItem href="/Genesis.1.1" citation={{ en: "Genesis 1:1" }} text={{ en: "x" }} color="red" timeStamp="5m" save={<button type="button">Remove</button>} />);
    const line = [...container.querySelector("article > div")!.children].map((c) => c.textContent);
    expect(line).toEqual(["Genesis 1:1", "Remove", "5m"]);
  });
  it("a note: the citation, the text with links, delete; none yet is the old message", async () => {
    const onDelete = vi.fn();
    const { rerender } = render(<NotesList notes={[<NoteListing key="1" citation="Genesis 1:3" href="/Genesis.1.3?with=Notes" text={"see https://example.com"} onDelete={onDelete} />]} />);
    expect(screen.getByRole("link", { name: "Genesis 1:3" })).toHaveAttribute("href", "/Genesis.1.3?with=Notes");
    expect(screen.getByRole("link", { name: "https://example.com" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Delete note" }));
    expect(onDelete).toHaveBeenCalled();
    rerender(<NotesList notes={[]} />);
    expect(screen.getByText("You haven't written any notes yet.")).toBeInTheDocument();
  });
  // @feature USL-011
  it("Hebrew interface: the saved page's empty message names the star", () => {
    render(<InterfaceLangProvider lang="hebrew"><UserHistoryList tab="saved" items={[]} settingsHref="/settings/account" /></InterfaceLangProvider>);
    expect(screen.getByText("לחיצה על סמל הכוכב בתוך מקורות או דפי מקורות תשמור אותם כאן.")).toBeInTheDocument();
  });
  it("Saved, History and Notes say they are empty in the same paragraph style; the disabled-history message keeps its own", () => {
    const cls = (text: RegExp) => screen.getByText(text).closest("p")!.className;
    const { rerender } = render(<UserHistoryList tab="saved" items={[]} settingsHref="/settings/account" />);
    const empty = cls(/Click the star icon/);
    rerender(<UserHistoryList tab="history" items={[]} settingsHref="/settings/account" />);
    expect(cls(/Texts and sheets that you read/)).toBe(empty);
    rerender(<NotesList notes={[]} />);
    expect(cls(/any notes yet/)).toBe(empty);
    rerender(<UserHistoryList tab="history" items={undefined} disabled settingsHref="/settings/account" />);
    expect(cls(/Reading history is currently disabled/)).not.toBe(empty);
  });
});
