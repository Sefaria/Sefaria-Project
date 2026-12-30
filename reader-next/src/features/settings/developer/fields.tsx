/**
 * The settings forms' fields, with the old site's markup and ids (static/js/common Input, Select, Checkbox, ToggleSwitch): a label with
 * something beside it, a hint, a character count, several lines — more than ~/ui/TextField carries for the sign-in forms.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useEffect, useRef, useState, type ChangeEvent, type InputHTMLAttributes, type KeyboardEvent, type ReactNode, type Ref } from "react";
import type { FieldErrorKey } from "~/lib/settings/developer/errors";
import { ChevronDownIcon } from "./icons";
import { FieldErrorText } from "./text";
import styles from "./developer.module.css";

export type FieldErrorValue = FieldErrorKey | null | undefined;

/** A field's error, under it. */
export function FieldError({ id, error }: { id: string; error: FieldErrorValue }) {
  if (!error) return null;
  return (
    <div className={styles.inputError} id={id} role="alert">
      <img className={styles.inputErrorIcon} src="/auth/icons/info-error.svg" alt="" aria-hidden="true" />
      <span><FieldErrorText error={error} /></span>
    </div>
  );
}

export interface InputProps extends Pick<InputHTMLAttributes<HTMLInputElement>, "maxLength" | "placeholder" | "required" | "dir" | "aria-describedby" | "onBlur"> {
  id: string;
  type?: "text" | "email";
  label: ReactNode;
  labelAddon?: ReactNode;
  value: string;
  onChange: (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => void;
  onBlur?: () => void;
  error?: FieldErrorValue;
  hint?: ReactNode;
  multiline?: boolean;
  rows?: number;
  /** A small addon in the field's corner (a character count). */
  fieldAddon?: ReactNode;
}

export function Input({ id, type = "text", label, labelAddon, value, error, hint, multiline, rows, fieldAddon, "aria-describedby": describedBy, ...rest }: InputProps) {
  const errorId = `${id}-error`;
  const hintId = `${id}-hint`;
  const shared = {
    ...rest,
    id,
    value,
    "aria-invalid": error ? ("true" as const) : undefined,
    "aria-describedby": [describedBy, hint && hintId, error && errorId].filter(Boolean).join(" ") || undefined,
  };
  return (
    <div className={`${styles.input} ${error ? styles.inputHasError : ""}`}>
      <div className={styles.inputLabelRow}>
        <span className={styles.inputLabelGroup}>
          <label className={styles.inputLabel} htmlFor={id}>{label}</label>
          {labelAddon}
        </span>
      </div>
      <div className={`${styles.inputField} ${fieldAddon ? styles.hasAddon : ""}`}>
        {multiline ? <textarea rows={rows} className={`${styles.inputControl} ${styles.inputControlMultiline}`} {...shared} /> : <input type={type} className={styles.inputControl} {...shared} />}
        {fieldAddon ? <span className={styles.inputFieldAddon}>{fieldAddon}</span> : null}
      </div>
      {hint ? <p className={styles.inputHint} id={hintId}>{hint}</p> : null}
      <FieldError id={errorId} error={error} />
    </div>
  );
}

export interface CheckboxProps {
  id: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: ReactNode;
}

export function Checkbox({ id, checked, onChange, label }: CheckboxProps) {
  return (
    <div className={styles.checkbox}>
      <label className={styles.checkboxRow} htmlFor={id}>
        <span className={styles.checkboxBox}>
          <input type="checkbox" id={id} className={styles.checkboxInput} checked={checked} onChange={(e) => onChange(e.target.checked)} />
          <svg className={`${styles.checkboxIcon} ${styles.checkboxIconOff}`} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
            <rect width="18" height="18" x="3" y="3" rx="2" />
          </svg>
          <svg className={`${styles.checkboxIcon} ${styles.checkboxIconOn}`} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
            <rect width="18" height="18" x="3" y="3" rx="2" />
            <path d="m16 9-5.5 5.5L8 12" />
          </svg>
        </span>
        <span className={styles.checkboxLabel}>{label}</span>
      </label>
    </div>
  );
}

/** An on/off switch, named by the element `<id>-label`. ~/ui/Switch is a whole labelled row; here the label sits elsewhere. */
export function ToggleSwitch({ id, checked, onChange }: { id: string; checked: boolean; onChange: (checked: boolean) => void }) {
  return (
    <span className={styles.toggleSwitch}>
      <input type="checkbox" role="switch" className={styles.toggleSwitchCheckbox} id={id} checked={checked} aria-labelledby={`${id}-label`} onChange={(e) => onChange(e.target.checked)} />
      <label className={styles.toggleSwitchLabel} htmlFor={id}><span className={styles.toggleSwitchThumb} /></label>
    </span>
  );
}

export interface SelectOption<V extends string> {
  value: V;
  label: ReactNode;
}
export interface SelectProps<V extends string> {
  id: string;
  label: ReactNode;
  options: SelectOption<V>[];
  value: V | "";
  onChange: (value: V) => void;
  placeholder: ReactNode;
  error?: FieldErrorValue;
}

/** A listbox under a button: arrows, Home and End move, Enter or Space choose, Escape closes it. */
export function Select<V extends string>({ id, label, options, value, onChange, placeholder, error }: SelectProps<V>) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const wrapRef = useRef<HTMLDivElement>(null);
  const buttonRef: Ref<HTMLButtonElement> = useRef(null);
  const chosen = options.findIndex((o) => o.value === value);
  const errorId = `${id}-error`;
  const listId = `${id}-list`;

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  const openList = () => {
    setActive(Math.max(chosen, 0));
    setOpen(true);
  };
  const pick = (i: number) => {
    const option = options[i];
    if (option) onChange(option.value);
    setOpen(false);
    buttonRef.current?.focus();
  };
  const onKeyDown = (e: KeyboardEvent) => {
    if (!open) {
      if (["Enter", " ", "ArrowDown", "ArrowUp"].includes(e.key)) {
        e.preventDefault();
        openList();
      }
      return;
    }
    if (e.key === "Tab") return setOpen(false);
    const moves: Record<string, () => void> = {
      ArrowDown: () => setActive((a) => Math.min(options.length - 1, a + 1)),
      ArrowUp: () => setActive((a) => Math.max(0, a - 1)),
      Home: () => setActive(0),
      End: () => setActive(options.length - 1),
      Enter: () => pick(active),
      " ": () => pick(active),
      Escape: () => {
        e.stopPropagation();
        setOpen(false);
      },
    };
    if (!moves[e.key]) return;
    e.preventDefault();
    moves[e.key]!();
  };

  return (
    <div className={`${styles.select} ${error ? styles.selectHasError : ""} ${open ? styles.isOpen : ""}`} ref={wrapRef}>
      <span className={styles.selectLabelRow}><span className={styles.selectLabel} id={`${id}-label`}>{label}</span></span>
      <div className={styles.selectField}>
        <button
          type="button"
          id={id}
          ref={buttonRef}
          className={`${styles.selectControl} ${chosen < 0 ? styles.isPlaceholder : ""}`}
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-controls={open ? listId : undefined}
          aria-labelledby={`${id}-label ${id}`}
          aria-activedescendant={open && active >= 0 ? `${id}-opt-${active}` : undefined}
          aria-invalid={error ? "true" : undefined}
          aria-describedby={error ? errorId : undefined}
          onClick={() => (open ? setOpen(false) : openList())}
          onKeyDown={onKeyDown}
        >
          <span className={styles.selectValue}>{options[chosen]?.label ?? placeholder}</span>
          <ChevronDownIcon className={styles.selectChevron} />
        </button>
        {open ? (
          <ul className={styles.selectMenu} role="listbox" id={listId} aria-labelledby={`${id}-label`}>
            {options.map((o, i) => (
              <li
                key={o.value}
                id={`${id}-opt-${i}`}
                role="option"
                aria-selected={i === chosen}
                className={`${styles.selectItem} ${i === active ? styles.isActive : ""} ${i === chosen ? styles.isChosen : ""}`}
                onMouseEnter={() => setActive(i)}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => pick(i)}
              >
                {o.label}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      <FieldError id={errorId} error={error} />
    </div>
  );
}
