/**
 * The Experiments page: every experiment this reader may see, as cards, with Try (the same confirmation sheet a try-link shows) or
 * Exit for the one this browser is in. Read-only experiments can be tried signed out; one that saves asks for an account.
 *
 * The leaderboard: three orders (Trending, the server's; Most loved; Newest) kept in the address as `?sort=`, rank numerals with three
 * live experiments or more, the counts the server shows (below 10 it sends none; "New" when it hides them all), and Vote for the
 * experiments this account is in. Signed out, Vote asks for an account and carries the vote through the sign-up's return address
 * (`?vote=<slug>`): back on the page it is cast if the account is in that experiment, else the page says to try it first.
 *
 * @feature SHL-105 Reader experiments: the Experiments page, feedback and the exit prompt
 * @feature SHL-106 Reader experiments: the leaderboard and votes
 */
import { useEffect, useRef, useState } from "react";
import { useRouter, useSearch } from "@tanstack/react-router";
import { useAppNavigate } from "~/features/shared/useAppNavigate";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "~/ui/Button/Button";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import { Skeleton } from "~/ui/Skeleton/Skeleton";
import { ExperimentCard, ExperimentStatsLine, VoteButton } from "~/ui/ExperimentCard/ExperimentCard";
import { SegmentedControl } from "~/ui/SegmentedControl/SegmentedControl";
import { SignUpModal } from "~/ui/SignUpModal/SignUpModal";
import { experimentAnalytics } from "~/lib/analytics";
import { withNext } from "~/lib/auth/utils";
import { keepSocialCtx } from "~/lib/reader/ctx";
import { navigateInApp } from "~/lib/routing/in-app";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { EXPERIMENTS_DESCRIPTION as DESCRIPTION } from "./experiments-head";
import { catalogueQueryOptions, findExperiment, type Experiment } from "~/lib/experiments/catalogue";
import { parseSlug } from "~/lib/experiments/slug";
import { voteExperiment } from "~/lib/experiments/api";
import { isNew, parseSort, RANK_MIN_LIVE, sortExperiments, type Sort } from "~/lib/experiments/leaderboard";
import { useViewer } from "~/features/auth/viewer";
import { getActiveExperiment } from "./active-store";
import { useActiveSlug } from "./active-slug";
import { startExperiment } from "./actions";
import { ConfirmSheet, ExperimentNotice } from "./ConfirmSheet";
import styles from "./ExperimentsPage.module.css";

const SORT_OPTIONS: { value: Sort; en: string; he: string }[] = [
  { value: "trending", en: "Trending", he: "פופולריים עכשיו" },
  { value: "loved", en: "Most loved", he: "האהובים ביותר" },
  { value: "newest", en: "Newest", he: "החדשים ביותר" },
];

export function ExperimentsPage() {
  const he = useInterfaceLang() === "hebrew";
  const router = useRouter();
  const qc = useQueryClient();
  const viewer = useViewer();
  const active = useActiveSlug();
  const q = useQuery({ ...catalogueQueryOptions(null), refetchOnWindowFocus: true });
  const [asked, setAsked] = useState<Experiment | null>(null);
  const [starting, setStarting] = useState(false);
  const [notice, setNotice] = useState<{ en: string; he: string } | null>(null);
  const [voting, setVoting] = useState<string | null>(null);
  // signed out, Vote opens the sign-up dialog; the slug rides along in the return address (?vote=) and is cast on the way back
  const [signUp, setSignUp] = useState<string | null>(null);
  // the page's own moves (the order, the vote's return) keep a Sefaria Social room's ctx (lib/routing/in-app.ts)
  const navigate = useAppNavigate();
  const search = useSearch({ strict: false }) as { sort?: unknown; vote?: unknown };
  const sort = parseSort(search.sort);
  const pendingVote = parseSlug(search.vote);
  const sortSearch = (v: Sort): { sort?: Sort } => (v === "trending" ? {} : { sort: v });
  const setSort = (v: Sort) =>
    navigate({
      to: "/experiments",
      search: sortSearch(v),
      replace: false,
      resetScroll: false,
    });
  const signUpNext = (slug: string) =>
    keepSocialCtx(`/experiments?${new URLSearchParams(sort === "trending" ? { vote: slug } : { sort, vote: slug })}`, router.history.location.search);
  useEffect(() => experimentAnalytics.catalogueViewed(), []);
  useEffect(() => {
    if (asked) experimentAnalytics.confirmationShown(asked.slug, "page");
  }, [asked]);

  const here = () => {
    const l = router.history.location;
    return { pathname: l.pathname, href: `${l.pathname}${l.search}${l.hash}` };
  };
  // inside a Sefaria Social room the reader stays in it (lib/routing/in-app.ts)
  const signIn = () => navigateInApp(router, { href: withNext("/login", here().href) });
  const start = async () => {
    if (!asked) return;
    setStarting(true);
    const r = await startExperiment(asked, {
      via: "page",
      signedIn: !!viewer,
      uid: viewer?.id ?? null,
      qc,
      previous: active,
      here: here(),
      navigate: (href) => router.navigate({ href: keepSocialCtx(href, router.history.location.search) }),
    });
    setStarting(false);
    setAsked(null);
    if (!r.ok) {
      setNotice(
        r.why === "cookies"
          ? { en: "This browser blocks the cookie an experiment needs.", he: "הדפדפן הזה חוסם את העוגייה שניסוי צריך." }
          : { en: "This experiment is not available.", he: "הניסוי הזה אינו זמין." },
      );
      void q.refetch();
    }
  };

  const vote = async (e: Experiment) => {
    // enrolled or voted: the server knows this reader (the catalogue is asked with the session), whatever the cached viewer says
    if (!viewer && !e.enrolled && !e.voted) return setSignUp(e.slug);
    setVoting(e.slug);
    const r = await voteExperiment(e.slug, !e.voted);
    if (r.ok) {
      experimentAnalytics.voteChanged(e.slug, r.data.voted === true);
      await qc.invalidateQueries({ queryKey: ["experiments", "catalogue"] });
    } else if (r.status === 401) setSignUp(e.slug);
    else setNotice({ en: "Your vote could not be saved. Try again.", he: "לא ניתן היה לשמור את ההצבעה. נסו שוב." });
    setVoting(null);
  };

  // back from sign-up with ?vote=<slug>: cast it if this account is in that experiment, else say voting needs a try first. Once.
  const handledVote = useRef<string | null>(null);
  useEffect(() => {
    if (!pendingVote || !q.data || handledVote.current === pendingVote) return;
    handledVote.current = pendingVote;
    navigate({ to: "/experiments", search: sortSearch(sort), replace: true, resetScroll: false });
    const e = findExperiment(q.data, pendingVote);
    if (!e || !e.listed || e.status !== "live" || e.voted || q.data.disabled) return;
    if (e.enrolled) void vote(e);
    else setNotice({ en: "Try it to vote: votes come from readers who have tried an experiment.", he: "נסו כדי להצביע: ההצבעות באות מקוראים שניסו את הניסוי." });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingVote, q.data]);

  const now = Date.now();
  const list = sortExperiments(
    (q.data?.experiments ?? []).filter((e) => e.listed),
    sort,
  );
  const liveCount = list.filter((e) => e.status === "live").length;
  let rank = 0;
  return (
    <div className={styles.page} lang={he ? "he" : "en"} dir={he ? "rtl" : "ltr"}>
      <h1 className={styles.heading}>
        <InterfaceText en="Experiments" he="ניסויים" />
      </h1>
      <p className={styles.intro}>
        <InterfaceText en={DESCRIPTION.english} he={DESCRIPTION.hebrew} />
      </p>
      <p className={styles.intro}>
        <InterfaceText
          en="Experiments are unfinished: they may change, break or end. One at a time; an experiment never changes your sheets, notes or saved texts."
          he="ניסויים אינם גמורים: הם עשויים להשתנות, להישבר או להסתיים. אחד בכל פעם; ניסוי לעולם אינו משנה את דפי המקורות, ההערות או הטקסטים השמורים שלכם."
        />
      </p>
      {q.isPending ? (
        <div className={styles.loading} aria-busy="true">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} height="96px" />
          ))}
        </div>
      ) : q.isError ? (
        <p role="alert" className={styles.empty}>
          <InterfaceText en="The experiments could not be loaded." he="לא ניתן היה לטעון את הניסויים." />{" "}
          <Button variant="secondary" size="sm" onClick={() => void q.refetch()}>
            <InterfaceText en="Try again" he="נסו שוב" />
          </Button>
        </p>
      ) : q.data?.disabled ? (
        <p className={styles.empty}>
          <InterfaceText en="Experiments are switched off for now." he="הניסויים כבויים כרגע." />
        </p>
      ) : list.length === 0 ? (
        <p className={styles.empty}>
          <InterfaceText en="No experiments are open right now. Come back soon." he="אין ניסויים פתוחים כרגע. חזרו בקרוב." />
        </p>
      ) : (
        <>
          <div className={styles.sort}>
            <SegmentedControl
              label={he ? "סדר" : "Order"}
              value={sort}
              onValueChange={setSort}
              options={SORT_OPTIONS.map((o) => ({ value: o.value, label: <InterfaceText en={o.en} he={o.he} /> }))}
            />
          </div>
          <ol className={styles.list} aria-label={he ? "ניסויים" : "Experiments"}>
            {list.map((e) => {
              const mine = e.slug === active;
              const needsAccount = !e.canEnter && e.reason === "signin" && !viewer;
              const live = e.status === "live";
              const shownRank = live && liveCount >= RANK_MIN_LIVE ? ++rank : undefined;
              const voteButton = live ? (
                <VoteButton
                  voted={e.voted}
                  count={e.stats?.votes ?? null}
                  pending={voting === e.slug}
                  disabled={!!viewer && !e.enrolled && !e.voted}
                  hint={viewer && !e.enrolled && !e.voted ? <InterfaceText en="Try it to vote" he="נסו כדי להצביע" /> : null}
                  onToggle={() => void vote(e)}
                />
              ) : null;
              return (
                <ExperimentCard
                  key={e.slug}
                  title={e.title}
                  pitch={e.pitch}
                  ownerName={e.ownerName}
                  rank={shownRank}
                  isNew={isNew(e, now)}
                  active={mine}
                  stats={
                    live ? (
                      <ExperimentStatsLine
                        tried={e.stats?.tried ?? null}
                        cameBackShare={e.stats?.cameBackShare ?? null}
                        votes={e.stats?.votes ?? null}
                        up={e.stats?.up}
                        down={e.stats?.down}
                        sayNew={!isNew(e, now)}
                      />
                    ) : null
                  }
                  note={
                    e.status === "draft" ? (
                      <InterfaceText en="Draft: visible to staff only." he="טיוטה: גלויה לצוות בלבד." />
                    ) : needsAccount ? (
                      <InterfaceText en="This one saves your work, so it needs an account." he="הניסוי הזה שומר את העבודה שלכם, ולכן נדרש חשבון." />
                    ) : null
                  }
                  actions={
                    <>
                      {voteButton}
                      {mine ? (
                        <Button variant="primary" onClick={() => getActiveExperiment().controls?.exit()}>
                          <InterfaceText en="Exit" he="יציאה" />
                        </Button>
                      ) : needsAccount ? (
                        <Button variant="primary" onClick={signIn}>
                          <InterfaceText en="Sign in to try" he="התחברו כדי לנסות" />
                        </Button>
                      ) : e.canEnter ? (
                        <Button variant="primary" onClick={() => setAsked(e)}>
                          <InterfaceText en="Try it" he="לנסות" />
                        </Button>
                      ) : null}
                    </>
                  }
                />
              );
            })}
          </ol>
        </>
      )}
      {signUp ? <SignUpModal kind="default" next={signUpNext(signUp)} onClose={() => setSignUp(null)} /> : null}
      {asked ? (
        <ConfirmSheet
          experiment={asked}
          needsSignIn={false}
          replacing={active && active !== asked.slug ? (getActiveExperiment().title ?? { en: active, he: active }) : null}
          starting={starting}
          onStart={() => void start()}
          onSignIn={signIn}
          onCancel={() => setAsked(null)}
        />
      ) : null}
      {notice ? <ExperimentNotice en={notice.en} he={notice.he} onClose={() => setNotice(null)} /> : null}
    </div>
  );
}
