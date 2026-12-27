// @feature USL-011 @feature SHL-074
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SaveTextButton } from "./ReaderControls";

describe("SaveTextButton", () => {
  it("is an outline star that is filled once the passage is saved, with its name as the tooltip", () => {
    const { rerender } = render(<SaveTextButton label={'Save "Genesis 1"'} saved={false} />);
    const button = screen.getByRole("button", { name: 'Save "Genesis 1"' });
    expect(button).toHaveAttribute("aria-pressed", "false");
    expect(button.querySelector("img")).toHaveAttribute("src", "/icons/lucide_star.svg");
    expect(button).toHaveAttribute("data-tooltip", 'Save "Genesis 1"');
    rerender(<SaveTextButton label={'Remove "Genesis 1"'} saved />);
    expect(screen.getByRole("button", { name: 'Remove "Genesis 1"' })).toHaveAttribute("aria-pressed", "true");
    expect(button.querySelector("img")).toHaveAttribute("src", "/icons/lucide_star_filled.svg");
  });
});
