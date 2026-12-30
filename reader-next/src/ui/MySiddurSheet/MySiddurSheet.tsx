import { useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { initialSelection, nickname, nusachim, nusachValue, siddurValue, versionTestId, type SiddurBooks } from "~/lib/siddur/books";
import { elementProps } from "~/lib/ui/element-props";
import { Icon } from "../Icon/Icon";
import { Button } from "../Button/Button";
import styles from "./MySiddurSheet.module.css";

export interface MySiddurSheetProps {
  /** The siddurim offered, by nusach. */
  books: SiddurBooks;
  /** The siddur whose text is open: its nusach and siddur are selected when the sheet opens. */
  currentBook: string;
  loggedIn: boolean;
  /** On the way to login: every control is off and nothing closes the sheet, so the text does not flash before the page changes. */
  leaving?: boolean;
  /** "Save to my account", signed in. Called with the chosen siddur's title. */
  onSave: (book: string) => void;
  /** "Save to my account", signed out: through login or registration. */
  onLogin: (book: string) => void;
  /** "Continue without saving". */
  onContinue: (book: string) => void;
  /** ×, Escape or a tap outside. */
  onClose: () => void;
  /** Analytics: receives the sheet's root element (src/lib/analytics useMessageTracking). */
  trackingRef?: (el: HTMLElement | null) => void;
  /** Analytics: how the sheet is about to end ("close_button", "escape_key", "background_clicked"). */
  exitRef?: RefObject<string | null>;
  /** Where focus goes on close when what had it before the sheet is gone (the header's settings button). */
  fallbackFocus?: () => HTMLElement | null;
}

const TABBABLE = 'button:not([disabled]), input:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])';

/**
 * My Siddur's sheet: choose a nusach, and a siddur where the nusach has several (listed by nickname), then save the choice to the
 * account or continue without saving. A bottom sheet on a phone, a centred dialog on a wider screen; rendered into `<body>` so
 * nothing on the page sits over it. Focus moves to the dialog itself on open (no ring on a radio nobody chose), stays inside it, and
 * returns where it was on close. Escape closes the sheet only: it never reaches the panel behind it.
 *
 * @feature SHL-097 My Siddur sheet
 */
export function MySiddurSheet({ books, currentBook, loggedIn, leaving = false, onSave, onLogin, onContinue, onClose, trackingRef, exitRef, fallbackFocus }: MySiddurSheetProps) {
  const he = useInterfaceLang() === "hebrew";
  const lang = he ? "he" : "en";
  const [selection, setSelection] = useState(() => initialSelection(books, currentBook));
  const dialog = useRef<HTMLDivElement>(null);
  const close = (exit: string) => {
    if (leaving) return;
    if (exitRef) exitRef.current = exit;
    onClose();
  };
  const closeRef = useRef(close);
  closeRef.current = close;

  // Focus: to the dialog on open, back to where it was (or the settings button) on close.
  const fallbackRef = useRef(fallbackFocus);
  fallbackRef.current = fallbackFocus;
  useEffect(() => {
    const before = document.activeElement instanceof HTMLElement && document.activeElement !== document.body ? document.activeElement : null;
    dialog.current?.focus({ preventScroll: true });
    return () => {
      const to = before?.isConnected ? before : fallbackRef.current?.();
      to?.focus({ preventScroll: true });
    };
  }, []);

  // Escape, caught on the document before anything else hears it: the panel's own Escape would close the panel.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      e.preventDefault();
      closeRef.current("escape_key");
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, []);

  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Tab" || !dialog.current) return;
    // a radio group is one stop: its checked radio
    const tabbable = [...dialog.current.querySelectorAll<HTMLElement>(TABBABLE)].filter((el) => !(el instanceof HTMLInputElement && el.type === "radio") || el.checked);
    if (!tabbable.length) return e.preventDefault();
    const first = tabbable[0]!;
    const last = tabbable[tabbable.length - 1]!;
    const at = document.activeElement;
    if (e.shiftKey && (at === first || at === dialog.current)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && at === last) {
      e.preventDefault();
      first.focus();
    }
  };

  if (typeof document === "undefined") return null;
  const book = selection?.book;
  const off = !book || leaving;
  const t = (en: string, heText: string) => (he ? heText : en);

  return createPortal(
    <div ref={trackingRef} className={styles.root} lang={lang} dir={he ? "rtl" : "ltr"} onClick={(e) => e.stopPropagation()}>
      <div className={styles.overlay} data-testid="my-siddur-overlay" onClick={() => close("background_clicked")} />
      <div ref={dialog} className={styles.sheet} role="dialog" aria-modal="true" aria-labelledby="mySiddurTitle" aria-busy={leaving || undefined} tabIndex={-1} data-testid="my-siddur-sheet" onKeyDown={onKeyDown}>
        <div className={styles.header}>
          <h2 id="mySiddurTitle">{t("My Siddur", "הסידור שלי")}</h2>
          <button type="button" className={styles.close} aria-label={t("Close", "סגירה")} disabled={leaving} data-testid="my-siddur-close" onClick={() => close("close_button")}>
            <Icon name="x" size="large" />
          </button>
        </div>
        <p className={styles.prompt}>{t("Choose your nusach", "בחירת נוסח")}</p>
        <div className={styles.nusachim}>
          {nusachim(books).map((nusach) => {
            const selected = selection?.nusach === nusach.key;
            return (
              <div key={nusach.key} className={styles.nusach} data-selected={selected || undefined}>
                <label className={styles.nusachLabel}>
                  <input
                    type="radio"
                    name="mySiddurNusach"
                    checked={selected}
                    disabled={leaving}
                    data-testid={`nusach-${nusach.key}`}
                    {...elementProps("radio_button", nusachValue(books, nusach.key), { keepsOpen: true })}
                    onChange={() => nusach.books[0] && setSelection({ nusach: nusach.key, book: nusach.books[0].title })}
                  />
                  <span className={styles.nusachName}>
                    {he ? null : <span>{nusach.names.en}</span>}
                    <span className={styles.nusachNameHe} lang="he" dir="rtl">{nusach.names.he}</span>
                  </span>
                </label>
                {selected && nusach.books.length > 1 ? (
                  <div className={styles.versions} role="radiogroup" aria-label={`${t("Siddurim", "סידורים")}: ${nusach.names[lang]}`} data-testid={`versions-${nusach.key}`}>
                    {nusach.books.map((b) => (
                      <label key={b.title} className={styles.version}>
                        <input
                          type="radio"
                          name="mySiddurVersion"
                          checked={selection?.book === b.title}
                          disabled={leaving}
                          data-testid={versionTestId(b.title)}
                          {...elementProps("radio_button", siddurValue(books, nusach.key, b.title), { keepsOpen: true })}
                          onChange={() => setSelection({ nusach: nusach.key, book: b.title })}
                        />
                        <span>{nickname(books, b.title, lang)}</span>
                      </label>
                    ))}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
        <div className={styles.buttons}>
          <Button
            variant="primary"
            size="xl"
            block
            disabled={off}
            data-testid="my-siddur-save"
            data-signup-source={loggedIn ? undefined : "siddur_picker"}
            {...elementProps("button", "save_to_my_account")}
            onClick={() => book && !off && (loggedIn ? onSave(book) : onLogin(book))}
          >
            {t("Save to my account", "שמירה לחשבון שלי")}
          </Button>
          <button type="button" className={styles.quiet} disabled={off} data-testid="my-siddur-continue" {...elementProps("button", "continue_without_saving")} onClick={() => book && onContinue(book)}>
            {t("Continue without saving", "להמשיך בלי לשמור")}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
