/**
 * A project's ⋮ menu on phones: a disclosure, not an ARIA menu (static/js/common/DropdownMenu.jsx).
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { KebabIcon } from "./icons";
import styles from "./developer.module.css";

export function ActionMenu({ id, label, children }: { id: string; label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    listRef.current?.querySelector<HTMLElement>("button")?.focus();
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      buttonRef.current?.focus();
    };
    const away = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("click", away, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      document.removeEventListener("click", away, true);
    };
  }, [open]);
  /** Tab off either end closes the menu and goes back to its button. */
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== "Tab") return;
    const items = [...(listRef.current?.querySelectorAll<HTMLElement>("button") ?? [])];
    if (document.activeElement !== (e.shiftKey ? items[0] : items.at(-1))) return;
    e.preventDefault();
    setOpen(false);
    buttonRef.current?.focus();
  };
  return (
    <div className={styles.projMenu} ref={wrapRef}>
      <button ref={buttonRef} type="button" className={`${styles.ico} ${styles.projMenuBtn}`} data-project-menu="" aria-label={label} aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen((o) => !o)}>
        <KebabIcon />
      </button>
      {open ? (
        <div className={styles.projMenuCard} id={id} ref={listRef} onKeyDown={onKeyDown} onClick={(e) => {
            if (!(e.target as Element).closest("button")) return;
            // focus goes to the ⋮ first, so a window the item opens has it to return to
            buttonRef.current?.focus();
            setOpen(false);
          }}>
          {children}
        </div>
      ) : null}
    </div>
  );
}

export const MenuItem = ({ onClick, icon, children }: { onClick: () => void; icon: ReactNode; children: ReactNode }) => (
  <button type="button" className={styles.projMenuOption} onClick={onClick}>
    <span className={styles.projMenuItem}>{icon}{children}</span>
  </button>
);
/** A line of the menu that can't be chosen: a fact, or an action that is off with the reason under it. */
export const MenuNote = ({ icon, reason, reasonId, children }: { icon: ReactNode; reason?: ReactNode; reasonId?: string; children: ReactNode }) => (
  <div className={`${styles.projMenuOption} ${reason ? styles.projMenuOff : styles.projMenuDone}`}>
    <span className={styles.projMenuItem} aria-disabled={reason ? "true" : undefined} aria-describedby={reason ? reasonId : undefined}>{icon}{children}</span>
    {reason ? <span className={styles.projMenuNote} id={reasonId}>{reason}</span> : null}
  </div>
);
