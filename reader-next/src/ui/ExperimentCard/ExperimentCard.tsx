import type { ReactNode } from "react";
import { Button } from "~/ui/Button/Button";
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
  /** The row's actions (Vote, Try or Exit). */
  actions: ReactNode;
  /** Stats line (ExperimentStats). */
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

const fmt = (n: number, he: boolean) => n.toLocaleString(he ? "he-IL" : "en-US");

export interface ExperimentStatsLineProps {
  tried: number | null;
  /** came back / tried, 0..1; null when hidden. */
  cameBackShare: number | null;
  votes: number | null;
  /** Staff only: feedback ratings up and down (shown whatever their size). */
  up?: number | null;
  down?: number | null;
  /** Say "New" when every count is hidden (default). False when the card already shows its New chip: the chip says it. */
  sayNew?: boolean;
}

const pct = (share: number, he: boolean) => `${Math.round(share * 100).toLocaleString(he ? "he-IL" : "en-US")}%`;

/**
 * "Tried by 1,200 · 25% came back · 56 votes", leaving out every count the server hid (below 10). When it hid them all (a new
 * experiment, few readers yet) the line says "New" in their place. Staff also see the up and down ratings.
 *
 * @feature SHL-099 Reader experiments: the leaderboard and votes
 */
export function ExperimentStatsLine({ tried, cameBackShare, votes, up, down, sayNew = true }: ExperimentStatsLineProps) {
  const parts: ReactNode[] = [];
  if (tried !== null) parts.push(<InterfaceText key="t" en={`Tried by ${fmt(tried, false)}`} he={`נוסה על ידי ${fmt(tried, true)}`} />);
  if (cameBackShare !== null) parts.push(<InterfaceText key="c" en={`${pct(cameBackShare, false)} came back`} he={`${pct(cameBackShare, true)} חזרו`} />);
  if (votes !== null) parts.push(<InterfaceText key="v" en={`${fmt(votes, false)} votes`} he={`${fmt(votes, true)} הצבעות`} />);
  if (!parts.length && sayNew) parts.push(<InterfaceText key="n" en="New" he="חדש" />);
  if (up != null || down != null)
    parts.push(
      <span key="s" data-testid="experiment-staff-ratings">
        <InterfaceText en={`Staff: ${fmt(up ?? 0, false)} up, ${fmt(down ?? 0, false)} down`} he={`לצוות: ${fmt(up ?? 0, true)} בעד, ${fmt(down ?? 0, true)} נגד`} />
      </span>,
    );
  if (!parts.length) return null;
  return (
    <span data-testid="experiment-stats">
      {parts.flatMap((p, i) =>
        i
          ? [
              <span key={`s${i}`} aria-hidden="true">
                {" · "}
              </span>,
              p,
            ]
          : [p],
      )}
    </span>
  );
}

export interface VoteButtonProps {
  voted: boolean;
  /** The public count, or null when hidden (below 10). */
  count: number | null;
  pending?: boolean;
  disabled?: boolean;
  /** Why it is disabled (e.g. "Try it to vote"), said beside it. */
  hint?: ReactNode;
  onToggle: () => void;
}

/**
 * Vote on an experiment: a toggle (`aria-pressed`) whose label carries the count. Disabled while the request is pending; there is no
 * optimistic count (the page refetches the catalogue after a vote).
 *
 * @feature SHL-099 Reader experiments: the leaderboard and votes
 */
export function VoteButton({ voted, count, pending, disabled, hint, onToggle }: VoteButtonProps) {
  const he = useInterfaceLang() === "hebrew";
  const n = count === null ? "" : ` (${fmt(count, he)})`;
  return (
    <>
      <Button variant="secondary" className={styles.vote} aria-pressed={voted} disabled={pending || disabled} loading={pending} onClick={onToggle} data-testid="experiment-vote">
        <InterfaceText en={`${voted ? "Voted" : "Vote"}${n}`} he={`${voted ? "הצבעתם" : "הצבעה"}${n}`} />
      </Button>
      {hint ? <span className={styles.hint}>{hint}</span> : null}
    </>
  );
}
