import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import { Icon } from "~/ui/Icon/Icon";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import styles from "./ExperimentBar.module.css";

/** The bar says an experiment is ending this many days ahead. */
export const ENDING_NOTICE_DAYS = 14;

export interface ExperimentBarProps {
  /** The experiment's name; null until the catalogue has answered (the bar then says only "Experiment"). */
  title: { en: string; he: string } | null;
  /** When the experiment ends (ISO date-time): within ENDING_NOTICE_DAYS the bar says so. */
  endsAt?: string | null;
  /** Today, for the ending notice (tests and stories pin it). */
  now?: number;
  /** A slot of the experiment failed: the bar says so, with Exit. */
  failed?: boolean;
  /** Exit is pending (the button is disabled). */
  leaving?: boolean;
  onExit: () => void;
  /** Feedback; left out, the bar has no Feedback button. */
  onFeedback?: () => void;
  /**
   * On a phone after the first scroll the bar is a pill (`"pill"`) floating at the bottom, and its place under the header folds away;
   * a tap on the pill expands it (`"bar"`, the whole bar floating at the top). Undefined: the bar in its place under the header.
   */
  float?: "pill" | "bar";
  onExpand?: () => void;
}

function endingDate(endsAt: string | null | undefined, now: number): Date | null {
  if (!endsAt) return null;
  const end = new Date(endsAt);
  if (Number.isNaN(end.getTime())) return null;
  const days = (end.getTime() - now) / 86_400_000;
  return days <= ENDING_NOTICE_DAYS && days > -1 ? end : null;
}

/**
 * The experiment bar: while an experiment is active, a labelled strip under the site header on every page, naming it, with Feedback and
 * Exit. It cannot be dismissed. Exit is a real button, first in the tab order (drawn last). Its own colours (the Labs night palette),
 * so it is never mistaken for a promotion banner. Its height is a token reserved in the first paint.
 *
 * @feature SHL-097 Reader experiments: the experiment bar
 */
export function ExperimentBar({ title, endsAt, now = Date.now(), failed, leaving, onExit, onFeedback, float, onExpand }: ExperimentBarProps) {
  const lang = useInterfaceLang();
  const he = lang === "hebrew";
  const end = endingDate(endsAt, now);
  const name = title ? (he ? title.he || title.en : title.en) : null;
  const label = he ? `ניסוי: ${name ?? ""}`.trim() : `Experiment: ${name ?? ""}`.trim();
  const dateText = end ? new Intl.DateTimeFormat(he ? "he-IL" : "en-US", { day: "numeric", month: "long", year: "numeric" }).format(end) : "";

  const bar = (floating: boolean) => (
    <section className={styles.bar} data-floating={floating ? "" : undefined} aria-label={he ? "ניסוי פעיל" : "Active experiment"} data-testid="experiment-bar">
      <button type="button" className={`${styles.button} ${styles.exit}`} onClick={onExit} disabled={leaving}>
        <InterfaceText en="Exit" he="יציאה" />
      </button>
      <span className={styles.flask} aria-hidden="true">
        <Icon name="flask" size={18} />
      </span>
      <p className={styles.text}>
        <span className={styles.title}>
          <InterfaceText en="Experiment:" he="ניסוי:" /> {name ? <bdi>{name}</bdi> : null}
        </span>
        {failed ? (
          <span className={styles.note} role="alert">
            <InterfaceText en="Something went wrong in this experiment" he="משהו השתבש בניסוי הזה" />
          </span>
        ) : end ? (
          <span className={styles.note}>
            <InterfaceText en={`Ends ${dateText}`} he={`יסתיים ב־${dateText}`} />
          </span>
        ) : null}
      </p>
      {onFeedback ? (
        <button type="button" className={styles.button} onClick={onFeedback}>
          <InterfaceText en="Feedback" he="משוב" />
        </button>
      ) : null}
    </section>
  );

  return (
    <div className={styles.slot} data-floating={float ? "" : undefined}>
      {/* in its place under the header: hidden from the tab order while a floating copy stands in for it */}
      <div className={styles.inPlace} inert={float ? true : undefined} aria-hidden={float ? true : undefined}>
        {bar(false)}
      </div>
      {float === "pill" ? (
        <button type="button" className={styles.pill} aria-expanded="false" onClick={onExpand} data-testid="experiment-pill">
          <span className={styles.flask} aria-hidden="true">
            <Icon name="flask" size={16} />
          </span>
          <span className={styles.pillText}>{label}</span>
        </button>
      ) : float === "bar" ? (
        bar(true)
      ) : null}
    </div>
  );
}
