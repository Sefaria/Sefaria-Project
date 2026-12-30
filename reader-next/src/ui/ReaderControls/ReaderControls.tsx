import { forwardRef, type ButtonHTMLAttributes } from "react";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { Icon } from "../Icon/Icon";
import styles from "./ReaderControls.module.css";

/**
 * The text panel's bar buttons, in the old ReaderControls' boxes (VERIFIED on sefaria.org, 1280px, 2026-10-29): the close × in 40x56;
 * the save star, filled once saved, flush to the end of 30x56; the display options' A (the Hebrew interface's א) in 40x56. No hover
 * background: hovering the star or the A fades in the old white tooltip card with the button's name (`.tooltip-toggle::before`); the
 * × has none.
 *
 * @feature SHL-074 In-panel text header (ReaderControls) @feature SHL-017 Display options dropdown
 */
type ButtonProps = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> & { label: string };

export function CloseTextButton({ label, className, ...rest }: ButtonProps) {
  return (
    <button type="button" {...rest} className={[styles.close, className].filter(Boolean).join(" ")} aria-label={label} title={label}>
      <Icon name="x" size="large" />
    </button>
  );
}

/** `hiddenOnPhone`: on a phone the button keeps its place but is neither seen nor reachable (My Siddur's one settings button stands alone). */
export function SaveTextButton({ label, saved, className, hiddenOnPhone, ...rest }: ButtonProps & { saved?: boolean; hiddenOnPhone?: boolean }) {
  return (
    <button type="button" {...rest} className={[styles.save, styles.tooltip, className].filter(Boolean).join(" ")} aria-label={label} aria-pressed={saved} data-tooltip={label} data-hidden-on-phone={hiddenOnPhone || undefined}>
      <Icon name="star" filled={saved} />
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
      <Icon name={he ? "alef" : "letter-a"} className={styles.languageIcon} />
      {siddur ? <Icon name="sliders-horizontal" size="large" className={styles.settingsIcon} data-testid="my-siddur-settings-icon" /> : null}
    </button>
  );
});
