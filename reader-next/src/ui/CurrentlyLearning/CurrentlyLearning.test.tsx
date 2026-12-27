// @feature USL-014 @feature USL-016
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import type { RecentBooks } from "~/lib/user/recent-books";
import { HistoryListBody } from "./HistoryList";
import { HomeSection } from "./HomeSection";

const now = Math.floor(Date.now() / 1000);
const item = (book: string, he: string, category: string) => ({ book, title: { en: book, he }, category, ref: `${book} 6:3`, he_ref: `${he} ו׳:ג׳`, time_stamp: now });
const BOOKS: RecentBooks = { total: 25, items: [item("Genesis", "בראשית", "Tanakh"), item("Exodus", "שמות", "Tanakh"), item("Berakhot", "ברכות", "Talmud"), item("Zohar", "זוהר", "Kabbalah"), item("Kuzari", "כוזרי", "Jewish Thought"), item("Tanya", "תניא", "Chasidut")] };
const one = { total: 1, items: BOOKS.items.slice(0, 1) };

describe("the library home's Currently Learning section", () => {
  it("signed in: three cards, each a link to its place, and All history with the count", () => {
    render(<HomeSection books={BOOKS} signedIn next="/texts" />);
    const section = screen.getByTestId("currently-learning");
    expect(within(section).getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Genesis", "Exodus", "Berakhot"]);
    expect(within(section).getByRole("link", { name: "Continue learning: Genesis" })).toHaveAttribute("href", "/Genesis.6.3");
    expect(within(section).getByRole("link", { name: /All history/ })).toHaveTextContent("(20+)");
    expect(section).toHaveAttribute("data-anl-attributes", '{"state":"has_books","books_shown":3,"books_total":25}');
  });

  it("with fewer than three texts the rest is the placeholder for the next", () => {
    render(<HomeSection books={one} signedIn next="/texts" />);
    expect(screen.getByText("What you learn next will appear here.")).toBeInTheDocument();
  });

  it("signed out: only the latest text, and the invitation to sign up (coming back here)", () => {
    render(<HomeSection books={BOOKS} signedIn={false} next="/texts" />);
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(1);
    expect(screen.queryByRole("link", { name: /All history/ })).toBeNull();
    expect(screen.getByRole("link", { name: "Sign up or log in" })).toHaveAttribute("href", "/register?next=%2Ftexts");
  });

  it("nothing for a reader with no texts", () => {
    const { container } = render(<HomeSection books={{ items: [], total: 0 }} signedIn next="/texts" />);
    expect(container).toBeEmptyDOMElement();
  });

  it("Hebrew: the Hebrew titles and places", () => {
    render(<InterfaceLangProvider lang="hebrew"><HomeSection books={one} signedIn next="/texts" /></InterfaceLangProvider>);
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("בלימוד כעת");
    expect(screen.getByRole("heading", { level: 3 })).toHaveTextContent("בראשית");
    expect(screen.getByText("ו׳:ג׳")).toBeInTheDocument();
  });
});

describe("the history icon's list", () => {
  const props = { onRetry: () => undefined, signedIn: true, historyOn: true, next: "/Genesis.1" };
  it("the drop-down shows five texts, numbered for analytics as nav clicks", () => {
    render(<HistoryListBody {...props} books={BOOKS} />);
    const rows = screen.getAllByRole("listitem");
    expect(rows).toHaveLength(5);
    expect(within(rows[0]!).getByRole("link")).toHaveAttribute("data-anl-event", "nav_clicked:click");
    expect(within(rows[4]!).getByRole("link")).toHaveAttribute("data-anl-attributes", '{"position":5}');
  });

  it("reading history off: the note, linking to the account settings", () => {
    render(<HistoryListBody {...props} historyOn={false} books={BOOKS} />);
    expect(screen.getByRole("link", { name: "Turn it back on" })).toHaveAttribute("href", "/settings/account");
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  });

  it("a failed load offers to try again", () => {
    let tried = 0;
    render(<HistoryListBody {...props} failed onRetry={() => tried++} />);
    screen.getByRole("button", { name: "Try again" }).click();
    expect(tried).toBe(1);
  });

  it("signed out: the latest text, then Sign up and Log in, coming back to this page", () => {
    render(<HistoryListBody {...props} signedIn={false} books={BOOKS} />);
    expect(screen.getAllByRole("listitem")).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Sign up" })).toHaveAttribute("href", "/register?next=%2FGenesis.1");
    expect(screen.getByRole("link", { name: "Log in" })).toHaveAttribute("data-signup-source", "currently_learning_history_menu");
  });

  it("no texts yet: says where they will appear", () => {
    render(<HistoryListBody {...props} books={{ items: [], total: 0 }} />);
    expect(screen.getByText(/Texts you learn will appear here/)).toBeInTheDocument();
  });
});
