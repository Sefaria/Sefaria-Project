import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { MySiddurMenuNote } from "./MySiddurMenuNote";

function setup(lang: "english" | "hebrew" = "english") {
  const onDone = vi.fn();
  const exitRef = { current: null as string | null };
  render(
    <InterfaceLangProvider lang={lang}>
      <div>
        <button type="button" aria-controls="mobile-nav">Menu</button>
        <MySiddurMenuNote onDone={onDone} exitRef={exitRef} />
      </div>
    </InterfaceLangProvider>,
  );
  return { onDone, exitRef };
}
afterEach(() => vi.useRealTimers());

// @feature SHL-101
describe("MySiddurMenuNote", () => {
  it("says the siddur is saved and names the menu item, as a status", () => {
    setup();
    const note = screen.getByRole("status");
    expect(note).toHaveTextContent("Your siddur is saved");
    expect(note).toHaveTextContent("Tap My Siddur in the menu to get back to your nusach anytime.");
  });
  it("in Hebrew, right to left, the name where the Hebrew sentence puts it", () => {
    setup("hebrew");
    const note = screen.getByRole("status");
    expect(note).toHaveAttribute("dir", "rtl");
    expect(note).toHaveTextContent("הסידור שלך נשמר");
    expect(note).toHaveTextContent("לחיצה על הסידור שלי בתפריט תחזיר אותך בדיוק לנוסח שלך.");
    expect(screen.getByRole("button", { name: "סגירה" })).toBeInTheDocument();
  });
  it("closed with the ×", async () => {
    const { onDone, exitRef } = setup();
    await userEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(exitRef.current).toBe("close_button");
  });
  it("closed by tapping the menu button it hangs from", async () => {
    const { onDone, exitRef } = setup();
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(exitRef.current).toBe("menu_opened");
  });
  it("closes by itself: fades after eight seconds, and is gone when the fade ends", () => {
    vi.useFakeTimers();
    const { onDone, exitRef } = setup();
    const note = screen.getByRole("status");
    act(() => void vi.advanceTimersByTime(7999));
    expect(note).not.toHaveAttribute("data-fading");
    act(() => void vi.advanceTimersByTime(1));
    expect(note).toHaveAttribute("data-fading", "true");
    expect(onDone).not.toHaveBeenCalled();
    fireEvent.animationEnd(note);
    expect(onDone).toHaveBeenCalledTimes(1);
    expect(exitRef.current).toBe("timed_out");
  });
  it("touching it holds it, and brings it back mid-fade", () => {
    vi.useFakeTimers();
    const { onDone } = setup();
    const note = screen.getByRole("status");
    act(() => void vi.advanceTimersByTime(8000));
    fireEvent.mouseEnter(note);
    expect(note).not.toHaveAttribute("data-fading");
    act(() => void vi.advanceTimersByTime(60_000));
    expect(note).not.toHaveAttribute("data-fading");
    fireEvent.mouseLeave(note);
    act(() => void vi.advanceTimersByTime(8000));
    expect(note).toHaveAttribute("data-fading", "true");
    expect(onDone).not.toHaveBeenCalled();
  });
});
