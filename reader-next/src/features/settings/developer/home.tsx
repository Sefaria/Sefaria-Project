/**
 * The Developer tab's home: the profile, then each project with its keys.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { Fragment, useState } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import { accountVerified, deleteKey, type DeveloperKey, type DeveloperProject } from "~/lib/settings/developer/api";
import { SlotText, useStrings } from "~/lib/settings/strings";
import { ProfilePic } from "~/ui/ProfilePic/ProfilePic";
import { ReconfirmBanner } from "./confirm-email";
import { DeleteKeyDialog, LimitKeyDialog } from "./dialogs";
import { PencilIcon, PlusIcon } from "./icons";
import { KeyColumns, type FreshKey } from "./keys-table";
import { GuardedButton, ProjectSection } from "./project-section";
import type { View } from "./steps";
import { T, useAccount } from "./text";
import { useIsPhone } from "./tips";
import type { DeveloperStore } from "./use-developer-state";
import styles from "./developer.module.css";

export interface HomeProps extends Pick<DeveloperStore, "state" | "run" | "notice" | "dismissNotice" | "justConfirmed"> {
  freshKey: FreshKey | null;
  freshProjectId: string | null;
  open: (view: View) => void;
}

export function Home({ state, run, notice, dismissNotice, justConfirmed, freshKey, freshProjectId, open }: HomeProps) {
  const canCreate = accountVerified(state);
  /** The project whose website is asked for, and the key that needs it when a key's switch asked. */
  const [needSite, setNeedSite] = useState<{ project: DeveloperProject; apiKey?: DeveloperKey } | null>(null);
  const [deleting, setDeleting] = useState<DeveloperKey | null>(null);
  const removeKey = (k: DeveloperKey) =>
    run(developerAnalytics.track(deleteKey(k.id), "key_deleted", { itemType: "key", itemId: k.id })).then(
      () => setDeleting(null), // the row disappearing is the confirmation
      () => {}, // the notice says why
    );
  return (
    <div className={styles.home}>
      {/* always in the page, so the message is announced when it arrives */}
      <div className={justConfirmed ? styles.success : styles.srOnly} role="status">
        {justConfirmed ? <p><T k="developer.home.email_confirmed.note" /></p> : null}
      </div>
      {notice ? (
        <div className={`${styles.toast} ${styles.toastWarn}`} role="alert">
          <img className={styles.toastIcon} src="/auth/icons/info-error.svg" alt="" aria-hidden="true" />
          <span className={styles.toastText}>{notice}</span>
          <button type="button" className={styles.textBtn} onClick={dismissNotice}><T k="developer.home.dismiss.button" /></button>
        </div>
      ) : null}
      {deleting ? (
        <DeleteKeyDialog
          apiKey={deleting}
          onDelete={() => void removeKey(deleting)}
          onCancel={() => {
            developerAnalytics.clicked("cancel_delete_key", { itemType: "key", itemId: deleting.id });
            setDeleting(null);
          }}
        />
      ) : null}
      {needSite ? (
        <LimitKeyDialog
          project={needSite.project}
          apiKey={needSite.apiKey}
          run={run}
          onDone={() => setNeedSite(null)}
          onCancel={() => {
            if (needSite.apiKey) developerAnalytics.clicked("cancel_limit_key", { itemType: "key", itemId: needSite.apiKey.id });
            else developerAnalytics.clicked("cancel_add_website", { itemType: "project", itemId: needSite.project.id });
            setNeedSite(null);
          }}
        />
      ) : null}
      {canCreate ? null : <ReconfirmBanner sentAt={state.confirmationSentAt} run={run} />}
      <ProfileCard state={state} open={open} />
      <Projects state={state} canCreate={canCreate} open={open} />
      <div className={styles.projects}>
        {state.projects.map((project) => (
          <ProjectSection
            key={project.id}
            project={project}
            fresh={project.id === freshProjectId}
            canCreate={canCreate}
            maxKeys={state.maxKeysPerProject || 5}
            open={open}
            run={run}
            freshKey={freshKey}
            onDeleteKey={setDeleting}
            onNeedSite={(apiKey) => setNeedSite({ project, apiKey })}
            onAddSite={() => setNeedSite({ project })}
          />
        ))}
      </div>
    </div>
  );
}

function ProfileCard({ state: { profile }, open }: Pick<HomeProps, "state" | "open">) {
  const { fullName, email, imageUrl } = useAccount();
  const name = fullName || profile?.developerName || "";
  const emails = [email, profile?.additionalEmail].filter((e): e is string => !!e);
  return (
    <div className={`${styles.note} ${styles.profileCard}`}>
      <ProfilePic url={imageUrl} name={name} size={32} alt="" />
      <span className={styles.profileWho}>
        <span className={styles.profileName} dir="auto">{name}</span>
        <span className={styles.profileEmail}>{emails.map((e, i) => <Fragment key={e}>{i ? ", " : null}<bdi dir="ltr">{e}</bdi></Fragment>)}</span>
      </span>
      <button type="button" className={styles.quiet} data-agent-action="edit-profile" onClick={() => open({ screen: "profile" })}>
        <PencilIcon />
        {/* on phones only the pencil shows; the words stay for screen readers */}
        <span className={styles.profileEditLabel}><T k="developer.home.edit_profile.button" /></span>
      </button>
    </div>
  );
}

/** The heading with New project, or before the first project an empty table asking for it. */
function Projects({ state, canCreate, open }: Pick<HomeProps, "state" | "open"> & { canCreate: boolean }) {
  const str = useStrings();
  const isPhone = useIsPhone();
  const max = state.maxProjects || 10;
  const unconfirmed = canCreate ? null : <T k="developer.common.confirm_email_first" />;
  const reason =
    unconfirmed ??
    (state.projects.length >= max ? (
      <SlotText
        id="developer.home.project_limit_reached.tooltip"
        slots={{
          max_projects: max,
          developers_sefaria_org_link: <a className={styles.inlineLink} href={`mailto:${str("developer.common.developers_email.address")}`}><T k="developer.home.project_limit_reached.developers_sefaria_org_link" /></a>,
        }}
      />
    ) : null);
  return (
    <>
      <div className={styles.sectionHead}>
        <div><h2 className={styles.h}><T k="developer.common.projects_and_keys.header" /></h2></div>
        {state.projects.length ? (
          <GuardedButton reason={reason} reasonId="devEProjLimitTip" className={styles.pill} action="new-project" noteElsewhere onClick={() => open({ screen: "newproj" })}>
            <PlusIcon />
            <T k="developer.home.new_project.button" />
          </GuardedButton>
        ) : null}
      </div>
      {isPhone && reason && state.projects.length ? <p className={styles.limitNote} id="devEProjLimitTip">{reason}</p> : null}
      {state.projects.length ? null : (
        <div className={styles.board}>
          <table className={styles.table}>
            <KeyColumns id="empty" />
            <tbody>
              <tr className={styles.emptyTableRow}>
                <td colSpan={5}>
                  <div className={styles.emptyState}>
                    <h3><T k="developer.home.empty.header" /></h3>
                    <p><T k="developer.home.empty.body" /></p>
                    <GuardedButton reason={unconfirmed} reasonId="devEFirstProjTip" className={styles.pill} action="new-project" onClick={() => open({ screen: "firstkey" })}>
                      <T k="developer.home.empty.create_project.button" />
                    </GuardedButton>
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
