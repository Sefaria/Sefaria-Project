import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DEFAULT_SETTINGS, displayMenuAvailability } from "~/lib/reader/settings";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { DisplaySettingsMenu } from "./DisplaySettingsMenu";

const NAMES = [
  { role: "button", english: "Smaller text", hebrew: "הקטן גופן" },
  { role: "button", english: "Larger text", hebrew: "הגדל גופן" },
  { role: "region", english: "Font size", hebrew: "גודל גופן" },
  { role: "region", english: "Layout", hebrew: "פריסה" },
  { role: "radio", english: "Source", hebrew: "מקור" },
  { role: "radio", english: "Translation", hebrew: "תרגום" },
] as const;

function setup(lang: "english" | "hebrew") {
  const availability = displayMenuAvailability({ settings: DEFAULT_SETTINGS, showsSource: true, primaryCategory: "Tanakh", book: "Genesis", hebrewSample: "בְּרֵאשִׁ֖ית" });
  render(
    <InterfaceLangProvider lang={lang}>
      <DisplaySettingsMenu settings={DEFAULT_SETTINGS} availability={availability} layoutKey="layoutTanakh" onChange={() => {}} />
    </InterfaceLangProvider>,
  );
}

// @feature TXD-036 @feature TXD-041
describe("DisplaySettingsMenu: screen reader names", () => {
  it.each(NAMES)("English interface: the $role is named $english", ({ role, english }) => {
    setup("english");
    expect(screen.getByRole(role, { name: english })).toBeInTheDocument();
  });
  it.each(NAMES)("Hebrew interface: the $role is named $hebrew, not $english", ({ role, english, hebrew }) => {
    setup("hebrew");
    expect(screen.queryByRole(role, { name: hebrew })).toBeInTheDocument();
    expect(screen.queryByRole(role, { name: english })).toBeNull();
  });
});
