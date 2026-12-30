import { useId, type ReactNode } from "react";
import styles from "./Switch.module.css";

export interface SwitchProps {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  /** The row's text. Without it, only the switch itself is drawn, named by `labelledBy`. */
  label?: ReactNode;
  /** The id of the element that names the switch, when not the whole row does: a card's heading, or the label without its description. */
  labelledBy?: string;
  /** The id of the element that describes it, likewise. */
  describedBy?: string;
  description?: ReactNode;
  disabled?: boolean;
  /** Shown as the description while disabled, so the user learns what to change (e.g. "Turn on vowels first"). */
  disabledReason?: ReactNode;
}

/** A labelled on/off setting. The whole row is the control. Replaces ToggleSwitch and ToggleSwitchLine. */
export function Switch({ checked, onCheckedChange, label, labelledBy, describedBy, description, disabled, disabledReason }: SwitchProps) {
  const descId = useId();
  const desc = label ? (disabled && disabledReason ? disabledReason : description) : undefined;
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-disabled={disabled || undefined}
      aria-labelledby={labelledBy}
      aria-describedby={desc ? descId : describedBy}
      className={label ? styles.row : `${styles.row} ${styles.bare}`}
      onClick={() => !disabled && onCheckedChange(!checked)}
    >
      {label ? (
        <span className={styles.text}>
          <span>{label}</span>
          {desc ? <span id={descId} className={styles.description}>{desc}</span> : null}
        </span>
      ) : null}
      <span className={styles.track} aria-hidden="true"><span className={styles.thumb} /></span>
    </button>
  );
}
