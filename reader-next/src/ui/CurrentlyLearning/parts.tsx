import { forwardRef, useEffect, useState, type ButtonHTMLAttributes, type CSSProperties, type ReactNode } from "react";
import { withNext } from "~/lib/auth/utils";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { bookCategory, bookTitle, formatCount, formatDay, placeHref, placeInBook, type BookLookup, type RecentBook } from "~/lib/user/recent-books";
import { Icon } from "../Icon/Icon";
import { Button } from "../Button/Button";
import { InterfaceText } from "../InterfaceText/InterfaceText";
import { Link } from "../Link/Link";
import { categoryColor } from "../tokens/category-color";
import styles from "./CurrentlyLearning.module.css";

/**
 * The pieces the library home's Currently Learning section, the history icon's list, the history page's Texts rows and the prompts
 * are built from (the old static/js/currentlyLearning/parts.jsx).
 *
 * @feature USL-014 Currently learning: recent books
 */

/** Of a title cut short to make room for a long place (the phone home's one-line rows). */
const TITLE_CHARACTERS_KEPT = 8;

/** The analytics event a click sends: `nav_clicked` in the history icon's list, `section_clicked` on a page. */
export type ClickEvent = "section_clicked" | "nav_clicked";

export const cx = (...names: (string | false | null | undefined)[]): string => names.filter(Boolean).join(" ");

/** The day is in the reader's time zone, which the server does not know: it shows once the page is the browser's. */
function useMounted(): boolean {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  return mounted;
}

/** As select_content sends a book when it opens, so the two can be joined. */
export const bookTags = (item: RecentBook, lookup?: BookLookup, position?: number) => ({
  "data-anl-item_type": "book",
  "data-anl-item_id": item.book,
  "data-anl-content_type": lookup?.(item.book)?.primary_category || bookCategory(item, lookup),
  "data-anl-attributes": position ? JSON.stringify({ position }) : undefined,
});

export interface HistoryIconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  open: boolean;
  /** Where the icon is: the desktop site header's row of icons, the phone site header, or the phone reader bar. */
  place: "site" | "phone" | "bar";
  /** A prompt points at the icon: its circle shows. */
  active?: boolean;
}

/** The history icon as a button. */
export const HistoryIconButton = forwardRef<HTMLButtonElement, HistoryIconButtonProps>(function HistoryIconButton({ open, place, active, className, ...props }, ref) {
  const he = useInterfaceLang() === "hebrew";
  const label = he ? "בלימוד כעת" : "Currently Learning";
  return (
    <button
      type="button"
      ref={ref}
      className={cx(styles.clHeaderButton, place === "site" && styles.inSiteHeader, place === "bar" && styles.inReaderBar, open && styles.clOpen, active && styles.clActive, className)}
      aria-label={label}
      title={place === "site" ? label : undefined}
      aria-expanded={open}
      data-history-icon={place}
      data-anl-event={open ? undefined : "nav_clicked:click"}
      data-anl-nav_location="header"
      data-anl-item_type="menu"
      data-anl-item_id="history_menu"
      data-anl-element_type="icon"
      data-anl-element_value="history"
      {...props}
    >
      <Icon name="rotate-ccw-clock" size={place === "phone" ? "large" : "medium"} color="inherit" />
    </button>
  );
});

const Stripe = ({ color }: { color: string }) => <span className={styles.clStripe} style={{ background: color }} aria-hidden="true" />;

const Bilingual = ({ text }: { text: { en: string; he: string } }) => <InterfaceText en={text.en} he={text.he} />;

export interface RowProps {
  item: RecentBook;
  position: number;
  /** The phone home's one line, "{title} {place}": the rest is left to screen readers. */
  compact?: boolean;
  clickEvent?: ClickEvent;
  lookup?: BookLookup;
}

/** A text as one link: its title, then "Left off at {place} · {day}", and an arrow. */
export function CurrentlyLearningRow({ item, position, compact, clickEvent = "section_clicked", lookup }: RowProps) {
  const mounted = useMounted();
  const lang = useInterfaceLang();
  const title = bookTitle(item, lookup);
  const titleKept = Math.min((lang === "hebrew" ? title.he : title.en).length, TITLE_CHARACTERS_KEPT);
  return (
    <li className={styles.clRow} data-book={item.book} style={{ "--cl-title-kept": titleKept } as CSSProperties}>
      <Link className={styles.clRowLink} href={placeHref(item)} data-anl-event={`${clickEvent}:click`} data-anl-element_type="card" {...bookTags(item, lookup, position)}>
        <Stripe color={categoryColor(bookCategory(item, lookup))} />
        <span className={styles.clRowText}>
          <span className={styles.clTitle}>
            <Bilingual text={title} />
          </span>
          <span className={styles.clMeta}>
            <span className={styles.clPlace}>
              <span className={cx(styles.clPlaceLabel, compact && styles.srOnly)}>
                <InterfaceText en="Left off at" he="עצרת ב-" />{" "}
              </span>
              <Bilingual text={placeInBook(item, lookup)} />
            </span>
            <span className={cx(styles.clDay, compact && styles.srOnly)}>{mounted ? formatDay(item.time_stamp, lang) : " "}</span>
          </span>
        </span>
        <span className={styles.clRowArrow} aria-hidden="true">
          <Icon name="arrow-right" size="large" color="inherit" />
        </span>
      </Link>
    </li>
  );
}

/** A home card: the title, the place, the day and "Continue →", whose link covers the whole card. */
export function CurrentlyLearningCard({ item, position, lookup }: { item: RecentBook; position: number; lookup?: BookLookup }) {
  const mounted = useMounted();
  const lang = useInterfaceLang();
  const title = bookTitle(item, lookup);
  return (
    <li className={styles.clCard} data-book={item.book} style={{ borderTopColor: categoryColor(bookCategory(item, lookup)) }}>
      <h3 className={styles.clTitle}>
        <Bilingual text={title} />
      </h3>
      <p className={styles.clPlace}>
        <InterfaceText en="Left off at" he="עצרת ב-" /> <Bilingual text={placeInBook(item, lookup)} />
      </p>
      <p className={styles.clDay}>{mounted ? formatDay(item.time_stamp, lang) : " "}</p>
      <Link
        className={cx(styles.clRowLink, styles.clContinue)}
        href={placeHref(item)}
        aria-label={`${lang === "hebrew" ? "להמשיך ללמוד" : "Continue learning"}: ${lang === "hebrew" ? title.he : title.en}`}
        data-anl-event="section_clicked:click"
        data-anl-element_type="card"
        {...bookTags(item, lookup, position)}
      >
        <InterfaceText en="Continue" he="להמשיך" />
        <Icon name="arrow-right" color="inherit" />
      </Link>
    </li>
  );
}

const SAMPLE_ROWS = [
  { category: "Kabbalah", en: "Your next text", he: "הטקסט הבא שלך" },
  { category: "Talmud", en: "Another text", he: "טקסט נוסף" },
  { category: "Midrash", en: "And another", he: "ועוד אחד" },
];

/** Pale rows where texts will go, shaped like real ones, so an empty list reads as "your texts go here". */
export const SampleRows = ({ count = SAMPLE_ROWS.length }: { count?: number }) => (
  <ul className={cx(styles.clList, styles.clSamples)} aria-hidden="true">
    {SAMPLE_ROWS.slice(0, count).map(({ category, en, he }) => (
      <li key={en} className={cx(styles.clRow, styles.clSample)}>
        <span className={styles.clRowLink}>
          <Stripe color={categoryColor(category)} />
          <span className={styles.clRowText}>
            <span className={styles.clTitle}>
              <InterfaceText en={en} he={he} />
            </span>
            <span className={styles.clSamplePlace}>
              <InterfaceText en="Where you left off" he="איפה שעצרת" />
            </span>
          </span>
        </span>
      </li>
    ))}
  </ul>
);

/** The dashed placeholder for the next text. `columns`: how many of the home's card columns it fills. */
export function EmptySlot({ as: Tag = "div", className, columns }: { as?: "div" | "li"; className?: string; columns?: number }) {
  return (
    <Tag className={cx(styles.clEmptySlot, className)} style={columns ? ({ "--cl-columns": columns } as CSSProperties) : undefined}>
      <p className={styles.clEmptySlotText}>
        <InterfaceText en="What you learn next will appear here." he="כאן יופיע הטקסט הבא שלך." />
      </p>
    </Tag>
  );
}

/** `total`: left out while it is not known yet. */
export function AllHistoryLink({ total, clickEvent = "section_clicked" }: { total?: number; clickEvent?: ClickEvent }) {
  return (
    <Link className={styles.clAllHistory} href="/history" data-anl-event={`${clickEvent}:click`} data-anl-item_type="page" data-anl-item_id="history" data-anl-element_type="link" data-anl-element_value="all_history">
      {/* one run of text, so the underline runs unbroken through the count */}
      <span>
        <InterfaceText en="All history" he="כל ההיסטוריה" />
        {total !== undefined ? (
          <>
            {" "}
            <span className={styles.clCount}>({formatCount(total)})</span>
          </>
        ) : null}
      </span>
    </Link>
  );
}

/** When the reader's history cannot load. */
export const LoadError = ({ onRetry, clickEvent = "section_clicked" }: { onRetry: () => void; clickEvent?: ClickEvent }) => (
  <div className={styles.clLoadError} role="status">
    <p className={styles.clLoadErrorText}>
      <InterfaceText en="We couldn't load your history right now." he="לא הצלחנו לטעון את ההיסטוריה כרגע." />
    </p>
    <button type="button" className={styles.clTryAgain} onClick={onRetry} data-anl-event={`${clickEvent}:click`} data-anl-item_type="control" data-anl-item_id="try_again" data-anl-element_type="button">
      <InterfaceText en="Try again" he="לנסות שוב" />
    </button>
  </div>
);

export const Message = ({ children }: { children: ReactNode }) => <p className={styles.clMessage}>{children}</p>;

export const EmptyStateMessage = () => (
  <Message>
    <InterfaceText en="Texts you learn will appear here, with your place saved as you move through each one." he="כאן יופיעו הטקסטים שלך, יחד עם המקום שלך בכל אחד מהם." />
  </Message>
);

/** Reading history is off: a link to the account settings, where it is turned back on (a page of the old site). */
export const HistoryOffNote = ({ clickEvent = "section_clicked" }: { clickEvent?: ClickEvent }) => (
  <p className={cx(styles.clMessage, styles.clHistoryOff)}>
    <InterfaceText en="You turned off reading history in settings." he="כיבית את היסטוריית הקריאה בהגדרות." />{" "}
    <a href="/settings/account" data-anl-event={`${clickEvent}:click`} data-anl-item_type="page" data-anl-item_id="account_settings" data-anl-element_type="link" data-anl-element_value="turn_it_back_on">
      <InterfaceText en="Turn it back on" he="צריך להפעיל אותה מחדש" />
    </a>{" "}
    <InterfaceText en="to see the texts you're currently learning." he="כדי לראות את הטקסטים שלך." />
  </p>
);

/**
 * "Sign up or log in for free to save your spot in all your texts.": one link to sign-up, which links to log in too. Hebrew opens
 * with a lead-in before the link. `next`: the address to come back to.
 */
export function SignUpInvitation({ next }: { next: string }) {
  const he = useInterfaceLang() === "hebrew";
  return (
    <>
      {he ? "אפשר " : null}
      <Link className={styles.clSignUpLink} href={withNext("/register", next)} data-signup-source="currently_learning_home" data-anl-event="section_clicked:click" data-anl-item_type="page" data-anl-item_id="register" data-anl-element_type="link" data-anl-element_value="sign_up_or_log_in">
        <InterfaceText en="Sign up or log in" he="להירשם או להתחבר" />
      </Link>{" "}
      <InterfaceText en="for free to save your spot in all your texts." he="בחינם כדי לשמור את המקום שלך בכל הטקסטים שבספרייה." />
    </>
  );
}

/**
 * Sign up and Log in, both coming back to this page. The old site drew its round Google / Apple / email buttons here; this
 * client's sign-in is its own pages, as from the Library Assistant. `source`: where the links are, for the sign-up funnel.
 */
export function SignInLinks({ source, next, clickEvent }: { source: string; next: string; clickEvent: "nav_clicked" | "message_clicked" }) {
  const tags = (value: "sign_up" | "log_in") => ({ "data-signup-source": source, "data-anl-event": `${clickEvent}:click`, "data-anl-item_type": "page", "data-anl-item_id": value === "sign_up" ? "register" : "login", "data-anl-element_type": "button", "data-anl-element_value": value });
  return (
    <div className={styles.clPitchLinks}>
      <Button variant="primary" size="sm" href={withNext("/register", next)} {...tags("sign_up")}>
        <InterfaceText en="Sign up" he="להרשמה" />
      </Button>
      <Button variant="secondary" size="sm" href={withNext("/login", next)} {...tags("log_in")}>
        <InterfaceText en="Log in" he="התחברות" />
      </Button>
    </div>
  );
}

export const ShowMoreButton = ({ onClick, disabled }: { onClick: () => void; disabled?: boolean }) => (
  <div className={styles.clLoadMore}>
    <div data-anl-event="section_clicked:click" data-anl-item_type="control" data-anl-item_id="show_more" data-anl-element_type="button">
      <Button variant="primary" onClick={onClick} disabled={disabled} className={styles.clShowMore}>
        <InterfaceText en="Show more" he="הצג עוד" />
      </Button>
    </div>
  </div>
);
