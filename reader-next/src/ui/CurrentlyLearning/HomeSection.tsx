import { useId, type CSSProperties } from "react";
import { listAttributes, type BookLookup, type RecentBooks } from "~/lib/user/recent-books";
import { InterfaceText } from "../InterfaceText/InterfaceText";
import { AllHistoryLink, CurrentlyLearningCard, CurrentlyLearningRow, EmptySlot, SignUpInvitation, cx } from "./parts";
import styles from "./CurrentlyLearning.module.css";

/** How many texts the home shows. */
export const HOMEPAGE_LIMIT = 3;

export interface HomeSectionProps {
  /** The reader's recent books (the first {@link HOMEPAGE_LIMIT} are shown). */
  books: RecentBooks;
  signedIn: boolean;
  /** Phones: a compact row per text on a tinted band; otherwise a card per text. */
  phone?: boolean;
  /** The address to come back to after signing up. */
  next: string;
  lookup?: BookLookup;
}

/**
 * The library home's "Currently Learning" section, above "Browse the Library": the reader's last texts (the old
 * static/js/currentlyLearning/HomeSection.jsx). Signed out: only the most recent text, and an invitation to sign up to keep the
 * rest. Nothing at all for a reader with no texts yet.
 *
 * @feature USL-014 Currently learning: recent books
 */
export function HomeSection({ books, signedIn, phone, next, lookup }: HomeSectionProps) {
  const headingId = useId();
  if (!books.items.length) return null;
  const items = books.items.slice(0, signedIn ? HOMEPAGE_LIMIT : 1);
  const columnsLeft = HOMEPAGE_LIMIT - items.length;
  return (
    <section
      className={cx(styles.currentlyLearning, styles.clHome, phone && styles.clHomePhone)}
      aria-labelledby={headingId}
      data-testid={phone ? "currently-learning-phone" : "currently-learning"}
      data-anl-event="section_viewed:scrollIntoView"
      data-anl-page_type="home"
      data-anl-section_name="currently_learning"
      data-anl-section_position="1"
      data-anl-attributes={listAttributes(items.length, books.total)}
    >
      <div className={styles.clHeader}>
        <h2 className={styles.clHeading} id={headingId}>
          <InterfaceText en="Currently Learning" he="בלימוד כעת" />
        </h2>
        {signedIn ? <AllHistoryLink total={books.total} /> : null}
      </div>
      {phone ? (
        <>
          <ul className={styles.clList}>
            {items.map((item, i) => (
              <CurrentlyLearningRow key={item.book} item={item} position={i + 1} compact lookup={lookup} />
            ))}
          </ul>
          {signedIn ? null : (
            <p className={styles.clSignUpLine}>
              <SignUpInvitation next={next} />
            </p>
          )}
        </>
      ) : (
        <ul className={styles.clCards}>
          {items.map((item, i) => (
            <CurrentlyLearningCard key={item.book} item={item} position={i + 1} lookup={lookup} />
          ))}
          {signedIn ? (
            columnsLeft > 0 ? <EmptySlot as="li" className={styles.clCard} columns={columnsLeft} /> : null
          ) : (
            <li className={cx(styles.clCard, styles.clSignUpSlot)} style={{ "--cl-columns": columnsLeft } as CSSProperties}>
              <p className={styles.clSignUpSlotTitle}>
                <InterfaceText en="Keep your place across the Library" he="לחזור לכל טקסט בדיוק במקום בו עצרת" />
              </p>
              <p className={styles.clSignUpSlotLine}>
                <SignUpInvitation next={next} />
              </p>
            </li>
          )}
        </ul>
      )}
    </section>
  );
}
