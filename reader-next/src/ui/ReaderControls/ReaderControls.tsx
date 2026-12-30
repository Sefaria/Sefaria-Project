import { forwardRef, type ButtonHTMLAttributes } from "react";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import styles from "./ReaderControls.module.css";

/**
 * The text panel's bar buttons as the old ReaderControls drew them (VERIFIED on sefaria.org, 1280px, 2026-10-29): a 44px serif "×"
 * in a 40x56 box; the save star (18px, `lucide_star.svg`, `lucide_star_filled.svg` once saved; flush to the end of a 30x56 box); the "A" image (17x16, `lang_icon_english.svg`, the
 * Hebrew interface's `lang_icon_hebrew.svg`) in a 40x56 box. No hover background — hovering the star or the "A" fades in the
 * old white tooltip card with the button's name (`.tooltip-toggle::before`); the "×" has none.
 *
 * @feature SHL-074 In-panel text header (ReaderControls) @feature SHL-017 Display options dropdown
 */
type ButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> & { label: string };

export function CloseTextButton({ label, className, ...rest }: ButtonProps) {
  return (
    <button type="button" {...rest} className={[styles.close, className].filter(Boolean).join(" ")} aria-label={label} title={label}>
      <span aria-hidden="true">×</span>
    </button>
  );
}

/** `hiddenOnPhone`: on a phone the button keeps its place but is neither seen nor reachable (My Siddur's one settings button stands alone). */
export function SaveTextButton({ label, saved, className, hiddenOnPhone, ...rest }: ButtonProps & { saved?: boolean; hiddenOnPhone?: boolean }) {
  return (
    <button type="button" {...rest} className={[styles.save, styles.tooltip, className].filter(Boolean).join(" ")} aria-label={label} aria-pressed={saved} data-tooltip={label} data-hidden-on-phone={hiddenOnPhone || undefined}>
      <img src={saved ? "/icons/lucide_star_filled.svg" : "/icons/lucide_star.svg"} alt="" width={18} height={18} />
    </button>
  );
}

/**
 * The "Aa" menu's trigger; takes the Popover's trigger props. `siddur`: on a siddur's text while My Siddur is on, a phone shows one
 * settings icon here in place of the "A" (and of the bookmark beside it: SaveTextButton's `hiddenOnPhone`); a wider screen is unchanged.
 * The swap is in CSS, so the server's markup is the same for every screen.
 */
export const DisplayOptionsButton = forwardRef<HTMLButtonElement, ButtonProps & { siddur?: boolean }>(function DisplayOptionsButton({ label, className, siddur, ...rest }, ref) {
  const he = useInterfaceLang() === "hebrew";
  return (
    <button ref={ref} type="button" {...rest} className={[styles.options, styles.tooltip, className].filter(Boolean).join(" ")} aria-label={label} data-tooltip={label} data-he={he || undefined} data-siddur={siddur || undefined}>
      <img src={he ? "/img/lang_icon_hebrew.svg" : "/img/lang_icon_english.svg"} alt="" />
      {siddur ? <span className={styles.settingsIcon} aria-hidden="true" data-testid="my-siddur-settings-icon" /> : null}
    </button>
  );
});
