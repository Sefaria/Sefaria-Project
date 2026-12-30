import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import type { Message, NewsletterList } from "~/lib/newsletter/api";
import { LEARNING_LEVELS, listLabel, sendsConfirmation, type SubscriptionDiff } from "~/lib/newsletter/model";
import { SlotText, useNewsletterStrings, type NewsletterStringKey } from "~/lib/newsletter/strings";
import { asset } from "../legacy-blocks";
import styles from "./Newsletter.module.css";
import { ErrorBanner } from "./NewsletterFormView";
import { CHECKMARK, SelectableOption } from "./SelectableOption";

const SURVEY = "learning_level_survey";

export interface ConfirmationViewProps {
  /** Where the confirmation went. */
  email: string;
  lists: readonly NewsletterList[];
  selected: Record<string, boolean>;
  /** What a signed-in reader changed; null for a visitor, whose sign-up is all new. */
  diff: SubscriptionDiff | null;
  optedOut: boolean;
  learningLevel: number | null;
  failure: Message | null;
  submitting: boolean;
  onLevel: (value: number) => void;
  onSave: () => void;
  onSkip: () => void;
}

/** What was saved, and the optional question about the reader's learning level. */
export function ConfirmationView({ email, lists, selected, diff, optedOut, learningLevel, failure, submitting, onLevel, onSave, onSkip }: ConfirmationViewProps) {
  const t = useNewsletterStrings();
  return (
    <div className={styles.view} data-anl-event="newsletter_signup_success:scrollIntoView" data-anl-batch={JSON.stringify({ form_name: "newsletter_confirmation", engagement_type: "success" })}>
      <div className={styles.outcome}>
        {/* thanks would read oddly to someone who just left every list */}
        {optedOut ? null : (
          <>
            <img className={styles.bigTick} src={asset(CHECKMARK)} alt="" />
            <h2 className={styles.title}>{t("newsletter_sign_up_page.thank_you")}</h2>
            <p className={styles.body}>
              {sendsConfirmation(lists, selected, diff) ? (
                <>
                  <SlotText id="newsletter_sign_up_page.confirmation_sent" slots={{ email: <strong>{email}</strong> }} />
                  <br />
                  {t("newsletter_sign_up_page.should_see_soon")}
                </>
              ) : (
                <>
                  {t("newsletter_sign_up_page.submission_received")}
                  <br />
                  {t("newsletter_sign_up_page.preferences_saved")}
                </>
              )}
            </p>
          </>
        )}
        <Summary lists={lists} selected={selected} diff={diff} optedOut={optedOut} />
      </div>
      <LearningLevelSurvey value={learningLevel} failure={failure} submitting={submitting} onLevel={onLevel} onSave={onSave} onSkip={onSkip} />
    </div>
  );
}

function Summary({ lists, selected, diff, optedOut }: Pick<ConfirmationViewProps, "lists" | "selected" | "diff" | "optedOut">) {
  const t = useNewsletterStrings();
  const lang = useInterfaceLang() === "hebrew" ? "he" : "en";
  const note = (id: NewsletterStringKey) => (
    <div className={styles.summary}>
      <p className={styles.summaryLabel}>{t(id)}</p>
    </div>
  );
  if (optedOut) return note("newsletter_sign_up_page.opted_out_marketing");
  const added = diff ? diff.added : Object.keys(selected).filter((k) => selected[k]);
  const removed = diff ? diff.removed : [];
  if (!added.length && !removed.length) return diff ? note("newsletter_sign_up_page.preferences_up_to_date") : null;
  const part = (id: NewsletterStringKey, keys: string[]) =>
    keys.length ? (
      <div data-anl-text={keys.join(", ")}>
        <p className={styles.summaryLabel}>{t(id)}</p>
        <p className={styles.summaryList}>{keys.map((k) => listLabel(lists, k, lang)).join(", ")}</p>
      </div>
    ) : null;
  return (
    <div className={styles.summary}>
      {part("newsletter_sign_up_page.subscribed_to", added)}
      {part("newsletter_sign_up_page.unsubscribed_from", removed)}
    </div>
  );
}

function LearningLevelSurvey({ value, failure, submitting, onLevel, onSave, onSkip }: { value: number | null } & Pick<ConfirmationViewProps, "failure" | "submitting" | "onLevel" | "onSave" | "onSkip">) {
  const t = useNewsletterStrings();
  return (
    <div className={styles.survey} data-anl-batch={JSON.stringify({ form_name: SURVEY, engagement_type: "optional_profile_data" })}>
      <h3 id="learning-level-header">{t("newsletter_sign_up_page.learning_level_header")}</h3>
      <span className={styles.optional}>{t("newsletter_sign_up_page.optional")}</span>
      {failure ? <ErrorBanner message={failure} formName={SURVEY} /> : null}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onSave();
        }}
      >
        <div className={styles.levels} role="radiogroup" aria-labelledby="learning-level-header">
          {LEARNING_LEVELS.map((level) => (
            <SelectableOption
              key={level.value}
              label={t(level.description)}
              input={{
                type: "radio",
                name: "learningLevel",
                value: level.value,
                checked: value === level.value,
                onChange: () => onLevel(level.value),
                disabled: submitting,
                "data-anl-event": "learning_level_selected:input",
                "data-anl-text": level.analyticsName,
                "data-anl-form_name": SURVEY,
              }}
            />
          ))}
        </div>
        <div className={styles.surveyActions}>
          <button type="submit" className={styles.primary} disabled={submitting || value === null} data-anl-event="learning_level_action:click" data-anl-action="save_learning_level" data-anl-form_name={SURVEY}>
            {t(submitting ? "newsletter_sign_up_page.submitting" : "newsletter_sign_up_page.submit")}
          </button>
          <p className={styles.skip}>
            <SlotText
              id="newsletter_sign_up_page.skip_prompt"
              slots={{
                skip_link: (
                  <button type="button" onClick={onSkip} disabled={submitting} data-anl-event="learning_level_action:click" data-anl-action="skip_learning_level" data-anl-form_name={SURVEY}>
                    {t("newsletter_sign_up_page.skip_this_step")}
                  </button>
                ),
              }}
            />
          </p>
        </div>
      </form>
    </div>
  );
}

/** The end: thanks, and the way to the home page (the static page's frame makes the link a navigation in the app). */
export function SuccessView() {
  const t = useNewsletterStrings();
  return (
    <div className={styles.view} data-anl-event="newsletter_signup_complete:scrollIntoView" data-anl-batch={JSON.stringify({ form_name: "newsletter_signup_complete", engagement_type: "form_complete" })}>
      <div className={styles.outcome}>
        <img className={styles.bigTick} src={asset(CHECKMARK)} alt="" />
        <h2 className={styles.title}>{t("newsletter_sign_up_page.all_set")}</h2>
        <p className={styles.body}>{t("newsletter_sign_up_page.thanks_for_joining")}</p>
      </div>
      <div className={styles.homeAction}>
        <a href="/" className={styles.primary} data-anl-event="completion_action:click" data-anl-action="go_to_homepage" data-anl-form_name="newsletter_signup_complete">
          {t("newsletter_sign_up_page.return_to_sefaria")}
        </a>
      </div>
    </div>
  );
}
