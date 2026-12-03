import type { ReactNode } from "react";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import styles from "./ExperimentCard.module.css";

export interface ExperimentCardProps {
  title: { en: string; he: string };
  pitch: { en: string; he: string };
  ownerName?: string;
  /** Rank numeral, left out when absent (fewer than three live experiments, or a phase without a leaderboard). */
  rank?: number;
  /** Live within the last 14 days. */
  isNew?: boolean;
  /** "Active" when this browser is in it now. */
  active?: boolean;
  /** Why it cannot be entered, when it cannot (e.g. needs an account). */
  note?: ReactNode;
  /** The row's actions (Try or Exit; Vote in a later phase). */
  actions: ReactNode;
  /** Stats line (a later phase). */
  stats?: ReactNode;
}

/**
 * One experiment on the Experiments page: rank, name, a New chip, the pitch, who runs it, and its actions. An `<li>` for an `<ol>`.
 * Below the phone breakpoint it stacks, with full-width actions.
 *
 * @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
 */
export function ExperimentCard({ title, pitch, ownerName, rank, isNew, active, note, actions, stats }: ExperimentCardProps) {
  const he = useInterfaceLang() === "hebrew";
  const pick = (b: { en: string; he: string }) => (he ? b.he || b.en : b.en);
  return (
    <li className={styles.card} data-active={active ? "" : undefined}>
      {rank !== undefined ? (
        <span className={styles.rank} aria-hidden="true">
          {rank.toLocaleString(he ? "he-IL" : "en-US")}
        </span>
      ) : null}
      <div className={styles.body}>
        <h2 className={styles.name}>
          <bdi>{pick(title)}</bdi>
          {isNew ? (
            <span className={styles.chip}>
              <InterfaceText en="New" he="חדש" />
            </span>
          ) : null}
          {active ? (
            <span className={styles.chip} data-kind="active">
              <InterfaceText en="You are in it" he="אתם בניסוי" />
            </span>
          ) : null}
        </h2>
        {pick(pitch) ? <p className={styles.pitch}>{pick(pitch)}</p> : null}
        {ownerName ? (
          <p className={styles.owner}>
            <InterfaceText en="By " he="מאת " />
            <bdi>{ownerName}</bdi>
          </p>
        ) : null}
        {stats ? <p className={styles.stats}>{stats}</p> : null}
        {note ? <p className={styles.note}>{note}</p> : null}
      </div>
      <div className={styles.actions}>{actions}</div>
    </li>
  );
}
