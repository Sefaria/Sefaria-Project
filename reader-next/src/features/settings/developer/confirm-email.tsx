/**
 * Confirming the account's email: the setup step for an email sign-in, "Check your email", and the banner when the address changed or
 * lost its confirmation later.
 *
 * @feature ACC-018 Developer settings: setting up
 */
import { useState, type ReactNode } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import { linkLive, sendConfirmation } from "~/lib/settings/developer/api";
import { isDailyLimit } from "~/lib/settings/developer/errors";
import { SlotText, useStrings } from "~/lib/settings/strings";
import { Link } from "~/ui/Link/Link";
import { ArrowLeftIcon, MailIcon } from "./icons";
import { Primary, Step, type Dots } from "./step";
import { T, useAccount, useAnnounce, useCountdown, useErrorMessage } from "./text";
import type { Run } from "./use-developer-state";
import styles from "./developer.module.css";

/** The server sends one email a minute. */
export const RESEND_SECONDS = 60;

/** "Didn't get it? Resend link", off with a countdown after a send. Not a live region, or the countdown would be read every second. */
export function ResendLine({ wait, onResend, action, className }: { wait: number; onResend: () => void; action: string; className?: string }) {
  return (
    <p className={className}>
      <T k="developer.common.no_email.note" />{" "}
      <button type="button" className={`${styles.inlineLink} ${styles.linkBtn} ${styles.resendLink}`} data-agent-action={action} disabled={!!wait} onClick={onResend}>
        {wait ? <T k="developer.common.resend_wait.button" params={{ wait }} /> : <T k="developer.common.resend.button" />}
      </button>
    </p>
  );
}

export const FormProblem = ({ children }: { children: ReactNode }) => (children ? <p className={`${styles.hint} ${styles.hintCenter} ${styles.errorText}`} role="alert">{children}</p> : null);

interface EmailRequest {
  sentAt: string | null;
  /** Is a link that still works out? Then this is a resend. */
  sent: boolean;
  run: Run;
  /** What screen readers hear once it went out. */
  sentText: string;
  onSent: () => void;
}
/** Sends the confirmation email and says so. */
function useConfirmationEmail({ sentAt, sent, run, sentText, onSent }: EmailRequest) {
  const errorMessage = useErrorMessage();
  const [wait, startWait] = useCountdown();
  const [error, setError] = useState("");
  const [announcer, announce] = useAnnounce();
  const send = async () => {
    try {
      await run(developerAnalytics.track(sendConfirmation(), sent ? "confirmation_resent" : "confirmation_sent"), { quiet: true });
    } catch (err) {
      // the one-a-minute limit means a link went out moments ago, and that link still works; the daily limit is a real refusal
      if (!sentAt || isDailyLimit(err)) return setError(errorMessage(err));
    }
    onSent();
    setError("");
    startWait(RESEND_SECONDS);
    announce(sentText);
  };
  return { wait, error, announcer, send: () => void send() };
}

const Address = ({ children }: { children: string }) => <bdi dir="ltr" className={styles.noWrap}><strong>{children}</strong></bdi>;

export interface ConfirmEmailProps extends Omit<EmailRequest, "sentText"> {
  dots: Dots;
  onBack: () => void;
}

/** Once a link is out, the step gives way to an inbox screen; there is no way back from it until the link is used or expires. */
export function ConfirmEmail({ dots, onBack, ...request }: ConfirmEmailProps) {
  const { email } = useAccount();
  const str = useStrings();
  const { wait, error, announcer, send } = useConfirmationEmail({ ...request, sentText: str("developer.confirm_email.sent.body", { email }) });
  const slots = { email: <><br /><Address>{email}</Address></> };
  const changeAddress = (
    <p className={`${styles.hint} ${styles.hintCenter}`}>
      <SlotText
        id="developer.confirm_email.change_address.note"
        slots={{
          change_it_account_link: (
            <Link className={styles.inlineLink} href="/settings/account#username-change" onClick={() => developerAnalytics.clicked("change_email", { elementType: "link" })}>
              <T k="developer.confirm_email.change_address.change_it_account_link" />
            </Link>
          ),
        }}
      />
    </p>
  );
  return (
    <>
      {announcer}
      {request.sent ? (
        <Step key="sent" icon={<MailIcon size={24} />} title={<T k="developer.common.check_email.header" />} lead={<p className={`${styles.lead} ${styles.leadCenter}`}><SlotText id="developer.confirm_email.sent.body" slots={slots} /></p>}>
          <div className={`${styles.form} ${styles.formCenter}`}>
            <ResendLine className={`${styles.hint} ${styles.hintCenter}`} wait={wait} onResend={send} action="resend-confirmation" />
            <FormProblem>{error}</FormProblem>
            {changeAddress}
          </div>
        </Step>
      ) : (
        <Step key="send" dots={dots} title={<T k="developer.confirm_email.header" />} lead={<p className={`${styles.lead} ${styles.leadCenter}`}><SlotText id="developer.confirm_email.intro" slots={slots} /></p>}>
          <div className={styles.form}>
            <Primary type="button" data-agent-action="send-confirmation" onClick={send}><T k="developer.common.send_confirmation.button" /></Primary>
            <FormProblem>{error}</FormProblem>
            {changeAddress}
            <button type="button" className={styles.ghostBtn} onClick={onBack}><ArrowLeftIcon /><T k="developer.common.back_to_settings.button" /></button>
          </div>
        </Step>
      )}
    </>
  );
}

/**
 * The account email changed or lost confirmation after setup: everything keeps working, and only creating projects and keys waits. The
 * whole confirmation happens in this banner, which goes away only once the email is confirmed.
 */
export function ReconfirmBanner({ sentAt, run }: { sentAt: string | null; run: Run }) {
  const { email } = useAccount();
  const str = useStrings();
  const [sentHere, setSentHere] = useState(false);
  const sent = sentHere || linkLive(sentAt); // a link older than 3 days has expired, so the banner asks for a new one
  const { wait, error, announcer, send } = useConfirmationEmail({ sentAt, sent, run, sentText: str("developer.banners.reconfirm.sent.body", { email }), onSent: () => setSentHere(true) });
  return (
    <div className={styles.banner} role="region" aria-label={str("developer.banners.reconfirm.region.aria")}>
      <div className={styles.bannerContent}>
        <span className={styles.bannerIcon} aria-hidden="true"><MailIcon /></span>
        {announcer}
        <div className={styles.bannerText}>
          {sent ? (
            <>
              <p className={styles.bannerTitle}><T k="developer.common.check_email.header" /></p>
              <p><SlotText id="developer.banners.reconfirm.sent.body" slots={{ email: <Address>{email}</Address> }} /></p>
              <ResendLine wait={wait} onResend={send} action="resend-confirmation" />
            </>
          ) : (
            <>
              <p className={styles.bannerTitle}><T k="developer.banners.reconfirm.header" /></p>
              <p><T k="developer.banners.reconfirm.body" /></p>
            </>
          )}
          {error ? <p className={styles.errorText} role="alert">{error}</p> : null}
        </div>
      </div>
      {sent ? null : (
        <div className={styles.bannerActions}>
          <button type="button" className={styles.pill} data-agent-action="send-confirmation" onClick={send}><T k="developer.common.send_confirmation.button" /></button>
        </div>
      )}
    </div>
  );
}
