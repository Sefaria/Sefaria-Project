/**
 * The confirmation sheet before entering an experiment: what it does, what it stores, and that it may change or disappear. A link
 * never enters an experiment without it. Signed out, an experiment that saves offers sign-in instead of Start (returning to the same
 * address, `exp` included).
 *
 * @feature SHL-095 Reader experiments: active experiment and try-link
 */
import { Modal } from "~/ui/Modal/Modal";
import { Button } from "~/ui/Button/Button";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import type { Experiment } from "~/lib/experiments/catalogue";
import styles from "./experiments.module.css";

export interface ConfirmSheetProps {
  experiment: Experiment;
  /** Signed out and the experiment needs an account: the sheet offers sign-in. */
  needsSignIn: boolean;
  /** Another experiment is active and will be replaced. */
  replacing?: { en: string; he: string } | null;
  starting?: boolean;
  onStart: () => void;
  onSignIn: () => void;
  onCancel: () => void;
}

export function ConfirmSheet({ experiment: e, needsSignIn, replacing, starting, onStart, onSignIn, onCancel }: ConfirmSheetProps) {
  const he = useInterfaceLang() === "hebrew";
  const pick = (b: { en: string; he: string }) => (he ? b.he || b.en : b.en);
  const title = pick(e.title);
  const notice = pick(e.dataNotice);
  return (
    <Modal open onClose={onCancel} label={he ? `ניסוי: ${title}` : `Experiment: ${title}`}>
      <div className={styles.sheet} data-testid="experiment-confirm">
        <h2 className={styles.sheetTitle}>
          <InterfaceText en="Try an experiment" he="נסו ניסוי" />: <bdi>{title}</bdi>
        </h2>
        {pick(e.description) ? <p className={styles.sheetText}>{pick(e.description)}</p> : null}
        <p className={styles.sheetText}>
          <strong>
            <InterfaceText en="What it stores: " he="מה נשמר: " />
          </strong>
          {notice || <InterfaceText en="Nothing." he="דבר." />}
        </p>
        <ul className={styles.promises}>
          <li><InterfaceText en="An experiment cannot change or delete your sheets, notes or saved texts." he="ניסוי אינו יכול לשנות או למחוק את דפי המקורות, ההערות או הטקסטים השמורים שלכם." /></li>
          <li><InterfaceText en="Anything you create inside it may be deleted when it ends. You will see a notice at least 14 days before." he="כל מה שתיצרו בתוכו עשוי להימחק כשיסתיים. הודעה תופיע לפחות 14 יום מראש." /></li>
          <li><InterfaceText en="You can exit at any time, and your reader goes back to how it was." he="אפשר לצאת בכל עת, והקורא יחזור להיות כפי שהיה." /></li>
          <li><InterfaceText en="Experiments are unfinished. They may be wrong, slow or break." he="ניסויים אינם גמורים. הם עלולים לטעות, להיות איטיים או להישבר." /></li>
        </ul>
        {replacing ? (
          <p className={styles.sheetText}>
            <InterfaceText en={`This replaces the experiment you are in now (${replacing.en}).`} he={`הניסוי הזה יחליף את הניסוי שבו אתם נמצאים כעת (${replacing.he || replacing.en}).`} />
          </p>
        ) : null}
        <div className={styles.actions}>
          {needsSignIn ? (
            <Button variant="primary" onClick={onSignIn}>
              <InterfaceText en="Sign in to start" he="התחברו כדי להתחיל" />
            </Button>
          ) : (
            <Button variant="primary" onClick={onStart} loading={starting}>
              <InterfaceText en="Start" he="התחלה" />
            </Button>
          )}
          <Button variant="secondary" onClick={onCancel}>
            <InterfaceText en="Cancel" he="ביטול" />
          </Button>
        </div>
      </div>
    </Modal>
  );
}

/** A short notice with one button (an invalid or unavailable try-link, an experiment that has ended). */
export function ExperimentNotice({ en, he: heText, onClose }: { en: string; he: string; onClose: () => void }) {
  const he = useInterfaceLang() === "hebrew";
  return (
    <Modal open onClose={onClose} label={he ? "ניסויים" : "Experiments"}>
      <div className={styles.sheet} role="status" data-testid="experiment-notice">
        <p className={styles.sheetText}>
          <InterfaceText en={en} he={heText} />
        </p>
        <div className={styles.actions}>
          <Button variant="primary" onClick={onClose}>
            <InterfaceText en="OK" he="אישור" />
          </Button>
        </div>
      </div>
    </Modal>
  );
}
