// The editor's dialogs: a modal <dialog> that asks one question (a title, a link address) or for a confirmation.
// They replace window.prompt and window.confirm, which look like a browser error to people who do not write code.
import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import styles from './Dialog.module.css';

interface DialogShellProps {
  title: string;
  children: ReactNode;
  onCancel(): void;
  onSubmit(): void;
  submitLabel: string;
  danger?: boolean;
  submitDisabled?: boolean;
}

function DialogShell({ title, children, onCancel, onSubmit, submitLabel, danger, submitDisabled }: DialogShellProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  useEffect(() => {
    const dialog = ref.current;
    // The dialog is unmounted, not closed, so the browser does not hand focus back to what opened it: do it here.
    const opener = document.activeElement;
    if (dialog && !dialog.open) {
      if (typeof dialog.showModal === 'function') dialog.showModal();
      else dialog.setAttribute('open', '');
    }
    return () => {
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!submitDisabled) onSubmit();
  };
  return (
    <dialog
      ref={ref}
      className={styles.dialog}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
    >
      <form method="dialog" onSubmit={submit}>
        <h2 id={titleId} className={styles.title}>
          {title}
        </h2>
        <div className={styles.body}>{children}</div>
        <div className={styles.actions}>
          <button type="button" className={styles.secondary} onClick={onCancel}>
            Cancel
          </button>
          <button type="submit" className={danger ? styles.danger : styles.primary} disabled={submitDisabled}>
            {submitLabel}
          </button>
        </div>
      </form>
    </dialog>
  );
}

export interface PromptDialogProps {
  title: string;
  label: string;
  submitLabel: string;
  initial?: string;
  placeholder?: string;
  hint?: ReactNode;
  onSubmit(value: string): void;
  onCancel(): void;
}

/** Asks for one line of text; Enter submits, Escape cancels. */
export function PromptDialog({
  title,
  label,
  submitLabel,
  initial = '',
  placeholder,
  hint,
  onSubmit,
  onCancel,
}: PromptDialogProps) {
  const [value, setValue] = useState(initial);
  const id = useId();
  const hintId = useId();
  return (
    <DialogShell
      title={title}
      submitLabel={submitLabel}
      submitDisabled={value.trim() === ''}
      onCancel={onCancel}
      onSubmit={() => onSubmit(value.trim())}
    >
      <label htmlFor={id} className={styles.label}>
        {label}
      </label>
      <input
        id={id}
        className={styles.input}
        type="text"
        value={value}
        placeholder={placeholder}
        // The dialog exists to ask for this value; autofocus tells showModal() to start in the field.
        // eslint-disable-next-line jsx-a11y/no-autofocus
        autoFocus
        autoComplete="off"
        aria-describedby={hint ? hintId : undefined}
        onChange={(e) => setValue(e.target.value)}
      />
      {hint && (
        <p id={hintId} className={styles.hint}>
          {hint}
        </p>
      )}
    </DialogShell>
  );
}

export interface ConfirmDialogProps {
  title: string;
  children: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  onConfirm(): void;
  onCancel(): void;
}

export function ConfirmDialog({ title, children, confirmLabel, danger, onConfirm, onCancel }: ConfirmDialogProps) {
  return (
    <DialogShell title={title} submitLabel={confirmLabel} danger={danger} onCancel={onCancel} onSubmit={onConfirm}>
      <div className={styles.text}>{children}</div>
    </DialogShell>
  );
}
