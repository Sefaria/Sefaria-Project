/**
 * Naming a new key, limiting it to the project's website, and the loader while it is made.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useEffect, useState, type FormEvent } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import type { DeveloperProject } from "~/lib/settings/developer/api";
import type { KeyFailure } from "~/lib/settings/developer/errors";
import { parseWebsite, toDomain, websiteHost } from "~/lib/settings/developer/website";
import { SlotText } from "~/lib/settings/strings";
import type { SetupDrafts } from "./drafts";
import { Input, ToggleSwitch, type FieldErrorValue } from "./fields";
import { required, siteError } from "./project-form";
import { FormError, Primary, Step, type Dots } from "./step";
import { T, useTextDir } from "./text";
import styles from "./developer.module.css";

/** Key names stop at the server's limit (powered_by ApiKey.label). */
const KEY_NAME_MAX = 100;

/** When to limit a key: in the key forms, and in the window that asks for a website from the key table. */
export const RestrictHint = ({ id }: { id: string }) => (
  <div className={`${styles.hint} ${styles.restrictHint}`} id={id}>
    <SlotText
      id="developer.key_form.restrict.help"
      slots={{ on: <strong><T k="developer.key_form.restrict.hint.on.emphasis" /></strong>, off: <strong><T k="developer.key_form.restrict.hint.off.emphasis" /></strong> }}
    />
  </div>
);

/** What was chosen about limiting the key. `websiteUrl`: typed here, to be saved to the project first. */
export interface KeyOptions {
  restrict: boolean;
  websiteUrl: string;
}

export interface KeyFormProps {
  project: DeveloperProject;
  dots?: Dots | null;
  onBack: () => void;
  inFlow?: boolean;
  /** Only when a key follows the project's step: the form's second button. */
  onSkip?: () => void;
  /** Never rejects: a failed key opens this form again with `failure` and the name typed. */
  onCreate: (label: string, options: KeyOptions) => void;
  failure?: KeyFailure;
  initialLabel?: string;
  /** Keeps the name typed while the reader goes back a step and forward again. */
  drafts?: SetupDrafts;
}

/**
 * "Restrict to website" is off by default, since a key used from a server or an AI tool must stay unlimited. Without a project website,
 * turning it on asks for one here.
 */
export function KeyForm({ project, dots, onBack, inFlow, onSkip, onCreate, failure, initialLabel, drafts }: KeyFormProps) {
  const textDir = useTextDir();
  const host = websiteHost(project.websiteUrl);
  const [label, setLabel] = useState(() => initialLabel || drafts?.keyLabel(project.id) || "");
  const [labelError, setLabelError] = useState<FieldErrorValue>(failure?.labelError);
  const [restrict, setRestrict] = useState(false);
  const [site, setSite] = useState("");
  const [siteProblem, setSiteProblem] = useState<FieldErrorValue>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => drafts?.keepKeyLabel(project.id, label), [drafts, project.id, label]);

  const reject = (field: "label" | "site", error: FieldErrorValue, id: string) => {
    developerAnalytics.rejected("key_created", [[field, error]]);
    document.getElementById(id)?.focus();
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const noName = required(label);
    setLabelError(noName);
    if (noName) return reject("label", noName, "devEKeyName");
    const badSite = restrict && !host ? siteError(site, true) : null;
    setSiteProblem(badSite);
    if (badSite) return reject("site", badSite, "devEKeySite");
    setBusy(true);
    drafts?.dropKeyLabel(project.id);
    onCreate(label.trim(), { restrict, websiteUrl: restrict && !host ? parseWebsite(site).url : "" });
  };
  const create = <Primary data-agent-action="create-key" disabled={busy}><T k="developer.key_form.create.button" /></Primary>;
  return (
    <Step dots={dots} onBack={onBack} inFlow={inFlow} title={<SlotText id="developer.key_form.intro" slots={{ project_name: <bdi dir="auto">{project.name}</bdi> }} />}>
      <form className={styles.form} onSubmit={submit} noValidate>
        <FormError message={busy ? null : failure?.message} />
        <Input
          id="devEKeyName"
          required
          dir={textDir(label)}
          maxLength={KEY_NAME_MAX}
          label={<T k="developer.key_form.name.label" />}
          value={label}
          onChange={(e) => {
            setLabel(e.target.value);
            if (e.target.value.trim()) setLabelError(null);
          }}
          error={labelError}
        />
        <div className={styles.restrict}>
          <div className={styles.restrictRow}>
            {/* a <label> for the switch, so tapping the words toggles it too */}
            <label className={styles.restrictLabel} id="devEKeyRestrict-label" htmlFor="devEKeyRestrict">
              {host ? <SlotText id="developer.key_form.restrict_to_host.label" slots={{ host: <bdi dir="ltr">{host}</bdi> }} /> : <T k="developer.common.restrict_to_website.label" />}
            </label>
            <ToggleSwitch id="devEKeyRestrict" checked={restrict} onChange={setRestrict} />
          </div>
          <RestrictHint id="devEKeyRestrict-hint" />
          {restrict && !host ? <WebsiteInput id="devEKeySite" value={site} onChange={setSite} error={siteProblem} onError={setSiteProblem} /> : null}
        </div>
        {onSkip ? (
          <div className={styles.footer}>
            <button type="button" className={styles.backBtn} onClick={onSkip}><T k="developer.common.skip.button" /></button>
            {create}
          </div>
        ) : create}
      </form>
    </Step>
  );
}

/** "Your website" where a key needs one: cleaned to its domain, and checked, when the reader leaves the field. */
export function WebsiteInput({ id, value, onChange, error, onError }: { id: string; value: string; onChange: (v: string) => void; error: FieldErrorValue; onError: (e: FieldErrorValue) => void }) {
  return (
    <Input
      id={id}
      dir="ltr"
      label={<T k="developer.common.your_website.label" />}
      placeholder="example.com"
      hint={<T k="developer.project_form.website.hint" />}
      value={value}
      onChange={(e) => {
        onChange(e.target.value);
        onError(null);
      }}
      onBlur={() => {
        onChange(toDomain(value));
        if (value.trim()) onError(siteError(value, true));
      }}
      error={error}
    />
  );
}

/** While a key is made. */
export const Waiting = ({ dots }: { dots?: Dots | null }) => (
  <Step
    dots={dots}
    title={<span role="status"><T k="developer.creating_key.header" /></span>}
    lead={
      <>
        <p className={styles.lead}><T k="developer.creating_key.note" /></p>
        <span className={`${styles.spinner} ${styles.spinnerBelow}`} aria-hidden="true" />
      </>
    }
  />
);
