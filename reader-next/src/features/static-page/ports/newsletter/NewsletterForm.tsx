import { useEffect, useRef, useState } from "react";
import { useViewer } from "~/features/auth/viewer";
import { fetchNewsletterLists, fetchSubscriptions, NewsletterError, saveLearningLevel, subscribe, updatePreferences, type Message, type NewsletterList, type Subscriptions } from "~/lib/newsletter/api";
import { EMPTY_FORM, recheck, recheckedOnBlur, subscriptionDiff, validate, type FieldErrors, type NewsletterFormData, type TextField } from "~/lib/newsletter/model";
import { useNewsletterStrings } from "~/lib/newsletter/strings";
import { Spinner } from "~/ui/Spinner/Spinner";
import { ConfirmationView, SuccessView } from "./ConfirmationView";
import styles from "./Newsletter.module.css";
import { NewsletterFormView } from "./NewsletterFormView";

export type Stage = "form" | "confirmation" | "success";
type Loaded = { status: "loading" } | { status: "unavailable" } | { status: "ready"; lists: NewsletterList[] };
type Sending = { status: "idle" } | { status: "submitting" } | { status: "failed"; message: Message };

const messageOf = (e: unknown): Message => (e instanceof NewsletterError ? e.shown : { key: "newsletter_sign_up_page.generic_error" });

/**
 * The sign-up form and what follows it: the lists (and a signed-in reader's own) are loaded, the choices saved, then the optional
 * learning-level question, then thanks. Everything typed stays in the form until it is saved, whatever the server answers.
 *
 * @feature STA-012 Educators, Word-by-Word, newsletter and sponsorship pages
 * @feature PRM-016 Newsletter signup form
 */
export function NewsletterForm({ stage, onStage, goHome }: { stage: Stage; onStage: (stage: Stage) => void; goHome: () => void }) {
  const t = useNewsletterStrings();
  const viewer = useViewer();
  // who is asked about is settled when the page opens: a sign-in in another tab must not swap the form under what is being typed
  const [signedIn] = useState(() => (viewer ? { email: viewer.email ?? "" } : null));
  const isSignedIn = signedIn !== null;
  const [loaded, setLoaded] = useState<Loaded>({ status: "loading" });
  const [data, setData] = useState<NewsletterFormData>(EMPTY_FORM);
  /** What the server had when the page opened: what counts as a change is measured against it. */
  const [saved, setSaved] = useState<Subscriptions | null>(null);
  const [sending, setSending] = useState<Sending>({ status: "idle" });
  const [errors, setErrors] = useState<FieldErrors>({});
  // errors show only once the reader has tried to send the form
  const [attempted, setAttempted] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const container = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    let current = true;
    Promise.all([fetchNewsletterLists(), isSignedIn ? fetchSubscriptions() : null]).then(
      ([lists, own]) => {
        if (!current) return;
        if (own) {
          setSaved(own);
          setData((d) => ({ ...d, selected: own.selected, wantsMarketingEmails: own.wantsMarketingEmails, learningLevel: own.learningLevel }));
        }
        setLoaded({ status: "ready", lists });
      },
      () => {
        if (current) setLoaded({ status: "unavailable" });
      },
    );
    return () => {
      current = false;
    };
  }, [isSignedIn]);

  useEffect(() => {
    if (stage !== "form") container.current?.scrollIntoView?.({ behavior: "instant", block: "start" });
  }, [stage]);

  const email = signedIn ? signedIn.email || (saved?.email ?? "") : data.email.trim();
  const diff = signedIn ? subscriptionDiff(saved?.selected ?? {}, data.selected) : null;
  const submitting = sending.status === "submitting";
  const failure = sending.status === "failed" ? sending.message : null;

  const send = async (call: () => Promise<{ learningLevelToken: string | null } | void>, next: Stage) => {
    if (submitting) return;
    setSending({ status: "submitting" });
    try {
      const answer = await call();
      if (!mounted.current) return;
      if (answer) setToken(answer.learningLevelToken);
      setSending({ status: "idle" });
      onStage(next);
    } catch (e) {
      if (mounted.current) setSending({ status: "failed", message: messageOf(e) });
    }
  };

  const onSubmit = () => {
    const found = validate(data, isSignedIn);
    setAttempted(true);
    setErrors(found);
    if (Object.keys(found).length) {
      setSending({ status: "idle" }); // the last save's failure is not what is wrong now
      // after the errors are drawn: from the title down they are all in view
      setTimeout(() => title.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }), 0);
      return;
    }
    if (diff) {
      const unchanged = !diff.added.length && !diff.removed.length && data.wantsMarketingEmails === (saved?.wantsMarketingEmails ?? true);
      if (unchanged) {
        setSending({ status: "idle" });
        onStage("confirmation");
        return;
      }
      void send(() => updatePreferences(data.selected, !data.wantsMarketingEmails), "confirmation");
      return;
    }
    void send(() => subscribe({ firstName: data.firstName, lastName: data.lastName, email, newsletters: data.selected }), "confirmation");
  };

  const onToggle = (key: string) => {
    const next = { ...data, selected: { ...data.selected, [key]: !data.selected[key] } };
    setData(next);
    if (attempted) setErrors((e) => recheck(e, ["newsletters"], next, isSignedIn));
  };
  const onBlur = (field: TextField) => {
    if (attempted) setErrors((e) => recheck(e, recheckedOnBlur(field, data, e), data, isSignedIn));
  };
  const onSaveLevel = () => {
    const level = data.learningLevel;
    if (level === null) return; // the button is off until one is chosen
    void send(() => saveLearningLevel(level, isSignedIn ? null : token), "success");
  };

  return (
    <div className={styles.root} ref={container} data-loading={(stage === "form" && loaded.status === "loading") || undefined}>
      {stage === "form" && loaded.status === "loading" ? (
        <div className={styles.loading} role="status">
          <Spinner size="38px" label="" />
          <span>{t("common.loading")}</span>
        </div>
      ) : null}
      {stage === "form" && loaded.status === "unavailable" ? (
        <div className={styles.unavailable}>{t(isSignedIn ? "newsletter_sign_up_page.preferences_unavailable" : "newsletter_sign_up_page.newsletter_unavailable")}</div>
      ) : null}
      {stage === "form" && loaded.status === "ready" ? (
        <NewsletterFormView
          data={data}
          signedIn={signedIn ? { email } : null}
          lists={loaded.lists}
          errors={errors}
          failure={failure}
          submitting={submitting}
          titleRef={title}
          onText={(field, value) => setData((d) => ({ ...d, [field]: value }))}
          onBlur={onBlur}
          onToggle={onToggle}
          onMarketing={(wantsMarketingEmails) => setData((d) => ({ ...d, wantsMarketingEmails }))}
          onSubmit={onSubmit}
        />
      ) : null}
      {stage === "confirmation" && loaded.status === "ready" ? (
        <ConfirmationView
          email={email}
          lists={loaded.lists}
          selected={data.selected}
          diff={diff}
          optedOut={!data.wantsMarketingEmails}
          learningLevel={data.learningLevel}
          failure={failure}
          submitting={submitting}
          onLevel={(learningLevel) => setData((d) => ({ ...d, learningLevel }))}
          onSave={onSaveLevel}
          onSkip={goHome}
        />
      ) : null}
      {stage === "success" ? <SuccessView /> : null}
    </div>
  );
}
