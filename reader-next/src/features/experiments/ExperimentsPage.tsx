/**
 * The Experiments page: every experiment this reader may see, as cards, with Try (the same confirmation sheet a try-link shows) or
 * Exit for the one this browser is in. Read-only experiments can be tried signed out; one that saves asks for an account.
 *
 * @feature SHL-105 Reader experiments: the Experiments page, feedback and the exit prompt
 */
import { useEffect, useState } from "react";
import { useRouter } from "@tanstack/react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "~/ui/Button/Button";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import { Skeleton } from "~/ui/Skeleton/Skeleton";
import { ExperimentCard } from "~/ui/ExperimentCard/ExperimentCard";
import { experimentAnalytics } from "~/lib/analytics";
import { withNext } from "~/lib/auth/utils";
import { keepSocialCtx } from "~/lib/reader/ctx";
import { navigateInApp } from "~/lib/routing/in-app";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { EXPERIMENTS_DESCRIPTION as DESCRIPTION } from "./experiments-head";
import { catalogueQueryOptions, type Experiment } from "~/lib/experiments/catalogue";
import { useViewer } from "~/features/auth/viewer";
import { getActiveExperiment } from "./active-store";
import { useActiveSlug } from "./active-slug";
import { startExperiment } from "./actions";
import { ConfirmSheet, ExperimentNotice } from "./ConfirmSheet";
import styles from "./ExperimentsPage.module.css";

const NEW_DAYS = 14;
const isNew = (e: Experiment, now: number) => !!e.liveAt && now - Date.parse(e.liveAt) < NEW_DAYS * 86_400_000;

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
    const r = await startExperiment(asked, { via: "page", signedIn: !!viewer, uid: viewer?.id ?? null, qc, previous: active, here: here(), navigate: (href) => router.navigate({ href: keepSocialCtx(href, router.history.location.search) }) });
    setStarting(false);
    setAsked(null);
    if (!r.ok) {
      setNotice(r.why === "cookies" ? { en: "This browser blocks the cookie an experiment needs.", he: "הדפדפן הזה חוסם את העוגייה שניסוי צריך." } : { en: "This experiment is not available.", he: "הניסוי הזה אינו זמין." });
      void q.refetch();
    }
  };

  const now = Date.now();
  const list = (q.data?.experiments ?? []).filter((e) => e.listed);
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
        <ol className={styles.list} aria-label={he ? "ניסויים" : "Experiments"}>
          {list.map((e) => {
            const mine = e.slug === active;
            const needsAccount = !e.canEnter && e.reason === "signin" && !viewer;
            return (
              <ExperimentCard
                key={e.slug}
                title={e.title}
                pitch={e.pitch}
                ownerName={e.ownerName}
                isNew={isNew(e, now)}
                active={mine}
                note={
                  e.status === "draft" ? (
                    <InterfaceText en="Draft: visible to staff only." he="טיוטה: גלויה לצוות בלבד." />
                  ) : needsAccount ? (
                    <InterfaceText en="This one saves your work, so it needs an account." he="הניסוי הזה שומר את העבודה שלכם, ולכן נדרש חשבון." />
                  ) : null
                }
                actions={
                  mine ? (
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
                  ) : null
                }
              />
            );
          })}
        </ol>
      )}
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
