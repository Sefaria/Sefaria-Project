import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useRef, useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { KeyboardLauncher } from "./KeyboardLauncher";

function Harness({ initial }: { initial: string }) {
  const ref = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(initial);
  return (
    <>
      <input ref={ref} aria-label="Search" value={value} onChange={(e) => setValue(e.target.value)} />
      <KeyboardLauncher inputRef={ref} value={value} onChange={setValue} onEnter={vi.fn()} focused />
      <button type="button">Outside</button>
    </>
  );
}

/** Renders the box holding `initial`, selects from `start` to `end` in it and opens the keyboard. */
const setup = async (initial: string, start: number, end: number) => {
  render(<Harness initial={initial} />);
  const box = screen.getByRole<HTMLInputElement>("textbox", { name: "Search" });
  box.focus();
  box.setSelectionRange(start, end);
  const launcher = screen.getByRole("button", { name: "Hebrew keyboard" });
  await userEvent.click(launcher);
  return { box, launcher };
};
const press = (name: string) => userEvent.click(screen.getByRole("button", { name }));
const keyboard = () => screen.queryByRole("group", { name: "Hebrew keyboard" });
const selection = (box: HTMLInputElement) => [box.selectionStart, box.selectionEnd];

// @feature SRC-017
describe("KeyboardLauncher", () => {
  it("a key types at the caret", async () => {
    const { box } = await setup("שלום", 2, 2);
    await press("ב");
    expect(box).toHaveValue("שלבום");
    expect(selection(box)).toEqual([3, 3]);
  });

  it("a key replaces a selection", async () => {
    const { box } = await setup("שלום", 1, 3);
    await press("ב");
    expect(box).toHaveValue("שבם");
    expect(selection(box)).toEqual([2, 2]);
  });

  it("Backspace removes the letter before the caret", async () => {
    const { box } = await setup("שלום", 2, 2);
    await press("Bksp");
    expect(box).toHaveValue("שום");
    expect(selection(box)).toEqual([1, 1]);
  });

  it("Backspace at the start leaves the text as it is", async () => {
    const { box } = await setup("שלום", 0, 0);
    await press("Bksp");
    expect(box).toHaveValue("שלום");
    expect(selection(box)).toEqual([0, 0]);
  });

  it("Escape closes the keyboard", async () => {
    const { launcher } = await setup("", 0, 0);
    expect(keyboard()).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(keyboard()).toBeNull();
    expect(launcher).toHaveAttribute("aria-expanded", "false");
  });

  it("a click outside closes the keyboard; a click in the box or on a key does not", async () => {
    const { box } = await setup("", 0, 0);
    await userEvent.click(box);
    expect(keyboard()).toBeInTheDocument();
    await press("ב");
    expect(keyboard()).toBeInTheDocument();
    await press("Outside");
    expect(keyboard()).toBeNull();
  });
});
