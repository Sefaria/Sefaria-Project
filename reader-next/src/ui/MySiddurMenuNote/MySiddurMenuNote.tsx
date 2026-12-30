import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { Icon } from "../Icon/Icon";
import styles from "./MySiddurMenuNote.module.css";

export interface MySiddurMenuNoteProps {
  /** The menu button the note hangs from, a sibling in the same bar: the caret points at its icon, and a tap on it closes the note. */
  anchorSelector?: string;
  /** The note is gone (×, faded out by itself, or the menu button was tapped). */
  onDone: () => void;
  /** Analytics: receives the note's element (src/lib/analytics useMessageTracking). */
  trackingRef?: (el: HTMLElement | null) => void;
  /** Analytics: how the note is about to end ("close_button", "timed_out", "menu_opened"). */
  exitRef?: RefObject<string | null>;
  /** How long the note stays before it fades by itself. */
  showForMs?: number;
}

const CARET_HALF = 9;
export const MENU_NOTE_SHOW_MS = 8000;

/**
 * "Your siddur is saved": a note hung under the phone's menu button after the first save, pointing the reader to "My Siddur" in the
 * menu. It fades by itself after eight seconds (not while it is hovered or holds focus), and closes on its × or a tap on the menu
 * button. Its parent must be positioned: the note is absolute under it.
 *
 * @feature SHL-101 My Siddur in the phone menu
 */
export function MySiddurMenuNote({ anchorSelector = '[aria-controls="mobile-nav"]', onDone, trackingRef, exitRef, showForMs = MENU_NOTE_SHOW_MS }: MySiddurMenuNoteProps) {
  const he = useInterfaceLang() === "hebrew";
  const note = useRef<HTMLDivElement | null>(null);
  const [fading, setFading] = useState(false);
  const [held, setHeld] = useState(false);
  const done = useRef(onDone);
  done.current = onDone;
  const end = (exit: string) => {
    if (exitRef) exitRef.current = exit;
    done.current();
  };
  const endRef = useRef(end);
  endRef.current = end;

  // The caret under the middle of the menu button, wherever the note's own box starts; a tap on that button opens the menu the note
  // points to, so the note has done its work.
  useLayoutEffect(() => {
    const el = note.current;
    const button = el?.parentElement?.querySelector<HTMLElement>(anchorSelector);
    if (!button || !el) return;
    const measure = () => {
      const b = (button.querySelector("svg, img") ?? button).getBoundingClientRect();
      const n = el.getBoundingClientRect();
      const centre = b.left + b.width / 2;
      const fromStart = getComputedStyle(el).direction === "rtl" ? n.right - centre : centre - n.left;
      el.style.setProperty("--my-siddur-caret-start", `${Math.round(fromStart - CARET_HALF)}px`);
    };
    measure();
    const onTap = () => endRef.current("menu_opened");
    button.addEventListener("click", onTap);
    window.addEventListener("resize", measure);
    return () => {
      button.removeEventListener("click", onTap);
      window.removeEventListener("resize", measure);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the button the note was hung from, read once
  }, []);

  // Fades by itself after a few seconds; touching or focusing it holds it, and brings it back mid-fade.
  useEffect(() => {
    if (held) return;
    const t = setTimeout(() => setFading(true), showForMs);
    return () => clearTimeout(t);
  }, [held, showForMs]);
  const hold = () => {
    setHeld(true);
    setFading(false);
  };

  const body = he ? "לחיצה על {name} בתפריט תחזיר אותך בדיוק לנוסח שלך." : "Tap {name} in the menu to get back to your nusach anytime.";
  const [before, after] = body.split("{name}");
  const setRefs = (el: HTMLDivElement | null) => {
    note.current = el;
    trackingRef?.(el);
  };

  return (
    <div
      ref={setRefs}
      className={styles.note}
      data-fading={fading || undefined}
      data-testid="my-siddur-menu-note"
      role="status"
      lang={he ? "he" : "en"}
      dir={he ? "rtl" : "ltr"}
      onMouseEnter={hold}
      onMouseLeave={() => setHeld(false)}
      onFocus={hold}
      onBlur={() => setHeld(false)}
      onAnimationEnd={(e) => {
        if (fading && e.target === e.currentTarget) end("timed_out");
      }}
    >
      <span className={styles.caret} aria-hidden="true" />
      <div className={styles.body}>
        <p className={styles.title}>{he ? "הסידור שלך נשמר" : "Your siddur is saved"}</p>
        <p className={styles.sub}>
          {before}
          <span className={styles.name}><Icon name="book-bookmark" color="default" className={styles.icon} /> {he ? "הסידור שלי" : "My Siddur"}</span>
          {after}
        </p>
      </div>
      <button type="button" className={styles.close} aria-label={he ? "סגירה" : "Close"} data-testid="my-siddur-menu-note-close" onClick={() => end("close_button")}>
        <Icon name="x" />
      </button>
    </div>
  );
}
