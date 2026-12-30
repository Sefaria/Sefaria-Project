import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { VirtualKeyboard } from "./VirtualKeyboard";

const setup = () => {
  const onType = vi.fn();
  const onControl = vi.fn();
  render(<VirtualKeyboard onType={onType} onControl={onControl} />);
  // A key keeps its button when its face changes, so these are found once, by their plain faces.
  return {
    onType,
    onControl,
    shin: screen.getByRole("button", { name: "ש" }),
    dalet: screen.getByRole("button", { name: "ד" }),
  };
};
const typed = (onType: ReturnType<typeof vi.fn>) => onType.mock.calls.map(([text]) => text);

// @feature SRC-017
describe("VirtualKeyboard", () => {
  it("Shift applies to one key only", async () => {
    const { onType, onControl, shin } = setup();
    const shifts = screen.getAllByRole("button", { name: "Shift" });
    await userEvent.click(shifts[0]!);
    for (const shift of shifts) expect(shift).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(shin);
    for (const shift of shifts) expect(shift).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(shin);
    expect(typed(onType)).toEqual(["A", "ש"]);
    expect(onControl).not.toHaveBeenCalled();
  });

  it("Caps stays on until it is pressed again", async () => {
    const { onType, onControl, shin, dalet } = setup();
    const caps = screen.getByRole("button", { name: "Caps" });
    await userEvent.click(caps);
    await userEvent.click(shin);
    await userEvent.click(dalet);
    expect(typed(onType)).toEqual(["A", "S"]);
    expect(caps).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(caps);
    expect(caps).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(shin);
    expect(typed(onType)).toEqual(["A", "S", "ש"]);
    expect(onControl).not.toHaveBeenCalled();
  });
});
