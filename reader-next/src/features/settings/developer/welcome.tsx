/**
 * The way in to Developer Settings: the welcome screen, and About you (also "Edit profile").
 *
 * @feature ACC-018 Developer settings: setting up
 */
import { useState, type FormEvent } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import type { DeveloperProfile } from "~/lib/settings/developer/api";
import { fieldErrorOf } from "~/lib/settings/developer/errors";
import { useStrings, type StringKey } from "~/lib/settings/strings";
import { ShareFirstDialog } from "./dialogs";
import { Input, Select, type FieldErrorValue } from "./fields";
import { CheckIcon } from "./icons";
import { ABOUT_MAX, cleanProfile, EMAIL_PATTERN, personFields, ROLES, TEXT_MAX, type PersonFields } from "./profile";
import { Community, FormError, Optional, Primary, ResourceLinks, SignedInAs, Step, type Dots } from "./step";
import { clampText, T, textLength, useAccount, useErrorMessage, useTextDir } from "./text";
import { InfoTip, tipId, useIsPhone } from "./tips";
import styles from "./developer.module.css";

export interface WelcomeProps {
  onStart: () => void;
  /** An email sign-in still has to confirm the address, which comes first. */
  withConfirm: boolean;
  /** A confirmed email sign-in keeps that step, with a check, so About you still reads "Step 2 of 4". */
  confirmDone: boolean;
  /** Arrived by the Powered by link without a developer profile: a window says why setup comes first. */
  share: boolean;
}

const STEPS: StringKey[] = ["developer.welcome.steps.about_you", "developer.welcome.steps.project", "developer.welcome.steps.create_key"];

export function Welcome({ onStart, withConfirm, confirmDone, share }: WelcomeProps) {
  const [shareNote, setShareNote] = useState(share);
  const steps: StringKey[] = withConfirm || confirmDone ? ["developer.welcome.steps.confirm_email", ...STEPS] : STEPS;
  return (
    <>
      {shareNote ? <ShareFirstDialog onClose={() => setShareNote(false)} /> : null}
      <Step title={<T k="developer.welcome.header" />} lead={<p className={styles.lead}><T k="developer.welcome.intro" /></p>}>
        <div className={styles.form}>
          <ol className={styles.path}>
            {steps.map((k, i) => {
              const done = confirmDone && i === 0;
              return (
                <li key={k} className={done ? styles.isDone : undefined}>
                  <span className={styles.n} aria-hidden="true">{i + 1}</span>
                  <T k={k} />
                  {done ? <span className={styles.pathDone} aria-hidden="true"><CheckIcon /></span> : null}
                </li>
              );
            })}
          </ol>
          <Primary type="button" data-agent-action="get-started" onClick={onStart}><T k="developer.welcome.get_started.button" /></Primary>
          <p className={styles.links}><ResourceLinks /></p>
        </div>
      </Step>
    </>
  );
}

export interface AboutYouProps {
  dots?: Dots;
  initial?: DeveloperProfile | null;
  /** "Edit profile": a way back, and Save. */
  edit?: boolean;
  onCancel?: () => void;
  onSave: (profile: DeveloperProfile) => Promise<unknown>;
}

type AboutErrors = Partial<Record<"developerName" | "role" | "additionalEmail", FieldErrorValue>>;

export function AboutYou({ dots, initial, edit, onCancel, onSave }: AboutYouProps) {
  const { fullName } = useAccount();
  const str = useStrings();
  const textDir = useTextDir();
  const errorMessage = useErrorMessage();
  const isPhone = useIsPhone();
  const [fields, setFields] = useState(() => personFields(initial));
  const [errors, setErrors] = useState<AboutErrors>({});
  const [banner, setBanner] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const setError = (key: keyof AboutErrors, error: FieldErrorValue) => setErrors((e) => ({ ...e, [key]: error }));
  const set = <K extends keyof PersonFields>(key: K, value: PersonFields[K]) => {
    setFields((f) => ({ ...f, [key]: value }));
    if (key in errors) setError(key as keyof AboutErrors, null);
  };
  const emailError = (): FieldErrorValue => (fields.additionalEmail.trim() && !EMAIL_PATTERN.test(fields.additionalEmail.trim()) ? "auth.invalid_email" : null);
  const nameError = (): FieldErrorValue => (!fullName && !fields.developerName.trim() ? "auth.required_field" : null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (saving) return;
    const next: AboutErrors = { developerName: nameError(), role: fields.role ? null : "auth.required_field", additionalEmail: emailError() };
    setErrors(next);
    if (next.developerName || next.role || next.additionalEmail) {
      developerAnalytics.rejected("profile_saved", Object.entries(next));
      document.getElementById(next.developerName ? "devEName" : next.role ? "devERole" : "devEEmail2")?.focus();
      return;
    }
    setBanner(null);
    setSaving(true);
    try {
      await onSave(cleanProfile(fields, fullName));
    } catch (err) {
      const onField = fieldErrorOf(err);
      if (onField?.field === "additionalEmail") setError("additionalEmail", onField.error);
      else setBanner(errorMessage(err));
      setSaving(false);
    }
  };

  const emailTip = <T k="developer.about_you.additional_email.tooltip" />;
  return (
    <Step dots={dots} onBack={edit ? onCancel : undefined} title={<T k="developer.about_you.header" />} lead={<SignedInAs />}>
      <form className={styles.form} onSubmit={submit} noValidate>
        <FormError message={banner} />
        {fullName ? null : (
          <Input
            id="devEName"
            maxLength={TEXT_MAX}
            required
            label={<T k="developer.about_you.name.label" />}
            dir={textDir(fields.developerName)}
            value={fields.developerName}
            onChange={(e) => set("developerName", e.target.value)}
            error={errors.developerName}
            onBlur={() => setError("developerName", nameError())}
          />
        )}
        <Select
          id="devERole"
          value={fields.role}
          onChange={(v) => set("role", v)}
          error={errors.role}
          label={<T k="developer.common.role.label" />}
          placeholder={<T k="developer.common.choose_one.placeholder" />}
          options={ROLES.map((r) => ({ value: r.value, label: <T k={r.key} /> }))}
        />
        <Input
          id="devEAbout"
          multiline
          rows={2}
          dir={textDir(fields.description)}
          label={<T k="developer.common.about.label" />}
          labelAddon={<Optional />}
          placeholder={str("developer.common.about.placeholder")}
          aria-describedby="devEAboutCount"
          value={fields.description}
          onChange={(e) => set("description", clampText(e.target.value, ABOUT_MAX))}
          fieldAddon={<span id="devEAboutCount" dir="ltr">{textLength(fields.description)}/{ABOUT_MAX}</span>}
        />
        <Input
          id="devEEmail2"
          type="email"
          dir="ltr"
          label={<T k="developer.about_you.additional_email.label" />}
          // on phones the tip is plain text under the field, not a "?"
          labelAddon={<>{isPhone ? null : <InfoTip fieldId="devEEmail2" icon="help" above>{emailTip}</InfoTip>}<Optional /></>}
          hint={isPhone ? emailTip : null}
          aria-describedby={isPhone ? undefined : tipId("devEEmail2")}
          value={fields.additionalEmail}
          onChange={(e) => set("additionalEmail", e.target.value)}
          error={errors.additionalEmail}
          onBlur={() => setError("additionalEmail", emailError())}
        />
        <Community id="devENews" checked={!!fields.developerNews} onChange={(v) => set("developerNews", v)} />
        <div className={styles.footer}>
          {onCancel ? <button type="button" className={styles.backBtn} onClick={onCancel}><T k="developer.common.cancel.button" /></button> : null}
          <Primary data-agent-action="save-profile" disabled={saving}><T k={edit ? "developer.about_you.save.button" : "developer.common.continue.button"} /></Primary>
        </div>
      </form>
    </Step>
  );
}
