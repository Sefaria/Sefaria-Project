/**
 * The experiments shell, between the site header and the page (src/routes/__root.tsx; its own chunk, loaded only while an experiment
 * is active or the address carries `exp`):
 *
 *  - Active (the `reader_exp` cookie): asks the catalogue every 30 seconds and on focus whether it may stay. Yes: the bar, the
 *    module (src/experiments/registry.ts), the persistent slot, and the cookie's 30 days refreshed. No (paused, retired, switched off,
 *    no module in this build): at once the cookie is cleared, the active slug reset and every slot unmounted; then "This experiment
 *    has ended", and OK reloads the page without it (lib/experiments/eject.ts) unless the reload guard holds it back — the reader is
 *    out of the experiment either way.
 *  - On a phone, reading: the full bar in its place; after the first scroll a pill at the top (the bar's place keeps its height, its
 *    bar hidden), a tap expands it, and the next scroll folds it again; back at the top, the bar in its place.
 *  - A try-link (`?exp=<slug>`): the confirmation sheet, never a silent entry. Start sets the cookie and drops `exp` (to the
 *    experiment's start page when this is not a text); Cancel, or an invalid or unavailable link, drops `exp` and leaves the reader
 *    where the browser would otherwise be (a full load when nothing else routes it to this client, so it lands in the classic reader).
 *  - Exit: clears the cookie and reloads the same address, which the browser's usual reader then serves.
 *  - Return visits: while active and signed in, enters again once a UTC day per browser (actions.ts enterOncePerDay).
 *
 * @feature SHL-102 Reader experiments: active experiment and try-link
 * @feature SHL-104 Reader experiments: the experiment bar
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useRouter } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ExperimentBar } from "~/ui/ExperimentBar/ExperimentBar";
import { experimentAnalytics, setAnalyticsDimension } from "~/lib/analytics";
import { withNext } from "~/lib/auth/utils";
import { CATALOGUE_REFETCH_MS, catalogueQueryOptions, enterable, findExperiment, type Catalogue, type Experiment } from "~/lib/experiments/catalogue";
import { clearExperimentCookie, setExperimentCookie } from "~/lib/experiments/cookie";
import { exitExperiment, sendExperimentFeedback, FEEDBACK_MAX, type Rating } from "~/lib/experiments/api";
import { ExperimentFeedback } from "~/ui/ExperimentFeedback/ExperimentFeedback";
import { Modal } from "~/ui/Modal/Modal";
import { enterOncePerDay, markEntered, secondsIn, startExperiment } from "./actions";
import { ejectExperiment } from "~/lib/experiments/eject";
import { tryLinkOf, withoutTryLink } from "~/lib/experiments/param";
import { keepSocialCtx } from "~/lib/reader/ctx";
import { navigateInApp } from "~/lib/routing/in-app";
import { useViewer } from "~/features/auth/viewer";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { optedIn } from "~/features/shell/reader-choice";
import { hasSocialCookie } from "~/features/shell/social-optin";
import { hasFollowCookie } from "~/features/reader-state/follow/params";
import { resetActiveExperiment, setActiveExperiment, useActiveExperiment } from "./active-store";
import { storeActiveSlug, useActiveSlug } from "./active-slug";
import { hasModule, loadExperimentModule } from "./load";
import { ConfirmSheet, ExperimentNotice } from "./ConfirmSheet";
import { useCoverTurn } from "./cover-turn";
import { ExperimentSlot } from "./ExperimentSlot";
import styles from "./experiments.module.css";

const PHONE = "(max-width: 600px)";

/** Would nginx send this browser's next page request here without `exp`? (Then dropping `exp` is a router move, not a full load.) */
function routedHere(cookie: string): boolean {
  return optedIn(cookie) || hasSocialCookie(cookie) || hasFollowCookie(cookie) || /(?:^|;\s*)reader_exp=[a-z]/.test(cookie);
}

function usePhone(): boolean {
  const [phone, setPhone] = useState(false);
  useEffect(() => {
    const m = window.matchMedia?.(PHONE);
    if (!m) return;
    setPhone(m.matches);
    const on = () => setPhone(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return phone;
}

/**
 * Has the reader scrolled away from the top (`on` only)? Any scroller counts (the window or a panel: scroll events are caught on the
 * document). Each scroll calls `onScroll` (the expanded bar folds back into the pill).
 */
function useScrolled(on: boolean, onScroll: () => void): boolean {
  const [scrolled, setScrolled] = useState(false);
  const cb = useRef(onScroll);
  cb.current = onScroll;
  useEffect(() => {
    if (!on) {
      setScrolled(false);
      return;
    }
    const handler = (e: Event) => {
      const t = e.target;
      const top = t instanceof Element ? t.scrollTop : (document.scrollingElement?.scrollTop ?? window.scrollY);
      setScrolled(top > 0);
      cb.current();
    };
    document.addEventListener("scroll", handler, { capture: true, passive: true });
    return () => document.removeEventListener("scroll", handler, { capture: true });
  }, [on]);
  return scrolled;
}

type Notice = { en: string; he: string; then: () => void };

export default function ExperimentShell({ reading, malformedLink, onMalformedShown }: { reading: boolean; malformedLink?: boolean; onMalformedShown?: () => void }) {
  const router = useRouter();
  const qc = useQueryClient();
  const loc = useLocation();
  const viewer = useViewer();
  const interfaceHe = useInterfaceLang() === "hebrew";
  const active = useActiveSlug();
  const href = () => {
    const l = router.history.location;
    return `${l.pathname}${l.search}${l.hash}`;
  };
  const link = tryLinkOf(loc.searchStr ?? "");
  const linkSlug = link.kind === "slug" ? link.slug : null;
  const [notice, setNotice] = useState<Notice | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [starting, setStarting] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const phone = usePhone();
  const scrolled = useScrolled(phone && reading, () => setExpanded(false));
  const state = useActiveExperiment();
  const [prompt, setPrompt] = useState<null | "exit" | "feedback">(null);
  const [sendState, setSendState] = useState<{ sending?: boolean; error?: boolean; sent?: boolean }>({});

  // ── the active experiment ──────────────────────────────────────────────────────────────────────────────────────────────────
  // always asked again on focus (staleTime 0): a reader coming back to the tab learns of a pause at once
  const activeQ = useQuery({ ...catalogueQueryOptions(active), enabled: !!active, staleTime: 0, refetchInterval: CATALOGUE_REFETCH_MS, refetchOnWindowFocus: true });
  const row = findExperiment(activeQ.data, active);
  const ejected = useRef<string | null>(null);

  const eject = useCallback(
    (slug: string, c: Catalogue | undefined) => {
      if (ejected.current === slug) return;
      ejected.current = slug;
      experimentAnalytics.exited(slug, secondsIn(slug), c?.disabled ? "kill" : "paused");
      markEntered(null);
      clearExperimentCookie();
      // out at once: no bar, no slot, no module, whether or not the reload below happens
      storeActiveSlug(qc, null);
      resetActiveExperiment();
      setNotice({ en: "This experiment has ended. Thank you for trying it.", he: "הניסוי הזה הסתיים. תודה שניסיתם אותו.", then: () => ejectExperiment() });
    },
    [qc],
  );

  useEffect(() => {
    if (!active) {
      resetActiveExperiment();
      return;
    }
    const c = activeQ.data;
    if (!c) return; // not answered yet (or the request failed: an outage never throws anyone out)
    if (!enterable(c, active) || !hasModule(active)) {
      eject(active, c);
      return;
    }
    setExperimentCookie(active); // 30 more days
    setActiveExperiment({ slug: active, title: findExperiment(c, active)?.title ?? null });
  }, [active, activeQ.data, eject]);

  // a return visit: enter again once a day while signed in (also enrols a reader who started signed out and signed in since)
  const uid = viewer?.id ?? null;
  useEffect(() => {
    if (!active || uid === null || state.slug !== active) return; // only once the server said this browser may stay
    void enterOncePerDay(active, uid);
  }, [active, uid, state.slug]);

  // every analytics event carries the active experiment (lib/analytics/core.ts)
  useEffect(() => {
    setAnalyticsDimension("experiment", active);
    return () => setAnalyticsDimension("experiment", null);
  }, [active]);

  // the module, once the server said yes
  useEffect(() => {
    if (!active || state.slug !== active || state.module) return;
    let live = true;
    void loadExperimentModule(active).then((m) => {
      if (!live) return;
      if (m) setActiveExperiment({ module: m });
      else eject(active, activeQ.data);
    });
    return () => {
      live = false;
    };
  }, [active, state.slug, state.module, eject, activeQ.data]);

  /** Exit asks first (the exit prompt); leaving is a full load of the same address, which the browser's usual reader serves. */
  const exit = useCallback(() => {
    setSendState({});
    setPrompt("exit");
  }, []);
  const openFeedback = useCallback(() => {
    setSendState({});
    setPrompt("feedback");
  }, []);
  const leave = async (answer: { rating: Rating; text: string } | null) => {
    if (!active) return;
    setLeaving(true);
    setSendState({ sending: true });
    const path = withoutTryLink(href()).split("#")[0];
    const body = answer ? { rating: answer.rating, text: answer.text, path } : {};
    // the server counts the exit (signed in) or keeps the comment (signed out); a slow answer never holds the reader for long
    const send = viewer ? exitExperiment(active, body) : answer?.text ? sendExperimentFeedback(active, body) : Promise.resolve(null);
    await Promise.race([send.catch(() => null), new Promise((r) => setTimeout(r, 2_000))]);
    if (answer) experimentAnalytics.feedbackSent(active, answer.rating !== null);
    experimentAnalytics.exited(active, secondsIn(active), "bar");
    markEntered(null);
    clearExperimentCookie();
    window.location.replace(withoutTryLink(href()));
  };
  const sendFeedback = async (answer: { rating: Rating; text: string }) => {
    if (!active) return;
    setSendState({ sending: true });
    const r = await sendExperimentFeedback(active, { ...answer, path: withoutTryLink(href()).split("#")[0] });
    if (r.ok) {
      experimentAnalytics.feedbackSent(active, answer.rating !== null);
      setSendState({ sent: true });
    } else setSendState({ error: true });
  };

  useEffect(() => {
    if (active) setActiveExperiment({ controls: { exit, openFeedback } });
  }, [active, exit, openFeedback]);

  // ── a try-link ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
  const linkQ = useQuery({ ...catalogueQueryOptions(linkSlug), enabled: !!linkSlug && linkSlug !== active });
  const offered = linkSlug && linkSlug !== active ? findExperiment(linkQ.data, linkSlug) : undefined;
  const needsSignIn = !!offered && !offered.canEnter && offered.reason === "signin" && !viewer;
  const sheet: Experiment | null = offered && !linkQ.data?.disabled && hasModule(offered.slug) && (offered.canEnter || needsSignIn) ? offered : null;

  /** Drop `exp` and stay where the browser would be without it. */
  const leaveLink = useCallback(() => {
    const to = withoutTryLink(href());
    if (routedHere(document.cookie)) navigateInApp(router, { href: to, replace: true });
    else window.location.replace(to);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [router]);

  useEffect(() => {
    if (link.kind === "malformed" || malformedLink) {
      setNotice({
        en: "This experiment link is not valid.",
        he: "הקישור לניסוי אינו תקין.",
        then: () => {
          onMalformedShown?.();
          leaveLink();
        },
      });
      return;
    }
    if (!linkSlug) return;
    if (linkSlug === active) {
      // already in it: the link has done its work
      navigateInApp(router, { href: withoutTryLink(href()), replace: true });
      return;
    }
    if (linkQ.isError || (linkQ.data && !sheet)) {
      setNotice({ en: "This experiment is not available.", he: "הניסוי הזה אינו זמין.", then: leaveLink });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [link.kind, malformedLink, linkSlug, active, linkQ.isError, linkQ.data, sheet, leaveLink]);

  const shown = useRef<string | null>(null);
  useEffect(() => {
    if (sheet && shown.current !== sheet.slug) {
      shown.current = sheet.slug;
      experimentAnalytics.confirmationShown(sheet.slug, "link");
    }
  }, [sheet]);

  const start = async () => {
    if (!sheet) return;
    setStarting(true);
    ejected.current = null;
    const r = await startExperiment(sheet, {
      via: "link",
      signedIn: !!viewer,
      uid: viewer?.id ?? null,
      qc,
      previous: active,
      here: { pathname: router.history.location.pathname, href: withoutTryLink(href()) },
      // inside a Sefaria Social room the reader stays in it, at the start page too (lib/routing/in-app.ts)
      navigate: (to) => router.navigate({ href: keepSocialCtx(to, router.history.location.search), replace: true }),
    });
    setStarting(false);
    if (!r.ok)
      setNotice(
        r.why === "cookies"
          ? { en: "This browser blocks the cookie an experiment needs.", he: "הדפדפן הזה חוסם את העוגייה שניסוי צריך.", then: leaveLink }
          : { en: "This experiment is not available.", he: "הניסוי הזה אינו זמין.", then: leaveLink },
      );
  };

  const signIn = () => navigateInApp(router, { href: withNext("/login", href()) });

  const replacing = sheet && active ? (state.title ?? { en: active, he: active }) : null;
  const float = phone && reading && scrolled ? (expanded ? "bar" : "pill") : undefined;

  // a try-link's sheet appears over the page by itself, as My Siddur's does: never over it, nor it over ours (cover-turn.ts)
  const showSheet = useCoverTurn("experiment-try-link", !!sheet && !notice);

  return (
    <>
      {active ? (
        <ExperimentBar
          title={row?.title ?? null}
          endsAt={row?.endsAt ?? null}
          failed={state.failed.length > 0}
          leaving={leaving}
          onExit={exit}
          onFeedback={openFeedback}
          float={float}
          onExpand={() => setExpanded(true)}
        />
      ) : null}
      {active && state.slug === active && state.module?.slots.persistent ? (
        <ExperimentSlot slug={active} slot="persistent" mount={state.module.slots.persistent} className={styles.persistent} />
      ) : null}
      {showSheet && sheet ? <ConfirmSheet experiment={sheet} needsSignIn={needsSignIn} replacing={replacing} starting={starting} onStart={start} onSignIn={signIn} onCancel={leaveLink} /> : null}
      {prompt && active ? (
        <Modal open onClose={() => !leaving && setPrompt(null)} label={prompt === "exit" ? (interfaceHe ? "יציאה מהניסוי" : "Exit the experiment") : interfaceHe ? "משוב" : "Feedback"}>
          <ExperimentFeedback
            mode={prompt}
            title={(interfaceHe ? state.title?.he || state.title?.en : state.title?.en) ?? active}
            maxLength={FEEDBACK_MAX}
            {...sendState}
            onSubmit={(a) => void (prompt === "exit" ? leave(a) : sendFeedback(a))}
            onSkip={() => void leave(null)}
            onCancel={() => setPrompt(null)}
          />
        </Modal>
      ) : null}
      {notice ? (
        <ExperimentNotice
          en={notice.en}
          he={notice.he}
          onClose={() => {
            const then = notice.then;
            setNotice(null);
            then();
          }}
        />
      ) : null}
    </>
  );
}
