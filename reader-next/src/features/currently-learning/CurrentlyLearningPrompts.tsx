import { useQueryClient } from "@tanstack/react-query";
import { useLocation, useRouter } from "@tanstack/react-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useViewer } from "~/features/auth/viewer";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { navigateInApp } from "~/lib/routing/in-app";
import { textQueryOptions, type VersionSelection } from "~/lib/text/queries";
import {
  PROMPTS_KEY,
  isNearPlace,
  lastSavedPlace,
  readAnonPrompts,
  updatePrompts,
  welcomeBackAllowed,
  welcomeShownChange,
  type LandedSection,
  type PromptsSeen,
} from "~/lib/user/currently-learning-prompts";
import { onFirstPlaceSaved } from "~/lib/user/history-pending";
import { useHistoryIconState } from "~/lib/user/history-icon-state";
import { placeHref, type RecentBook } from "~/lib/user/recent-books";
import { FirstReadNote, SignUpStep, WelcomeBackCard } from "~/ui/CurrentlyLearning/Prompts";
import { useOwnSettings } from "./use-currently-learning";

export const FIRST_READ_AFTER_MS = 30_000; // in a text
export const RETURN_AFTER_SECONDS = 30 * 60; // the saved place's age
export const SEGMENTS_AWAY = 3;
export const WELCOME_DELAY_MS = 3_000; // so it does not land as the page does
export const SIGN_UP_STEP_DELAY_MS = 1_500;

/** Every modal dialog (sign-up included) but the history drawer. */
const SITE_MESSAGES = 'dialog[open], [aria-modal="true"]:not([data-testid="history-drawer"])';

/** Whether a modal or a site-wide banner has shown on this page load: the welcome back card skips the load then. */
function useSiteMessageOnThisLoad(): boolean {
  const [shown, setShown] = useState(false);
  useEffect(() => {
    if (shown) return undefined;
    if (document.querySelector(SITE_MESSAGES)) return setShown(true);
    const observer = new MutationObserver(() => {
      if (!document.querySelector(SITE_MESSAGES)) return;
      setShown(true);
      observer.disconnect();
    });
    observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["open"] });
    return () => observer.disconnect();
  }, [shown]);
  return shown;
}

// Signed out, "Take me there" opens the place and then offers to sign up; the reading panel may be drawn afresh on the way, so
// what is owed is kept here, not in the component.
let owedSignUpStep: { place: RecentBook; at: number } | null = null;
/** The books this page load has already checked for a welcome back (a book is checked once a load). */
const checkedBooks = new Set<string>();

/** Test helper. */
export function resetPromptsForTest(): void {
  owedSignUpStep = null;
  checkedBooks.clear();
}

export interface CurrentlyLearningPromptsProps {
  /** The book the main panel shows. */
  book: string;
  /** Where the reader landed: the address's ref (a section, or a verse in it). */
  landedRef: string;
  landed: LandedSection;
  /** The versions shown, to ask for the section before in (it is usually on hand already). */
  versions: VersionSelection;
}

/**
 * The reader's Currently Learning prompts, for the main reading panel: the first-read note (once ever, when the reader's first
 * place is saved and they have been in a text half a minute), the welcome back card (back in a text, away from where they were)
 * and, signed out, its sign-up step after "Take me there" (the old CurrentlyLearningPrompts).
 *
 * @feature USL-016 Currently learning: welcome back and first-read prompts
 */
export function CurrentlyLearningPrompts({ book, landedRef, landed, versions }: CurrentlyLearningPromptsProps) {
  const viewer = useViewer();
  const signedIn = !!viewer;
  const uid = viewer?.id ?? null;
  const qc = useQueryClient();
  const router = useRouter();
  const lang = useInterfaceLang();
  const next = useLocation({ select: (l) => l.pathname + (l.searchStr ?? "") });
  const settings = useOwnSettings(viewer);
  const settingsKnown = !signedIn || settings !== undefined;
  const historyOn = !signedIn || settings?.reading_history !== false;
  // what the reader has seen: the account's when signed in, this browser's when not (read once the page is the browser's)
  const [anonSeen, setAnonSeen] = useState<PromptsSeen | null>(null);
  useEffect(() => setAnonSeen(readAnonPrompts()), []);
  const accountSeen = settings?.[PROMPTS_KEY];
  const seen = useMemo<PromptsSeen | null>(() => (signedIn ? (settingsKnown ? (accountSeen ?? {}) : null) : anonSeen), [signedIn, settingsKnown, accountSeen, anonSeen]);
  const update = useCallback(
    (changes: PromptsSeen) => {
      updatePrompts(qc, viewer?.profileUrl, signedIn, changes);
      if (!signedIn) setAnonSeen(readAnonPrompts());
    },
    [qc, viewer?.profileUrl, signedIn],
  );

  const siteMessage = useSiteMessageOnThisLoad();
  const { listOpen } = useHistoryIconState();

  // ── welcome back ──
  const [welcome, setWelcome] = useState<RecentBook | null>(null);
  const seenRef = useRef(seen);
  seenRef.current = seen;
  const landing = useRef({ landedRef, landed, versions });
  landing.current = { landedRef, landed, versions };
  const seenKnown = seen !== null;
  useEffect(() => {
    const prompts = seenRef.current;
    if (!book || !prompts || !historyOn || siteMessage || checkedBooks.has(book) || !welcomeBackAllowed(prompts, book, signedIn)) return undefined;
    checkedBooks.add(book);
    const at = landing.current;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const lengthOf = async (sectionRef: string) => {
      const section = await qc.fetchQuery(textQueryOptions(sectionRef, at.versions));
      return section.segments.length;
    };
    lastSavedPlace(uid, book)
      .then(async (place) => {
        if (!place || place.time_stamp > Date.now() / 1000 - RETURN_AFTER_SECONDS) return;
        if ((await isNearPlace(place.ref, at.landedRef, at.landed, SEGMENTS_AWAY, lengthOf)) || cancelled) return;
        timer = setTimeout(() => {
          update(welcomeShownChange(seenRef.current ?? {}, book, signedIn));
          setWelcome(place);
        }, WELCOME_DELAY_MS);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [book, seenKnown, historyOn, siteMessage, signedIn, uid, qc, update]);

  const stopWelcome = useCallback(() => {
    update({ welcomeDone: true });
    setWelcome(null);
  }, [update]);

  // ── the sign-up step owed after "Take me there" ──
  const [signUpStep, setSignUpStep] = useState<RecentBook | null>(null);
  const [owed, setOwed] = useState(() => owedSignUpStep);
  useEffect(() => {
    if (!owed) return undefined;
    const timer = setTimeout(() => {
      owedSignUpStep = null;
      setOwed(null);
      setSignUpStep(owed.place);
    }, Math.max(0, owed.at - Date.now()));
    return () => clearTimeout(timer);
  }, [owed]);

  // ── first read ──
  const [firstPlaceSaved, setFirstPlaceSaved] = useState(false);
  const [readLongEnough, setReadLongEnough] = useState(false);
  const [firstReadClosed, setFirstReadClosed] = useState(false);
  // decided once what the reader has seen is known, and kept: showing the note marks it seen
  const [wanted, setWanted] = useState<boolean | null>(null);
  useEffect(() => {
    if (wanted === null && seen) setWanted(!seen.firstReadShown);
  }, [wanted, seen]);
  useEffect(() => onFirstPlaceSaved(() => setFirstPlaceSaved(true)), []);
  useEffect(() => {
    if (!wanted) return undefined;
    const timer = setTimeout(() => setReadLongEnough(true), FIRST_READ_AFTER_MS);
    return () => clearTimeout(timer);
  }, [wanted]);
  const firstRead = !!wanted && firstPlaceSaved && readLongEnough && !firstReadClosed;
  useEffect(() => {
    if (firstRead) update({ firstReadShown: true });
  }, [firstRead, update]);

  // Opening the list closes every prompt, and counts as using the welcome back card.
  useEffect(() => {
    if (!listOpen) return;
    if (welcome) stopWelcome();
    setSignUpStep(null);
    setFirstReadClosed(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- on the list opening only
  }, [listOpen]);

  // A site-wide modal or banner that shows after the card takes the rest of the page load.
  useEffect(() => {
    if (siteMessage) setWelcome(null);
  }, [siteMessage]);

  const go = () => {
    if (!welcome) return;
    const place = welcome;
    stopWelcome();
    if (!signedIn) setOwed((owedSignUpStep = { place, at: Date.now() + SIGN_UP_STEP_DELAY_MS }));
    navigateInApp(router, { href: placeHref(place) });
  };

  const shown = historyOn ? (welcome ? "welcome" : signUpStep ? "signUp" : firstRead ? "firstRead" : null) : null;
  const he = lang === "hebrew";
  const announced = { welcome: he ? "שמחים שחזרת" : "Welcome back", signUp: he ? "אפשר להירשם או להתחבר כדי לעשות את זה בכל טקסט" : "Sign up or log in to do this in every text", firstRead: he ? "המקום שלך נשמר תוך כדי לימוד." : "Saving your place as you learn." };
  return (
    <>
      {/* a live region is announced only once it is on the page, so this one always is */}
      <p role="status" style={{ position: "absolute", width: 1, height: 1, overflow: "hidden", clipPath: "inset(50%)", whiteSpace: "nowrap" }}>
        {shown ? announced[shown] : null}
      </p>
      {shown === "welcome" && welcome ? <WelcomeBackCard place={welcome} signedIn={signedIn} next={next} onGo={go} onClose={stopWelcome} /> : null}
      {shown === "signUp" && signUpStep ? <SignUpStep place={signUpStep} next={next} onClose={() => setSignUpStep(null)} /> : null}
      {shown === "firstRead" ? <FirstReadNote onClose={() => setFirstReadClosed(true)} /> : null}
    </>
  );
}
