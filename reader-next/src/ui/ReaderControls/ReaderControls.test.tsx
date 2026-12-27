import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DisplayOptionsButton, SaveTextButton } from "./ReaderControls";

// @feature SHL-100
describe("the reader bar on a siddur's text, while My Siddur is on", () => {
  it("the display button carries the settings icon beside its letter: CSS shows one of them, by the screen's width", () => {
    render(<DisplayOptionsButton label="Preferences" siddur />);
    const button = screen.getByRole("button", { name: "Preferences" });
    expect(button).toHaveAttribute("data-siddur", "true");
    expect(button.querySelector("img")).not.toBeNull();
    expect(screen.getByTestId("my-siddur-settings-icon")).toHaveAttribute("aria-hidden", "true");
  });
  it("the bookmark is marked to be hidden on a phone, keeping its place", () => {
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
