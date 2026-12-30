/**
 * My Siddur in a text panel: the sheet that opens by itself on a reader's first siddur text, and what its buttons do.
 *
 *  - It opens by itself when a siddur's text is showing on a phone, the reader has no choice yet, has not closed the sheet this
 *    visit, and nothing else covers the page. Never on a table of contents (no text panel there), never in the server's render.
 *  - "Save to my account", signed in: saves to the profile (`settings.siddur`) and opens the chosen siddur.
 *  - "Save to my account", signed out: keeps the choice for the visit, then goes to this client's own login page with a `next` that
 *    has Django save the choice and bring the reader back to their prayer in the chosen siddur.
 *  - "Continue without saving": opens the chosen siddur. Signed out, the choice lasts for the visit; signed in, the account's
 *    saved siddur is left as it is.
 *  - Switching siddur lands on the same prayer, or near it (/api/siddur/switch); when the lookup fails the reader stays put.
 *
 * @feature SHL-097 My Siddur sheet
 * @feature SHL-098 My Siddur opens by itself, once
 * @feature SHL-099 Saving and switching siddur
 */
import { useRouter } from "@tanstack/react-router";
import { useCallback, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { MY_SIDDUR, mySiddurAnalytics, useMessageTracking } from "~/lib/analytics";
import { withNext } from "~/lib/auth/utils";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { keepSocialCtx } from "~/lib/reader/ctx";
import { refToUrl } from "~/lib/ref/url";
import { navigateInApp } from "~/lib/routing/in-app";
import { pinnedVersions, saveChoicePath, siddurLabel } from "~/lib/siddur/books";
import { SIGNUP_SOURCE, type SwitchHow, findInSiddur, keepChoiceForVisit, markMenuNotePending, markPickerSeen, pickerSeen, saveSiddurToProfile } from "~/lib/siddur/choice";
import type { VersionSelection } from "~/lib/text/queries";
import { MySiddurSheet } from "~/ui/MySiddurSheet/MySiddurSheet";
import { recordSignupSource } from "../auth/signup-source";
import { usePageCover } from "../shell/page-cover";
import { useMySiddur } from "./data";
import { announceSwitch } from "./switched";

/** Where a switch lands: the siddur's table of contents, or a place in its text. */
type Landing = { how: SwitchHow; toc: string } | { how: SwitchHow; ref: string; versions: VersionSelection };

export interface MySiddurPanelInput {
  /** The index title of the text the panel shows. */
  book: string;
  /** Where the reader is: the ref a switch starts from. */
  currentRef: () => string;
  signedIn: boolean;
  /** Show another place of a siddur in this panel, replacing the current entry in history. */
  openInPanel: (ref: string, versions: VersionSelection) => void;
  /** The address that would show it (for the way back from login). */
  hrefInPanel: (ref: string, versions: VersionSelection) => string;
}

export interface MySiddurPanel {
  /** The panel shows an offered siddur while My Siddur is on: the reader bar has its one settings button on a phone. */
  offered: boolean;
  /** As `offered`, and the screen is a phone's (known after the first render): the display menu has its "Current Siddur" section. */
  active: boolean;
  /** The open siddur as the display menu names it. */
  label: string;
  /** Change, in the display menu. */
  change: () => void;
  /** The sheet, while it is open. */
  sheet: ReactNode;
}

export function useMySiddurPanel({ book, currentRef, signedIn, openInPanel, hrefInPanel }: MySiddurPanelInput): MySiddurPanel {
  const router = useRouter();
  const he = useInterfaceLang() === "hebrew";
  const siddur = useMySiddur();
  const { books } = siddur;
  const offered = !!siddur.offered(book);
  const active = siddur.active && offered;
  const [open, setOpen] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const covered = usePageCover("my-siddur", open && active);

  // Opens by itself, once. A layout effect: the sheet is there in the first paint that could show it, not a frame after the text.
  const hasChoice = !!siddur.chosen;
  useLayoutEffect(() => {
    if (active && !open && !dismissed && covered === false && !hasChoice && !pickerSeen()) setOpen(true);
  }, [active, open, dismissed, covered, hasChoice]);

  // analytics: the sheet is a message, from when it is on the page until it is gone
  const exitRef = useRef<string | null>(null);
  const trackingRef = useMessageTracking({ project: MY_SIDDUR, messageName: "siddur_picker", messageType: "modal", exitRef });

  const finish = () => {
    setOpen(false);
    setDismissed(true); // stays closed for this visit even where cookies are refused
  };

  /** Where the reader lands in `chosen`: null when it is the open siddur, or the lookup failed. */
  const landingIn = useCallback(
    async (chosen: string): Promise<Landing | null> => {
      if (chosen === book) return null;
      const landing = await findInSiddur(currentRef(), chosen);
      if (!landing) return null;
      return landing.how === "book" ? { how: landing.how, toc: `/${refToUrl(chosen)}` } : { how: landing.how, ref: landing.ref, versions: pinnedVersions(books, chosen) };
    },
    [book, books, currentRef],
  );

  const switchTo = async (chosen: string) => {
    const landing = await landingIn(chosen);
    if (!landing) return;
    if ("toc" in landing) navigateInApp(router, { href: landing.toc, replace: true });
    else openInPanel(landing.ref, landing.versions);
    announceSwitch(landing.how);
  };

  const close = () => {
    markPickerSeen();
    finish();
  };

  const save = (chosen: string) => {
    const entry = siddur.offered(chosen);
    if (!entry) return;
    siddur.setChosenId(entry.id);
    void saveSiddurToProfile(entry.id).then((outcome) => {
      if (outcome.ok) {
        mySiddurAnalytics.saved(chosen);
        markMenuNotePending(); // "Your siddur is saved", under the menu button, once
      } else mySiddurAnalytics.saveFailed(chosen, outcome.error);
    });
    finish();
    void switchTo(chosen);
  };

  const continueWithoutSaving = (chosen: string) => {
    const entry = siddur.offered(chosen);
    if (!entry) return;
    markPickerSeen();
    // signed in, the account's siddur (if any) is never changed by this button
    if (!signedIn) {
      keepChoiceForVisit(entry.id);
      siddur.setChosenId(entry.id);
    }
    finish();
    void switchTo(chosen);
  };

  const login = async (chosen: string) => {
    const entry = siddur.offered(chosen);
    if (!entry || leaving) return;
    keepChoiceForVisit(entry.id); // what save-choice checks the link against
    siddur.setChosenId(entry.id);
    setLeaving(true); // the sheet stays up, its controls off: no flash of the text on the way out
    const here = `${window.location.pathname}${window.location.search}`;
    const landing = await landingIn(chosen);
    const back = !landing ? here : "toc" in landing ? keepSocialCtx(landing.toc, here) : hrefInPanel(landing.ref, landing.versions);
    recordSignupSource("/login", SIGNUP_SOURCE);
    navigateInApp(router, { href: withNext("/login", saveChoicePath(entry.id, back)) });
  };

  const change = () => {
    mySiddurAnalytics.changeSiddur();
    setOpen(true);
  };

  const sheet =
    open && active && books ? (
      <MySiddurSheet
        books={books}
        currentBook={book}
        loggedIn={signedIn}
        leaving={leaving}
        onSave={save}
        onLogin={(b) => void login(b)}
        onContinue={continueWithoutSaving}
        onClose={close}
        trackingRef={trackingRef}
        exitRef={exitRef}
        fallbackFocus={() => document.querySelector<HTMLElement>("[data-siddur]")}
      />
    ) : null;

  return { offered: siddur.on && offered, active, label: active ? siddurLabel(books, book, he ? "he" : "en") : "", change, sheet };
}
