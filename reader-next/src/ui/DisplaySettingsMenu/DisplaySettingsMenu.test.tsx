import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DEFAULT_SETTINGS, displayMenuAvailability, type ReaderSettings } from "~/lib/reader/settings";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { DisplaySettingsMenu } from "./DisplaySettingsMenu";

const HE = "בְּרֵאשִׁ֖ית";
function setup(over: Partial<ReaderSettings> = {}, ctx: Partial<Parameters<typeof displayMenuAvailability>[0]> = {}, layoutKey: "layoutTanakh" | "layoutTalmud" | "layoutDefault" = "layoutTanakh", directions?: { primary?: "rtl" | "ltr"; translation?: "rtl" | "ltr" }) {
  const settings = { ...DEFAULT_SETTINGS, ...over };
  const onChange = vi.fn();
  const availability = displayMenuAvailability({ settings, showsSource: true, primaryCategory: "Tanakh", book: "Genesis", hebrewSample: HE, ...ctx });
  const { unmount } = render(<DisplaySettingsMenu settings={settings} availability={availability} layoutKey={layoutKey} onChange={onChange} directions={directions} />);
  return { onChange, unmount };
}

// @feature SHL-017 @feature TXD-041 @feature SHL-020
describe("DisplaySettingsMenu: language", () => {
  it("shows Source / Translation / Source with Translation with the current one checked", () => {
    setup({ language: "english" });
    expect(screen.getByRole("radio", { name: "Translation" })).toBeChecked();
  });
  it("changing language reports the new content language", async () => {
    const { onChange } = setup();
    await userEvent.click(screen.getByRole("radio", { name: "Source" }));
    expect(onChange).toHaveBeenCalledWith({ language: "hebrew" });
  });
});

// @feature TXD-033 @feature TXD-034
describe("DisplaySettingsMenu: layout", () => {
  it("offers stacked / side-by-side layouts when bilingual and writes biLayout", async () => {
    const { onChange } = setup({ language: "bilingual" });
    expect(screen.getByRole("radio", { name: "Show Source & Translation Stacked" })).toBeChecked();
    await userEvent.click(screen.getByRole("radio", { name: "Show RTL Text Right of LTR Text" }));
    expect(onChange).toHaveBeenCalledWith({ biLayout: "heRight" });
  });
  it("draws the old layout icons for the texts' directions, and two options when both texts read one way", () => {
    const { unmount } = setup({ language: "bilingual" });
    const icon = (name: string) => screen.getByRole("radio", { name }).querySelector("span")?.getAttribute("style") ?? "";
    expect(icon("Show RTL Text Left of LTR Text")).toContain("/icons/mixed-beside-rtlltr.svg");
    expect(icon("Show RTL Text Right of LTR Text")).toContain("/icons/mixed-beside-ltrrtl.svg");
    unmount();
    setup({ language: "bilingual" }, {}, "layoutTanakh", { primary: "rtl", translation: "rtl" });
    expect(screen.getAllByRole("radio", { name: /^Show (RTL|Source)/ }).map((r) => r.getAttribute("aria-label"))).toEqual(["Show Source & Translation Stacked", "Show RTL Text Right of LTR Text"]);
  });
  it("offers segmented / continuous for a single language and writes the book's own key", async () => {
    const { onChange } = setup({ language: "hebrew" }, { primaryCategory: "Talmud", book: "Berakhot" }, "layoutTalmud");
    expect(screen.getByRole("radio", { name: "Show Text as a Paragraph" })).toBeChecked();
    await userEvent.click(screen.getByRole("radio", { name: "Show Text Segmented" }));
    expect(onChange).toHaveBeenCalledWith({ layoutTalmud: "segmented" });
  });
  it("hides layout on narrow bilingual panels", () => {
    setup({ language: "bilingual" }, { panelWidth: 500 });
    expect(screen.queryByRole("radiogroup", { name: "text layout toggle" })).toBeNull();
  });
});

// @feature TXD-036
describe("DisplaySettingsMenu: font size", () => {
  it("steps by 1.15", async () => {
    const { onChange } = setup();
    await userEvent.click(screen.getByRole("button", { name: "Larger text" }));
    expect(onChange).toHaveBeenCalledWith({ fontSize: expect.closeTo(71.875, 3) });
  });
});

// @feature TXD-037 @feature TXD-038
describe("DisplaySettingsMenu: vowels and cantillation", () => {
  it("shows both switches for text with nikud and te'amim", () => {
    setup();
    expect(screen.getByRole("switch", { name: "Vowels" })).toBeChecked();
    expect(screen.getByRole("switch", { name: "Cantillation" })).toBeChecked();
  });
  it("vowels off → none; on → nikud only (old behaviour)", async () => {
    const { onChange } = setup({ vowels: "all" });
    await userEvent.click(screen.getByRole("switch", { name: "Vowels" }));
    expect(onChange).toHaveBeenCalledWith({ vowels: "none" });
  });
  it("turning vowels back on gives nikud without cantillation", async () => {
    const { onChange } = setup({ vowels: "none" });
    await userEvent.click(screen.getByRole("switch", { name: "Vowels" }));
    expect(onChange).toHaveBeenCalledWith({ vowels: "partial" });
  });
  it("cantillation is disabled, with a reason, while vowels are off", async () => {
    const { onChange } = setup({ vowels: "none" });
    const sw = screen.getByRole("switch", { name: /Cantillation/ });
    expect(sw).toHaveAttribute("aria-disabled", "true");
    expect(sw).toHaveAccessibleDescription("Turn on vowels first");
    await userEvent.click(sw);
    expect(onChange).not.toHaveBeenCalled();
  });
  it("cantillation toggles between nikud-only and everything", async () => {
    const { onChange } = setup({ vowels: "partial" });
    await userEvent.click(screen.getByRole("switch", { name: "Cantillation" }));
    expect(onChange).toHaveBeenCalledWith({ vowels: "all" });
  });
  it("offers neither for unvocalised text", () => {
    setup({}, { hebrewSample: "בראשית" });
    expect(screen.queryByRole("switch", { name: "Vowels" })).toBeNull();
    expect(screen.queryByRole("switch", { name: "Cantillation" })).toBeNull();
  });
});

// @feature TXT-003 @feature TXT-006
describe("DisplaySettingsMenu: aliyot and punctuation", () => {
  it("shows aliyot only for the Torah", async () => {
    const { onChange } = setup();
    await userEvent.click(screen.getByRole("switch", { name: "Aliyot" }));
    expect(onChange).toHaveBeenCalledWith({ aliyotTorah: true });
  });
  it("no aliyot elsewhere", () => {
    setup({}, { book: "Isaiah" });
    expect(screen.queryByRole("switch", { name: "Aliyot" })).toBeNull();
  });
  it("shows punctuation only for Talmud", async () => {
    const { onChange } = setup({}, { primaryCategory: "Talmud", book: "Berakhot" }, "layoutTalmud");
    await userEvent.click(screen.getByRole("switch", { name: "Punctuation" }));
    expect(onChange).toHaveBeenCalledWith({ punctuationTalmud: false });
  });
});

// @feature SHL-019
describe("DisplaySettingsMenu: side panel", () => {
  it("offers only the language control", () => {
    setup({}, { inSidebar: true });
    expect(screen.getByRole("radiogroup", { name: "Source-translation toggle" })).toBeInTheDocument();
    expect(screen.queryByRole("radiogroup", { name: "text layout toggle" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Font size" })).toBeNull();
    expect(screen.queryByRole("switch")).toBeNull();
  });
});

describe("DisplaySettingsMenu: session recording", () => {
  const settings = DEFAULT_SETTINGS;
  const availability = displayMenuAvailability({ settings, showsSource: true, primaryCategory: "Tanakh", book: "Genesis", hebrewSample: HE });
  it("has no recording entry unless asked for", () => {
    render(<DisplaySettingsMenu settings={settings} availability={availability} layoutKey="layoutTanakh" onChange={() => {}} />);
    expect(screen.queryByRole("button", { name: "Record session" })).toBeNull();
  });
  it("offers Record session and Load recording…", async () => {
    const onRecordSession = vi.fn();
    const onLoadRecording = vi.fn();
    render(<DisplaySettingsMenu settings={settings} availability={availability} layoutKey="layoutTanakh" onChange={() => {}} onRecordSession={onRecordSession} onLoadRecording={onLoadRecording} />);
    await userEvent.click(screen.getByRole("button", { name: "Record session" }));
    await userEvent.click(screen.getByRole("button", { name: "Load recording…" }));
    expect(onRecordSession).toHaveBeenCalledTimes(1);
    expect(onLoadRecording).toHaveBeenCalledTimes(1);
  });
});

// @feature SHL-100
describe("DisplaySettingsMenu: My Siddur's section", () => {
  const menu = (siddur?: { label: string; onChange: () => void }, lang: "english" | "hebrew" = "english") =>
    render(
      <InterfaceLangProvider lang={lang}>
        <DisplaySettingsMenu settings={DEFAULT_SETTINGS} availability={displayMenuAvailability({ settings: DEFAULT_SETTINGS, showsSource: true, primaryCategory: "Liturgy", book: "Siddur Sefard", hebrewSample: HE })} layoutKey="layoutDefault" onChange={() => {}} siddur={siddur} />
      </InterfaceLangProvider>,
    );
  it("absent unless the open text is a siddur with My Siddur on", () => {
    menu();
    expect(screen.queryByTestId("my-siddur-menu-section")).toBeNull();
  });
  it("names the current siddur, with Change, which says what it changes and that it opens a dialog", async () => {
    const onChange = vi.fn();
    menu({ label: "Sefard · Standard", onChange });
    const section = screen.getByTestId("my-siddur-menu-section");
    expect(section).toHaveTextContent("Current Siddur");
    expect(section).toHaveTextContent("Sefard · Standard");
    const change = screen.getByRole("button", { name: "Change: Current Siddur, Sefard · Standard" });
    expect(change).toHaveAttribute("aria-haspopup", "dialog");
    expect(change).toHaveTextContent("Change");
    await userEvent.click(change);
    expect(onChange).toHaveBeenCalledTimes(1);
  });
  it("is the menu's last section of sefaria.org's own", () => {
    menu({ label: "Chabad", onChange: () => {} });
    const section = screen.getByTestId("my-siddur-menu-section");
    expect(section.previousElementSibling?.tagName).toBe("HR");
    expect(section.nextElementSibling).toBeNull();
  });
  it("in Hebrew", () => {
    menu({ label: "ספרד · רגיל", onChange: () => {} }, "hebrew");
    expect(screen.getByTestId("my-siddur-menu-section")).toHaveTextContent("הסידור הנוכחי");
    expect(screen.getByRole("button", { name: "שינוי: הסידור הנוכחי, ספרד · רגיל" })).toHaveTextContent("שינוי");
  });
});
