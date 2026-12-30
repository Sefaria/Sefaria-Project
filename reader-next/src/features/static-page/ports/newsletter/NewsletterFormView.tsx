import type { ReactNode, Ref } from "react";
import type { Message, NewsletterList } from "~/lib/newsletter/api";
import type { FieldErrors, NewsletterFormData, TextField } from "~/lib/newsletter/model";
import { SlotText, useNewsletterStrings, type NewsletterStringKey } from "~/lib/newsletter/strings";
import { InterfaceSpan } from "../legacy-blocks";
import styles from "./Newsletter.module.css";
import { SelectableOption } from "./SelectableOption";

const FORM = "newsletter_signup";

/** One of the page's strings, or the server's own words as they are. */
export function MessageText({ message }: { message: Message }) {
  const t = useNewsletterStrings();
  return <>{"key" in message ? t(message.key) : message.text}</>;
}

/** A failed save, in the form it belongs to. `role="alert"`: a screen reader says it when it appears. */
export function ErrorBanner({ message, formName }: { message: Message; formName: string }) {
  return (
    <div className={styles.errorBanner} role="alert" data-anl-event="form_error:scrollIntoView" data-anl-engagement_type="error" data-anl-form_name={formName}>
      <span className={styles.errorIcon} aria-hidden="true">
        ⚠️
      </span>
      <span>
        <MessageText message={message} />
      </span>
    </div>
  );
}

function InlineError({ field, errors }: { field: keyof FieldErrors; errors: FieldErrors }) {
  const t = useNewsletterStrings();
  const error = errors[field];
  return error ? (
    <div className={styles.inlineError} id={`${field}-error`} role="alert">
      {t(error)}
    </div>
  ) : null;
}

function ErrorSummary({ errors }: { errors: FieldErrors }) {
  const t = useNewsletterStrings();
  return (
    <div className={styles.errorSummary} role="alert" aria-live="assertive" data-anl-event="form_error:scrollIntoView" data-anl-engagement_type="error">
      <h3>
        <span className={styles.errorIcon} aria-hidden="true">
          ⚠️
        </span>
        {t("newsletter_sign_up_page.fix_errors")}
      </h3>
      <ul>
        {Object.entries(errors).map(([field, error]) => (
          <li key={field}>
            <a href={`#${field}-error`}>{t(error)}</a>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Whether to get marketing emails at all (signed-in readers): "No" turns the lists below off and, once saved, leaves them all. */
function MarketingChoice({ value, onChange, disabled }: { value: boolean; onChange: (wants: boolean) => void; disabled: boolean }) {
  const t = useNewsletterStrings();
  return (
    <div className={styles.marketing}>
      <div className={styles.marketingLabel}>{t("newsletter_sign_up_page.marketing_email_question")}</div>
      <div className={styles.toggle} role="radiogroup" aria-label={t("newsletter_sign_up_page.marketing_email_preference")}>
        {(["yes", "no"] as const).map((name) => (
          <label key={name}>
            <input
              type="radio"
              name="marketingEmails"
              value={name}
              checked={value === (name === "yes")}
              onChange={() => onChange(name === "yes")}
              disabled={disabled}
              data-anl-event="marketing_email_preference:click"
              data-anl-text={name}
              data-anl-form_name={FORM}
            />
            <span>{t(`newsletter_sign_up_page.${name}`)}</span>
          </label>
        ))}
      </div>
      <div className={styles.marketingNote}>{t("newsletter_sign_up_page.admin_emails_note")}</div>
    </div>
  );
}

export interface NewsletterFormViewProps {
  data: NewsletterFormData;
  /** The signed-in reader's address, or null for a visitor. */
  signedIn: { email: string } | null;
  lists: readonly NewsletterList[];
  errors: FieldErrors;
  /** Why the last save failed. */
  failure: Message | null;
  submitting: boolean;
  titleRef?: Ref<HTMLHeadingElement>;
  onText: (field: TextField, value: string) => void;
  onBlur: (field: TextField) => void;
  onToggle: (key: string) => void;
  onMarketing: (wants: boolean) => void;
  onSubmit: () => void;
}

/** The form: a visitor's name, address and lists; or a signed-in reader's lists, with the choice to get no marketing emails. */
export function NewsletterFormView({ data, signedIn, lists, errors, failure, submitting, titleRef, onText, onBlur, onToggle, onMarketing, onSubmit }: NewsletterFormViewProps) {
  const t = useNewsletterStrings();
  const listsOff = !!signedIn && !data.wantsMarketingEmails;
  const text = (id: TextField, label: NewsletterStringKey, autoComplete: string): ReactNode => (
    <div className={styles.field}>
      <input
        id={id}
        type={id === "email" || id === "confirmEmail" ? "email" : "text"}
        autoComplete={autoComplete}
        placeholder={t(label)}
        aria-label={t(label)}
        value={data[id]}
        onChange={(e) => onText(id, e.target.value)}
        onBlur={() => onBlur(id)}
        disabled={submitting}
        aria-invalid={!!errors[id]}
        aria-describedby={errors[id] ? `${id}-error` : undefined}
        data-anl-event="form_interaction:inputStart"
        data-anl-item_id={id}
        data-anl-form_name={FORM}
      />
    </div>
  );
  return (
    <div className={styles.view} data-anl-batch={JSON.stringify({ form_name: FORM, form_destination: signedIn ? "manage_preferences" : "new_subscription" })}>
      <div className={styles.formHeader}>
        <h2 className={styles.title} ref={titleRef}>
          {t(signedIn ? "newsletter_sign_up_page.manage_title" : "newsletter_sign_up_page.subscribe_title")}
        </h2>
        {signedIn ? null : <p className={styles.body}>{t("newsletter_sign_up_page.subscribe_subtitle")}</p>}
      </div>

      {signedIn ? (
        <>
          <div className={styles.account}>
            <SlotText id="newsletter_sign_up_page.managing_subscriptions_for" slots={{ email: <strong>{signedIn.email}</strong> }} />
          </div>
          <MarketingChoice value={data.wantsMarketingEmails} onChange={onMarketing} disabled={submitting} />
        </>
      ) : null}

      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          onSubmit();
        }}
      >
        {failure ? <ErrorBanner message={failure} formName={FORM} /> : null}
        {Object.keys(errors).length ? <ErrorSummary errors={errors} /> : null}

        {signedIn ? null : (
          <>
            <div className={styles.section}>
              {/* above the row, so the two inputs stay level */}
              <InlineError field="firstName" errors={errors} />
              <InlineError field="lastName" errors={errors} />
              <div className={styles.names}>
                {text("firstName", "common.first_name", "given-name")}
                {text("lastName", "common.last_name", "family-name")}
              </div>
            </div>
            <div className={styles.contact}>
              <InlineError field="email" errors={errors} />
              {text("email", "common.email_address", "email")}
              <InlineError field="confirmEmail" errors={errors} />
              {text("confirmEmail", "newsletter_sign_up_page.confirm_email_address", "email")}
            </div>
          </>
        )}

        <div>
          <p className={styles.body}>{t("newsletter_sign_up_page.select_lists_section")}</p>
          <InlineError field="newsletters" errors={errors} />
          <div
            className={styles.lists}
            data-off={listsOff || undefined}
            data-invalid={!!errors.newsletters || undefined}
            role="group"
            aria-label={t("newsletter_sign_up_page.newsletter_options")}
            aria-describedby={errors.newsletters ? "newsletters-error" : undefined}
          >
            {lists.map((list) => (
              <SelectableOption
                key={list.key}
                label={<InterfaceSpan en={list.displayName.en ?? ""} he={list.displayName.he ?? ""} />}
                icon={list.icon}
                input={{
                  type: "checkbox",
                  checked: !!data.selected[list.key],
                  onChange: () => onToggle(list.key),
                  disabled: submitting || listsOff,
                  "data-anl-event": "newsletter_selected:input",
                  "data-anl-text": list.key,
                  "data-anl-form_name": FORM,
                }}
              />
            ))}
          </div>
        </div>

        <div className={styles.actions}>
          <button type="submit" className={styles.primary} disabled={submitting} data-anl-event="newsletter_action:click" data-anl-action={signedIn ? "update_preferences" : "submit"} data-anl-form_name={FORM}>
            {t(submitting ? (signedIn ? "newsletter_sign_up_page.updating" : "newsletter_sign_up_page.submitting") : signedIn ? "newsletter_sign_up_page.update_preferences" : "newsletter_sign_up_page.submit")}
          </button>
        </div>
      </form>

      <div className={styles.privacy}>
        <p>{t("newsletter_sign_up_page.privacy_note_1")}</p>
        <p>{t("newsletter_sign_up_page.privacy_note_2")}</p>
      </div>
    </div>
  );
}
