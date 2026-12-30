/**
 * A project's details: the fields shared by the setup step, the single screens and the publish form, with their checks.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useState } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import { MAX_DESCRIPTION_LENGTH, type DeveloperProject, type ProjectBody } from "~/lib/settings/developer/api";
import { SITE_INVALID, type ProjectField } from "~/lib/settings/developer/errors";
import type { Item } from "~/lib/settings/developer/flow";
import { droppedPath, parseWebsite, toDomain } from "~/lib/settings/developer/website";
import { SlotText, useStrings, type StringKey } from "~/lib/settings/strings";
import { Input, Select, type FieldErrorValue } from "./fields";
import { TEXT_MAX } from "./profile";
import { Optional, OutLink, SecurityBadge } from "./step";
import { clampText, T, textLength, useTextDir } from "./text";
import styles from "./developer.module.css";

/** Why the website matters. "Learn more" is the article on keeping a key safe. */
export function SiteSecurityHint() {
  const str = useStrings();
  return (
    <SlotText
      id="developer.project_form.website.security.note"
      slots={{ learn_more_link: <OutLink url={str("developer.common.site_security_learn_more.url")}><T k="developer.project_form.website.security.learn_more_link" /></OutLink> }}
    />
  );
}

/** "What are you building?", from one person to an organization, "Something else" last. */
const PURPOSES: { value: string; key: StringKey }[] = [
  { value: "personal", key: "developer.project_form.purpose.option_01" },
  { value: "school", key: "developer.project_form.purpose.option_02" },
  { value: "research", key: "developer.project_form.purpose.option_03" },
  { value: "community", key: "developer.project_form.purpose.option_04" },
  { value: "commercial", key: "developer.project_form.purpose.option_05" },
  { value: "other", key: "developer.project_form.purpose.option_06" },
];

export interface ProjectFormFields {
  name: string;
  purpose: string;
  description: string;
  organization: string;
  websiteUrl: string;
}
type Errors = Partial<Record<ProjectField, FieldErrorValue>>;

export const required = (v: string): FieldErrorValue => (v.trim() ? null : "auth.required_field");
/** Shown on blur under every website field. https:// and www. are cleaned up, not errors. */
export const siteError = (value: string, needed: boolean): FieldErrorValue => (!value.trim() ? (needed ? "auth.required_field" : null) : parseWebsite(value).valid ? null : SITE_INVALID);

/** In the form's order: the first with an error takes focus. */
const CHECKED: ProjectField[] = ["name", "purpose", "description", "websiteUrl"];
const FIELD_IDS: Record<ProjectField, string> = { name: "devEProjName", purpose: "devEProjPurpose", description: "devEProjDesc", websiteUrl: "devEProjSite" };

/** The project's saved details as the form starts: a saved https://www.example.com shows as example.com. */
export const projectFormFields = (project?: Partial<DeveloperProject> | null): ProjectFormFields => ({
  name: project?.name || "",
  purpose: project?.purpose || "",
  description: project?.description || "",
  organization: project?.organization || "",
  websiteUrl: toDomain(project?.websiteUrl),
});

export interface ProjectForm {
  fields: ProjectFormFields;
  errors: Errors;
  set: (key: keyof ProjectFormFields, value: string) => void;
  /** Starts the form over from other details, without errors. */
  reset: (fields: ProjectFormFields) => void;
  check: (key: ProjectField) => void;
  /** Checks everything, moving focus to the first problem. With `action`, a rejected save is reported as that action's failure. */
  validate: (action?: string, item?: Item) => boolean;
  problems: () => Errors;
  body: (extra?: ProjectBody) => ProjectBody;
  /** A server refusal about one field: shown there, with focus. */
  setFieldError: (key: ProjectField, error: FieldErrorValue) => void;
}

/** `siteRequired`: a public project is listed on Powered by Sefaria and needs its website. */
export function useProjectForm(initial: () => ProjectFormFields, siteRequired = false): ProjectForm {
  const [fields, setFields] = useState(initial);
  const [errors, setErrors] = useState<Errors>({});
  const problem = (key: ProjectField): FieldErrorValue => (key === "websiteUrl" ? siteError(fields.websiteUrl, siteRequired) : required(fields[key]));
  const problems = (): Errors => Object.fromEntries(CHECKED.map((k) => [k, problem(k)]));
  return {
    fields,
    errors,
    set: (key, value) => {
      setFields((f) => ({ ...f, [key]: value }));
      setErrors((e) => (key in e ? { ...e, [key]: null } : e)); // any change clears the error; blur checks again
    },
    reset: (next) => {
      setFields(next);
      setErrors({});
    },
    check: (key) => setErrors((e) => ({ ...e, [key]: problem(key) })),
    validate: (action, item) => {
      const all = problems();
      setErrors(all);
      const first = CHECKED.find((k) => all[k]);
      if (!first) return true;
      if (action) developerAnalytics.rejected(action, Object.entries(all), item);
      document.getElementById(FIELD_IDS[first])?.focus();
      return false;
    },
    problems,
    body: (extra) => ({
      aiAssisted: false,
      visibility: "private",
      ...extra,
      name: fields.name.trim(),
      purpose: fields.purpose,
      description: fields.description.trim(),
      organization: fields.organization.trim(),
      websiteUrl: parseWebsite(fields.websiteUrl).url,
    }),
    setFieldError: (key, error) => {
      setErrors((e) => ({ ...e, [key]: error }));
      // after the render, so a field in a section that just opened can take focus
      setTimeout(() => document.getElementById(FIELD_IDS[key])?.focus(), 0);
    },
  };
}

export interface ProjectFieldsetProps extends Pick<ProjectForm, "fields" | "set" | "errors" | "check"> {
  /** On the publish form, where the website is required and its hint is about the address alone. */
  showcase?: boolean;
  siteRequired?: boolean;
}

export function ProjectFieldset({ fields, set, errors, check, showcase = false, siteRequired = false }: ProjectFieldsetProps) {
  const textDir = useTextDir();
  /** The domain that will be saved, when cleaning the address dropped more than its scheme. */
  const [domainNote, setDomainNote] = useState<string | null>(null);
  return (
    <>
      <Input
        id="devEProjName"
        maxLength={TEXT_MAX}
        required
        dir={textDir(fields.name)}
        label={<T k="developer.project_form.name.label" />}
        value={fields.name}
        onChange={(e) => set("name", e.target.value)}
        error={errors.name}
        onBlur={() => check("name")}
      />
      <Input
        id="devEProjOrg"
        maxLength={TEXT_MAX}
        dir={textDir(fields.organization)}
        label={<T k="developer.project_form.org.label" />}
        labelAddon={<Optional />}
        value={fields.organization}
        onChange={(e) => set("organization", e.target.value)}
      />
      <Select
        id="devEProjPurpose"
        value={fields.purpose}
        onChange={(v) => set("purpose", v)}
        error={errors.purpose}
        label={<T k="developer.project_form.purpose.label" />}
        placeholder={<T k="developer.common.choose_one.placeholder" />}
        options={PURPOSES.map((o) => ({ value: o.value, label: <T k={o.key} /> }))}
      />
      <Input
        id="devEProjDesc"
        required
        multiline
        rows={3}
        dir={textDir(fields.description)}
        label={<T k="developer.project_form.description.label" />}
        value={fields.description}
        onChange={(e) => set("description", clampText(e.target.value, MAX_DESCRIPTION_LENGTH))}
        error={errors.description}
        onBlur={() => check("description")}
        aria-describedby="devEProjDescCount"
        fieldAddon={<span id="devEProjDescCount" dir="ltr">{textLength(fields.description)}/{MAX_DESCRIPTION_LENGTH}</span>}
      />
      <Input
        id="devEProjSite"
        dir="ltr"
        required={showcase || siteRequired}
        label={<T k="developer.project_form.website.label" />}
        labelAddon={showcase ? null : <>{siteRequired ? null : <Optional />}<SecurityBadge /></>}
        placeholder="example.com"
        hint={
          <>
            {/* always on the page, so screen readers announce the note when it appears */}
            <span className={styles.domainNote} role="status">
              {domainNote ? <SlotText id="developer.project_form.website.domain_only.hint" slots={{ host: <strong><bdi dir="ltr">{domainNote}</bdi></strong> }} /> : null}
            </span>
            {showcase ? <T k="developer.project_form.website.hint" /> : <SiteSecurityHint />}
          </>
        }
        value={fields.websiteUrl}
        onChange={(e) => {
          setDomainNote(null);
          set("websiteUrl", e.target.value);
        }}
        error={errors.websiteUrl}
        // cleaned on blur, so typing isn't interrupted
        onBlur={() => {
          const domain = toDomain(fields.websiteUrl);
          setDomainNote(droppedPath(fields.websiteUrl, domain) ? domain : null);
          set("websiteUrl", domain);
          check("websiteUrl");
        }}
      />
    </>
  );
}
