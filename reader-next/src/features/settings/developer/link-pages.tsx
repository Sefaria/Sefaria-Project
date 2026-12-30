/**
 * The pages the emailed confirmation link opens. Neither needs a login: settings carries on by itself wherever it is open.
 *
 * @feature ACC-021 Developer settings: the emailed link's pages
 */
import { useEffect, useState, type ReactNode } from "react";
import { useAppNavigate } from "~/features/shared/useAppNavigate";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import { CONFIRMATION_SIGNAL_KEY, requestNewLink } from "~/lib/settings/developer/api";
import { readEmailLink, type DeadLinkStatus, type EmailLink } from "~/lib/settings/developer/email-link";
import { useStrings } from "~/lib/settings/strings";
import { Button } from "~/ui/Button/Button";
import { FormProblem, RESEND_SECONDS, ResendLine } from "./confirm-email";
import { CheckIcon, MailIcon } from "./icons";
import { T, useAnnounce, useCountdown, useErrorMessage } from "./text";
import styles from "./developer.module.css";

/** With no login, the server names the link's account, which joins the flow to its user in analytics. */
const startLinkFlow = (account: number | null) => developerAnalytics.startFlow("confirm_email_link", { account_id: account });

/** An icon, a title and one action, like the confirmation steps in Developer Settings. */
function LinkPage({ ok, title, body, children }: { ok?: boolean; title: ReactNode; body?: ReactNode; children: ReactNode }) {
  return (
    <div className={`${styles.page} ${styles.standalonePage}`}>
      <div className={`${styles.wrap} ${styles.standalone}`}>
        <section className={styles.card} aria-labelledby="devELinkTitle">
          <div className={styles.head}>
            <span className={`${styles.ico} ${ok ? styles.ok : ""}`} aria-hidden="true">{ok ? <CheckIcon size={24} /> : <MailIcon size={24} />}</span>
            <h1 className={styles.title} id="devELinkTitle">{title}</h1>
            {body ? <p className={`${styles.lead} ${styles.leadCenter}`}>{body}</p> : null}
          </div>
          <div className={styles.form}>{children}</div>
        </section>
      </div>
    </div>
  );
}

const Continue = () => (
  <Button variant="primary" size="xl" block href="/settings/developer?continue" data-agent-action="continue-to-developer-settings"><T k="developer.link_pages.confirmed.continue.button" /></Button>
);

/** /settings/developer/email-confirmed: the link worked. */
export function EmailConfirmedPage() {
  useEffect(() => {
    try {
      window.localStorage.setItem(CONFIRMATION_SIGNAL_KEY, String(Date.now())); // a settings tab waiting for this checks at once
    } catch {
      /* storage is off: that tab finds out at its next check */
    }
    let left = false;
    // the account is for analytics only: the page is the same without it
    void readEmailLink().catch(() => null).then((link) => {
      if (left) return;
      startLinkFlow(link?.account ?? null);
      developerAnalytics.stepStarted("link_confirmed");
    });
    return () => {
      left = true;
      developerAnalytics.endFlow("navigated");
    };
  }, []);
  return <LinkPage ok title={<T k="developer.link_pages.confirmed.header" />}><Continue /></LinkPage>;
}

/** The step each link that can't confirm reports. */
const STEPS: Record<DeadLinkStatus, string> = {
  "already-confirmed": "link_already_used",
  expired: "link_expired",
  "not-account-email": "link_wrong_address",
  "address-in-use": "link_address_in_use",
};

/** Where a link lands when it can't confirm: already used, expired, or sent to a former address. */
export function EmailLinkPage({ status, linkKey, account }: { status: DeadLinkStatus; linkKey: string; account: number | null }) {
  const str = useStrings();
  const errorMessage = useErrorMessage();
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");
  const [wait, startWait] = useCountdown();
  const [announcer, announce] = useAnnounce();
  useEffect(() => {
    startLinkFlow(account);
    return () => developerAnalytics.endFlow("navigated");
  }, [account]);
  useEffect(() => developerAnalytics.stepStarted(sent ? "new_link_sent" : STEPS[status]), [sent, status]);

  const sendNewLink = async () => {
    try {
      await developerAnalytics.track(requestNewLink(linkKey), "confirmation_resent", { attributes: { account_id: account } });
      setSent(true);
      setError("");
      startWait(RESEND_SECONDS);
      announce(str("developer.link_pages.resent.body"));
    } catch (err) {
      setError(errorMessage(err, "developer.link_pages.resend_failed.error"));
    }
  };
  const newLink = <T k="developer.link_pages.expired.send_new.button" />;
  return (
    <>
      {announcer}
      {sent ? (
        // with no login it can't name the address
        <LinkPage title={<T k="developer.common.check_email.header" />} body={<T k="developer.link_pages.resent.body" />}>
          <ResendLine className={`${styles.hint} ${styles.hintCenter}`} wait={wait} onResend={() => void sendNewLink()} action="send-new-link" />
          <FormProblem>{error}</FormProblem>
        </LinkPage>
      ) : status === "already-confirmed" ? (
        <LinkPage ok title={<T k="developer.link_pages.already_confirmed.header" />} body={<T k="developer.link_pages.already_confirmed.body" />}><Continue /></LinkPage>
      ) : (
        // One page for every link that won't work, also for an address another account uses. Only an expired link is renewed here
        // without a login; otherwise the button opens Developer Settings, whose banner sends one to the current address.
        <LinkPage title={<T k="developer.link_pages.expired.header" />} body={<T k="developer.link_pages.expired.body" />}>
          {status === "expired" ? (
            <Button variant="primary" size="xl" block data-agent-action="send-new-link" onClick={() => void sendNewLink()}>{newLink}</Button>
          ) : (
            <Button variant="primary" size="xl" block href="/settings/developer" data-agent-action="send-new-link">{newLink}</Button>
          )}
          <FormProblem>{error}</FormProblem>
        </LinkPage>
      )}
    </>
  );
}

/**
 * /settings/developer/email-link: asks which link this browser opened. Without one (the address typed in, or the session gone) or
 * without an answer, Developer Settings itself is the page to be on: its banner or setup sends a new link.
 */
export function EmailLinkRoute() {
  const navigate = useAppNavigate();
  const [link, setLink] = useState<EmailLink | null>(null);
  useEffect(() => {
    let left = false;
    void readEmailLink().catch(() => null).then((answer) => {
      if (left) return;
      if (answer && answer.status !== "confirmed") setLink(answer);
      else navigate({ href: "/settings/developer", replace: true });
    });
    return () => void (left = true);
  }, [navigate]);
  if (!link || link.status === "confirmed") return <div className={`${styles.page} ${styles.standalonePage}`} aria-busy="true" />;
  return <EmailLinkPage status={link.status} linkKey={link.key} account={link.account} />;
}
