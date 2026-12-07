/**
 * The shell's half of a text open beside the social page (src/lib/surfaces/beside.ts, contract 1.1 openBeside): while the address is
 * a text with `ctx=social.beside` and the `social` lab is on, the social page's column at the inline start of the page row and the
 * control that closes the text. The server renders the empty column (the text beside it does not move when the page arrives); after
 * hydration the column gets the page view's element (SurfaceMount.tsx, its own chunk), moved from /social still mounted.
 *
 * @feature SHL-079 A text beside the social page
 */
import { lazy, Suspense, useEffect, useState, useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { useLocation, useRouter } from "@tanstack/react-router";
import { useLab } from "~/features/reader-state/labs";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import {
  besideCollapsed,
  besidePhonePage,
  isBeside,
  roomOf,
  setBesideCollapsed,
  setBesidePhonePage,
  subscribeBesideCollapsed,
  subscribeBesidePhonePage,
  withTransition,
} from "~/lib/surfaces/beside";
import { setSolePanelClose } from "~/lib/reader/sole-panel-close";
import styles from "./SurfaceBeside.module.css";

const SurfaceBesideMount = lazy(() => import("./SurfaceMount").then((m) => ({ default: m.SurfaceBesideMount })));

/** Is a text open beside the social page (and the lab on)? */
export function useBeside(): boolean {
  const on = useLab("social");
  const loc = useLocation();
  return on && isBeside({ pathname: loc.pathname, search: loc.searchStr ?? "" });
}

/** The live room the text beside the social page belongs to, or null (Sefaria Social spec 066). */
export function useBesideRoom(): string | null {
  const loc = useLocation();
  return roomOf({ pathname: loc.pathname, search: loc.searchStr ?? "" });
}

/** On a phone beside a live room's text, is Social's page shown instead of the text (src/lib/surfaces/beside.ts)? */
export const useBesidePhonePage = (): boolean => useSyncExternalStore(subscribeBesidePhonePage, besidePhonePage, () => false);

/** Is the text beside the social page collapsed to its rail (src/lib/surfaces/beside.ts)? */
export const useBesideCollapsed = (): boolean => useSyncExternalStore(subscribeBesideCollapsed, besideCollapsed, () => false);

/** Collapse or expand the social page's column, as a view transition (the column folds to its rail, or opens again). */
function setCollapsed(next: boolean) {
  void withTransition(async () => {
    flushSync(() => setBesideCollapsed(next));
  }, next ? "close" : "open");
}

/** The social page's column beside the text. */
let hydratedOnce = false;

export function SurfaceBesidePane() {
  // after the first hydration, a pane mounted by a navigation renders its content at once (the page's element is waiting for it)
  const [hydrated, setHydrated] = useState(hydratedOnce);
  useEffect(() => {
    hydratedOnce = true;
    setHydrated(true);
  }, []);
  // closing the text forgets a collapse: the next text opened beside the page comes in with the column open
  useEffect(() => () => setBesideCollapsed(false), []);
  const lang = useInterfaceLang();
  return (
    // data-reader-state-ui: reading or scrolling the feed beside a followed shiur is not the person moving the reader (follow me
    // breaks away on the person's own input: src/lib/reader-state/sefaria/host.ts onLocalInput)
    <aside className={styles.pane} aria-label={lang === "hebrew" ? "רשת חברתית" : "Social"} data-social-beside="pane" data-reader-state-ui="" id="social-beside-pane">
      {hydrated && (
        <Suspense fallback={null}>
          <SurfaceBesideMount />
        </Suspense>
      )}
    </aside>
  );
}

/**
 * On a phone, the floating "Back to feed" button (on desktop the text's own close button does it: TextPanel.tsx). Escape closes
 * the text too, unless something used the key first (the panel's own handler, a menu, a dialog, a field).
 */
export function SurfaceBesideClose() {
  return useBesideRoom() ? <RoomPageToggle /> : <TextClose />;
}

/**
 * In a live room (Sefaria Social spec 066) nothing here ends the session: only Social's Leave room does. On a phone the floating
 * button switches between the room's text and Social's page instead (the text covers the page there); Escape and the text's own
 * close button do nothing to the room.
 */
function RoomPageToggle() {
  const shown = useBesidePhonePage();
  const he = useInterfaceLang() === "hebrew";
  // the text's own close button (TextPanel.tsx reads this) brings Social into view and leaves the room's text where it is: leaving
  // is Social's Leave room
  useEffect(
    () =>
      setSolePanelClose({
        label: { en: "Show Social beside the room's text", he: "הצגת הרשת החברתית לצד טקסט החדר" },
        close: () => {
          setBesideCollapsed(false);
          setBesidePhonePage(true);
        },
      }),
    [],
  );
  // leaving the room's text for good forgets the choice
  useEffect(() => () => setBesidePhonePage(false), []);
  const label = shown ? (he ? "חזרה לטקסט" : "Back to the text") : he ? "חזרה לחדר" : "Return to room";
  return (
    <button type="button" className={styles.close} onClick={() => setBesidePhonePage(!shown)} aria-pressed={shown} aria-controls="social-beside-pane" data-social-beside="room-toggle" data-reader-state-ui="">
      <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
        <path d="M10 3L5 8l5 5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      </svg>
      <span>{label}</span>
    </button>
  );
}

function TextClose() {
  const router = useRouter();
  const lang = useInterfaceLang();
  const he = lang === "hebrew";
  const label = { en: "Close the text and go back to the feed", he: "סגירת הטקסט וחזרה לפיד" };
  const close = () => void import("~/lib/surfaces/beside").then((m) => m.closeBeside(router as never));
  // on desktop the text's own close button does it (TextPanel.tsx reads this)
  useEffect(() => setSolePanelClose({ label, close }), [router]); // eslint-disable-line react-hooks/exhaustive-deps -- label and close are stable for a router
  // Escape closes it too, unless something on the page used the key first (a menu, a dialog, the sidebar)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
      const t = e.target as HTMLElement | null;
      if (t?.closest("input, textarea, select, [contenteditable=true], [role=dialog], dialog, [aria-modal=true]")) return;
      if (document.querySelector("[role=dialog], dialog[open], [aria-modal=true]")) return;
      close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  return (
    <button type="button" className={styles.close} onClick={close} aria-label={he ? label.he : label.en} data-social-beside="close">
      <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
        <path d="M10 3L5 8l5 5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      </svg>
      <span>{he ? "חזרה לפיד" : "Back to feed"}</span>
    </button>
  );
}

/**
 * Collapse the social page's column to a rail at the inline start, so the text takes the row, and open it again. Open: a small tab on
 * the seam between the page and the text. Collapsed: the rail, which names the page. Desktop only (on a phone the text already covers
 * the page and "Back to feed" returns to it). Both are marked as reader-state controls, so pressing them never counts as breaking away
 * from a followed shiur.
 */
export function SurfaceBesideToggle() {
  const collapsed = useBesideCollapsed();
  const he = useInterfaceLang() === "hebrew";
  // in a live room the column shows any of Social's pages (the room's, the feed, a profile): it is named for Social (spec 066)
  const room = useBesideRoom() !== null;
  if (collapsed) {
    const label = room ? (he ? "הצגת הרשת החברתית" : "Show Social") : he ? "הצגת הפיד" : "Show the feed";
    return (
      <button type="button" className={styles.rail} onClick={() => setCollapsed(false)} aria-expanded="false" aria-controls="social-beside-pane" aria-label={label} title={label} data-social-beside="expand" data-reader-state-ui="">
        <Chevron />
        <span className={styles.railTitle}>{room ? (he ? "חברתי" : "Social") : he ? "פיד" : "Feed"}</span>
      </button>
    );
  }
  const label = room ? (he ? "כיווץ הרשת החברתית לצד" : "Collapse Social to the side") : he ? "כיווץ הפיד לצד" : "Collapse the feed to the side";
  return (
    <button type="button" className={styles.collapse} onClick={() => setCollapsed(true)} aria-expanded="true" aria-controls="social-beside-pane" aria-label={label} title={label} data-social-beside="collapse" data-reader-state-ui="">
      <Chevron />
    </button>
  );
}

/** A chevron pointing to the inline start (mirrored in RTL); the stylesheet turns it toward the end on the rail. */
function Chevron() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">
      <path d="M10 3L5 8l5 5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" fill="none" />
    </svg>
  );
}
