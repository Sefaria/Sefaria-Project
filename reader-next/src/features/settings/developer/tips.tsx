/**
 * The tooltips of the Developer tab: an "i" or "?" beside a field, and the reason a button is off.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { HelpIcon, InfoIcon } from "./icons";
import styles from "./developer.module.css";

/** The id of a field's hidden tip text, for its aria-describedby. */
export const tipId = (fieldId: string) => `${fieldId}Tip`;

/** Text fields match :focus-visible on a click too, so track how focus last moved: after a pointer press the tip stays closed. */
let lastFocusByPointer = false;
if (typeof document !== "undefined") {
  document.addEventListener("pointerdown", () => void (lastFocusByPointer = true), true);
  document.addEventListener("keydown", () => void (lastFocusByPointer = false), true);
}
function keyboardFocused(node: Element): boolean {
  if (lastFocusByPointer) return false;
  try {
    return node.matches(":focus-visible");
  } catch {
    return true;
  }
}

/** Escape closes a tip wherever focus is (WCAG 1.4.13). Capture, so it hears the key before a dialog's or the page's own handling. */
function useEscape(active: boolean, onEscape: (e: KeyboardEvent) => void) {
  const handler = useRef(onEscape);
  useEffect(() => void (handler.current = onEscape));
  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") handler.current(e);
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [active]);
}

export interface InfoTipProps {
  /** The field the tip explains: its text is also hidden text the field is described by, and it opens while the field has keyboard focus. */
  fieldId: string;
  icon?: "info" | "help";
  wide?: boolean;
  /** Opens over the label instead of over the field. */
  above?: boolean;
  /** The tip holds a link: it stays open while hovered, and the icon is a real button for keyboard users (named by `label`). */
  interactive?: boolean;
  label?: string;
  /** Text before the icon that also opens the tip on hover. */
  lead?: ReactNode;
  children: ReactNode;
}

/** Hover opens it and a tap toggles it (without ticking a surrounding label's checkbox). Not a tab stop unless `interactive`. */
export function InfoTip({ fieldId, wide, icon = "info", above = false, interactive = false, label, lead, children }: InfoTipProps) {
  const [open, setOpen] = useState(false);
  const closeTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const show = () => {
    clearTimeout(closeTimer.current);
    setOpen(true);
  };
  const hideSoon = () => {
    clearTimeout(closeTimer.current);
    closeTimer.current = setTimeout(() => setOpen(false), interactive ? 200 : 0);
  };
  useEffect(() => () => clearTimeout(closeTimer.current), []);
  useEscape(open, (e) => {
    e.stopPropagation(); // only the tip closes, not the dialog around it
    clearTimeout(closeTimer.current);
    setOpen(false);
  });
  useEffect(() => {
    const field = document.getElementById(fieldId);
    if (!field) return;
    const onFocus = () => {
      if (keyboardFocused(field)) setOpen(true);
    };
    const onBlur = () => setOpen(false);
    field.addEventListener("focus", onFocus);
    field.addEventListener("blur", onBlur);
    return () => {
      field.removeEventListener("focus", onFocus);
      field.removeEventListener("blur", onBlur);
    };
  }, [fieldId]);
  return (
    <span
      className={styles.infoTip}
      onMouseEnter={show}
      onMouseLeave={hideSoon}
      onFocus={interactive ? show : undefined}
      onBlur={interactive ? (e) => { if (!e.currentTarget.contains(e.relatedTarget)) hideSoon(); } : undefined}
    >
      {lead}
      <button
        type="button"
        className={styles.infoButton}
        tabIndex={interactive ? 0 : -1}
        aria-hidden={interactive ? undefined : "true"}
        aria-label={interactive ? label : undefined}
        aria-expanded={interactive ? open : undefined}
        onClick={(e) => {
          e.preventDefault();
          setOpen((o) => !o);
        }}
      >
        {icon === "help" ? <HelpIcon /> : <InfoIcon />}
      </button>
      {open ? (
        <span className={`${styles.popover} ${wide ? styles.popoverWide : ""} ${above ? styles.popoverAbove : ""}`} aria-hidden={interactive ? undefined : "true"} role={interactive ? "tooltip" : undefined}>
          {children}
        </span>
      ) : null}
      {interactive ? null : <span id={tipId(fieldId)} hidden>{children}</span>}
    </span>
  );
}

/** Around a button that is off and its tooltip saying why. Escape hides the tooltip; it returns on the next hover or focus. */
export function TipWrap({ children }: { children: ReactNode }) {
  const [dismissed, setDismissed] = useState(false);
  const [active, setActive] = useState(false);
  const ref = useRef<HTMLSpanElement>(null);
  useEscape(active, () => setDismissed(true));
  const start = () => {
    setActive(true);
    setDismissed(false);
  };
  const end = () => {
    setActive(false);
    setDismissed(false);
  };
  return (
    <span
      ref={ref}
      className={`${styles.tipWrap} ${dismissed ? styles.isDismissed : ""}`}
      onMouseEnter={start}
      onMouseLeave={() => { if (!ref.current?.contains(document.activeElement)) end(); }}
      onFocus={() => { if (!active) start(); }}
      onBlur={(e) => { if (!ref.current?.contains(e.relatedTarget)) end(); }}
    >
      {children}
    </span>
  );
}

/** The tooltip itself, inside a TipWrap. */
export const Tip = ({ id, children }: { id: string; children: ReactNode }) => <span className={`${styles.popover} ${styles.tip}`} id={id} role="tooltip">{children}</span>;

/** The header's phone breakpoint. Phones have no tooltips, so what a tip says is plain text there. False on the server. */
const PHONE = "(max-width: 842px)";
const subscribePhone = (onChange: () => void) => {
  const mq = window.matchMedia?.(PHONE);
  mq?.addEventListener("change", onChange);
  return () => mq?.removeEventListener("change", onChange);
};
export const useIsPhone = (): boolean => useSyncExternalStore(subscribePhone, () => !!window.matchMedia?.(PHONE).matches, () => false);
