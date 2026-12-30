// @feature VER-005 @feature TXD-064
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { VersionLine } from "./VersionLine";

const change = { onClick: vi.fn(), book: "Genesis", versionTitle: "The JPS Tanakh", category: "Tanakh" };
const cutOff = (cut: boolean) => {
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(cut ? 300 : 100);
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(100);
};
afterEach(() => vi.restoreAllMocks());

describe("VersionLine", () => {
  it("names the version, and offers the change under its full name whatever width it is", async () => {
    render(<VersionLine version="JPS, 1985" change={change} />);
    expect(screen.getByText("JPS, 1985")).toHaveAttribute("lang", "en");
    await userEvent.click(screen.getByRole("button", { name: "Change translation" }));
    expect(change.onClick).toHaveBeenCalledTimes(1);
  });

  it("has no link where there is nothing to change to", () => {
    render(<VersionLine version="JPS, 1985" />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("speaks Hebrew in the Hebrew interface", () => {
    render(<InterfaceLangProvider lang="hebrew"><VersionLine version="JPS" change={change} /></InterfaceLangProvider>);
    expect(screen.getByRole("button", { name: "החלפת תרגום" })).toHaveTextContent("החלפה");
  });

  it("a cut-off name shows whole under a mouse; Escape hides it without reaching the panel", () => {
    cutOff(true);
    const onKeyDown = vi.fn();
    render(<div onKeyDown={onKeyDown}><VersionLine attribution={{ text: "The William Davidson Talmud", lang: "en" }} version="(Koren)" change={change} /></div>);
    const box = screen.getByText("(Koren)").closest("[class*=tipBox]")!;
    fireEvent.pointerEnter(box, { pointerType: "mouse" });
    expect(box).toHaveAttribute("data-tooltip", "The William Davidson Talmud (Koren)");
    fireEvent.keyDown(screen.getByRole("button"), { key: "Escape" });
    expect(box).not.toHaveAttribute("data-tooltip");
    expect(onKeyDown).not.toHaveBeenCalled();
  });

  it("no card for a name that fits, nor on touch", () => {
    cutOff(false);
    const { unmount } = render(<VersionLine version="JPS" />);
    fireEvent.pointerEnter(screen.getByText("JPS").closest("[class*=tipBox]")!, { pointerType: "mouse" });
    expect(document.querySelector("[data-tooltip]")).toBeNull();
    unmount();
    cutOff(true);
    render(<VersionLine version="JPS" />);
    fireEvent.pointerEnter(screen.getByText("JPS").closest("[class*=tipBox]")!, { pointerType: "touch" });
    expect(document.querySelector("[data-tooltip]")).toBeNull();
  });

  it("reports the link as shown once a book", () => {
    const seen = vi.fn();
    document.addEventListener("scrollIntoView", seen);
    const shown = () => screen.getByRole("button").dispatchEvent(new CustomEvent("scrollIntoView", { bubbles: true }));
    const { rerender } = render(<VersionLine version="JPS" change={{ ...change, book: "Exodus" }} />);
    shown(); shown();
    expect(seen).toHaveBeenCalledTimes(1);
    rerender(<VersionLine version="JPS" change={{ ...change, book: "Leviticus" }} />);
    shown();
    expect(seen).toHaveBeenCalledTimes(2);
    document.removeEventListener("scrollIntoView", seen);
  });
});
