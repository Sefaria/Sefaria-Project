/**
 * "Share your project with Sefaria": the Powered by form as a page of developer settings, opened from a project or from its own link
 * (/settings/developer?share). Details shared with the other forms are filled in and saved back; the answers only Powered by asks for are
 * saved on the project, so the form reopens with them.
 *
 * @feature ACC-020 Developer settings: publishing to Powered by Sefaria
 */
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { langCode, useInterfaceLang } from "~/lib/i18n/interface-lang";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import type { DeveloperProfile, DeveloperProject, ProjectBody } from "~/lib/settings/developer/api";
import { fieldErrorOf } from "~/lib/settings/developer/errors";
import { websiteHost } from "~/lib/settings/developer/website";
import { SlotText, useStrings } from "~/lib/settings/strings";
import { DONATE, DONATE_HE } from "~/lib/shell/links";
import { Checkbox, FieldError, Input, Select, type FieldErrorValue } from "./fields";
import { CheckIcon, ExternalIcon, PencilIcon, PublishIcon } from "./icons";
import { ABOUT_MAX, cleanProfile, personFields, ROLES, TEXT_MAX } from "./profile";
import { ProjectFieldset, projectFormFields, required, siteError, useProjectForm } from "./project-form";
import { answersToStore, CATEGORIES, MONTHLY_USERS, savedAnswers, TOOLS, type PublishAnswers } from "./publish-options";
import { Community, FormError, Optional, OutLink, Primary, SignedInAs, Step, type Dots } from "./step";
import { clampText, scrollToCenter, T, textLength, useAccount, useErrorMessage, useTextDir } from "./text";
import styles from "./developer.module.css";

/** Written for both ways in: from a project, and from a link by someone who has never opened developer settings. */
function Lead() {
  const str = useStrings();
  return (
    <div className={styles.shareLead}>
      <p className={styles.lead}><SlotText id="developer.publish_form.lead.intro" slots={{ love_to_hear: <strong><T k="developer.publish_form.lead.love_to_hear.emphasis" /></strong> }} /></p>
      <p className={styles.lead}>
        <SlotText
          id="developer.publish_form.review_process.body"
          slots={{ powered_by_sefaria_link: <OutLink url={str("developer.common.powered_by_gallery.url")}><T k="developer.publish_form.review_process.powered_by_sefaria_link" /></OutLink> }}
        />
      </p>
      <p className={styles.lead}>
        <SlotText
          id="developer.publish_form.contact.note"
          slots={{
            developers_sefaria_org_link: (
              <a className={styles.inlineLink} href={`mailto:${str("developer.common.developers_email.address")}`}><bdi dir="ltr"><T k="developer.publish_form.contact.developers_sefaria_org_link" /></bdi></a>
            ),
          }}
        />
      </p>
    </div>
  );
}

/** After "Submit for review": no promise that it will be published. */
export function Submitted({ project, onDone }: { project: DeveloperProject; onDone: () => void }) {
  const str = useStrings();
  return (
    <Step
      iconOk
      icon={<CheckIcon size={24} />}
      title={<T k="developer.publish_submitted.header" />}
      lead={
        <p className={styles.lead}>
          <SlotText
            id="developer.publish_submitted.body"
            slots={{
              project_name: <bdi dir="auto">{project.name}</bdi>,
              powered_by_sefaria_link: <OutLink url={str("developer.common.powered_by_gallery.url")}><T k="developer.publish_submitted.powered_by_sefaria_link" /></OutLink>,
            }}
          />
        </p>
      }
    >
      <div className={styles.form}><Primary type="button" onClick={onDone}><T k="developer.common.back_to_settings.button" /></Primary></div>
    </Step>
  );
}

const NEW_PROJECT = "__new__";

interface PickerProps {
  projects: DeveloperProject[];
  value: string;
  onPick: (id: string) => void;
  canAddNew: boolean;
  /** The name shown is about to follow the one being typed. */
  pending: boolean;
}

/** A project already submitted is shown but can't be picked. "Create a new project" only shows under the project limit. */
function ProjectPicker({ projects, value, onPick, canAddNew, pending }: PickerProps) {
  const options = projects.map((p) => ({
    value: p.id,
    label:
      p.visibility === "public" ? (
        <span className={`${styles.pickOpt} ${styles.isDone}`}>
          <bdi dir="auto">{p.name}</bdi>
          <span className={styles.pickNote}> · <T k="developer.home.project_menu.submitted.note" /></span>
        </span>
      ) : <>{p.name}</>,
  }));
  if (canAddNew) options.push({ value: NEW_PROJECT, label: <T k="developer.publish_form.project_picker.option.new_project" /> });
  return (
    <div className={`${styles.pickWrap} ${pending ? styles.isPending : ""}`}>
      <Select
        id="devESharePick"
        value={value}
        onChange={(id) => { if (projects.find((p) => p.id === id)?.visibility !== "public") onPick(id); }}
        label={<T k="developer.publish_form.project_picker.label" />}
        placeholder={<T k="developer.publish_form.project_picker.placeholder" />}
        options={options}
      />
    </div>
  );
}

/** A filled-in part of the form as a summary to check, with an Edit button. The visible label stays "Edit"; `name` tells the two apart. */
const Summary = ({ name, onEdit, children }: { name: string; onEdit: () => void; children: ReactNode }) => (
  <div className={styles.summary}>
    <div className={styles.summaryBody}>{children}</div>
    <button type="button" className={`${styles.quiet} ${styles.summaryEdit}`} onClick={onEdit} aria-label={name}><PencilIcon /><T k="developer.publish_form.summary_edit.button" /></button>
  </div>
);

function Radios<V extends string>({ name, value, options, onChange }: { name: string; value: string; options: { value: V; label: ReactNode }[]; onChange: (v: V) => void }) {
  return options.map((o) => (
    <label key={o.value} className={styles.radio}>
      <input type="radio" name={name} checked={value === o.value} onChange={() => onChange(o.value)} />
      {o.label}
    </label>
  ));
}

const toggled = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
/** Is something the form requires missing from the saved project? Then its fields open rather than a summary. */
const incomplete = (p: DeveloperProject | null) => !!p && (!p.websiteUrl?.trim() || !p.description?.trim() || !p.purpose);

export interface PublishFormProps {
  project: DeveloperProject | null;
  projects: DeveloperProject[];
  canAddNew: boolean;
  onPickProject: (id: string | null) => void;
  profile: DeveloperProfile | null;
  dots?: Dots | null;
  onBack: () => void;
  onCancel: () => void;
  onSubmit: (profile: DeveloperProfile, project: ProjectBody, isNew: boolean) => Promise<unknown>;
}

type Errors = Partial<Record<"websiteUrl" | "cats" | "sourceUrl" | "role", FieldErrorValue>>;
const FOCUS: Record<keyof Errors, string> = { websiteUrl: "devEProjSite", cats: "devEShareCat0", sourceUrl: "devEShareSource", role: "devEShareRole" };

/**
 * With no project chosen yet, the page shows About you and the project choice; the rest appears under the choice, so nothing moves in
 * above it. About you keeps what was typed when the project changes.
 */
export function PublishForm({ project, projects, canAddNew, onPickProject, profile, dots, onBack, onCancel, onSubmit }: PublishFormProps) {
  const { fullName, email } = useAccount();
  const str = useStrings();
  const lang = langCode(useInterfaceLang());
  const textDir = useTextDir();
  const errorMessage = useErrorMessage();
  const formRef = useRef<HTMLFormElement>(null);
  const form = useProjectForm(() => projectFormFields(project));
  /** "Create a new project": empty fields, and Submit creates the project and sends it for review together. The form starts so with no projects yet. */
  const [creating, setCreating] = useState(!project && !projects.length && canAddNew);
  const picked = !!project || creating;
  const [person, setPersonFields] = useState(() => personFields(profile));
  const [answers, setAnswers] = useState(() => savedAnswers(project));
  /** About you and the project start as summaries; one opens by itself when something in it is missing or wrong. */
  const [editYou, setEditYou] = useState(!person.role);
  const [editProject, setEditProject] = useState(creating || incomplete(project));
  const [errors, setErrors] = useState<Errors>({});
  const [banner, setBanner] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const clear = (key: keyof Errors) => setErrors((e) => (e[key] ? { ...e, [key]: null } : e));
  const setPerson = <K extends keyof typeof person>(key: K, value: (typeof person)[K]) => setPersonFields((f) => ({ ...f, [key]: value }));
  const answer = <K extends keyof PublishAnswers>(key: K, value: PublishAnswers[K]) => setAnswers((a) => ({ ...a, [key]: value }));

  // the dropdown's project name follows the Project name field 2 seconds after typing stops, with a small spinner meanwhile
  const projectId = project?.id ?? null;
  const typedName = form.fields.name;
  const [settled, setSettled] = useState({ id: projectId, name: typedName });
  useEffect(() => {
    const t = setTimeout(() => setSettled({ id: projectId, name: typedName }), 2000);
    return () => clearTimeout(t);
  }, [typedName, projectId]);
  const nameOr = (name: string) => name.trim() || project?.name || "";
  const shownName = nameOr(settled.id === projectId ? settled.name : ""); // a name typed for another project never shows for this one

  const pick = (id: string) => {
    const next = projects.find((p) => p.id === id) ?? null;
    setCreating(!next);
    form.reset(projectFormFields(next));
    if (savedAnswers(next).categories.length) setAnswers(savedAnswers(next)); // submitted before: its own answers; otherwise what's typed stays
    setEditProject(!next || incomplete(next));
    onPickProject(next?.id ?? null);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!picked || busy) return;
    const next: Errors = {
      websiteUrl: required(form.fields.websiteUrl),
      cats: answers.categories.length ? null : "developer.publish_form.category.error",
      sourceUrl: siteError(answers.sourceUrl, false) ? "developer.publish_form.source_code.invalid.error" : null, // not a website, so its own message
      role: person.role ? null : "auth.required_field",
    };
    const projectOk = form.validate();
    setErrors(next);
    const first = (Object.keys(FOCUS) as (keyof Errors)[]).find((k) => next[k]);
    if (!projectOk || first) {
      developerAnalytics.rejected("project_submitted", [...Object.entries(form.problems()), ...Object.entries(next)]);
      if (!projectOk || next.websiteUrl) setEditProject(true);
      if (next.role) setEditYou(true);
      // after the render, so a part that just opened has its fields; the checkboxes are visually hidden, so focus alone wouldn't scroll
      setTimeout(() => {
        const bad = projectOk && first ? document.getElementById(FOCUS[first]) : formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]');
        if (!bad) return;
        bad.focus({ preventScroll: true });
        scrollToCenter(bad.closest("fieldset") ?? bad);
      }, 0);
      return;
    }
    setBusy(true);
    setBanner(null);
    try {
      await onSubmit(
        cleanProfile(person, fullName),
        form.body({
          aiAssisted: answers.builtWithAi ? answers.builtWithAi === "yes" : !!project?.aiAssisted,
          visibility: "public",
          poweredBy: answersToStore(answers, person.role),
        }),
        creating,
      );
    } catch (err) {
      const onField = fieldErrorOf(err);
      if (onField && (onField.field === "websiteUrl" || onField.field === "name")) {
        setEditProject(true);
        form.setFieldError(onField.field, onField.error);
      } else {
        setBanner(errorMessage(err));
      }
      setBusy(false);
    }
  };

  const role = ROLES.find((r) => r.value === person.role);
  const { fields } = form;
  return (
    <Step dots={dots} onBack={onBack} inFlow={!!dots} iconOk icon={<span className={styles.icoDev}><PublishIcon size={24} /></span>} title={<T k="developer.publish_form.header" />} lead={<Lead />}>
      <form className={`${styles.form} ${styles.shareForm}`} onSubmit={submit} noValidate ref={formRef}>
        <FormError message={banner} />

        <section className={styles.shareSection} aria-labelledby="devEShareYou">
          <h3 id="devEShareYou"><T k="developer.publish_form.about_you.header" /></h3>
          <p className={styles.shareNote}>
            <SlotText id="developer.publish_form.about_you.privacy.note" slots={{ will_not_be_shown: <strong><T k="developer.publish_form.about_you.privacy.will_not_be_shown.emphasis" /></strong> }} />
          </p>
          {editYou ? (
            <>
              <SignedInAs />
              <Select
                id="devEShareRole"
                value={person.role}
                onChange={(v) => {
                  setPerson("role", v);
                  clear("role");
                }}
                error={errors.role}
                label={<T k="developer.common.role.label" />}
                placeholder={<T k="developer.common.choose_one.placeholder" />}
                options={ROLES.map((r) => ({ value: r.value, label: <T k={r.key} /> }))}
              />
              <Input
                id="devEShareAbout"
                multiline
                rows={2}
                dir={textDir(person.description)}
                label={<T k="developer.common.about.label" />}
                labelAddon={<Optional />}
                placeholder={str("developer.common.about.placeholder")}
                aria-describedby="devEShareAboutCount"
                value={person.description}
                onChange={(e) => setPerson("description", clampText(e.target.value, ABOUT_MAX))}
                fieldAddon={<span id="devEShareAboutCount" dir="ltr">{textLength(person.description)}/{ABOUT_MAX}</span>}
              />
            </>
          ) : (
            <Summary name={str("developer.home.edit_profile.button")} onEdit={() => setEditYou(true)}>
              <span className={styles.summaryTitle} dir="auto">{fullName || email}</span>
              {fullName && email ? <bdi className={styles.summaryMeta} dir="ltr">{email}</bdi> : null}
              {role ? <span className={styles.summaryMeta}><T k={role.key} /></span> : null}
              {person.description ? <span className={styles.summaryText}><bdi dir={textDir(person.description)}>{person.description}</bdi></span> : null}
            </Summary>
          )}
          <Input
            id="devEShareCurrentRole"
            maxLength={TEXT_MAX}
            dir={textDir(answers.currentRole)}
            label={<T k="developer.publish_form.current_role.label" />}
            labelAddon={<Optional />}
            placeholder={str("developer.publish_form.current_role.placeholder")}
            value={answers.currentRole}
            onChange={(e) => answer("currentRole", e.target.value)}
          />
          <Checkbox id="devEShareShowName" checked={answers.showName} onChange={(v) => answer("showName", v)} label={<T k="developer.publish_form.show_name.label" />} />
        </section>

        <section className={styles.shareSection} aria-labelledby="devEShareProj">
          <h3 id="devEShareProj"><T k="developer.publish_form.project.header" /></h3>
          <p className={styles.shareNote}>
            <SlotText id="developer.publish_form.project.visibility.note" slots={{ will_be_shown: <strong><T k="developer.publish_form.project.visibility.will_be_shown.emphasis" /></strong> }} />
            {creating ? null : <> <T k="developer.publish_form.project.updates_project.note" /></>}
          </p>
          <ProjectPicker
            pending={!!project && !creating && shownName !== nameOr(typedName)}
            projects={projects.map((p) => (p.id === projectId ? { ...p, name: shownName } : p))}
            value={creating ? NEW_PROJECT : projectId ?? ""}
            canAddNew={canAddNew}
            onPick={pick}
          />
          {!picked ? null : editProject ? (
            <ProjectFieldset
              showcase
              fields={fields}
              set={(k, v) => {
                form.set(k, v);
                if (k === "websiteUrl") clear("websiteUrl");
              }}
              errors={{ ...form.errors, websiteUrl: form.errors.websiteUrl || errors.websiteUrl }}
              check={form.check}
            />
          ) : (
            <Summary name={str("developer.home.project.edit_details.button")} onEdit={() => setEditProject(true)}>
              {/* name and organization are each isolated, so in Hebrew the name comes first and quotes in an organization stay in place */}
              <span className={styles.summaryTitle}>
                <span dir={textDir(fields.name)}>{fields.name}</span>
                {fields.organization ? <span className={styles.summaryMeta}> · <bdi dir={textDir(fields.organization)}>{fields.organization}</bdi></span> : null}
              </span>
              {fields.description ? <span className={styles.summaryText}><bdi dir={textDir(fields.description)}>{fields.description}</bdi></span> : null}
              {fields.websiteUrl ? <bdi className={styles.summaryMeta} dir="ltr">{websiteHost(fields.websiteUrl) || fields.websiteUrl}</bdi> : null}
            </Summary>
          )}
        </section>

        {picked ? (
          <>
            {/* the live Powered by form's order and wording, with its one required question first */}
            <section className={styles.shareSection} aria-labelledby="devEShareMore">
              <h3 id="devEShareMore"><T k="developer.publish_form.more.header" /></h3>
              <div className={styles.shareMoreBody}>
                <fieldset className={styles.choices} aria-describedby={errors.cats ? "devEShareCats-error" : undefined}>
                  <legend><T k="developer.publish_form.category.label" /> <span className={styles.hintInline}><T k="developer.publish_form.category.hint" /></span></legend>
                  {CATEGORIES.map((c, i) => (
                    <Checkbox
                      key={c.id}
                      id={`devEShareCat${i}`}
                      checked={answers.categories.includes(c.id)}
                      onChange={() => {
                        answer("categories", toggled(answers.categories, c.id));
                        clear("cats");
                      }}
                      label={<T k={c.key} />}
                    />
                  ))}
                  <FieldError id="devEShareCats-error" error={errors.cats} />
                </fieldset>
                <Input
                  id="devEShareSource"
                  dir="ltr"
                  label={<T k="developer.publish_form.source_code.label" />}
                  labelAddon={<Optional />}
                  value={answers.sourceUrl}
                  onChange={(e) => {
                    answer("sourceUrl", e.target.value);
                    clear("sourceUrl");
                  }}
                  error={errors.sourceUrl}
                />
                <fieldset className={styles.choices}>
                  <legend><T k="developer.publish_form.sefaria_tools.label" /> <Optional /></legend>
                  {TOOLS.map((tool, i) => (
                    <Checkbox
                      key={tool.value}
                      id={`devEShareTool${i}`}
                      checked={answers.tools.includes(tool.value)}
                      onChange={() => answer("tools", toggled(answers.tools, tool.value))}
                      label={
                        // only the name is isolated, so the icon follows it in reading order in Hebrew
                        <>
                          <bdi><T k={tool.key} /></bdi>
                          {tool.url ? (
                            <>
                              {" "}
                              <a className={`${styles.inlineLink} ${styles.toolLink}`} href={tool.url} target="_blank" rel="noopener noreferrer" onClick={(e) => e.stopPropagation()} aria-label={`${str(tool.key)} ${str("developer.common.opens_in_new_tab.aria")}`}>
                                <ExternalIcon />
                              </a>
                            </>
                          ) : null}
                        </>
                      }
                    />
                  ))}
                </fieldset>
                <Input
                  id="devEShareTech"
                  dir={textDir(answers.otherTech)}
                  labelAddon={<Optional />}
                  label={<T k="developer.publish_form.other_tech.label" />}
                  placeholder={str("developer.publish_form.other_tech.placeholder")}
                  value={answers.otherTech}
                  onChange={(e) => answer("otherTech", e.target.value)}
                />
                <Input
                  id="devEShareInspired"
                  multiline
                  rows={3}
                  dir={textDir(answers.inspired)}
                  labelAddon={<Optional />}
                  label={<T k="developer.publish_form.inspiration.label" />}
                  value={answers.inspired}
                  onChange={(e) => answer("inspired", e.target.value)}
                />
                <fieldset className={styles.choices}>
                  <legend><T k="developer.publish_form.vibe_coded.label" /> <Optional /></legend>
                  <Radios
                    name="devEShareAi"
                    value={answers.builtWithAi}
                    onChange={(v) => answer("builtWithAi", v)}
                    options={[
                      { value: "yes", label: <T k="developer.publish_form.vibe_coded.option.yes" /> },
                      { value: "no", label: <T k="developer.publish_form.vibe_coded.option.no" /> },
                    ]}
                  />
                </fieldset>
                <fieldset className={styles.choices}>
                  <legend><T k="developer.publish_form.monthly_users.label" /> <Optional /></legend>
                  <Radios name="devEShareUsers" value={answers.users} onChange={(v) => answer("users", v)} options={MONTHLY_USERS.map((o) => ({ value: o.value, label: <T k={o.key} /> }))} />
                  {answers.users === "other" ? (
                    <Input
                      id="devEShareUsersOther"
                      dir={textDir(answers.usersOther)}
                      label={<T k="developer.publish_form.monthly_users.count.label" />}
                      value={answers.usersOther}
                      onChange={(e) => answer("usersOther", e.target.value)}
                    />
                  ) : null}
                </fieldset>
                <Input
                  id="devEShareElse"
                  multiline
                  rows={3}
                  dir={textDir(answers.anythingElse)}
                  labelAddon={<Optional />}
                  label={<T k="developer.publish_form.anything_else.label" />}
                  value={answers.anythingElse}
                  onChange={(e) => answer("anythingElse", e.target.value)}
                />
              </div>
            </section>

            {/* the logo is encouraged, not required: nothing here blocks submitting */}
            <section className={styles.shareSection} aria-labelledby="devEShareLogo">
              <h3 id="devEShareLogo"><T k="developer.publish_form.support.header" /> <Optional /></h3>
              <p className={styles.shareNote}><T k="developer.publish_form.support.intro" /></p>
              <p className={styles.shareNote}>
                <SlotText
                  id="developer.publish_form.support.logo.body"
                  slots={{
                    copyright_trademark_guidelines_link: (
                      <OutLink url={str("developer.common.name_and_logo_usage.url")}><T k="developer.publish_form.support.logo.copyright_trademark_guidelines_link" /></OutLink>
                    ),
                  }}
                />
              </p>
              <p className={styles.shareNote}>
                <SlotText
                  id="developer.publish_form.support.donate.body"
                  slots={{ donation_link: <OutLink url={`${lang === "he" ? DONATE_HE : DONATE}?c_src=DeveloperSettingsPublish`}><T k="developer.publish_form.support.donate.donation_link" /></OutLink> }}
                />
              </p>
              <fieldset className={styles.choices}>
                <legend className={styles.srOnly}><T k="developer.publish_form.support.added.aria" /></legend>
                <Checkbox id="devEShareLogoYes" checked={answers.logo} onChange={(v) => answer("logo", v)} label={<T k="developer.publish_form.support.logo_added.label" />} />
                <Checkbox id="devEShareDonate" checked={answers.donateLink} onChange={(v) => answer("donateLink", v)} label={<T k="developer.publish_form.support.donate_added.label" />} />
              </fieldset>
            </section>

            <Community id="devEShareNews" checked={!!person.developerNews} onChange={(v) => setPerson("developerNews", v)} />
          </>
        ) : null}

        <div className={styles.footer}>
          <button type="button" className={styles.backBtn} onClick={onCancel}><T k="developer.common.cancel.button" /></button>
          {picked ? (
            <Primary data-agent-action="share-project" disabled={busy}><T k={creating ? "developer.publish_form.create_and_submit.button" : "developer.publish_form.submit.button"} /></Primary>
          ) : null}
        </div>
      </form>
    </Step>
  );
}
