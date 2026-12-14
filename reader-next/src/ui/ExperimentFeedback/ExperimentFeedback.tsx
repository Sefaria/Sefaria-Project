import { useId, useState, type FormEvent } from "react";
import { Button } from "~/ui/Button/Button";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import styles from "./ExperimentFeedback.module.css";

export type ExperimentRating = 1 | -1 | null;

export interface ExperimentFeedbackProps {
  /** "feedback": a comment from the bar; "exit": the exit prompt (a rating, an optional comment, and Exit without either). */
  mode: "feedback" | "exit";
  /** The experiment's title in the interface language. */
  title: string;
  sending?: boolean;
  /** An error from the last send (the form keeps what was typed). */
  error?: boolean;
  /** Feedback sent (mode "feedback"): the thank-you line. */
  sent?: boolean;
  maxLength?: number;
  onSubmit: (v: { rating: ExperimentRating; text: string }) => void;
  /** Exit prompt: leave without answering. */
  onSkip?: () => void;
  onCancel: () => void;
}

/**
 * The experiment's feedback form, and the exit prompt (a thumbs up or down, an optional comment). Used inside a Modal.
 *
 * @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
 */
export function ExperimentFeedback({ mode, title, sending, error, sent, maxLength = 2000, onSubmit, onSkip, onCancel }: ExperimentFeedbackProps) {
  const he = useInterfaceLang() === "hebrew";
  const ids = { text: useId(), heading: useId() };
  const [rating, setRating] = useState<ExperimentRating>(null);
  const [text, setText] = useState("");
  const exit = mode === "exit";
  if (sent) {
    return (
      <div className={styles.form} dir={he ? "rtl" : "ltr"} data-testid="experiment-feedback-sent">
        <p role="status" className={styles.sent}>
          <InterfaceText en="Thank you. The team behind this experiment reads every note." he="תודה. הצוות שמאחורי הניסוי קורא כל הערה." />
        </p>
        <div className={styles.actions}>
          <Button variant="primary" onClick={onCancel}>
            <InterfaceText en="Close" he="סגירה" />
          </Button>
        </div>
      </div>
    );
  }
  const empty = !text.trim() && rating === null;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (exit ? empty : !text.trim()) return;
    onSubmit({ rating, text: text.trim() });
  };
  return (
    <form className={styles.form} onSubmit={submit} aria-labelledby={ids.heading} dir={he ? "rtl" : "ltr"} data-testid={exit ? "experiment-exit-prompt" : "experiment-feedback"}>
      <h2 id={ids.heading} className={styles.title}>
        {exit ? <InterfaceText en="Before you go: how was it?" he="לפני שאתם יוצאים: איך היה?" /> : <InterfaceText en="Feedback on this experiment" he="משוב על הניסוי" />}
        <span className={styles.name}>
          <bdi>{title}</bdi>
        </span>
      </h2>
      {exit ? (
        <div className={styles.rating} role="group" aria-label={he ? "דירוג" : "Rating"}>
          <button type="button" className={styles.thumb} aria-pressed={rating === 1} onClick={() => setRating(rating === 1 ? null : 1)}>
            <span aria-hidden="true">👍</span> <InterfaceText en="Liked it" he="אהבתי" />
          </button>
          <button type="button" className={styles.thumb} aria-pressed={rating === -1} onClick={() => setRating(rating === -1 ? null : -1)}>
            <span aria-hidden="true">👎</span> <InterfaceText en="Not for me" he="לא בשבילי" />
          </button>
        </div>
      ) : null}
      <label htmlFor={ids.text} className={styles.label}>
        {exit ? <InterfaceText en="Anything to add? (optional)" he="משהו להוסיף? (לא חובה)" /> : <InterfaceText en="What worked, what did not?" he="מה עבד ומה לא?" />}
      </label>
      <textarea id={ids.text} className={styles.text} value={text} maxLength={maxLength} rows={4} onChange={(e) => setText(e.target.value)} />
      <p className={styles.note}>
        <InterfaceText en="Please do not include personal details." he="נא לא לכלול פרטים אישיים." />
      </p>
      {error ? (
        <p role="alert" className={styles.error}>
          <InterfaceText en="It could not be sent. Please try again." he="לא ניתן היה לשלוח. נסו שוב." />
        </p>
      ) : null}
      <div className={styles.actions}>
        <Button type="submit" variant="primary" loading={sending} disabled={exit ? empty : !text.trim()}>
          {exit ? <InterfaceText en="Send and exit" he="שליחה ויציאה" /> : <InterfaceText en="Send" he="שליחה" />}
        </Button>
        {exit ? (
          <Button variant="secondary" onClick={onSkip} disabled={sending}>
            <InterfaceText en="Exit without answering" he="יציאה בלי לענות" />
          </Button>
        ) : null}
        <Button variant="secondary" onClick={onCancel} disabled={sending}>
          {exit ? <InterfaceText en="Stay in the experiment" he="להישאר בניסוי" /> : <InterfaceText en="Cancel" he="ביטול" />}
        </Button>
      </div>
    </form>
  );
}
