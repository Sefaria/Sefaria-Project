/**
 * One project on the home: its details and actions, then a table of its keys.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useEffect, useRef, type ReactNode } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import { websiteHost } from "~/lib/settings/developer/website";
import { useStrings } from "~/lib/settings/strings";
import { CheckIcon, ExternalIcon, PencilIcon, PlusIcon, PublishIcon } from "./icons";
import { KeysTable, type KeysTableProps } from "./keys-table";
import { ActionMenu, MenuItem, MenuNote } from "./menu";
import type { View } from "./steps";
import { scrollToCenter, T, useTextDir } from "./text";
import { Tip, TipWrap, useIsPhone } from "./tips";
import styles from "./developer.module.css";

export interface GuardedButtonProps {
  reason?: ReactNode;
  reasonId: string;
  action?: string;
  className?: string;
  /** The line phones show is rendered elsewhere, under the button's whole row. */
  noteElsewhere?: boolean;
  onClick: () => void;
  children: ReactNode;
}

/**
 * A button that can be off with the reason beside it: a tooltip, or on phones, which have none, a line under it. aria-disabled rather
 * than disabled, so it can still be hovered and focused to read why.
 */
export function GuardedButton({ reason, reasonId, action, className, noteElsewhere, onClick, children }: GuardedButtonProps) {
  const isPhone = useIsPhone();
  return (
    <>
      <TipWrap>
        <button
          type="button"
          className={className}
          data-agent-action={action}
          aria-disabled={reason ? "true" : undefined}
          aria-describedby={reason ? reasonId : undefined}
          onClick={() => { if (!reason) onClick(); }}
        >
          {children}
        </button>
        {reason && !isPhone ? <Tip id={reasonId}>{reason}</Tip> : null}
      </TipWrap>
      {reason && isPhone && !noteElsewhere ? <p className={styles.btnNote} id={reasonId}>{reason}</p> : null}
    </>
  );
}

export interface ProjectSectionProps extends KeysTableProps {
  /** Made during this visit: tinted for a moment and scrolled to, in place of a "saved" message. */
  fresh: boolean;
  /** The email is confirmed, so projects and keys can be made and published. */
  canCreate: boolean;
  maxKeys: number;
  open: (view: View) => void;
  onAddSite: () => void;
}

export function ProjectSection({ project, fresh, canCreate, maxKeys, open, onAddSite, ...table }: ProjectSectionProps) {
  const str = useStrings();
  const textDir = useTextDir();
  const isPhone = useIsPhone();
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (fresh && ref.current) scrollToCenter(ref.current);
  }, [fresh]);

  const { id } = project;
  const titleId = `devEProj-${id}`;
  const item = { itemType: "project", itemId: id } as const;
  const host = websiteHost(project.websiteUrl);
  const submitted = project.visibility === "public";
  const submittedNote = <T k="developer.home.project_menu.submitted.note" />;
  const editText = <T k="developer.home.project.edit_details.button" />;
  const siteText = <T k="developer.home.project_menu.add_website.button" />;
  const publishText = <T k="developer.home.project_menu.publish.button" />;
  const publishReason = canCreate ? null : <T k="developer.common.confirm_email_to_publish" />;
  const keyReason = !canCreate ? <T k="developer.common.confirm_email_first" /> : project.keys.length >= maxKeys ? <T k="developer.home.key_limit_reached.tooltip" params={{ max_keys: maxKeys }} /> : null;

  const edit = () => open({ screen: "editproj", projectId: id });
  const addSite = (elementType: "button" | "menu_item") => {
    developerAnalytics.clicked("add_website", { elementType, ...item });
    onAddSite();
  };
  const publish = (elementType: "button" | "menu_item") => {
    developerAnalytics.clicked("publish_project", { elementType, ...item });
    open({ screen: "share", projectId: id });
  };
  const siteLink = (className = "") => (
    <a className={`${styles.siteLink} ${className}`} href={project.websiteUrl} target="_blank" rel="noopener noreferrer" aria-label={str("developer.home.project.website_link.aria", { host })}>
      <bdi dir="ltr">{host}</bdi>
      <ExternalIcon />
    </a>
  );

  return (
    <section ref={ref} className={styles.project} aria-labelledby={titleId} data-project={id} data-fresh-project={fresh ? "" : undefined}>
      <div className={styles.projHead}>
        <div className={styles.projInfo}>
          <h3 className={styles.projName} id={titleId}>
            <bdi dir="auto">{project.name}</bdi>
            {project.organization ? <span className={styles.org}> · <bdi dir="auto">{project.organization}</bdi></span> : null}
          </h3>
          {/* the paragraph follows the interface; bdi keeps a Hebrew description's punctuation at its end */}
          {project.description ? <span className={styles.desc}><bdi dir={textDir(project.description)}>{project.description}</bdi></span> : null}
          {/* phones: the website and "submitted" show here, always rendered and hidden by CSS on desktop, so nothing jumps after load */}
          {host ? siteLink(styles.phoneOnly) : null}
          {submitted ? <span className={`${styles.chipDone} ${styles.phoneOnly} ${styles.phoneStatus}`}><CheckIcon />{submittedNote}</span> : null}
        </div>
        {isPhone ? (
          <div className={`${styles.projMenuWrap} ${styles.phoneOnly}`}>
            <ActionMenu id={`devEProjMenu-${id}`} label={str("developer.home.project_menu.open.aria", { project_name: project.name })}>
              <MenuItem icon={<PencilIcon />} onClick={edit}>{editText}</MenuItem>
              {host ? null : <MenuItem icon={<PlusIcon />} onClick={() => addSite("menu_item")}>{siteText}</MenuItem>}
              {submitted ? (
                <MenuNote icon={<CheckIcon />}>{submittedNote}</MenuNote>
              ) : publishReason ? (
                <MenuNote icon={<PublishIcon />} reason={publishReason} reasonId={`devEPubMenuTip-${id}`}>{publishText}</MenuNote>
              ) : (
                <MenuItem icon={<PublishIcon />} onClick={() => publish("menu_item")}>{publishText}</MenuItem>
              )}
            </ActionMenu>
          </div>
        ) : null}
        <div className={styles.projSide}>
          <div className={styles.actions}>
            <button type="button" className={styles.quiet} data-agent-action="edit-project" onClick={edit}><PencilIcon />{editText}</button>
            <GuardedButton reason={keyReason} reasonId={`devEKeyTip-${id}`} className={styles.pill} action="new-key" onClick={() => open({ screen: "newkey", projectId: id })}>
              <PlusIcon />
              <T k="developer.home.project.add_key.button" />
            </GuardedButton>
          </div>
        </div>
        {/* the project's two optional extras, on wider screens: a button until done, then a quiet fact. On phones the ⋮ menu has them. */}
        {isPhone ? null : (
          <div className={styles.projExtras}>
            <span className={styles.chips}>
              {host ? siteLink() : <button type="button" className={styles.chip} data-agent-action="add-website" onClick={() => addSite("button")}><PlusIcon />{siteText}</button>}
              {submitted ? (
                <span className={`${styles.chip} ${styles.chipDone}`}><CheckIcon />{submittedNote}</span>
              ) : (
                <GuardedButton reason={publishReason} reasonId={`devEPubTip-${id}`} className={styles.chip} action="publish-project" onClick={() => publish("button")}>
                  <PublishIcon />
                  {publishText}
                </GuardedButton>
              )}
            </span>
          </div>
        )}
      </div>
      {project.keys.length ? <KeysTable project={project} {...table} /> : null}
    </section>
  );
}
