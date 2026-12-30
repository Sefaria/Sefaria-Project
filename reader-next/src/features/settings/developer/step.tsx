/**
 * One screen of Developer Settings and the pieces its forms share.
 *
 * @feature ACC-018 Developer settings: setting up
 */
import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { developerAnalytics, type ClickValue } from "~/lib/settings/developer/analytics";
import { SlotText, useStrings, type StringKey } from "~/lib/settings/strings";
import { AuthErrorBanner } from "~/ui/AuthErrorBanner/AuthErrorBanner";
import { Button } from "~/ui/Button/Button";
import { Checkbox } from "./fields";
import { BookIcon, DownloadIcon, HelpIcon, InfoIcon, ShieldIcon } from "./icons";
import { OpensInNewTab, scrollToCenter, T, useAccount } from "./text";
import styles from "./developer.module.css";

/** Which step of the first setup this is, from 0, and of how many. */
export interface Dots {
  at: number;
  of: number;
}

/** Every scrolling box above an element, and the window, back to the top: which one scrolls depends on the page's width. */
export function scrollToTop(from?: Element | null) {
  for (let el = from?.parentElement; el; el = el.parentElement) if (el.scrollTop) el.scrollTop = 0;
  window.scrollTo?.(0, 0);
}

export interface StepProps {
  title: ReactNode;
  lead?: ReactNode;
  icon?: ReactNode;
  iconOk?: boolean;
  dots?: Dots | null;
  onBack?: () => void;
  /** A step of the setup flow: the back arrow beside its title instead of the "Projects and API keys" link above. */
  inFlow?: boolean;
  children?: ReactNode;
}

/** A centred step: the first setup's steps show their number; single screens show a way back instead. Opens at the top, on its title. */
export function Step({ title, lead, icon, iconOk, dots, onBack, inFlow, children }: StepProps) {
  const str = useStrings();
  const titleRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    scrollToTop(titleRef.current);
    titleRef.current?.focus({ preventScroll: true });
  }, []);
  return (
    <div className={styles.wrap}>
      {onBack && !inFlow ? (
        // Named for the table's heading: the page heading above already says "Developer Settings"
        <button type="button" className={styles.back} onClick={onBack}>
          <span className={styles.arrow} aria-hidden="true" />
          <T k="developer.common.projects_and_keys.header" />
        </button>
      ) : null}
      <section className={styles.card} aria-labelledby="devEStepTitle">
        <div className={styles.head}>
          {onBack && inFlow ? (
            <button type="button" className={styles.stepBack} onClick={onBack} aria-label={str("developer.frame.step_back.aria")}>
              <span className={styles.arrow} aria-hidden="true" />
            </button>
          ) : null}
          {icon && !dots ? <span className={`${styles.ico} ${iconOk ? styles.ok : ""}`} aria-hidden="true">{icon}</span> : null}
          <h2 className={styles.title} id="devEStepTitle" tabIndex={-1} ref={titleRef}>
            {dots ? (
              <span className={`${styles.n} ${styles.stepN}`}>
                <span aria-hidden="true">{dots.at + 1}</span>
                <span className={styles.srOnly}><T k="developer.frame.step_count.aria" params={{ current: dots.at + 1, total: dots.of }} /></span>
              </span>
            ) : null}
            {dots ? " " : null}
            {title}
          </h2>
          {lead}
        </div>
        {children}
      </section>
    </div>
  );
}

/** Required fields carry no mark; optional ones say so, quietly. */
export const Optional = () => <span className={styles.opt}><T k="developer.frame.optional.label" /></span>;

export const SecurityBadge = () => <span className={styles.recBadge}><ShieldIcon size={12} /><T k="developer.project_form.website.security_badge.label" /></span>;

/** A note to read before acting. */
export const Note = ({ children }: { children: ReactNode }) => (
  <p className={styles.note}>
    <span className={styles.noteIcon} aria-hidden="true"><InfoIcon /></span>
    <span>{children}</span>
  </p>
);

/** The step's main button, the sign-in forms' size. */
export const Primary = ({ children, type = "submit", ...rest }: Pick<ButtonHTMLAttributes<HTMLButtonElement>, "type" | "disabled" | "onClick"> & { "data-agent-action"?: string; children: ReactNode }) => (
  <Button variant="primary" size="xl" block type={type} className={styles.primary} {...rest}>{children}</Button>
);

/** A failed save, at the top of its form. Scrolled into view when it appears, so a Save at the bottom of a long form shows why it failed. */
export function FormError({ message }: { message: string | null | undefined }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (message && ref.current) scrollToCenter(ref.current);
  }, [message]);
  return <div ref={ref}><AuthErrorBanner error={message ? { message } : null} /></div>;
}

/** "Signed in as Reader One (user1@example.com)": the account's own name and email, which a profile can't change. */
export function SignedInAs() {
  const { fullName, email } = useAccount();
  if (!email) return null;
  return (
    <p className={styles.signed}>
      <span className={styles.signedLabel}><T k="developer.common.signed_in_as.note" /></span> {fullName ? <strong dir="auto">{fullName}</strong> : null}{" "}
      <bdi className={styles.signedEmail} dir="ltr">({email})</bdi>
    </p>
  );
}

/** A link inside a sentence, to another site. */
export function OutLink({ url, className, children }: { url: string; className?: string; children: ReactNode }) {
  return <a className={`${styles.inlineLink} ${className ?? ""}`} href={url} target="_blank" rel="noopener noreferrer">{children}</a>;
}

/** The newsletter and the Discord link side by side: in About you, and in the publish form, whose box starts from the profile. */
export function Community({ id, checked, onChange }: { id: string; checked: boolean; onChange: (checked: boolean) => void }) {
  const str = useStrings();
  return (
    <section className={`${styles.note} ${styles.community}`} aria-labelledby={`${id}Title`}>
      <h3 className={styles.communityTitle} id={`${id}Title`}><T k="developer.about_you.community.header" /></h3>
      <Checkbox id={id} checked={checked} onChange={onChange} label={<T k="developer.about_you.community.newsletter.label" />} />
      <p className={styles.communityLink}>
        <SlotText
          id="developer.about_you.community.discord.body"
          slots={{ join_discord_link: <OutLink url={str("developer.common.discord_signup.url")} className={styles.communityJoin}><T k="developer.about_you.community.discord.join_discord_link" /></OutLink> }}
        />
      </p>
    </section>
  );
}

/** "Learn about API keys" comes first: it is the easier starting point than the technical docs. */
const RESOURCES: { url: StringKey; text: StringKey; click: ClickValue; Icon: typeof HelpIcon; minor?: boolean }[] = [
  { url: "developer.common.site_security_learn_more.url", text: "developer.common.api_keys_learn.link", click: "learn_api_keys", Icon: HelpIcon },
  { url: "developer.common.api_docs.url", text: "developer.common.docs.link", click: "api_docs", Icon: BookIcon },
  { url: "developer.common.library_export.url", text: "developer.common.download_library.link", click: "download_library", Icon: DownloadIcon, minor: true },
];

/** The developer links: on the welcome screen, beside the home's title, and in its "Resources" list on phones. */
export function ResourceLinks() {
  const str = useStrings();
  return RESOURCES.map(({ url, text, click, Icon, minor }) => (
    <a key={click} className={minor ? styles.docsMinor : styles.docs} href={str(url)} target="_blank" rel="noopener noreferrer" onClick={() => developerAnalytics.clicked(click, { elementType: "link" })}>
      <Icon size={12} />
      <T k={text} />
      <OpensInNewTab />
    </a>
  ));
}
