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
 *
 * @feature SHL-102 Reader experiments: active experiment and try-link
 * @feature SHL-104 Reader experiments: the experiment bar
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useRouter } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ExperimentBar } from "~/ui/ExperimentBar/ExperimentBar";
import { experimentAnalytics } from "~/lib/analytics";
import { withNext } from "~/lib/auth/utils";
import { isReaderPath } from "~/lib/reader/paths";
import { CATALOGUE_REFETCH_MS, catalogueQueryOptions, enterable, findExperiment, type Catalogue, type Experiment } from "~/lib/experiments/catalogue";
import { clearExperimentCookie, setExperimentCookie } from "~/lib/experiments/cookie";
import { ejectExperiment } from "~/lib/experiments/eject";
import { tryLinkOf, withoutTryLink } from "~/lib/experiments/param";
import { keepSocialCtx } from "~/lib/reader/ctx";
import { navigateInApp } from "~/lib/routing/in-app";
import { useViewer } from "~/features/auth/viewer";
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

const SINCE_KEY = "reader_exp_since";
const PHONE = "(max-width: 600px)";

function since(slug: string): number | null {
  try {
    const [s, t] = (localStorage.getItem(SINCE_KEY) ?? "").split(":");
    return s === slug && Number(t) ? Math.round((Date.now() - Number(t)) / 1000) : null;
  } catch {
    return null;
  }
}
function markSince(slug: string | null) {
  try {
    if (slug) localStorage.setItem(SINCE_KEY, `${slug}:${Date.now()}`);
    else localStorage.removeItem(SINCE_KEY);
  } catch {
    /* storage blocked: no duration */
  }
}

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

  // ── the active experiment ──────────────────────────────────────────────────────────────────────────────────────────────────
  // always asked again on focus (staleTime 0): a reader coming back to the tab learns of a pause at once
  const activeQ = useQuery({ ...catalogueQueryOptions(active), enabled: !!active, staleTime: 0, refetchInterval: CATALOGUE_REFETCH_MS, refetchOnWindowFocus: true });
  const row = findExperiment(activeQ.data, active);
  const ejected = useRef<string | null>(null);

  const eject = useCallback(
    (slug: string, c: Catalogue | undefined) => {
      if (ejected.current === slug) return;
      ejected.current = slug;
      experimentAnalytics.exited(slug, since(slug), c?.disabled ? "kill" : "paused");
      markSince(null);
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

  const exit = useCallback(() => {
    if (!active) return;
    setLeaving(true);
    experimentAnalytics.exited(active, since(active), "bar");
    markSince(null);
    clearExperimentCookie();
    window.location.replace(withoutTryLink(href()));
    // the router's href is read at call time
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);

  useEffect(() => {
    if (active) setActiveExperiment({ controls: { exit, openFeedback: () => undefined } });
  }, [active, exit]);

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

  const start = () => {
    if (!sheet) return;
    setStarting(true);
    if (!setExperimentCookie(sheet.slug)) {
      setStarting(false);
      setNotice({ en: "This browser blocks the cookie an experiment needs.", he: "הדפדפן הזה חוסם את העוגייה שניסוי צריך.", then: leaveLink });
      return;
    }
    if (active) experimentAnalytics.exited(active, since(active), "switch");
    markSince(sheet.slug);
    experimentAnalytics.entered(sheet.slug, "link", !!viewer);
    ejected.current = null;
    storeActiveSlug(qc, sheet.slug);
    const l = router.history.location;
    const to = isReaderPath(l.pathname) || !sheet.startPath ? withoutTryLink(href()) : sheet.startPath;
    // inside a Sefaria Social room the reader stays in it, at the start page too (lib/routing/in-app.ts)
    void router.navigate({ href: keepSocialCtx(to, l.search), replace: true }).finally(() => setStarting(false));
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
          float={float}
          onExpand={() => setExpanded(true)}
        />
      ) : null}
      {active && state.slug === active && state.module?.slots.persistent ? (
        <ExperimentSlot slug={active} slot="persistent" mount={state.module.slots.persistent} className={styles.persistent} />
      ) : null}
      {showSheet && sheet ? <ConfirmSheet experiment={sheet} needsSignIn={needsSignIn} replacing={replacing} starting={starting} onStart={start} onSignIn={signIn} onCancel={leaveLink} /> : null}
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
