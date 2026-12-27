/**
 * My Siddur around the phone's menu: the "My Siddur" link in it, for a signed-in reader with a saved siddur, and the note hung from
 * the menu button after the first save ("Your siddur is saved"), which points to that link once.
 *
 * @feature SHL-101 My Siddur in the phone menu
 */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useSyncExternalStore } from "react";
import { MY_SIDDUR, mySiddurAnalytics, useMessageTracking } from "~/lib/analytics";
import { indexDetailsQueryOptions } from "~/lib/catalog/index-details";
import { refToUrl } from "~/lib/ref/url";
import { siddurUrl } from "~/lib/siddur/books";
import { markMenuNoteDone, markMenuNotePending, menuNoteState, subscribeMenuNote, takeSavedAfterLogin } from "~/lib/siddur/choice";
import { MySiddurMenuNote } from "~/ui/MySiddurMenuNote/MySiddurMenuNote";
import { useMySiddur, useSavedSiddur } from "./data";

/**
 * The menu's "My Siddur" link: the saved siddur at its first section (its table of contents until that is known; looked up only
 * once the menu is open). Null for anyone else, including a signed-in reader who only continued without saving.
 */
export function useMySiddurMenuLink(menuOpen: boolean): { href: string; onClick: () => void } | null {
  const saved = useSavedSiddur();
  const { books } = useMySiddur();
  const details = useQuery({ ...indexDetailsQueryOptions(saved?.title ?? ""), enabled: menuOpen && !!saved }).data as { firstSectionRef?: string } | undefined;
  if (!saved) return null;
  return {
    href: details?.firstSectionRef ? siddurUrl(books, details.firstSectionRef, saved.title) : `/${refToUrl(saved.title)}`,
    onClick: mySiddurAnalytics.menuLinkClicked,
  };
}

/**
 * A save Django made on the way back from login or registration (its `siddur_saved` cookie): reported once, and the note is due.
 * Mounted once, in the shell.
 */
export function useMySiddurSavedAfterLogin(): void {
  const savedTitle = useSavedSiddur()?.title;
  useEffect(() => {
    if (!savedTitle || !takeSavedAfterLogin()) return;
    markMenuNotePending();
    mySiddurAnalytics.saved(savedTitle);
  }, [savedTitle]);
}

/** The note, beside a menu button (its parent must be positioned), while a save is waiting to be pointed out. */
export function MySiddurMenuNoteHost() {
  const shown = useMySiddurNoteShown();
  const exitRef = useRef<string | null>(null);
  const trackingRef = useMessageTracking({ project: MY_SIDDUR, messageName: "siddur_saved_note", messageType: "toast", exitRef });
  if (!shown) return null;
  return <MySiddurMenuNote onDone={markMenuNoteDone} trackingRef={trackingRef} exitRef={exitRef} />;
}

/** Whether the note is showing: the menu button it hangs from gets a soft circle behind it. */
export function useMySiddurNoteShown(): boolean {
  const saved = useSavedSiddur();
  const note = useSyncExternalStore(subscribeMenuNote, menuNoteState, () => null);
  return !!saved && note === "pending";
}
