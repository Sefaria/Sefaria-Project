import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { InterfaceLangProvider } from "~/lib/i18n/interface-lang";
import { Segment, type SegmentProps } from "./Segment";

const he = { html: "בְּרֵאשִׁית בָּרָא", lang: "he", dir: "rtl" as const };
const en = { html: "When God began to create", lang: "en", dir: "ltr" as const };
const base: SegmentProps = { segmentRef: "Genesis 1:1", address: "1", primary: he, translation: en, language: "bilingual" };

// @feature TXD-043 @feature TXD-031
describe("which sides are shown", () => {
  it("bilingual shows both versions", () => {
    render(<Segment {...base} />);
    expect(screen.getByText("When God began to create")).toBeInTheDocument();
    expect(screen.getByText("בְּרֵאשִׁית בָּרָא")).toBeInTheDocument();
  });
  it("english hides the primary", () => {
    render(<Segment {...base} language="english" />);
    expect(screen.queryByText("בְּרֵאשִׁית בָּרָא")).toBeNull();
    expect(screen.getByText("When God began to create")).toBeInTheDocument();
  });
  it("hebrew hides the translation", () => {
    render(<Segment {...base} language="hebrew" />);
    expect(screen.queryByText("When God began to create")).toBeNull();
  });
  it("english falls back to the primary when there is no translation", () => {
    render(<Segment {...base} translation={undefined} language="english" />);
    expect(screen.getByText("בְּרֵאשִׁית בָּרָא")).toBeInTheDocument();
  });
  it("renders nothing for a segment with no text", () => {
    const { container } = render(<Segment {...base} primary={{ ...he, html: "  " }} translation={undefined} />);
    expect(container).toBeEmptyDOMElement();
  });
  it("marks the arrangement so layouts can style it", () => {
    const { container } = render(<Segment {...base} />);
    expect(container.querySelector("[data-sides='both']")).not.toBeNull();
  });
});

// @feature TXD-045
describe("gutter number", () => {
  it("uses English numerals in an English interface", () => {
    render(<Segment {...base} address="12" />);
    expect(screen.getByText("12")).toBeInTheDocument();
  });
  it("uses Hebrew numerals in a Hebrew interface (bilingual)", () => {
    render(<InterfaceLangProvider lang="hebrew"><Segment {...base} address="12" /></InterfaceLangProvider>);
    expect(screen.getByText("יב")).toBeInTheDocument();
  });
  it("shows an English numeral beside a Hebrew-only segment in an English panel", () => {
    render(<Segment {...base} translation={undefined} language="english" address="3" />);
    expect(screen.getByText("3")).toBeInTheDocument();
  });
  it("omits the number when no address is given (liturgy, dictionaries)", () => {
    render(<Segment {...base} address={undefined} />);
    expect(screen.queryByText("1")).toBeNull();
  });
  it("hides the gutter from assistive technology (the group is named by its ref)", () => {
    render(<Segment {...base} />);
    expect(screen.getByRole("group", { name: "Genesis 1:1" })).toBeInTheDocument();
  });
});

describe("connections dot", () => {
  it("scales opacity with the count and announces it", () => {
    const { container } = render(<Segment {...base} linkCount={50} />);
    expect(container.querySelector<HTMLElement>("span[style*='opacity']")!.style.opacity).toBe("0.7");
    expect(screen.getByText("50 connections available")).toBeInTheDocument();
  });
  it("is invisible with no connections and says nothing", () => {
    const { container } = render(<Segment {...base} linkCount={0} />);
    expect(container.querySelector<HTMLElement>("span[style*='opacity']")!.style.opacity).toBe("0");
    expect(screen.queryByText(/connections available/)).toBeNull();
  });
  it("is absent when the count is unknown", () => {
    const { container } = render(<Segment {...base} />);
    expect(container.querySelector("span[style*='opacity']")).toBeNull();
  });
});

// @feature TXD-048 @feature TXD-049 @feature TXD-050
describe("selecting a segment", () => {
  it("is not interactive without onSelect", () => {
    render(<Segment {...base} />);
    expect(screen.getByRole("group")).not.toHaveAttribute("tabindex");
  });
  it("is a tab stop when it can be chosen, as every verse on sefaria.org is", () => {
    render(<Segment {...base} onSelect={vi.fn()} />);
    expect(screen.getByRole("group")).toHaveAttribute("tabindex", "0");
  });
  it("selects on click", async () => {
    const onSelect = vi.fn();
    render(<Segment {...base} onSelect={onSelect} />);
    await userEvent.click(screen.getByText("When God began to create"));
    expect(onSelect).toHaveBeenCalledWith("Genesis 1:1");
  });
  // @feature SHL-096
  it("has a second empty slot where the verse's text starts, outside the text too", () => {
    const { container } = render(<Segment {...base} />);
    const slots = [...container.querySelectorAll("[data-decorations]")];
    expect(slots.map((s) => s.getAttribute("data-decorations"))).toEqual(["", "inline-start"]);
    const start = slots[1]!;
    expect(start.parentElement).toBe(screen.getByRole("group"));
    expect(start).toBeEmptyDOMElement();
    expect(start).toHaveAttribute("data-no-select", "true");
  });
  // @feature SHL-095
  it("has an empty slot for a surface's decorations, outside the text, where a click does not select the verse", async () => {
    const onSelect = vi.fn();
    const { container } = render(<Segment {...base} onSelect={onSelect} />);
    const slot = container.querySelector("[data-decorations]")!;
    expect(slot.parentElement).toBe(screen.getByRole("group"));
    expect(slot).toBeEmptyDOMElement();
    expect(slot).toHaveAttribute("data-no-select", "true");
    expect(container.querySelector("p [data-decorations]")).toBeNull();
    const mark = document.createElement("button");
    mark.textContent = "Reader One";
    slot.append(mark);
    await userEvent.click(mark);
    expect(onSelect).not.toHaveBeenCalled();
  });
  it("selects with Enter and Space when focused", async () => {
    const onSelect = vi.fn();
    render(<Segment {...base} onSelect={onSelect} />);
    screen.getByRole("group").focus();
    await userEvent.keyboard("{Enter}");
    await userEvent.keyboard(" ");
    expect(onSelect).toHaveBeenCalledTimes(2);
  });
  it("does not select when a citation inside the text is clicked", async () => {
    const onSelect = vi.fn();
    const onRefClick = vi.fn();
    render(
      <Segment
        {...base}
        translation={{ ...en, html: 'see <a class="refLink" href="Exodus.12.2" data-ref="Exodus 12:2">Exodus 12</a>' }}
        onSelect={onSelect}
        onRefClick={onRefClick}
      />,
    );
    await userEvent.click(screen.getByRole("link", { name: "Exodus 12" }));
    expect(onRefClick).toHaveBeenCalledWith("Exodus 12:2", expect.anything());
    expect(onSelect).not.toHaveBeenCalled();
  });
  it("does not select when a footnote marker is clicked", async () => {
    const onSelect = vi.fn();
    render(<Segment {...base} translation={{ ...en, html: 'x<sup class="footnote-marker">a</sup><i class="footnote">n</i>' }} onSelect={onSelect} />);
    await userEvent.click(screen.getByRole("button", { name: "a" }));
    expect(onSelect).not.toHaveBeenCalled();
  });
  it("reflects the highlight", () => {
    const { container } = render(<Segment {...base} highlighted />);
    expect(container.querySelector("[data-highlighted='true']")).not.toBeNull();
  });

  // @feature TXD-057 Text selection and double-click guard
  it("a click that ends a text selection does not choose the verse", async () => {
    const onSelect = vi.fn();
    render(<Segment {...base} onSelect={onSelect} />);
    const body = screen.getByRole("group");
    const range = document.createRange();
    range.selectNodeContents(body.querySelector("p")!);
    window.getSelection()!.removeAllRanges();
    window.getSelection()!.addRange(range);
    fireEvent.click(body); // the click a browser sends at the end of a drag (the selection is still there)
    expect(onSelect).not.toHaveBeenCalled();
    window.getSelection()!.removeAllRanges();
    fireEvent.click(body);
    expect(onSelect).toHaveBeenCalledOnce();
  });
});

// @feature TXD-045 @feature TXT-025
describe("rules found by comparing with sefaria.org (parity run)", () => {
  it("English only, the translation has a blank (whitespace) entry here: the row stays blank (Arukh HaShulchan 1:11)", () => {
    render(<Segment {...base} language="english" translation={{ ...en, html: "  " }} />);
    expect(screen.getByRole("group")).toBeInTheDocument();
    expect(screen.queryByText("בְּרֵאשִׁית בָּרָא")).toBeNull();
    expect(screen.getByText("1")).toBeInTheDocument();
  });
  it("English only, the translation entry is an empty string: no entry, the Hebrew shows (Arukh HaShulchan 5:1)", () => {
    render(<Segment {...base} language="english" translation={{ ...en, html: "" }} />);
    expect(screen.getByText("בְּרֵאשִׁית בָּרָא")).toBeInTheDocument();
  });
  it("a Hebrew translation on its own is numbered in Hebrew even in an English panel (Zohar: the panel's label language)", () => {
    render(<Segment {...base} language="english" labelLang="he" primary={undefined} translation={he} address="3" />);
    expect(screen.getByText("ג")).toBeInTheDocument();
  });
  it("a Hebrew primary on its own (no translation) is numbered in English in an English panel", () => {
    render(<Segment {...base} language="english" translation={undefined} address="3" />);
    expect(screen.getByText("3")).toBeInTheDocument();
  });
  it("a Hebrew primary on its own keeps digits even when the panel's labels are Hebrew (legacy would show no number)", () => {
    render(<Segment {...base} language="english" labelLang="he" translation={undefined} address="3" />);
    expect(screen.getByText("3")).toBeInTheDocument();
  });
  it("numbers follow the panel's label language in a bilingual panel", () => {
    render(<Segment {...base} language="bilingual" labelLang="he" address="3" />);
    expect(screen.getByText("ג")).toBeInTheDocument();
  });
});

// @feature TXD-026 Bilingual image rule (legacy VersionContent): both sides a picture → only the translation's is shown
describe("images", () => {
  const heImg = { ...he, html: '<img src="https://textimages.sefaria.org/a-he.png" alt="תרשים">' };
  const enImg = { ...en, html: '<img src="https://textimages.sefaria.org/a-en.png" alt="Diagram">' };
  it("bilingual with an image on both sides shows the translation's only", () => {
    const { container } = render(<Segment {...base} primary={heImg} translation={enImg} />);
    const imgs = [...container.querySelectorAll("img")].map((i) => i.getAttribute("src"));
    expect(imgs).toEqual(["https://textimages.sefaria.org/a-en.png"]);
    expect(screen.getByText("Diagram")).toBeInTheDocument(); // the caption
    expect(container.querySelector('[data-side="primary"]')).toBeEmptyDOMElement(); // the column stays
  });
  it("one side alone shows its own image; an image beside text keeps both", () => {
    const { container: heOnly } = render(<Segment {...base} primary={heImg} translation={enImg} language="hebrew" />);
    expect(heOnly.querySelector("img")!.getAttribute("src")).toBe("https://textimages.sefaria.org/a-he.png");
    const { container: mixed } = render(<Segment {...base} primary={heImg} />);
    expect(mixed.querySelectorAll("img")).toHaveLength(1);
    expect(screen.getAllByText("When God began to create").length).toBeGreaterThan(0);
  });
});

// The gutter CSS (Segment.module.css) places the number from these attributes: which sides show, and each side's direction.
// @feature TXD-045
describe("attributes the number's placement reads", () => {
  it("a lone side says which side it is and its direction", () => {
    const { container } = render(<Segment {...base} translation={undefined} primary={en} />);
    expect(container.querySelector("[data-sides='primary'] > p > [data-side='primary'][dir='ltr']")).not.toBeNull();
  });
  it("a lone Hebrew translation in English mode is marked rtl", () => {
    const { container } = render(<Segment {...base} translation={{ ...he }} language="english" />);
    expect(container.querySelector("[data-sides='translation'] > p > [data-side='translation'][dir='rtl']")).not.toBeNull();
  });
  it("both sides are marked for side-by-side columns", () => {
    const { container } = render(<Segment {...base} />);
    expect(container.querySelectorAll("[data-sides='both'] > p > [data-side]")).toHaveLength(2);
  });
});
