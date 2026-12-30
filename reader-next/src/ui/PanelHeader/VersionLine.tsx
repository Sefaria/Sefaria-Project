import { useEffect, useRef, useState } from "react";
import { InterfaceText } from "../InterfaceText/InterfaceText";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { dirFor } from "~/lib/i18n/direction";
import type { LabelLang } from "~/lib/reader/labels";
import styles from "./VersionLine.module.css";

export interface VersionLineProps {
  attribution?: { text: string; lang: LabelLang };
  /** The translation's name as the header shows it (short title; in parentheses after an attribution). */
  version?: string;
  /** "Change translation": given only where there is another translation to change to. */
  change?: { onClick: () => void; book: string; versionTitle: string; category?: string };
}

/** The books whose link was already reported as shown: once a book in a page's life, as the old header. */
const shownFor = new Set<string>();

/**
 * The line under the title in a text panel's bar: the edition's attribution and the translation's name, cut with an ellipsis, then the
 * "Change translation" link, which never is. It reads "Change" on a phone and in a panel 600px wide or less; its accessible name is
 * always the full one. A name that is cut off shows whole in a card while a mouse is over it; Escape hides the card.
 *
 * @feature VER-005 Version title subtitle in text header @feature TXD-064 Change translation link
 */
export function VersionLine({ attribution, version, change }: VersionLineProps) {
  const he = useInterfaceLang() === "hebrew";
  const line = useRef<HTMLSpanElement>(null);
  const [tip, setTip] = useState<string>();
  useEffect(() => {
    if (!tip) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation(); // before the panel's own Escape, which would close the panel
      setTip(undefined);
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [tip]);
  return (
    <div className={styles.row} data-version-line="">
      <span
        className={styles.tipBox}
        data-tooltip={tip}
        onPointerEnter={(e) => {
          const el = line.current;
          if (e.pointerType === "touch" || !el || el.scrollWidth <= el.clientWidth + 1) return;
          setTip([attribution?.text, version].filter(Boolean).join(" "));
        }}
        onPointerLeave={() => setTip(undefined)}
      >
        <span className={styles.line} dir="auto" ref={line} aria-live="polite">
          {attribution ? <span className={styles.attribution} lang={attribution.lang} dir={dirFor(attribution.lang)}>{attribution.text}</span> : null}
          {attribution && version ? " " : null}
          {/* the version's name is always set as English, left to right (sefaria.org's `.en` span), whatever the interface */}
          {version ? <span lang="en" dir="ltr">{version}</span> : null}
        </span>
      </span>
      {change ? <ChangeTranslation key={change.book} {...change} label={he ? "החלפת תרגום" : "Change translation"} /> : null}
    </div>
  );
}

function ChangeTranslation({ onClick, book, versionTitle, category, label }: NonNullable<VersionLineProps["change"]> & { label: string }) {
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const el = button.current;
    // the tracker listens at the document: an event stopped here is not reported again
    const once = (e: Event) => (shownFor.has(book) ? e.stopPropagation() : void shownFor.add(book));
    el?.addEventListener("scrollIntoView", once);
    return () => el?.removeEventListener("scrollIntoView", once);
  }, [book]);
  return (
    <button
      ref={button}
      type="button"
      className={styles.change}
      aria-label={label}
      data-anl-event="element_clicked:click|element_shown:scrollIntoView"
      data-anl-flow="reader"
      data-anl-element_type="link"
      data-anl-element_value="change_translation"
      data-anl-item_type="translation"
      data-anl-item_id={versionTitle}
      data-anl-book={book}
      data-anl-category={category}
      onClick={onClick}
    >
      <span className={styles.long} aria-hidden="true">{label}</span>
      <span className={styles.short} aria-hidden="true"><InterfaceText en="Change" he="החלפה" /></span>
    </button>
  );
}
