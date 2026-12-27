import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { versionTestId } from "~/lib/siddur/books";
import { SIDDUR_BOOKS } from "~/lib/siddur/fixture";
import { MySiddurSheet, type MySiddurSheetProps } from "./MySiddurSheet";

function setup(props: Partial<MySiddurSheetProps> = {}, lang: "english" | "hebrew" = "english") {
  const h = { onSave: vi.fn(), onLogin: vi.fn(), onContinue: vi.fn(), onClose: vi.fn() };
  const exitRef = { current: null as string | null };
  const view = render(
    <InterfaceLangProvider lang={lang}>
      <MySiddurSheet books={SIDDUR_BOOKS} currentBook="Siddur Sefard" loggedIn={false} exitRef={exitRef} {...h} {...props} />
    </InterfaceLangProvider>,
  );
  return { ...h, exitRef, ...view };
}
const sheet = () => screen.getByTestId("my-siddur-sheet");
const radio = (id: string) => screen.getByTestId(id) as HTMLInputElement;

// @feature SHL-097
describe("MySiddurSheet", () => {
  it("a labelled dialog with four nusach cards, each with its English and Hebrew name", () => {
    setup();
    expect(screen.getByRole("dialog", { name: "My Siddur" })).toBe(sheet());
    expect(sheet()).toHaveAttribute("aria-modal", "true");
    expect(screen.getByText("Choose your nusach")).toBeInTheDocument();
    for (const [key, en, he] of [["ashkenaz", "Ashkenaz", "אשכנז"], ["sefard", "Sefard", "ספרד"], ["edot", "Edot HaMizrach", "עדות המזרח"], ["chabad", "Chabad", 'חב"ד']] as const) {
      const card = radio(`nusach-${key}`).closest("label")!;
      expect(within(card).getByText(en)).toBeInTheDocument();
      expect(within(card).getByText(he)).toHaveAttribute("lang", "he");
    }
  });
  it("the Hebrew interface: Hebrew words, and each nusach by its Hebrew name only", () => {
    setup({}, "hebrew");
    expect(screen.getByRole("dialog", { name: "הסידור שלי" })).toBeInTheDocument();
    expect(screen.getByText("בחירת נוסח")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "שמירה לחשבון שלי" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "להמשיך בלי לשמור" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "סגירה" })).toBeInTheDocument();
    expect(screen.queryByText("Ashkenaz")).toBeNull();
    expect(screen.getByRole("radiogroup", { name: "סידורים: ספרד" })).toBeInTheDocument();
  });
  it("preselects the page's nusach and version", () => {
    setup({ currentBook: "Weekday Siddur Sefard Linear" });
    expect(radio("nusach-sefard").checked).toBe(true);
    expect(radio(versionTestId("Weekday Siddur Sefard Linear")).checked).toBe(true);
  });
  it("versions show only under the selected nusach, by nickname", () => {
    setup();
    const versions = screen.getByRole("radiogroup", { name: "Siddurim: Sefard" });
    expect(within(versions).getAllByRole("radio").map((r) => r.closest("label")!.textContent)).toEqual(["Standard", "Weekday Linear", "Shabbat Linear"]);
    expect(screen.queryByTestId("versions-ashkenaz")).toBeNull();
  });
  it("selecting another nusach opens its versions and preselects its first", async () => {
    const { onContinue } = setup();
    await userEvent.click(radio("nusach-ashkenaz"));
    expect(screen.queryByTestId("versions-sefard")).toBeNull();
    expect(radio(versionTestId("The Koren Shalem Siddur; Ashkenaz")).checked).toBe(true);
    await userEvent.click(radio(versionTestId("Siddur Ashkenaz")));
    await userEvent.click(screen.getByTestId("my-siddur-continue"));
    expect(onContinue).toHaveBeenCalledWith("Siddur Ashkenaz");
  });
  it("a nusach with one version shows no list", async () => {
    setup();
    await userEvent.click(radio("nusach-chabad"));
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });
  it("logged out: Save to my account goes through login; Continue without saving keeps nothing", async () => {
    const h = setup();
    expect(screen.getByTestId("my-siddur-save")).toHaveAttribute("data-signup-source", "siddur_picker");
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    expect(h.onLogin).toHaveBeenCalledWith("Siddur Sefard");
    expect(h.onSave).not.toHaveBeenCalled();
    await userEvent.click(screen.getByTestId("my-siddur-continue"));
    expect(h.onContinue).toHaveBeenCalledWith("Siddur Sefard");
  });
  it("logged in: Save to my account saves", async () => {
    const h = setup({ loggedIn: true });
    expect(screen.getByTestId("my-siddur-save")).not.toHaveAttribute("data-signup-source");
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    expect(h.onSave).toHaveBeenCalledWith("Siddur Sefard");
    expect(h.onLogin).not.toHaveBeenCalled();
  });
  it("×, Escape and a tap outside close, each saying how", async () => {
    const h = setup();
    await userEvent.click(screen.getByTestId("my-siddur-close"));
    expect(h.exitRef.current).toBe("close_button");
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(h.exitRef.current).toBe("escape_key");
    await userEvent.click(screen.getByTestId("my-siddur-overlay"));
    expect(h.exitRef.current).toBe("background_clicked");
    expect(h.onClose).toHaveBeenCalledTimes(3);
  });
  it("Escape closes the sheet only: it never reaches a listener behind it", () => {
    const behind = vi.fn();
    document.addEventListener("keydown", behind);
    const h = setup();
    fireEvent.keyDown(sheet(), { key: "Escape" });
    expect(h.onClose).toHaveBeenCalledTimes(1);
    expect(behind).not.toHaveBeenCalled();
    document.removeEventListener("keydown", behind);
  });
  it("focus stays in the sheet: Shift+Tab from where it starts goes to its last control, Tab from there to its first", async () => {
    setup();
    expect(document.activeElement).toBe(sheet());
    await userEvent.tab({ shift: true });
    expect(document.activeElement).toBe(screen.getByTestId("my-siddur-continue"));
    await userEvent.tab();
    expect(document.activeElement).toBe(screen.getByTestId("my-siddur-close"));
  });
  it("rendered into <body>, outside what rendered it, so nothing on the page sits over it", () => {
    const { container } = setup();
    expect(container.contains(sheet())).toBe(false);
    expect(document.body.contains(sheet())).toBe(true);
  });
  it("leaving for login: every control off, and nothing closes it", async () => {
    const h = setup({ leaving: true });
    expect(sheet()).toHaveAttribute("aria-busy", "true");
    expect(screen.getByTestId("my-siddur-save")).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByTestId("my-siddur-continue")).toBeDisabled();
    expect(screen.getByTestId("my-siddur-close")).toBeDisabled();
    for (const r of screen.getAllByRole("radio")) expect(r).toBeDisabled();
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    fireEvent.keyDown(document.body, { key: "Escape" });
    fireEvent.click(screen.getByTestId("my-siddur-overlay"));
    expect(h.onClose).not.toHaveBeenCalled();
    expect(h.onLogin).not.toHaveBeenCalled();
  });
  it("clicks in the sheet do not reach a click handler of what rendered it", async () => {
    const outer = vi.fn();
    const h = { onSave: vi.fn(), onLogin: vi.fn(), onContinue: vi.fn(), onClose: vi.fn() };
    render(<div onClick={outer}><MySiddurSheet books={SIDDUR_BOOKS} currentBook="Siddur Sefard" loggedIn {...h} /></div>);
    await userEvent.click(radio("nusach-edot"));
    await userEvent.click(screen.getByTestId("my-siddur-save"));
    expect(h.onSave).toHaveBeenCalledWith("Siddur Edot HaMizrach");
    expect(outer).not.toHaveBeenCalled();
  });
  it("focus moves to the dialog on open (no ring on a radio) and returns on close", () => {
    const opener = document.createElement("button");
    document.body.appendChild(opener);
    opener.focus();
    const { unmount } = setup();
    expect(document.activeElement).toBe(sheet());
    act(() => unmount());
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });
  it("when what had focus is gone, focus goes to the fallback (the header's settings button)", () => {
    const opener = document.createElement("button");
    const settings = document.createElement("button");
    document.body.append(opener, settings);
    opener.focus();
    const { unmount } = setup({ fallbackFocus: () => settings });
    opener.remove();
    act(() => unmount());
    expect(document.activeElement).toBe(settings);
    settings.remove();
  });
  it("each option declares its analytics value in English, in either interface", () => {
    setup({}, "hebrew");
    expect(radio("nusach-edot")).toHaveAttribute("data-element-value", "edot_hamizrach");
    expect(radio("nusach-edot")).toHaveAttribute("data-element-keeps-open", "true");
    expect(radio(versionTestId("Weekday Siddur Sefard Linear"))).toHaveAttribute("data-element-value", "sefard_weekday_linear");
    expect(screen.getByTestId("my-siddur-save")).toHaveAttribute("data-element-value", "save_to_my_account");
    expect(screen.getByTestId("my-siddur-continue")).toHaveAttribute("data-element-value", "continue_without_saving");
  });
});
