import { render, screen } from "@testing-library/react";
import library from "@sefaria/design-system/icons/icons.json";
import { FLIPPED, Icon, ICON_NAMES, STARTS_RED } from "./Icon";

const entry = (name: string) => library.find((i) => i.name === name);

describe("Icon", () => {
  it("draws the design system's file for every name", () => {
    for (const name of ICON_NAMES) {
      const { container, unmount } = render(<Icon name={name} />);
      expect(container.querySelector("svg")?.childElementCount, name).toBeGreaterThan(0);
      unmount();
    }
  });
  it("mirrors in Hebrew exactly the icons the design system marks", () => {
    expect([...FLIPPED].sort()).toEqual(ICON_NAMES.filter((n) => entry(n)?.hebrew === "flip").sort());
  });
  it("starts red exactly the icons the design system marks, and every other one muted", () => {
    expect([...STARTS_RED].sort()).toEqual(ICON_NAMES.filter((n) => entry(n)?.color === "icon-error").sort());
    expect(ICON_NAMES.filter((n) => !["icon-muted", "icon-error"].includes(entry(n)?.color ?? ""))).toEqual([]);
  });
  it("is hidden from assistive tech unless it is named", () => {
    const { container } = render(<Icon name="search" />);
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    render(<Icon name="search" label="Search" />);
    expect(screen.getByRole("img", { name: "Search" })).not.toHaveAttribute("aria-hidden");
  });
  it("fills the shape when asked", () => {
    const { container } = render(<Icon name="star" filled />);
    expect(container.querySelector("svg")).toHaveAttribute("fill", "currentColor");
  });
});
