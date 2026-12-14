import { useId, useState, type FormEvent, type ReactNode } from "react";
import { isCategory, type Catalog, type TocNode } from "~/lib/catalog/toc";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { refToUrl } from "~/lib/ref/url";
import { FilterRow, PanelSectionHeading } from "../ConnectionsPanel/FilterRow";
import { Icon } from "../Icon/Icon";
import { InterfaceText } from "../InterfaceText/InterfaceText";
import { LoadingState } from "../Feedback/Feedback";
import { categoryColor } from "../tokens/category-color";
import styles from "./CompareView.module.css";

export interface CompareViewProps {
  catalog: Catalog | undefined;
  /** The words in the search box, and typing in it (the owner looks up completions). */
  query: string;
  onQuery: (query: string) => void;
  /** Text completions for `query` (titles and refs), newest answer; undefined while none have come. */
  completions?: readonly string[];
  /** Enter in the box: the owner resolves the words to a ref or a book. */
  onSubmit: (query: string) => void;
  /** The book chosen (its table of contents shows), and choosing or leaving it. */
  book?: string;
  onBook: (title: string | undefined) => void;
  /** The chosen book's table of contents (the owner loads it). */
  bookToc?: ReactNode;
}

const visibleChildren = (nodes: readonly TocNode[] | undefined) => (nodes ?? []).filter((n) => isCategory(n) || (!n.hidden && !n.isCollection));

/**
 * Compare Text: find another text and open it in a panel beside this one (the old compare panel, ReaderApp.openComparePanel). A search
 * box for titles and refs, and the library to browse: categories, then books, then the book's table of contents. Choosing a place opens
 * it beside the text; this panel keeps its own.
 *
 * @feature CON-066 Compare Text
 */
export function CompareView({ catalog, query, onQuery, completions, onSubmit, book, onBook, bookToc }: CompareViewProps) {
  const hebrew = useInterfaceLang() === "hebrew";
  const inputId = useId();
  const listId = useId();
  // the categories walked into, from the top ("Tanakh", "Torah")
  const [path, setPath] = useState<string[]>([]);
  const label = hebrew ? "חיפוש" : "Search";
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (query.trim()) onSubmit(query.trim());
  };

  let nodes: readonly TocNode[] = catalog?.tree ?? [];
  for (const name of path) {
    const next = nodes.find((n) => isCategory(n) && n.category === name);
    nodes = next && isCategory(next) ? (next.contents ?? []) : [];
  }
  const top = path[0];
  const here = path.at(-1);
  const hereHe = (() => {
    let level: readonly TocNode[] = catalog?.tree ?? [];
    let he = "";
    for (const name of path) {
      const n = level.find((x) => isCategory(x) && x.category === name);
      if (!n || !isCategory(n)) break;
      he = n.heCategory;
      level = n.contents ?? [];
    }
    return he;
  })();

  const showSuggestions = query.trim().length > 0 && completions && completions.length > 0;

  return (
    <div className={styles.view}>
      <form role="search" className={styles.search} onSubmit={submit}>
        <button type="submit" className={styles.searchButton} aria-label={label}>
          <Icon name="search" size="18px" />
        </button>
        <input
          id={inputId}
          type="search"
          value={query}
          onChange={(e) => onQuery(e.target.value)}
          placeholder={label}
          aria-label={hebrew ? "חיפוש טקסט להשוואה" : "Search for a text to compare"}
          aria-controls={showSuggestions ? listId : undefined}
          autoComplete="off"
          dir="auto"
        />
      </form>

      {showSuggestions ? (
        <ul id={listId} className={styles.suggestions} aria-label={hebrew ? "הצעות" : "Suggestions"}>
          {completions.map((c) => (
            <li key={c}>
              <button type="button" className={styles.suggestion} dir="auto" onClick={() => onSubmit(c)}>
                {c}
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      {book ? (
        <section aria-label={book}>
          <button type="button" className={styles.back} onClick={() => onBook(undefined)}>
            <Icon name={hebrew ? "chevron-right" : "chevron-left"} size="1em" />
            <InterfaceText en={here ?? "Browse the Library"} he={hereHe || "עיון בספריה"} />
          </button>
          <PanelSectionHeading variant="title">{book}</PanelSectionHeading>
          {bookToc ?? <LoadingState />}
        </section>
      ) : !catalog ? (
        <LoadingState />
      ) : (
        <section aria-label={here ?? (hebrew ? "עיון בספריה" : "Browse the Library")}>
          {path.length ? (
            <button type="button" className={styles.back} onClick={() => setPath((p) => p.slice(0, -1))}>
              <Icon name={hebrew ? "chevron-right" : "chevron-left"} size="1em" />
              <InterfaceText en={path.length > 1 ? path.at(-2)! : "Browse the Library"} he={path.length > 1 ? "חזרה" : "עיון בספריה"} />
            </button>
          ) : null}
          <PanelSectionHeading>
            {here ? <InterfaceText en={here} he={hereHe || here} /> : <InterfaceText en="Browse the Library" he="עיון בספריה" />}
          </PanelSectionHeading>
          {visibleChildren(nodes).map((n) =>
            isCategory(n) ? (
              <FilterRow
                key={`c:${n.category}`}
                label={{ en: n.category, he: n.heCategory }}
                color={categoryColor(top ?? n.category)}
                href={`/texts/${[...path, n.category].map(encodeURIComponent).join("/")}`}
                onNavigate={() => setPath((p) => [...p, n.category])}
              />
            ) : (
              <FilterRow
                key={`b:${n.title}`}
                label={{ en: n.title, he: n.heTitle }}
                color={categoryColor(top ?? n.primary_category ?? n.categories[0] ?? "")}
                description={n.enShortDesc || n.heShortDesc ? { en: n.enShortDesc, he: n.heShortDesc } : undefined}
                href={`/${refToUrl(n.title)}`}
                onNavigate={() => onBook(n.title)}
              />
            ),
          )}
        </section>
      )}
    </div>
  );
}
