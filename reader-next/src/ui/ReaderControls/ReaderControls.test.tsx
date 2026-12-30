// @feature USL-011 @feature SHL-074
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DisplayOptionsButton, SaveTextButton } from "./ReaderControls";

describe("SaveTextButton", () => {
  it("is an outline star that is filled once the passage is saved, with its name as the tooltip", () => {
    const { rerender } = render(<SaveTextButton label={'Save "Genesis 1"'} saved={false} />);
    const button = screen.getByRole("button", { name: 'Save "Genesis 1"' });
    expect(button).toHaveAttribute("aria-pressed", "false");
    expect(button.querySelector("[data-icon=star]")).toHaveAttribute("fill", "none");
    expect(button).toHaveAttribute("data-tooltip", 'Save "Genesis 1"');
    rerender(<SaveTextButton label={'Remove "Genesis 1"'} saved />);
    expect(screen.getByRole("button", { name: 'Remove "Genesis 1"' })).toHaveAttribute("aria-pressed", "true");
    expect(button.querySelector("[data-icon=star]")).toHaveAttribute("fill", "currentColor");
  });
});

// @feature SHL-100
describe("the reader bar on a siddur's text, while My Siddur is on", () => {
  it("the display button carries the settings icon beside its letter: CSS shows one of them, by the screen's width", () => {
    render(<DisplayOptionsButton label="Preferences" siddur />);
    const button = screen.getByRole("button", { name: "Preferences" });
    expect(button).toHaveAttribute("data-siddur", "true");
    expect(button.querySelector("[data-icon=letter-a]")).not.toBeNull();
    expect(screen.getByTestId("my-siddur-settings-icon")).toHaveAttribute("aria-hidden", "true");
  });
  it("the star is marked to be hidden on a phone, keeping its place", () => {
    render(<SaveTextButton label="Save" hiddenOnPhone />);
    expect(screen.getByRole("button", { name: "Save" })).toHaveAttribute("data-hidden-on-phone", "true");
  });
  it("any other text: the buttons are as they were", () => {
    render(<><DisplayOptionsButton label="Text display options" /><SaveTextButton label="Save" /></>);
    expect(screen.getByRole("button", { name: "Text display options" })).not.toHaveAttribute("data-siddur");
    expect(screen.queryByTestId("my-siddur-settings-icon")).toBeNull();
    expect(screen.getByRole("button", { name: "Save" })).not.toHaveAttribute("data-hidden-on-phone");
  });
});
