import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { linkSummary, topLevelSummary, type CategorySummary } from "~/lib/connections/summary";
import { linksForRefs } from "~/lib/connections/links";
import { ResourcesView } from "./ResourcesView";
import type { ResourceCounts } from "~/lib/connections/related";
import { STORY_CATALOG, STORY_LINKS } from "./story-data";

const cat = (category: string, count: number, hasEnglish = false): CategorySummary => ({ category, count, hasEnglish, books: [] });
const related = () => within(screen.getByRole("region", { name: "Related Texts" }));
const view = (summary: ReturnType<typeof topLevelSummary>, lang?: "hebrew") => {
  const ui = <ResourcesView summary={summary} catalog={STORY_CATALOG} basePath="/Genesis.1.1" />;
  return render(lang ? <InterfaceLangProvider lang={lang}>{ui}</InterfaceLangProvider> : ui);
};

// @feature CON-012 @feature CON-019 @feature CON-023 @feature CON-024
describe("ResourcesView", () => {
  it("lists categories with counts, each a link to its category view", () => {
    view(topLevelSummary([cat("Commentary", 58), cat("Talmud", 8)]));
    const link = screen.getByRole("link", { name: /Commentary/ });
    expect(link).toHaveTextContent("(58)");
    expect(link).toHaveAttribute("href", "/Genesis.1.1?with=Commentary+ConnectionsList");
  });

  // the design review (2026-11-22): the sidebar's aleph / ayin button changed nothing on Resources. sefaria.org's category rows are
  // ContentText, so they follow the sidebar's language; the tools keep the interface's words.
  it("shows the related texts in the sidebar's language, the tools in the interface's", () => {
    render(<ResourcesView summary={topLevelSummary([cat("Commentary", 3, true)])} catalog={STORY_CATALOG} basePath="/Genesis.1.1" lang="he" />);
    const row = related().getByRole("link", { name: /מפרשים/ });
    expect(row).toHaveTextContent("(3)");
    expect(row).not.toHaveTextContent("EN"); // the English-available tag is for an English sidebar
    expect(screen.getByRole("link", { name: /About this Text/ })).toBeInTheDocument();
  });

  it("carries display state on every link", () => {
    render(<ResourcesView summary={topLevelSummary([cat("Commentary", 1)])} catalog={STORY_CATALOG} basePath="/Genesis.1.1" search="&lang=en" />);
    expect(screen.getByRole("link", { name: /Commentary/ })).toHaveAttribute("href", "/Genesis.1.1?with=Commentary+ConnectionsList&lang=en");
  });

  // @feature CON-075 Interactive pages on a passage. They come from Sefaria Social, so they must not wait on /api/related's counts:
  // the end-to-end run (2026-11-29) had Social answer while www.sefaria.org's /api/related timed out, and the row never showed.
  it("shows Interactive Pages while the resource counts are still loading", () => {
    render(<ResourcesView summary={topLevelSummary([cat("Commentary", 1)])} catalog={STORY_CATALOG} basePath="/Genesis.1.1" assetsCount={2} />);
    expect(screen.getByRole("link", { name: /Interactive Pages/ })).toHaveTextContent("(2)");
    expect(screen.queryByRole("link", { name: /Web Pages/ })).toBeNull();
  });

  it("folds Quoting Commentary into Commentary", () => {
    view(topLevelSummary([cat("Commentary", 10), cat("Quoting Commentary", 3)]));
    expect(screen.getByRole("link", { name: /Commentary/ })).toHaveTextContent("(13)");
    expect(screen.queryByRole("link", { name: /Quoting/ })).toBeNull();
  });

  it("shows four rows and expands with More / See Less", async () => {
    view(topLevelSummary(["Commentary", "Talmud", "Midrash", "Halakhah", "Kabbalah", "Musar"].map((c) => cat(c, 1))));
    expect(related().getAllByRole("link")).toHaveLength(4);
    const more = screen.getByRole("button", { name: "More" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(more);
    expect(related().getAllByRole("link")).toHaveLength(6);
    expect(screen.getByRole("button", { name: "See Less" })).toHaveAttribute("aria-expanded", "true");
    await userEvent.click(screen.getByRole("button", { name: "See Less" }));
    expect(related().getAllByRole("link")).toHaveLength(4);
  });

  it("has no More button with four or fewer rows", () => {
    view(topLevelSummary([cat("Commentary", 1), cat("Talmud", 1)]));
    expect(screen.queryByRole("button", { name: "More" })).toBeNull();
  });

  it("lists essays first, as Essay filters", () => {
    const essays = [{ title: { en: "Fox on Genesis", he: "פוקס" }, sourceRef: "Fox 1" }];
    view(topLevelSummary([cat("Commentary", 1)], essays));
    const links = related().getAllByRole("link");
    expect(links[0]).toHaveTextContent("Fox on Genesis");
    expect(links[0]).toHaveAttribute("href", "/Genesis.1.1?with=Fox+on+Genesis%7CEssay");
  });

  it("says so when there are no connections", () => {
    view(topLevelSummary([]));
    expect(screen.getByText("No connections known here.")).toBeInTheDocument();
  });

  it("uses Hebrew labels in a Hebrew interface", () => {
    view(topLevelSummary([cat("Commentary", 2), cat("Talmud", 1)]), "hebrew");
    expect(screen.getByRole("link", { name: /מפרשים/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /תלמוד/ })).toBeInTheDocument();
    // legacy's connection_panel_section strings, and the sections named in Hebrew
    expect(screen.getByRole("heading", { name: "מקורות לעיון" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "מקורות לעיון" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "כלים" })).toBeInTheDocument();
    expect(screen.queryByText("טקסטים קשורים")).toBeNull();
    expect(screen.queryByRole("region", { name: "Related Texts" })).toBeNull();
  });

  it("renders a summary built from real Genesis 1:1 links", () => {
    const verse = linksForRefs(STORY_LINKS, ["Genesis 1:1"]);
    const summary = topLevelSummary(linkSummary(verse, { catalog: STORY_CATALOG, baseCategory: "Tanakh" }));
    view(summary);
    expect(related().getAllByRole("link")[0]).toHaveTextContent("Commentary");
  });

  // @feature CON-013 @feature CON-014 @feature CON-015 @feature CON-017
  describe("tools and resources (old ConnectionsPanel rules)", () => {
    const counts: ResourceCounts = { sheets: 979, webpages: null, audio: 1, topics: 7, manuscripts: 0, guides: 0, translations: 46 };
    const withCounts = (c?: ResourceCounts) =>
      render(<ResourcesView summary={topLevelSummary([cat("Commentary", 1)])} catalog={STORY_CATALOG} basePath="/Genesis.1.1" counts={c} sheetsHref="https://voices.sefaria.org/sheets-with-ref/Genesis.1.1" />);

    it("top tools link to their sidebar views; Translations shows its count", () => {
      withCounts(counts);
      expect(screen.getByRole("link", { name: "About this Text" })).toHaveAttribute("href", "/Genesis.1.1?with=About");
      expect(screen.getByRole("link", { name: "Table of Contents" })).toHaveAttribute("href", "/Genesis.1.1?with=Navigation");
      expect(screen.getByRole("link", { name: "Search in this Text" })).toHaveAttribute("href", "/Genesis.1.1?with=SidebarSearch");
      expect(screen.getByRole("link", { name: /Translations/ })).toHaveTextContent("(46)");
    });

    it("resources: zero counts hide, unknown counts show without a number, Sheets opens Voices in a new tab", () => {
      withCounts(counts);
      const res = within(screen.getByRole("region", { name: "Resources" }));
      const sheets = res.getByRole("link", { name: /Sheets/ });
      expect(sheets).toHaveTextContent("(979)");
      expect(sheets).toHaveAttribute("href", "https://voices.sefaria.org/sheets-with-ref/Genesis.1.1");
      expect(sheets).toHaveAttribute("target", "_blank");
      expect(res.getByRole("link", { name: "Web Pages" })).toHaveAttribute("href", "/Genesis.1.1?with=WebPages");
      expect(res.getByRole("link", { name: /Topics/ })).toHaveTextContent("(7)");
      expect(res.queryByRole("link", { name: /Manuscripts/ })).toBeNull();
      expect(res.getByRole("link", { name: /Torah Readings/ })).toHaveTextContent("(1)");
    });

    // @feature CON-073
    it("findings: no row with the lab off; hidden at 0; with a count, after Web Pages, and it alone shows the section", () => {
      const zero = { ...counts, sheets: 0, webpages: 0, audio: 0, topics: 0, translations: 0 };
      const view = (findingsCount?: number, c: ResourceCounts = counts) =>
        render(<ResourcesView summary={topLevelSummary([cat("Commentary", 1)])} catalog={STORY_CATALOG} basePath="/Genesis.1.1" counts={c} findingsCount={findingsCount} sheetsHref="https://voices.sefaria.org/sheets-with-ref/Genesis.1.1" />);
      const { unmount } = view(undefined);
      expect(screen.queryByRole("link", { name: /Findings/ })).toBeNull();
      unmount();
      view(0).unmount();
      expect(screen.queryByRole("link", { name: /Findings/ })).toBeNull();
      view(3);
      const res = within(screen.getByRole("region", { name: "Resources" }));
      const row = res.getByRole("link", { name: /Findings/ });
      expect(row).toHaveTextContent("(3)");
      expect(row).toHaveAttribute("href", "/Genesis.1.1?with=Findings");
      expect(res.getAllByRole("link").map((l) => l.textContent?.replace(/\s*\(.*$/, ""))).toEqual(["Sheets", "Web Pages", "Findings", "Topics", "Torah Readings"]);
      cleanup();
      view(2, zero);
      expect(within(screen.getByRole("region", { name: "Resources" })).getAllByRole("link")).toHaveLength(1);
    });

    it("no resources section until counts arrive, or when everything is zero", () => {
      withCounts(undefined);
      expect(screen.queryByRole("region", { name: "Resources" })).toBeNull();
      expect(screen.getByRole("link", { name: "Translations" })).toBeInTheDocument(); // count not known yet
    });

    it("tools: Notes always shows; no Compare Text unless panels can sit side by side", () => {
      withCounts({ ...counts, sheets: 0, webpages: 0, audio: 0, topics: 0, translations: 0 });
      expect(screen.queryByRole("region", { name: "Resources" })).toBeNull();
      expect(screen.queryByRole("link", { name: /Translations/ })).toBeNull();
      const tools = within(screen.getByRole("region", { name: "Tools" }));
      expect(tools.getAllByRole("link").map((l) => l.textContent)).toEqual(["Add to Sheet", "Dictionaries", "Notes", "Share", "Feedback", "Advanced"]);
    });
  });
});

// @feature CON-076 @feature USL-011
describe("Save to Favorites in the Tools list (a phone's Save)", () => {
  const summary = topLevelSummary([cat("Commentary", 1)]);
  const tools = () => within(screen.getByRole("region", { name: "Tools" }));
  const row = () => tools().getByRole("button", { name: /Favorites/ });

  it("is not there unless the panel offers it", () => {
    view(summary);
    expect(screen.queryByRole("button", { name: /Favorites/ })).toBeNull();
  });

  it("not saved: \"Save to Favorites\" with an outline star and no check, after Dictionaries and before Notes", async () => {
    const onToggle = vi.fn();
    render(<ResourcesView summary={summary} catalog={STORY_CATALOG} basePath="/Genesis.1.1" saveToFavorites={{ saved: false, onToggle }} />);
    expect(row()).toHaveTextContent(/^Save to Favorites$/);
    expect(row()).toHaveAttribute("aria-pressed", "false");
    expect(row().querySelector("svg")).toHaveAttribute("fill", "none");
    expect(row().querySelector("img")).toBeNull();
    const names = [...screen.getByRole("region", { name: "Tools" }).querySelectorAll("a, button")].map((e) => e.textContent);
    expect(names).toEqual(["Add to Sheet", "Dictionaries", "Save to Favorites", "Notes", "Share", "Feedback", "Advanced"]);
    await userEvent.click(row());
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("saved: \"Saved to Favorites\" with a filled star and a check after the words; the words carry the state, no tooltip", () => {
    render(<ResourcesView summary={summary} catalog={STORY_CATALOG} basePath="/Genesis.1.1" saveToFavorites={{ saved: true, onToggle: () => {} }} />);
    expect(row()).toHaveTextContent(/^Saved to Favorites$/);
    expect(row()).toHaveAttribute("aria-pressed", "true");
    expect(row().querySelector("svg")).toHaveAttribute("fill", "currentColor");
    expect(row().querySelector("img")).toHaveAttribute("src", "/icons/checkmark.svg");
    expect(row()).not.toHaveAttribute("title");
    expect(row()).not.toHaveAttribute("data-tooltip");
  });

  it("Hebrew interface: שמירה במועדפים / נשמר במועדפים", () => {
    const ui = (saved: boolean) => <InterfaceLangProvider lang="hebrew"><ResourcesView summary={summary} catalog={STORY_CATALOG} basePath="/Genesis.1.1" saveToFavorites={{ saved, onToggle: () => {} }} /></InterfaceLangProvider>;
    const { rerender } = render(ui(false));
    expect(screen.getByRole("button", { name: "שמירה במועדפים" })).toHaveAttribute("aria-pressed", "false");
    rerender(ui(true));
    expect(screen.getByRole("button", { name: "נשמר במועדפים" })).toHaveAttribute("aria-pressed", "true");
  });
});
