import { useEffect, useId, useRef, type ReactNode, type TextareaHTMLAttributes } from "react";
import { useStrings } from "~/lib/settings/strings";
import { Button } from "~/ui/Button/Button";
import { Spinner } from "~/ui/Spinner/Spinner";
import { Switch } from "~/ui/Switch/Switch";
import { VisuallyHidden } from "~/ui/VisuallyHidden/VisuallyHidden";
import styles from "./AssistantTab.module.css";

/** The longest instructions, and the longest request to change the profile, that the assistant's service takes. */
export const MAX_TEXT = 300;

/** How the last save of each kind went, over all of them: false until something was saved. */
export type Saved = false | "ok" | "fail";
/** The instructions as typed: what the service has, not sent yet, or too long to send. */
export type DraftState = "clean" | "dirty" | "over";

/** A card's title (which names its switch) and hint, with the switch at the end of the row. Without `onChange`, its place is kept. */
export function CardHead({ id, title, hint, on = false, disabled, onChange }: { id: string; title: string; hint?: string; on?: boolean; disabled?: boolean; onChange?: (on: boolean) => void }) {
  return (
    <div className={styles.cardHead}>
      <div className={styles.cardHeadText}>
        <h3 className={styles.cardTitle} id={`${id}-label`}>{title}</h3>
        {hint ? <p className={styles.hint} id={`${id}-hint`}>{hint}</p> : null}
      </div>
      {onChange ? (
        <Switch checked={on} disabled={disabled} onCheckedChange={onChange} labelledBy={`${id}-label`} describedBy={hint ? `${id}-hint` : undefined} />
      ) : (
        <span className={styles.switchPlace} aria-hidden="true" />
      )}
    </div>
  );
}

/** How much of the limit is used: read with its field, not on every keystroke. */
export function Counter({ id, length }: { id: string; length: number }) {
  const t = useStrings();
  return (
    <span className={`${styles.count} ${length > MAX_TEXT ? styles.countOver : ""}`}>
      <span aria-hidden="true" dir="ltr">{`${length} / ${MAX_TEXT}`}</span>
      <VisuallyHidden id={id}>{t("assistant_settings.character_count.aria", { count: length, max: MAX_TEXT })}</VisuallyHidden>
    </span>
  );
}

/** A field of several lines, with its error. Named by `label`, or by `aria-labelledby`. */
export function TextArea({ id, label, error, describedBy, ...rest }: { id: string; label?: string; error?: string | null; describedBy?: string } & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const errorId = useId();
  return (
    <div className={styles.field}>
      {label ? <label htmlFor={id}>{label}</label> : null}
      <textarea {...rest} id={id} dir="auto" className={styles.textarea} aria-invalid={error ? true : undefined} aria-describedby={[describedBy, error ? errorId : null].filter(Boolean).join(" ") || undefined} />
      {error ? <p id={errorId} className={styles.fieldError} role="alert">{error}</p> : null}
    </div>
  );
}

/**
 * The page's save status. A save that is running, or one that failed, is said even while the reader types; typing only holds back
 * "Changes saved". The element is always there, so a screen reader announces its text.
 */
export function SaveStatus({ saving, saved, draft }: { saving: boolean; saved: Saved; draft: DraftState }) {
  const t = useStrings();
  const failed = draft === "over" || (saved === "fail" && !saving);
  return (
    <p className={`${styles.saveStatus} ${failed ? styles.saveStatusFail : ""}`} role="status">
      {failed ? (
        t("assistant_settings.save_status.not_saved")
      ) : saving ? (
        <>
          <Spinner size="1em" label="" />
          {t("assistant_settings.save_status.saving")}
        </>
      ) : saved && draft !== "dirty" ? (
        <>
          <svg className={styles.savedIcon} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
            <path d="M20 6 9 17l-5-5" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
          </svg>
          {t("assistant_settings.save_status.saved")}
        </>
      ) : null}
    </p>
  );
}

/** Asks before something is cleared for good. Cancel has the focus first; Escape and a click outside cancel. */
export function ClearDialog({ title, text, confirm, onClear, onCancel }: { title: string; text: string; confirm: string; onClear: () => void; onCancel: () => void }) {
  const t = useStrings();
  const ids = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const cancel = useRef<HTMLButtonElement & HTMLAnchorElement>(null);
  useEffect(() => {
    const d = dialog.current;
    if (d && !d.open) {
      if (d.showModal) d.showModal();
      else d.setAttribute("open", "");
    }
    cancel.current?.focus();
    return () => d?.close?.(); // gives the focus back to what opened it
  }, []);
  return (
    <dialog
      ref={dialog}
      role="alertdialog"
      className={styles.dialog}
      aria-labelledby={`${ids}-title`}
      aria-describedby={`${ids}-text`}
      onCancel={(e) => {
        e.preventDefault();
        onCancel();
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onCancel();
      }}
    >
      <div className={styles.dialogBody}>
        <h3 id={`${ids}-title`}>{title}</h3>
        <p id={`${ids}-text`}>{text}</p>
        <div className={styles.dialogActions}>
          <Button variant="danger" onClick={onClear}>{confirm}</Button>
          <Button ref={cancel} onClick={onCancel}>{t("developer.common.cancel.button")}</Button>
        </div>
      </div>
    </dialog>
  );
}

export function ErrorNote({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <>
      <p className={styles.error} role="alert">{children}</p>
      {action ? <div className={styles.actions}>{action}</div> : null}
    </>
  );
}

/** The Profile card's height when it was last shown on this device, so the placeholder can be as tall. Only a number. */
export const PROFILE_HEIGHT_KEY = "laProfileCardHeight";
export function readProfileHeight(): number | null {
  try {
    return Number(window.localStorage.getItem(PROFILE_HEIGHT_KEY)) || null;
  } catch {
    return null;
  }
}
export function rememberProfileHeight(height: number): void {
  try {
    if (height) window.localStorage.setItem(PROFILE_HEIGHT_KEY, String(Math.round(height)));
  } catch {
    /* no storage: the placeholder keeps its default height */
  }
}

/** The two cards while the service is being asked: their titles are known, their bodies grey and about as tall as what comes. */
export function PersonalizationSkeleton() {
  const t = useStrings();
  const profile = useRef<HTMLElement>(null);
  // written to the element after hydration: the server has no storage to read it from
  useEffect(() => {
    const height = readProfileHeight();
    if (height && profile.current) profile.current.style.minHeight = `${height}px`;
  }, []);
  return (
    <>
      <VisuallyHidden as="p" role="status">{t("assistant_settings.loading")}</VisuallyHidden>
      <section ref={profile} className={styles.card} id="profile" aria-busy="true" aria-labelledby="laProfile-label">
        <CardHead id="laProfile" title={t("assistant_settings.profile.title")} hint={t("assistant_settings.profile.hint")} />
        <div className={styles.skeletonBox} aria-hidden="true">
          <span className={styles.skeletonLine} />
          <span className={styles.skeletonLine} />
        </div>
      </section>
      <section className={styles.card} id="instructions" aria-busy="true" aria-labelledby="laInstructions-label">
        <CardHead id="laInstructions" title={t("assistant_settings.instructions.title")} hint={t("assistant_settings.instructions.hint")} />
        <div className={styles.body} aria-hidden="true">
          <span className={`${styles.skeletonLine} ${styles.skeletonField}`} />
          <span className={`${styles.skeletonLine} ${styles.skeletonMeta}`} />
        </div>
      </section>
    </>
  );
}
