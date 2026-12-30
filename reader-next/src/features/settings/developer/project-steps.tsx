/**
 * Creating a project (a setup step, and "New project") and editing one.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import type { DeveloperKey, DeveloperProject, ProjectBody } from "~/lib/settings/developer/api";
import { fieldErrorOf } from "~/lib/settings/developer/errors";
import { toDomain, websiteHost } from "~/lib/settings/developer/website";
import { DeleteProjectDialog, RemoveSiteDialog } from "./dialogs";
import type { SetupDrafts } from "./drafts";
import { ProjectFieldset, projectFormFields, useProjectForm, type ProjectForm } from "./project-form";
import { FormError, Note, Primary, Step, type Dots } from "./step";
import { T, useErrorMessage } from "./text";
import styles from "./developer.module.css";

/** Sends a save, showing a refusal on its field, or above the form when it isn't about one. False when it was refused. */
function useSave(form: ProjectForm): { banner: string | null; busy: boolean; save: (send: () => Promise<unknown>) => Promise<boolean>; fail: (err: unknown) => void } {
  const errorMessage = useErrorMessage();
  const [banner, setBanner] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const fail = (err: unknown) => {
    const onField = fieldErrorOf(err);
    if (onField && onField.field !== "label" && onField.field !== "additionalEmail") form.setFieldError(onField.field, onField.error);
    else setBanner(errorMessage(err));
  };
  return {
    banner,
    busy,
    fail,
    save: async (send) => {
      setBanner(null);
      setBusy(true);
      try {
        await send();
        return true;
      } catch (err) {
        fail(err);
        setBusy(false);
        return false;
      }
    },
  };
}

export interface NewProjectProps {
  dots?: Dots;
  title?: ReactNode;
  onBack: () => void;
  inFlow?: boolean;
  /** The second button: Skip in setup, Cancel for a project from the home. */
  second: ReactNode;
  onSecond: () => void;
  onCreate: (project: ProjectBody) => Promise<unknown>;
  drafts?: SetupDrafts;
}

/** The project and its first key are separate steps, so a project can be saved without a key. */
export function NewProject({ dots, title, onBack, inFlow, second, onSecond, onCreate, drafts }: NewProjectProps) {
  const form = useProjectForm(() => drafts?.project ?? projectFormFields());
  const { banner, busy, save } = useSave(form);
  const { fields } = form;
  useEffect(() => drafts?.keepProject(fields), [drafts, fields]);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy || !form.validate("project_created")) return;
    drafts?.keepProject(null); // the project will exist: coming back starts a new one
    if (!(await save(() => onCreate(form.body())))) drafts?.keepProject(fields);
  };
  return (
    <Step dots={dots} onBack={onBack} inFlow={inFlow} title={title ?? <T k="developer.project_form.header" />}>
      <form className={styles.form} onSubmit={submit} noValidate>
        <FormError message={banner} />
        <ProjectFieldset fields={form.fields} set={form.set} errors={form.errors} check={form.check} />
        <Note><T k="developer.project_form.account_note.note" /></Note>
        <div className={styles.footer}>
          <button type="button" className={styles.backBtn} onClick={onSecond}>{second}</button>
          <Primary data-agent-action="save-project" disabled={busy}><T k="developer.common.continue.button" /></Primary>
        </div>
      </form>
    </Step>
  );
}

export interface EditProjectProps {
  project: DeveloperProject;
  dots?: Dots;
  /** Back from the key step in setup: the project exists, so the step edits it instead of creating another. */
  inSetup?: boolean;
  onBack: () => void;
  onSave: (project: ProjectBody) => Promise<unknown>;
  onDelete?: () => Promise<unknown>;
}

export function EditProject({ project, dots, inSetup, onBack, onSave, onDelete }: EditProjectProps) {
  const isPublic = project.visibility === "public";
  const form = useProjectForm(() => projectFormFields(project), isPublic);
  const { banner, busy, save: send, fail } = useSave(form);
  const [asking, setAsking] = useState(false);
  /** Asking about removing or changing the website that keys are limited to. */
  const [siteWarn, setSiteWarn] = useState<{ keys: DeveloperKey[]; newHost: string | null } | null>(null);
  const item = { itemType: "project", itemId: project.id } as const;

  const save = (override?: ProjectBody) => send(() => onSave({ ...form.body({ aiAssisted: !!project.aiAssisted, visibility: project.visibility || "private" }), ...override }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (busy || !form.validate("project_updated", item)) return;
    const oldSite = toDomain(project.websiteUrl);
    const newSite = toDomain(form.fields.websiteUrl);
    const limited = oldSite && newSite !== oldSite ? project.keys.filter((k) => k.restrictToWebsite) : [];
    if (limited.length) setSiteWarn({ keys: limited, newHost: newSite ? websiteHost(newSite) : null });
    else void save();
  };
  /** Saves the form's other changes with the website left as it was. */
  const keepSite = () => {
    setSiteWarn(null);
    form.set("websiteUrl", project.websiteUrl || "");
    void save({ websiteUrl: project.websiteUrl });
  };

  return (
    <Step dots={dots} onBack={onBack} inFlow={inSetup} title={inSetup ? <T k="developer.edit_project.header" /> : <T k="developer.edit_project.intro" params={{ project_name: project.name }} />}>
      {siteWarn ? (
        <RemoveSiteDialog
          host={websiteHost(project.websiteUrl)}
          keys={siteWarn.keys}
          newHost={siteWarn.newHost}
          onKeep={siteWarn.newHost ? () => setSiteWarn(null) : keepSite}
          onSave={() => {
            setSiteWarn(null);
            void save();
          }}
        />
      ) : null}
      <form className={styles.form} onSubmit={submit} noValidate>
        <FormError message={banner} />
        <ProjectFieldset fields={form.fields} set={form.set} errors={form.errors} check={form.check} siteRequired={isPublic} />
        <Primary data-agent-action="save-project" disabled={busy}><T k={inSetup ? "developer.edit_project.save_continue.button" : "developer.edit_project.save.button"} /></Primary>
      </form>
      {onDelete ? (
        <div className={styles.danger}>
          <button
            type="button"
            className={`${styles.textBtn} ${styles.red}`}
            aria-haspopup="dialog"
            onClick={() => {
              developerAnalytics.clicked("delete_project", item);
              setAsking(true);
            }}
          >
            <T k="developer.edit_project.delete.button" />
          </button>
        </div>
      ) : null}
      {asking && onDelete ? (
        <DeleteProjectDialog
          project={project}
          onCancel={() => {
            developerAnalytics.clicked("cancel_delete_project", item);
            setAsking(false);
          }}
          onDelete={() =>
            onDelete().catch((err: unknown) => {
              setAsking(false);
              fail(err);
            })
          }
        />
      ) : null}
    </Step>
  );
}
