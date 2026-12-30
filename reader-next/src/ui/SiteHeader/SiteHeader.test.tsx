import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { SiteHeader, leavesFrom } from "./SiteHeader";
import { SiteHostProvider, libraryHref } from "~/lib/routing/library-href";
import { STUB_SEARCH } from "./story-data";

// @feature GUI-002 @feature GUI-003 @feature GUI-009 @feature GUI-010 @feature GUI-011 @feature I18-008
describe("SiteHeader", () => {
  it("Texts and Topics stay in the app on the Library host; on the Voices host Topics is Django's and loads in full", () => {
    expect(leavesFrom("/topics", "https://www.sefaria.org/Genesis.1")).toBe(false);
    expect(leavesFrom("/texts", "https://www.sefaria.org/Genesis.1")).toBe(false);
    expect(leavesFrom("/topics", "https://voices.sefaria.org/sheets/1")).toBe(true);
    expect(leavesFrom("/topics", "https://chiburim.sefaria.org.il/sheets/1")).toBe(true);
  });
  it("on the Library host the logo, Texts, Topics and the switcher's Library are relative; on a Voices host they keep the Library's address", async () => {
    const links = (host: string) => {
      const { unmount } = render(<SiteHostProvider value={host}><SiteHeader next="/" search={STUB_SEARCH} /></SiteHostProvider>);
      const nav = screen.getByRole("navigation", { name: "Primary navigation" });
      const out = {
        logo: within(nav).getAllByRole("link")[0]!.getAttribute("href"),
        texts: within(nav).getByRole("link", { name: "Texts" }).getAttribute("href"),
        topics: within(nav).getByRole("link", { name: "Topics" }).getAttribute("href"),
        mobile: [...document.querySelectorAll("#mobile-nav a")].map((a) => a.getAttribute("href")).filter((h) => /\/(texts|topics)$/.test(h ?? "")),
      };
      unmount();
      return out;
    };
    expect(links("www.sefaria.org")).toEqual({ logo: "/", texts: "/texts", topics: "/topics", mobile: ["/texts", "/topics"] });
    const lib = libraryHref("/", "voices.sefaria.org").replace(/\/$/, "");
    expect(lib).toMatch(/^https?:\/\//); // the Library's origin in this environment (SITE_ORIGIN)
    for (const host of ["voices.sefaria.org", "chiburim.sefaria.org.il"])
      expect(links(host)).toEqual({ logo: `${lib}/`, texts: `${lib}/texts`, topics: `${lib}/topics`, mobile: [`${lib}/texts`, `${lib}/topics`] });
  });
  it("libraryHref: relative on the Library host (or unknown), the Library's address on Voices", () => {
    expect(libraryHref("/topics", "www.sefaria.org", "https://www.sefaria.org", "https://voices.sefaria.org")).toBe("/topics");
    expect(libraryHref("/topics", undefined, "https://www.sefaria.org", "https://voices.sefaria.org")).toBe("/topics");
    expect(libraryHref("/topics", "voices.sefaria.org", "https://www.sefaria.org", "https://voices.sefaria.org")).toBe("https://www.sefaria.org/topics");
    expect(libraryHref("/topics", "voices.x.cauldron.sefaria.org", "", "https://voices.x.cauldron.sefaria.org")).toBe("/topics"); // SITE_ORIGIN "" (production): as before, relative
  });
  it("primary links go to the library's pages", () => {
    render(<SiteHeader next="/Genesis.1" search={STUB_SEARCH} />);
    const nav = screen.getByRole("navigation", { name: "Primary navigation" });
    // relative: this client's own pages, navigated in the app
    expect(within(nav).getByRole("link", { name: "Texts" })).toHaveAttribute("href", "/texts");
    expect(within(nav).getByRole("link", { name: "Topics" })).toHaveAttribute("href", "/topics");
    expect(within(nav).getByRole("link", { name: "Donate" })).toHaveAttribute("href", expect.stringContaining("c_src=Header"));
  });
  it("Enter in the search box runs the smart submit with the trimmed words", async () => {
    const seen: string[] = [];
    render(<SiteHeader next="/" search={{ ...STUB_SEARCH, onSmartSubmit: (q) => seen.push(q) }} />);
    const box = screen.getAllByRole("combobox")[0]!;
    await userEvent.type(box, "  shema {Enter}");
    expect(seen).toEqual(["shema"]);
    expect(box).toHaveAttribute("maxlength", "75");
  });
  it("the language menu links to the interface route with where to come back to", async () => {
    render(<SiteHeader next="/Genesis.1?lang=bi" search={STUB_SEARCH} />);
    await userEvent.click(screen.getByRole("button", { name: "Toggle Interface Language Menu" }));
    const dialog = screen.getByRole("dialog", { name: "Toggle Interface Language Menu" });
    expect(within(dialog).getByRole("link", { name: "עברית" })).toHaveAttribute("href", "/interface/hebrew?next=%2FGenesis.1%3Flang%3Dbi");
    expect(within(dialog).getByRole("link", { name: "English" })).toHaveAttribute("aria-current", "true");
  });
  // Tab out of the globe's menu and it closes; focus goes on to where it was going, not back to the button
  it("the language menu closes when focus leaves it", async () => {
    render(<SiteHeader next="/" search={STUB_SEARCH} />);
    const button = screen.getByRole("button", { name: "Toggle Interface Language Menu" });
    await userEvent.click(button);
    const dialog = screen.getByRole("dialog", { name: "Toggle Interface Language Menu" });
    const items = within(dialog).getAllByRole("link");
    items[items.length - 1]!.focus();
    await userEvent.tab();
    expect(screen.queryByRole("dialog", { name: "Toggle Interface Language Menu" })).toBeNull();
    expect(button).toHaveAttribute("aria-expanded", "false");
    expect(document.activeElement).not.toBe(button);
    expect(document.activeElement).not.toBe(document.body);
  });
  it("the module switcher offers Library, Voices and Developers", async () => {
    render(<SiteHeader next="/" search={STUB_SEARCH} />);
    await userEvent.click(screen.getByRole("button", { name: "Library" }));
    const dialog = screen.getByRole("dialog", { name: "Library" });
    expect(within(dialog).getByRole("link", { name: "Developers" })).toHaveAttribute("target", "_blank");
    expect(within(dialog).getByRole("link", { name: /More from Sefaria/ })).toBeInTheDocument();
  });
  it("the phone menu opens and closes with Escape", async () => {
    render(<SiteHeader next="/" search={STUB_SEARCH} />);
    const menu = document.getElementById("mobile-nav")!;
    expect(menu).toHaveAttribute("hidden");
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    expect(menu).not.toHaveAttribute("hidden");
    await userEvent.keyboard("{Escape}");
    expect(menu).toHaveAttribute("hidden");
  });
  // Regression: the text panel's Menu button (after the menu in the page) opens it; focus goes into the menu and Escape brings it back
  it("opened from another button, focus goes into the menu; Escape returns it to that button", async () => {
    function Panel({ open, onChange }: { open: boolean; onChange: (v: boolean) => void }) {
      return (
        <>
          <SiteHeader next="/" search={STUB_SEARCH} menuOpen={open} onMenuOpenChange={onChange} />
          <button type="button" onClick={() => onChange(true)}>Panel menu</button>
        </>
      );
    }
    const onChange = vi.fn();
    const { rerender } = render(<Panel open={false} onChange={onChange} />);
    const opener = screen.getByRole("button", { name: "Panel menu" });
    opener.focus();
    rerender(<Panel open onChange={onChange} />);
    const menu = document.getElementById("mobile-nav")!;
    expect(menu).toHaveFocus();
    await userEvent.tab();
    expect(menu.contains(document.activeElement)).toBe(true);
    await userEvent.keyboard("{Escape}");
    expect(onChange).toHaveBeenLastCalledWith(false);
    expect(opener).toHaveFocus();
  });
  it("opened with the header's own Menu button, focus stays on it (the menu follows it)", async () => {
    render(<SiteHeader next="/" search={STUB_SEARCH} />);
    const button = screen.getByRole("button", { name: "Menu" });
    await userEvent.click(button);
    expect(button).toHaveFocus();
  });
  // @feature SRC-024
  it("the phone menu has its own search box, and a search closes the menu", async () => {
    const onSearch = vi.fn();
    render(<SiteHeader next="/" search={{ ...STUB_SEARCH, onSearch }} />);
    const menu = document.getElementById("mobile-nav")!;
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    const box = within(menu).getByRole("combobox");
    await userEvent.type(box, "light{Enter}");
    expect(menu).toHaveAttribute("hidden");
  });
  it("Hebrew interface: Hebrew labels, right-to-left, and the phone menu's language row goes to English", () => {
    render(<InterfaceLangProvider lang="hebrew"><SiteHeader next="/" search={STUB_SEARCH} /></InterfaceLangProvider>);
    expect(screen.getAllByRole("banner")[0]).toHaveAttribute("dir", "rtl");
    // VERIFIED on sefaria.org 2026-11-10 (Playwright, /interface/hebrew): the desktop bar says טקסטים, the phone menu מקורות,
    // and Donate goes to the Hebrew campaign (468442) from both
    const nav = within(screen.getByRole("navigation", { name: "ניווט ראשי" }));
    expect(nav.getByRole("link", { name: "טקסטים" })).toBeInTheDocument();
    expect(nav.getByRole("link", { name: "תרומה" })).toHaveAttribute("href", "https://donate.sefaria.org/give/468442/#!/donation/checkout?c_src=Header");
    const mobile = document.getElementById("mobile-nav")!;
    expect(within(mobile).getByRole("link", { name: "מקורות", hidden: true })).toHaveAttribute("href", "/texts");
    expect(within(mobile).getByRole("link", { name: "תרומה", hidden: true })).toHaveAttribute("href", "https://donate.sefaria.org/give/468442/#!/donation/checkout?c_src=MobileNavMenu");
    expect(within(mobile).getByRole("link", { name: "English", hidden: true })).toHaveAttribute("href", "/interface/english?next=%2F");
  });
  // sefaria.org's phone menu says ניתוק for Log Out in Hebrew (static/js/sefaria/i18n/interface/he.json header.logout, as of master #4070)
  it("Hebrew interface, signed in: the phone menu's Log Out is ניתוק, as the account menu's", () => {
    render(<InterfaceLangProvider lang="hebrew"><SiteHeader next="/" search={STUB_SEARCH} viewer={{ name: "Ada Lovelace", profileUrl: "/profile/ada" }} /></InterfaceLangProvider>);
    const mobile = document.getElementById("mobile-nav")!;
    expect(within(mobile).getByRole("link", { name: "ניתוק", hidden: true })).toHaveAttribute("href", "https://www.sefaria.org/logout?next=/texts");
    expect(within(mobile).queryByRole("link", { name: "התנתקות", hidden: true })).toBeNull();
  });
  // @feature GUI-001 Mobile header bar
  it("phone bar: the menu button and the logo; the right-hand slot is empty (no content-language toggle)", () => {
    render(<SiteHeader next="/" search={STUB_SEARCH} />);
    expect(screen.getByRole("button", { name: "Menu" })).toHaveAttribute("aria-controls", "mobile-nav");
    expect(document.getElementById("header-page-action")).toBeEmptyDOMElement();
  });
  // @feature GUI-010 @feature GUI-003 @feature ANL-002
  it("signed out: Sign Up and the account menu's Log in / Sign up are this client's pages, with next and nav_bar", async () => {
    render(<SiteHeader next="/Genesis.1?lang=bi" search={STUB_SEARCH} />);
    const signup = screen.getAllByRole("link", { name: "Sign Up" })[0]!;
    expect(signup).toHaveAttribute("href", "/register?next=%2FGenesis.1%3Flang%3Dbi");
    expect(signup).toHaveAttribute("data-signup-source", "nav_bar");
    await userEvent.click(screen.getByRole("button", { name: "Account menu" }));
    const menu = screen.getByRole("dialog", { name: "Account menu" });
    expect(within(menu).getByRole("link", { name: "Log in" })).toHaveAttribute("href", "/login?next=%2FGenesis.1%3Flang%3Dbi");
  });
  // @feature GUI-003
  it("signed out: the phone menu starts with Sign Up • Log In, once each", () => {
    render(<SiteHeader next="/Genesis.1?lang=bi" search={STUB_SEARCH} />);
    const mobile = document.getElementById("mobile-nav")!;
    const row = within(mobile).getByTestId("mobile-auth-row");
    expect(within(row).getByRole("link", { name: "Sign Up", hidden: true })).toHaveAttribute("href", "/register?next=%2FGenesis.1%3Flang%3Dbi");
    expect(within(row).getByRole("link", { name: "Log In", hidden: true })).toHaveAttribute("href", "/login?next=%2FGenesis.1%3Flang%3Dbi");
    expect(within(mobile).getAllByRole("link", { name: /^(sign up|log in)$/i, hidden: true })).toHaveLength(2);
  });
  it("on the login page, Sign Up keeps that page's own next", () => {
    render(<SiteHeader next="/login?next=%2FGenesis.1" search={STUB_SEARCH} />);
    expect(screen.getAllByRole("link", { name: "Sign Up" })[0]).toHaveAttribute("href", "/register?next=%2FGenesis.1");
  });
  it("signed in: no Sign Up or language menu; Saved; the picture opens name, settings, language and Log Out", async () => {
    render(<SiteHeader next="/" search={STUB_SEARCH} viewer={{ name: "Ada Lovelace", profileUrl: "/profile/ada" }} />);
    expect(screen.queryByRole("link", { name: "Sign Up" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Toggle Interface Language Menu" })).toBeNull();
    expect(screen.getByRole("link", { name: "Saved items" })).toHaveAttribute("href", "/saved");
    await userEvent.click(screen.getByRole("button", { name: "Account menu" }));
    const menu = screen.getByRole("dialog", { name: "Account menu" });
    expect(menu).toHaveTextContent("Ada Lovelace");
    // the name row is data-prevent-close: clicking it keeps the menu open
    await userEvent.click(within(menu).getByText("Ada Lovelace"));
    expect(screen.getByRole("dialog", { name: "Account menu" })).toBeInTheDocument();
    expect(within(menu).getByRole("link", { name: "Account Settings" })).toHaveAttribute("href", "https://www.sefaria.org/settings/account");
    // Torah Tracker and New Additions are this client's pages: relative, in the app
    expect(within(menu).getByRole("link", { name: "Torah Tracker" })).toHaveAttribute("href", "/torahtracker");
    expect(within(menu).getByRole("link", { name: "New Additions" })).toHaveAttribute("href", "/updates");
    expect(within(menu).getByRole("link", { name: "Log Out" })).toHaveAttribute("href", "https://www.sefaria.org/logout?next=/texts");
    const mobile = document.getElementById("mobile-nav")!;
    expect(within(mobile).getByRole("link", { name: "Log Out", hidden: true })).toBeInTheDocument();
    expect(within(mobile).queryByRole("link", { name: "Log In", hidden: true })).toBeNull();
    expect(within(mobile).queryByTestId("mobile-auth-row")).toBeNull();
  });
});

// @feature ACC-003
describe("SiteHeader opt-in items", () => {
  it("absent without the opt-in; with it, both menus offer Report a problem and Back to the classic reader", async () => {
    const { rerender } = render(<SiteHeader next="/" search={STUB_SEARCH} viewer={{ name: "Ada" }} />);
    expect(screen.queryByTestId("back-to-classic-mobile")).toBeNull();
    const seen: string[] = [];
    const optIn = { onBackToClassic: (s: string) => seen.push(`back:${s}`), onReportProblem: (s: string) => seen.push(`report:${s}`) };
    rerender(<SiteHeader next="/" search={STUB_SEARCH} viewer={{ name: "Ada" }} optIn={optIn} />);
    await userEvent.click(screen.getByRole("button", { name: "Account menu" }));
    const dialog = screen.getByRole("dialog", { name: "Account menu" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Report a problem" }));
    expect(screen.queryByRole("dialog", { name: "Account menu" })).toBeNull(); // the menu closed
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    await userEvent.click(screen.getByTestId("back-to-classic-mobile"));
    expect(seen).toEqual(["report:account_menu", "back:mobile_menu"]);
    expect(document.getElementById("mobile-nav")).toHaveAttribute("hidden");
  });
});

// @feature AI-001 (sefaria.org #3934: the header pill replaced the stand-alone banner)
describe("SiteHeader Library Assistant pill", () => {
  it("only while the assistant is on the page; a click asks it to open", async () => {
    const { rerender } = render(<SiteHeader next="/" search={STUB_SEARCH} viewer={{ name: "Ada" }} />);
    expect(screen.queryByTestId("assistant-pill")).toBeNull();
    const opened = vi.fn();
    rerender(<SiteHeader next="/" search={STUB_SEARCH} viewer={{ name: "Ada" }} onOpenAssistant={opened} />);
    const pill = screen.getByTestId("assistant-pill");
    expect(pill).toHaveAttribute("role", "button");
    expect(pill).toHaveTextContent("Library Assistant");
    await userEvent.click(pill);
    expect(opened).toHaveBeenCalledTimes(1);
    expect(opened).toHaveBeenCalledWith("header");
  });

  // sefaria.org Header.jsx MobileNavMenu (#3934): "✦ Library Assistant" between Topics and Learning Schedules, closes the menu
  it("the phone menu has its item only while the assistant is on the page; it closes the menu and opens it from mobile_nav_menu", async () => {
    const { rerender } = render(<SiteHeader next="/" search={STUB_SEARCH} />);
    expect(screen.queryByTestId("assistant-menu-item")).toBeNull();
    const opened = vi.fn();
    rerender(<SiteHeader next="/" search={STUB_SEARCH} onOpenAssistant={opened} />);
    await userEvent.click(screen.getByRole("button", { name: "Menu" }));
    const menu = document.getElementById("mobile-nav")!;
    const item = within(menu).getByTestId("assistant-menu-item");
    expect(item).toHaveAttribute("role", "button");
    expect(item).toHaveTextContent("Library Assistant");
    const rows = [...menu.querySelectorAll(":scope > a")].map((a) => a.textContent);
    expect(rows.slice(0, 4)).toEqual(["Texts", "Topics", "Library Assistant", "Learning Schedules"]);
    await userEvent.click(item);
    expect(opened).toHaveBeenCalledWith("mobile_nav_menu");
    expect(menu).not.toBeVisible();
  });

  it("the phone menu's item in Hebrew is עוזר הספרייה", () => {
    render(<InterfaceLangProvider lang="hebrew"><SiteHeader next="/" search={STUB_SEARCH} onOpenAssistant={() => {}} /></InterfaceLangProvider>);
    expect(within(document.getElementById("mobile-nav")!).getByTestId("assistant-menu-item")).toHaveTextContent("עוזר הספרייה");
  });
});

// @feature SHL-101
describe("SiteHeader: My Siddur in the phone menu", () => {
  const mobileLinks = () => [...document.querySelectorAll("#mobile-nav > a")].map((a) => a.textContent);
  it("no item unless a saved siddur is given", () => {
    render(<SiteHeader next="/" search={STUB_SEARCH} />);
    expect(screen.queryByTestId("my-siddur-menu-link")).toBeNull();
  });
  it("sits under Texts, with the book-bookmark icon, and opens the saved siddur", () => {
    render(<SiteHeader next="/" search={STUB_SEARCH} mySiddur={{ href: "/Siddur_Sefard,_Upon_Arising,_Modeh_Ani" }} />);
    const link = screen.getByTestId("my-siddur-menu-link");
    expect(link).toHaveAttribute("href", "/Siddur_Sefard,_Upon_Arising,_Modeh_Ani");
    expect(link.querySelector("img")).toHaveAttribute("src", "/icons/book-bookmark.svg");
    expect(mobileLinks().slice(0, 3)).toEqual(["Texts", "My Siddur", "Topics"]);
  });
  it("in Hebrew", () => {
    render(<InterfaceLangProvider lang="hebrew"><SiteHeader next="/" search={STUB_SEARCH} mySiddur={{ href: "/Siddur_Sefard" }} /></InterfaceLangProvider>);
    expect(screen.getByTestId("my-siddur-menu-link")).toHaveTextContent("הסידור שלי");
  });
  it("tapping it reports the click, then closes the menu", async () => {
    const onClick = vi.fn();
    const onMenuOpenChange = vi.fn();
    render(<SiteHeader next="/" search={STUB_SEARCH} menuOpen onMenuOpenChange={onMenuOpenChange} mySiddur={{ href: "#siddur", onClick }} />);
    await userEvent.click(screen.getByTestId("my-siddur-menu-link"));
    expect(onClick).toHaveBeenCalledTimes(1);
    expect(onMenuOpenChange).toHaveBeenCalledWith(false);
  });
  it("a note hung from the menu button sits beside it, and the button is marked", () => {
    render(<SiteHeader next="/" search={STUB_SEARCH} menuNote={<div data-testid="note" />} />);
    const button = document.querySelector<HTMLElement>('button[aria-controls="mobile-nav"]')!;
    expect(button).toHaveAttribute("data-noted", "true");
    expect(button.parentElement).toContainElement(screen.getByTestId("note"));
  });
});
