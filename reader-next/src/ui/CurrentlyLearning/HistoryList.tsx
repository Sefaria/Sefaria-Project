import { useEffect, useLayoutEffect, useRef, useState, type MouseEvent, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import type { BookLookup, RecentBooks } from "~/lib/user/recent-books";
import { InterfaceText } from "../InterfaceText/InterfaceText";
import { Popover } from "../Popover/Popover";
import { AllHistoryLink, CurrentlyLearningRow, EmptySlot, EmptyStateMessage, HistoryIconButton, HistoryOffNote, LoadError, Message, SampleRows, SignInLinks, cx, type HistoryIconButtonProps } from "./parts";
import { Icon } from "../Icon/Icon";
import styles from "./CurrentlyLearning.module.css";

/** How many texts the desktop drop-down shows (the drawer shows as many as fit). */
export const DROPDOWN_LIMIT = 5;
const CLICK_EVENT = "nav_clicked";

export interface HistoryListData {
  /** The reader's recent books; undefined while none are on hand. */
  books?: RecentBooks;
  /** The last load failed. */
  failed?: boolean;
  onRetry: () => void;
  signedIn: boolean;
  /** The reader keeps a reading history (off: a note with a link to turn it back on). */
  historyOn: boolean;
  /** The address to come back to after signing in. */
  next: string;
  lookup?: BookLookup;
}

/**
 * How many of the `rowCount` rows fit in `bodyRef` (the drawer's body, which takes the room under its title) above the footer.
 * Every row is rendered and measured, and again when the window resizes. Null until measured.
 */
function useRowsThatFit(bodyRef: RefObject<HTMLDivElement | null>, enabled: boolean, rowCount: number): number | null {
  const [measured, setMeasured] = useState<{ rowCount: number; fit: number } | null>(null);
  const fit = measured && measured.rowCount === rowCount ? measured.fit : null;
  // eslint-disable-next-line react-hooks/exhaustive-deps -- measured after every render until a count is known: the rows' heights come from the layout, not from state
  useLayoutEffect(() => {
    const body = bodyRef.current;
    if (!enabled || fit !== null || !body) return;
    const room = body.getBoundingClientRect().bottom - (body.querySelector<HTMLElement>("[data-cl-footer]")?.offsetHeight ?? 0);
    const fitting = Array.from(body.querySelectorAll("[data-book]")).filter((row) => Math.floor(row.getBoundingClientRect().bottom) <= room);
    setMeasured({ rowCount, fit: Math.max(1, fitting.length) });
  });
  useEffect(() => {
    if (!enabled) return undefined;
    const measureAgain = () => setMeasured(null);
    window.addEventListener("resize", measureAgain);
    return () => window.removeEventListener("resize", measureAgain);
  }, [enabled]);
  return fit;
}

/** The list's content in each state. `inDrawer`: the phone drawer, which shows as many rows as fit. */
export function HistoryListBody({ books, failed, onRetry, signedIn, historyOn, next, lookup, inDrawer }: HistoryListData & { inDrawer?: boolean }) {
  const bodyRef = useRef<HTMLDivElement>(null);
  const rowCount = books?.items.length ?? 0;
  const fitsMany = !!inDrawer && signedIn && rowCount > 1;
  const fit = useRowsThatFit(bodyRef, fitsMany, rowCount);

  if (!historyOn || (!books && failed)) {
    return <div className={styles.clPanelBody}>{historyOn ? <LoadError clickEvent={CLICK_EVENT} onRetry={onRetry} /> : <HistoryOffNote clickEvent={CLICK_EVENT} />}</div>;
  }
  if (!books) {
    // nothing on hand yet: the panel keeps its size, with no "Loading…" to flash
    return (
      <div className={cx(styles.clPanelBody, styles.clPending)} aria-busy="true">
        <SampleRows />
        {signedIn ? (
          <div className={styles.clFooter}>
            <AllHistoryLink clickEvent={CLICK_EVENT} />
          </div>
        ) : null}
      </div>
    );
  }
  if (!signedIn) {
    const first = books.items[0];
    return (
      <div className={styles.clPanelBody}>
        {first ? (
          <ul className={styles.clList}>
            <CurrentlyLearningRow item={first} position={1} clickEvent={CLICK_EVENT} lookup={lookup} />
          </ul>
        ) : (
          <>
            <Message>
              <InterfaceText en="The most recent text you've learned will always appear here." he="הטקסט האחרון שלמדת תמיד יופיע כאן." />
            </Message>
            <SampleRows count={1} />
          </>
        )}
        <div className={styles.clPitch}>
          <p className={styles.clSignUpPrompt}>
            <InterfaceText
              en={<>Want to keep your place in <b>all</b> your texts? Sign up or log in for free.</>}
              he={<>רוצה לשמור את המקום שלך ב<b>כל</b> הטקסטים? אפשר להירשם או להתחבר בחינם.</>}
            />
          </p>
          <SignInLinks source="currently_learning_history_menu" next={next} clickEvent="nav_clicked" />
        </div>
      </div>
    );
  }
  if (!books.items.length) {
    return (
      <div className={cx(styles.clPanelBody, styles.clEmpty)}>
        <EmptyStateMessage />
        <SampleRows />
      </div>
    );
  }
  const items = inDrawer ? books.items : books.items.slice(0, DROPDOWN_LIMIT);
  const shown = fitsMany ? (fit ?? items.length) : items.length;
  return (
    <div className={cx(styles.clPanelBody, fitsMany && styles.clFitRows)} ref={bodyRef}>
      <ul className={cx(styles.clList, shown < items.length && styles.clRowsCut)}>
        {items.slice(0, shown).map((item, i) => (
          <CurrentlyLearningRow key={item.book} item={item} position={i + 1} clickEvent={CLICK_EVENT} lookup={lookup} />
        ))}
      </ul>
      {items.length === 1 ? <EmptySlot className={styles.clPanelSlot} /> : null}
      <div className={styles.clFooter} data-cl-footer="">
        <AllHistoryLink clickEvent={CLICK_EVENT} total={books.total} />
      </div>
    </div>
  );
}

export interface HistoryMenuProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** A prompt points at the icon. */
  active?: boolean;
  /** The list's content, rendered only while open (so it loads on each open). */
  children: ReactNode;
}

/**
 * Desktop: the site header's history icon and its drop-down (the old CurrentlyLearningHeaderDropdown).
 *
 * @feature USL-014 Currently learning: recent books
 */
export function HistoryDropdown({ open, onOpenChange, active, children }: HistoryMenuProps) {
  const lang = useInterfaceLang();
  const label = lang === "hebrew" ? "בלימוד כעת" : "Currently Learning";
  // a link in the list navigates in the app: the list closes
  const onClick = (e: MouseEvent<HTMLDivElement>) => {
    if ((e.target as Element).closest("a[href]")) onOpenChange(false);
  };
  return (
    <Popover
      open={open}
      onOpenChange={onOpenChange}
      label={label}
      panelClassName={styles.clDropdownMenu}
      trigger={(p) => <HistoryIconButton {...(p as unknown as HistoryIconButtonProps)} open={open} place="site" active={active} data-testid="history-menu" />}
    >
      <div className={cx(styles.currentlyLearning, styles.clDropdownPanel)} lang={lang === "hebrew" ? "he" : "en"} dir={lang === "hebrew" ? "rtl" : "ltr"} data-anl-nav_location="history_menu" onClick={onClick}>
        <h2 className={styles.clHeading}>
          <InterfaceText en="Currently Learning" he="בלימוד כעת" />
        </h2>
        {children}
      </div>
    </Popover>
  );
}

const FOCUSABLE = 'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Phones: a drawer from the trailing edge over a dimmed page. Focus stays in it while it is open. */
function HistoryDrawer({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  const lang = useInterfaceLang();
  const drawerRef = useRef<HTMLDivElement>(null);
  // the latest onClose, so the drawer is set up once however often its opener renders
  const close = useRef(onClose);
  useEffect(() => void (close.current = onClose));
  useEffect(() => {
    const onClose = () => close.current();
    const drawer = drawerRef.current;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    drawer?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") return onClose();
      if (e.key !== "Tab" || !drawer) return;
      const stops = Array.from(drawer.querySelectorAll<HTMLElement>(FOCUSABLE));
      const first = stops[0];
      const last = stops[stops.length - 1];
      if (!first || !last) return;
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      previous?.focus();
    };
  }, []);
  const onClick = (e: MouseEvent<HTMLDivElement>) => {
    if ((e.target as Element).closest("a[href]")) onClose();
  };
  const titleId = "cl-drawer-title";
  return createPortal(
    <div className={styles.clDrawerBox} data-anl-nav_location="history_menu">
      <div className={styles.clDrawerScrim} onClick={onClose} />
      <div className={cx(styles.currentlyLearning, styles.clDrawer)} role="dialog" aria-modal="true" aria-labelledby={titleId} data-testid="history-drawer" lang={lang === "hebrew" ? "he" : "en"} dir={lang === "hebrew" ? "rtl" : "ltr"} ref={drawerRef} onClick={onClick}>
        <div className={styles.clDrawerHeader}>
          <h2 className={styles.clHeading} id={titleId}>
            <InterfaceText en="Currently Learning" he="בלימוד כעת" />
          </h2>
          <button type="button" className={styles.clDrawerClose} aria-label={lang === "hebrew" ? "סגירה" : "Close"} onClick={onClose}>
            <Icon name="x" size="large" />
          </button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  );
}

/**
 * Phones: the history icon at the end of the site header, or in the reader bar, and its drawer (the old
 * CurrentlyLearningMobileButton).
 *
 * @feature USL-014 Currently learning: recent books
 */
export function HistoryDrawerButton({ open, onOpenChange, active, place, children }: HistoryMenuProps & { place: "phone" | "bar" }) {
  return (
    <>
      <HistoryIconButton open={open} place={place} active={active} aria-haspopup="dialog" onClick={() => onOpenChange(true)} data-testid={`history-drawer-button-${place}`} />
      {open ? <HistoryDrawer onClose={() => onOpenChange(false)}>{children}</HistoryDrawer> : null}
    </>
  );
}
