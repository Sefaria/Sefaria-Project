import { useEffect, useState, type CSSProperties, type InputHTMLAttributes, type ReactNode } from "react";
import { asset } from "../legacy-blocks";
import styles from "./Newsletter.module.css";

const ICONS = "/static/icons/newsletter-signup/";
const DEFAULT_ICON = "news-and-resources.svg";
export const CHECKMARK = `${ICONS}newsletter-selected-checkbox.svg`;

/** The list's icon, or the default one when ActiveCampaign names a file the site does not have. */
function useIcon(icon: string | null | undefined): string | null {
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => {
    if (!icon || icon === DEFAULT_ICON) return;
    // a CSS mask that does not load only leaves a grey square, so the file is tried as an image
    const img = new Image();
    img.onerror = () => setFailed(icon);
    img.src = asset(`${ICONS}${icon}`);
    return () => {
      img.onerror = null;
    };
  }, [icon]);
  if (!icon) return null;
  return asset(`${ICONS}${failed === icon ? DEFAULT_ICON : icon}`);
}

/** A checkbox or radio drawn as a card with a tick at its end: the lists of the form, and the learning-level survey's choices. */
export function SelectableOption({ label, icon, input }: { label: ReactNode; icon?: string | null; input: InputHTMLAttributes<HTMLInputElement> & { type: "checkbox" | "radio" } & Record<`data-anl-${string}`, string> }) {
  const iconUrl = useIcon(icon);
  return (
    <label className={styles.option} data-selected={input.checked || undefined}>
      <input {...input} className={styles.optionInput} />
      {iconUrl ? <span className={styles.optionIcon} style={{ "--_icon": `url("${iconUrl}")` } as CSSProperties} data-icon={iconUrl} aria-hidden="true" /> : null}
      <span className={styles.optionText}>{label}</span>
      <span className={styles.optionTick}>
        <img src={asset(CHECKMARK)} alt="" />
      </span>
    </label>
  );
}
