/**
 * The Developer tab's windows: what a delete or a changed website does before it is done, the website a limited key needs, and why
 * setup comes before publishing.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import { setKeyRestriction, updateProject, withWebsite, type DeveloperKey, type DeveloperProject } from "~/lib/settings/developer/api";
import { parseWebsite } from "~/lib/settings/developer/website";
import { SlotText } from "~/lib/settings/strings";
import type { FieldErrorValue } from "./fields";
import { RestrictHint, WebsiteInput } from "./key-form";
import { SiteSecurityHint, siteError } from "./project-form";
import { T } from "./text";
import type { Run } from "./use-developer-state";
import styles from "./developer.module.css";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

interface DialogProps {
  /** Prefix of the title's and the text's ids. */
  id: string;
  role?: "dialog" | "alertdialog";
  title: ReactNode;
  onClose: () => void;
  /** The buttons. The one marked data-autofocus takes focus when the window opens; without one, the title does. */
  actions: ReactNode;
  /** With it the window is a form. */
  onSubmit?: (e: FormEvent) => void;
  wide?: boolean;
  children: ReactNode;
}

/** A window over the page: focus moves in and returns on close, Tab stays inside, and Escape or a click on the backdrop closes it. */
function Dialog({ id, role = "alertdialog", title, onClose, actions, onSubmit, wide, children }: DialogProps) {
  const ref = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useEffect(() => void (close.current = onClose));
  useEffect(() => {
    const opener = document.activeElement;
    const stage = ref.current;
    (stage?.querySelector<HTMLElement>("[data-autofocus]") ?? stage?.querySelector<HTMLElement>("h2"))?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") return close.current();
      if (e.key !== "Tab" || !stage) return;
      const items = [...stage.querySelectorAll<HTMLElement>(FOCUSABLE)];
      const [first, last] = [items[0], items.at(-1)];
      const at = document.activeElement;
      const next = !stage.contains(at) ? first : e.shiftKey && (at === first || !items.includes(at as HTMLElement)) ? last : !e.shiftKey && at === last ? first : null;
      if (!next) return;
      e.preventDefault();
      next.focus();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);
  const Box = onSubmit ? "form" : "section";
  return (
    <div
      ref={ref}
      className={styles.modalStage}
      role={role}
      aria-modal="true"
      aria-labelledby={`${id}Title`}
      aria-describedby={`${id}Text`}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <Box className={`${styles.deleteModal} ${wide ? styles.limitModal : ""}`} onSubmit={onSubmit} noValidate={onSubmit ? true : undefined}>
        <h2 id={`${id}Title`} tabIndex={-1} dir="auto">{title}</h2>
        {children}
        <div className={styles.deleteActions}>{actions}</div>
      </Box>
    </div>
  );
}

const DangerButton = ({ onClick, children }: { onClick: () => void; children: ReactNode }) => (
  <button type="button" className={`${styles.deleteBtn} ${styles.deleteBtnDanger}`} onClick={onClick}>{children}</button>
);
/** The safe choice: it takes focus in a window that warns. */
const SafeButton = ({ onClick, focus = true, children }: { onClick: () => void; focus?: boolean; children: ReactNode }) => (
  <button type="button" className={styles.deleteBtn} data-autofocus={focus ? "" : undefined} onClick={onClick}>{children}</button>
);

const KeyNames = ({ keys }: { keys: DeveloperKey[] }) => (
  <ul className={styles.dialogList}>
    {keys.map((k) => <li key={k.id}><strong><bdi dir="auto">{k.label}</bdi></strong></li>)}
  </ul>
);
const Host = ({ children }: { children: string }) => <strong><bdi dir="ltr">{children}</bdi></strong>;

/** Over the welcome screen, for a reader who followed the Powered by link before setting up. */
export const ShareFirstDialog = ({ onClose }: { onClose: () => void }) => (
  <Dialog
    id="devEShareFirst"
    role="dialog"
    title={<T k="developer.publish_form.setup_first_dialog.header" />}
    onClose={onClose}
    actions={<button type="button" className={styles.pill} data-autofocus="" onClick={onClose}><T k="developer.publish_form.setup_first_dialog.confirm.button" /></button>}
  >
    <p id="devEShareFirstText"><T k="developer.publish_form.setup_first_dialog.body" /></p>
  </Dialog>
);

/**
 * Removing or changing a project's website affects the keys limited to it, so it names them first. Removing: Cancel keeps the website and
 * saves the rest. Changing (`newHost`): Cancel only closes the window.
 */
export function RemoveSiteDialog({ host, keys, newHost, onKeep, onSave }: { host: string; keys: DeveloperKey[]; newHost: string | null; onKeep: () => void; onSave: () => void }) {
  return (
    <Dialog
      id="devERmSite"
      title={<T k={newHost ? "developer.change_site_dialog.header" : "developer.remove_site_dialog.header"} />}
      onClose={onKeep}
      actions={
        <>
          <DangerButton onClick={onSave}><T k={newHost ? "developer.change_site_dialog.confirm.button" : "developer.remove_site_dialog.confirm.button"} /></DangerButton>
          <SafeButton onClick={onKeep}><T k={newHost ? "developer.common.cancel.button" : "developer.remove_site_dialog.cancel.button"} /></SafeButton>
        </>
      }
    >
      <div id="devERmSiteText">
        <p><SlotText id="developer.remove_site_dialog.key_list.body" slots={{ host: <Host>{host}</Host> }} /></p>
        <KeyNames keys={keys} />
        <p>
          {newHost ? <SlotText id="developer.change_site_dialog.consequence.body" slots={{ new_host: <Host>{newHost}</Host> }} /> : <T k="developer.remove_site_dialog.consequence.body" />}
        </p>
      </div>
    </Dialog>
  );
}

/** Names the keys that will stop working. */
export function DeleteProjectDialog({ project, onDelete, onCancel }: { project: DeveloperProject; onDelete: () => void; onCancel: () => void }) {
  const { keys } = project;
  return (
    <Dialog
      id="devEDelProj"
      title={<SlotText id="developer.delete_project_dialog.header" slots={{ project_name: <bdi dir="auto">{project.name}</bdi> }} />}
      onClose={onCancel}
      actions={
        <>
          <DangerButton onClick={onDelete}><T k="developer.delete_project_dialog.confirm.button" /></DangerButton>
          <SafeButton onClick={onCancel}><T k="developer.common.cancel.button" /></SafeButton>
        </>
      }
    >
      <div id="devEDelProjText">
        <p>
          <T k={keys.length === 0 ? "developer.delete_project_dialog.undo_warning.note" : keys.length === 1 ? "developer.delete_project_dialog.key_list.body_one" : "developer.delete_project_dialog.key_list.body_other"} />
        </p>
        {keys.length ? <KeyNames keys={keys} /> : null}
      </div>
    </Dialog>
  );
}

export const DeleteKeyDialog = ({ apiKey, onDelete, onCancel }: { apiKey: DeveloperKey; onDelete: () => void; onCancel: () => void }) => (
  <Dialog
    id="devEDel"
    title={<T k="developer.delete_key_dialog.header" params={{ key_name: apiKey.label }} />}
    onClose={onCancel}
    actions={
      <>
        <DangerButton onClick={onDelete}><T k="developer.delete_key_dialog.confirm.button" /></DangerButton>
        <SafeButton onClick={onCancel}><T k="developer.common.cancel.button" /></SafeButton>
      </>
    }
  >
    <p id="devEDelText"><T k="developer.delete_key_dialog.body" /></p>
  </Dialog>
);

/**
 * "Add your website". From a key's switch (`apiKey`) it says why the key needs one, saves it to the project, then limits the key. Focus
 * starts on the title, so a phone's keyboard doesn't open on its own.
 */
export function LimitKeyDialog({ project, apiKey, run, onDone, onCancel }: { project: DeveloperProject; apiKey?: DeveloperKey; run: Run; onDone: () => void; onCancel: () => void }) {
  const [site, setSite] = useState("");
  const [error, setError] = useState<FieldErrorValue>(null);
  const [busy, setBusy] = useState(false);
  const item = { itemType: "project", itemId: project.id } as const;
  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const problem = siteError(site, true);
    setError(problem);
    if (problem) {
      developerAnalytics.rejected("website_added", [["site", problem]], item);
      document.getElementById("devELimitSite")?.focus();
      return;
    }
    setBusy(true);
    try {
      await run(developerAnalytics.track(updateProject(project.id, withWebsite(project, parseWebsite(site).url)), "website_added", item));
      if (apiKey) await run(developerAnalytics.track(setKeyRestriction(apiKey.id, true), "key_restricted", { itemType: "key", itemId: apiKey.id }));
      onDone();
    } catch {
      setBusy(false); // the page's notice says why; the window stays open with the address typed
    }
  };
  return (
    <Dialog
      id="devELimit"
      role="dialog"
      wide
      title={<T k={apiKey ? "developer.common.restrict_to_website.label" : "developer.limit_key_dialog.add_website.header"} />}
      onClose={onCancel}
      onSubmit={save}
      actions={
        <>
          <button type="submit" className={styles.pill} disabled={busy || !site.trim()}><T k={apiKey ? "developer.limit_key_dialog.confirm.button" : "developer.limit_key_dialog.save_website.button"} /></button>
          <SafeButton focus={false} onClick={onCancel}><T k="developer.common.cancel.button" /></SafeButton>
        </>
      }
    >
      {apiKey ? <RestrictHint id="devELimitText" /> : <p className={styles.hint} id="devELimitText"><SiteSecurityHint /></p>}
      <WebsiteInput id="devELimitSite" value={site} onChange={setSite} error={error} onError={setError} />
    </Dialog>
  );
}
