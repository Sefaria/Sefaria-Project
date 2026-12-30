import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { SIGNUP_KINDS, SIGNUP_CONTENT } from "~/lib/auth/signup-content";
import { SignUpModal } from "./SignUpModal";

const base = { onClose: () => {}, next: "/Genesis.1.1?with=all" };

// @feature GUI-004
describe("SignUpModal", () => {
  it("Notes: the words the live site shows, and Sign Up / Sign in with the current address as next", () => {
    render(<SignUpModal {...base} kind="notes" />);
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("Don’t lose that thought!");
    expect(dialog).toHaveTextContent("Create a free account to do more on Sefaria");
    for (const b of ["Take notes on this text", "Build & create source sheets", "Connect with other users", "Get updates on new features"]) expect(dialog).toHaveTextContent(b);
    expect(screen.getByRole("link", { name: "Sign Up" })).toHaveAttribute("href", "/register?next=%2FGenesis.1.1%3Fwith%3Dall");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login?next=%2FGenesis.1.1%3Fwith%3Dall");
    expect(screen.getByRole("link", { name: "Sign Up" })).toHaveAttribute("data-signup-source", "signup_modal_notes");
  });
  it("Add to Sheet words", () => {
    render(<SignUpModal {...base} kind="add-to-sheet" />);
    expect(screen.getByRole("dialog")).toHaveTextContent("Want to make your own source sheet?");
  });
  // @feature USL-011
  it("Save: \"Want to save this?\", saving passages and sheets, and the texts being learned; the other kinds keep \"Save texts\"", () => {
    render(<SignUpModal {...base} kind="save" />);
    const dialog = screen.getByRole("dialog");
    expect(screen.getByRole("heading", { name: "Want to save this?" })).toBeInTheDocument();
    for (const b of ["Save passages and source sheets", "Take notes", "View the texts you are currently learning", "Build & share source sheets"]) expect(dialog).toHaveTextContent(b);
    expect(SIGNUP_CONTENT.save.bullets.map((b) => b.icon)).toEqual(["star", "square-pen", "rotate-ccw-clock", "file-plus"]);
    expect(SIGNUP_CONTENT.save).toMatchObject({ h2: { he: "רוצים לשמור את זה?" }, bullets: [{ text: { he: "שמרו קטעים ודפי מקורות" } }, {}, { text: { he: "צפייה בטקסטים שבלימוד כעת" } }, {}] });
    expect(SIGNUP_CONTENT["view-history"].bullets.map((b) => b.text.en)).toEqual(expect.arrayContaining(["Save texts", "View your reading history"]));
    expect(SIGNUP_CONTENT.default.bullets[0]!.text.en).toBe("Save texts");
  });
  it("closes with the close button", async () => {
    const onClose = vi.fn();
    render(<SignUpModal {...base} kind="notes" onClose={onClose} />);
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(onClose).toHaveBeenCalled();
  });
  it("is not there with no kind", () => {
    render(<SignUpModal {...base} />);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
  it("Hebrew interface", () => {
    render(<InterfaceLangProvider lang="hebrew"><SignUpModal {...base} kind="notes" /></InterfaceLangProvider>);
    expect(screen.getByRole("dialog")).toHaveTextContent("אל תשכחו את המחשבה שעלתה בכם!");
    expect(screen.getByRole("link", { name: "להרשמה" })).toBeInTheDocument();
  });
  it("every kind has words in both languages", () => {
    for (const k of SIGNUP_KINDS) {
      const c = SIGNUP_CONTENT[k];
      expect(c.h2.en && c.h2.he).toBeTruthy();
      expect(c.bullets.length).toBeGreaterThan(2);
    }
  });
});
