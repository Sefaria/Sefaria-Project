import { useInfiniteQuery, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { tocQueryOptions } from "~/lib/catalog/toc";
import { filterLinks, linksForRefs, makeIndexLookup, sortLinks, withoutEssays, type RelatedLink } from "~/lib/connections/links";
import { linksQueryOptions } from "~/lib/connections/queries";
import { filterParams, linkCountsQueryOptions, linkListQueryOptions, representativeLinks, refOfSelection, selectionScope, summaryForSelection, type LinkWithText } from "~/lib/connections/tm-links";
import { linksOnTextModel } from "~/lib/connections/tm-links";
import { privateSheetsQueryOptions, resourceCounts, resourcesQueryOptions, sectionSheetsQueryOptions, sheetsAskedApart, withSheets } from "~/lib/connections/related";
import { refToUrl } from "~/lib/ref/url";
import { forgetBeforeEditor, invalidateAfterWrite } from "~/lib/cache/invalidate";
import { categoryView, essaysFor, linkSummary, topLevelSummary } from "~/lib/connections/summary";
import { categoryLabel } from "~/lib/connections/terms";
import type { ConnectionsView } from "~/lib/connections/url";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import type { ReaderSettings } from "~/lib/reader/settings";
import { vocalizationMode } from "~/lib/reader/settings";
import type { Segment, TextPassage } from "~/lib/text/model";
import { segmentsInRef, loadRefFor } from "~/lib/text/segments-in-ref";
import { textQueryOptions } from "~/lib/text/queries";
import { CategoryView } from "~/ui/ConnectionsPanel/CategoryView";
import { ConnectionsPanel, ResourcesTitle } from "~/ui/ConnectionsPanel/ConnectionsPanel";
import { ResourcesView } from "~/ui/ConnectionsPanel/ResourcesView";
import { TextList, type LinkedTextItem } from "~/ui/ConnectionsPanel/TextList";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import { categoryColor } from "~/ui/tokens/category-color";
import { EmptyState, LoadingState } from "~/ui/Feedback/Feedback";
import { PartLoad, ViewLoad } from "./LoadStatus";
import { TranslationsView } from "~/ui/TranslationsView/TranslationsView";
import { allTranslationsQueryOptions, bucketLanguage, bucketTranslations, currentFirst, languageName, orderLanguages, parseVersionKey, type TranslationVersion } from "~/lib/versions/translations";
import { TranslationOpenView } from "~/ui/TranslationsView/TranslationOpenView";
import { AboutView } from "~/ui/AboutView/AboutView";
import { entriesForCategories, lexiconQueryOptions, shouldActivateLookup } from "~/lib/lexicon/lookup";
import { useDictionarySearch } from "../shared/useDictionarySearch";
import { DictionarySearch } from "~/ui/DictionarySearch/DictionarySearch";
import { LexiconView } from "~/ui/LexiconView/LexiconView";
import { gtagEvent, readerAnalytics, uaEvent } from "~/lib/analytics";
import { useViewer } from "~/features/auth/viewer";
import { deleteNote, notesQuery, refsForSave, saveNote } from "~/lib/user/notes";
import { syncHistory } from "~/lib/user/history";
import { NotesView } from "~/ui/NotesView/NotesView";
import { AddToSheetView } from "~/ui/AddToSheetView/AddToSheetView";
import { addConnection, addToSheet, deleteConnection, createSheet, sourcesFor, userSheetsQuery, type SheetVersion } from "~/lib/user/sheets";
import { AddConnectionView } from "~/ui/AddConnectionView/AddConnectionView";
import { VOICES } from "~/lib/shell/links";
import { NamedEntityView } from "~/ui/NamedEntityView/NamedEntityView";
import { entityQueryOptions, entitySourceNote } from "~/lib/connections/entity";
import { localizedRef, topicsForRefs } from "~/lib/connections/topics";
import { TopicsView } from "~/ui/TopicsView/TopicsView";
import { TopicSearch } from "~/ui/TopicsView/TopicSearch";
import { addLinkToResources, addRefTopicLink, CREATE_NEW_TOPIC, selectionRange, topicSuggestions } from "~/lib/user/topic-links";
import { createTopic, parentTopicOptions } from "~/lib/topics/topic-editor";
import { topicTocTreeQueryOptions } from "~/lib/topics/topic-toc";
import { TopicCreateForm } from "~/ui/TopicsView/TopicCreateForm";
import { nameQueryOptions } from "~/lib/search/autocomplete";
import { manuscriptsForRefs, mediaForRefs } from "~/lib/connections/media";
import { mergePages, sitesOf, sortPages, webPagesQueryOptions } from "~/lib/connections/webpages";
import { WebPagesView } from "~/ui/WebPagesView/WebPagesView";
import { findingsForRefs, findingsQueryOptions, groupByMethod } from "~/lib/connections/findings";
import { FindingsView } from "~/ui/FindingsView/FindingsView";
import { assetsApiOrigin, assetsForRefs, assetsQueryOptions, type PassageAsset } from "~/lib/connections/assets";
import { AssetsView } from "~/ui/AssetsView/AssetsView";
import { useLab } from "~/features/reader-state/labs";
import { ManuscriptsView } from "~/ui/ManuscriptsView/ManuscriptsView";
import { TorahReadingsView } from "~/ui/TorahReadingsView/TorahReadingsView";
import { indexDetailsQueryOptions } from "~/lib/catalog/index-details";
import { contentDraft, lexiconEntryQueryOptions, lexiconIdentity, lexiconNameOf, renameLexiconHeadword, saveLexiconContent } from "~/lib/lexicon/admin";
import { LexiconContentEdit, LexiconHeadwordEdit } from "~/ui/LexiconEditView/LexiconEditView";
import { tocStructures, type TocIndexRecord } from "~/lib/toc/model";
import { TocView } from "~/ui/TocView/TocView";
import { mergeTextResultsVersions, searchPathQueryOptions, textSearchQueryOptions, type SearchHit } from "~/lib/search/text-search";
import { versionApiToParam } from "~/lib/workspace/url";
import { SidebarSearch } from "~/ui/SidebarSearch/SidebarSearch";
import { AutocorrectBanner } from "~/ui/SearchPage/SearchPage";
import { autocorrectQueryOptions, decideAutocorrect, NO_AUTOCORRECT } from "~/lib/search/autocorrect";
import { useLocation } from "@tanstack/react-router";
import { useLibraryHref } from "~/lib/routing/library-href";
import { useSidebarScroll } from "./use-sidebar-scroll";
import { GDocAdvert } from "~/ui/AddToSheetView/GDocAdvert";

import { IMAGE_NOT_SUPPORTED, anyFullImage, refsHaveImage } from "~/lib/text/sheet-source";
import { currVersionsOf, sendFeedback } from "~/lib/feedback/feedback";
import { ShareView } from "~/ui/ShareView/ShareView";
import type { SignUpKind } from "~/lib/auth/signup-content";
import { SignUpModal } from "~/ui/SignUpModal/SignUpModal";
import { AdvancedToolsView } from "~/ui/AdvancedToolsView/AdvancedToolsView";
import { FeedbackView } from "~/ui/FeedbackView/FeedbackView";
import { aboutVersions, versionSectionOrder } from "~/lib/versions/about";
import { bookVersionsQueryOptions, versionsQueryOptions } from "~/lib/versions/book-versions";
import type { VersionMeta } from "~/lib/text/model";
import { SITE_ORIGIN } from "~/lib/config";
import { withoutCtx } from "~/lib/reader/ctx";

export interface ConnectionsPaneProps {
  view: ConnectionsView;
  /** The address of each sidebar view (the owning panel decides; docs/WORKSPACE.md). */
  hrefFor: (view: ConnectionsView) => string;
  /** The section containing the selection and the segments selected within it. */
  sectionRef: string;
  section: TextPassage | undefined;
  selectedRefs: string[];
  baseCategory: string | undefined;
  settings: ReaderSettings;
  /** Titles of the versions on screen, for essays that apply to one translation. */
  shownVersions: Record<string, string | undefined>;
  /** Follow a sidebar view link. */
  onNavigate: (href: string) => void;
  /** Open a connected text (in the owning panel, CON-033). */
  onOpenText: (ref: string) => void;
  /** Open an interactive page beside this text, linked to it (CON-075). */
  onOpenAsset?: (asset: PassageAsset) => void;
  /** The panel with a translation chosen (a real link), and choosing it / opening the passage in it. */
  translationHref: (v: TranslationVersion) => string;
  /** The sidebar previewing a translation (a link on each preview), and the version it now previews (`vside`). */
  translationPreviewHref: (v: TranslationVersion) => string;
  versionFilter?: string;
  /** The About box's version actions: choose a source version, preview a version in the sidebar. */
  selectSourceHref: (v: VersionMeta) => string;
  onSelectSource: (v: VersionMeta) => void;
  versionOpenHref: (v: VersionMeta) => string;
  /** Title of the source version the URL names (`vhe`), if any. */
  currentSourceTitle?: string;
  /** A name clicked in the text (`namedEntity`): the Lexicon view then shows who or what it is. */
  entity?: { slug: string; text: string };
  /** The words a Lexicon view looks up (`lookup`), and opening a text from it (a citation, a dictionary entry). */
  lookupWords?: string;
  onOpenRef: (ref: string) => void;
  /** Send the owning panel to a place, leaving the sidebar as it is (table of contents links). */
  onGoToRef: (ref: string) => void;
  /** The versions the panel shows ("<language>|<title>"), reported with feedback. */
  versions?: { primary?: string; translation?: string };
  /** Search in this text (`sbsq`): the query run, running a new one, and opening a hit. */
  searchQuery?: string;
  onSearchQuery: (query: string) => void;
  onOpenSearchHit: (hit: SearchHit) => void;
  onSelectTranslation: (v: TranslationVersion) => void;
  onOpenTranslation: (v: TranslationVersion) => void;
  /** A source version's Open Text: a new panel in that version (as a translation's). */
  onOpenSource?: (v: VersionMeta) => void;
  /** The Tools list's "Save to Favorites" on a phone: the panel's own Save state and action (USL-011), for what is selected. */
  save?: { saved: boolean; onToggle: () => void };
  /** The texts open in every panel (each panel's chosen verse or section), for Add Connection (the old allOpenRefs). */
  allOpenRefs?: string[];
  onClose: () => void;
  /** The sidebar's own language (`lang2`) and changing it (the aleph / ayin button in its header). */
  lang?: "en" | "he";
  onLang?: (lang: "en" | "he") => void;
}

/**
 * The About box's current versions: the ones the text shows (the old AboutBox's currObjectVersions). The source version the
 * text shows leads in Hebrew and bilingual, named or not; English text shows no source version and Hebrew text no translation
 * (VERIFIED on sefaria.org 2026-11-10, Genesis 1:1 with=About: lang=bi "Current Version: Miqra according to the Masorah" then
 * "Current Translation"; lang=en the translation only; lang=he the version only).
 */
function aboutCurrent(language: ReaderSettings["language"], section: Pick<TextPassage, "primaryVersion" | "translationVersion"> | undefined, namedSource?: string) {
  return {
    translationTitle: language === "hebrew" ? undefined : section?.translationVersion?.versionTitle,
    sourceTitle: language === "english" ? undefined : (namedSource ?? section?.primaryVersion?.versionTitle),
  };
}

/** What the sidebar names when it is slow or failed. */
const CONNECTIONS = { en: "connections", he: "קשרים" };
const RESOURCES = { en: "sheets, topics and other resources", he: "דפי מקורות, נושאים ומשאבים נוספים" };

/** In the sidebar one language shows at a time: bilingual follows the interface language. */
function sidebarLanguage(language: ReaderSettings["language"], interfaceLang: "english" | "hebrew"): "hebrew" | "english" {
  return language === "bilingual" ? interfaceLang : language;
}

const partsOf = (segs: Segment[], side: "primary" | "translation") => segs.map((s) => s[side]).filter((h): h is string => Boolean(h));

/**
 * The resources sidebar for the selected verse(s). Loads the section's links (once; cached), the catalog,
 * and — for the connected-texts view — the text of each link, grouped by containing section so all of
 * Rashi's comments on a verse arrive in one request.
 *
 * @feature CON-012 @feature CON-019 @feature CON-025 @feature CON-030 @feature CON-032 @feature CON-071 @feature CON-073
 */
function ConnectionsPaneInner(props: ConnectionsPaneProps & { onSignUp: (kind: SignUpKind) => void; recentFilters: readonly string[]; onRecentChip: () => void }) {
  const { view, hrefFor, sectionRef, selectedRefs, settings, onNavigate, onOpenText, onClose } = props;
  // signed in: the reader's notes on the selection (the Notes tool and its count in Tools)
  const viewer = useViewer();
  const uid = viewer?.id ?? null;
  const notesRefs = selectedRefs.length ? selectedRefs : [sectionRef];
  const notesQ = useQuery(notesQuery(uid, notesRefs));
  const qcNotes = useQueryClient();
  const interfaceLang = useInterfaceLang();
  // topic pages are this client's (absolute only on a host that does not serve them)
  const libHref = useLibraryHref();
  const topicHref = (slug: string) => libHref(`/topics/${slug}`);
  const hebrew = interfaceLang === "hebrew";
  const catalogQ = useQuery(tocQueryOptions());
  // With the text model's APIs on (tm): the section's link counts instead of all its links; "the section's links" is then one link
  // per book and the essays, which is all this component reads of them besides counting and listing (tm-links.ts).
  const tm = linksOnTextModel();
  const rowsQ = useQuery({ ...linksQueryOptions(sectionRef), enabled: !tm });
  const countsQ = useQuery({ ...linkCountsQueryOptions(sectionRef), enabled: tm });
  const linksQ = tm ? countsQ : rowsQ;
  const catalog = catalogQ.data;
  const tmCounts = tm ? countsQ.data : undefined;
  const sectionLinks = useMemo(() => (tm ? (tmCounts ? representativeLinks(tmCounts) : undefined) : rowsQ.data), [tm, tmCounts, rowsQ.data]);
  // a connected text's "Add to Sheet" (the old connectionRefs): the sheet picker for that text, until Back or another view
  const [sheetItem, setSheetItem] = useState<LinkedTextItem | null>(null);
  const viewKey = JSON.stringify(view);
  useEffect(() => setSheetItem(null), [viewKey]);
  // Translation Open's Add to Sheet (VER-013), until the view changes
  const [translationSheet, setTranslationSheet] = useState(false);
  useEffect(() => setTranslationSheet(false), [viewKey, props.versionFilter]);

  const selected = useMemo(() => (sectionLinks ? linksForRefs(sectionLinks, selectedRefs) : []), [sectionLinks, selectedRefs]);
  const lookup = useMemo(() => makeIndexLookup(catalog, sectionLinks ?? []), [catalog, sectionLinks]);

  // the sidebar's own language (`lang2`, the toggle in its header) wins; else the text's setting (never both at once, SHL-014)
  const language = props.lang ? (props.lang === "he" ? "hebrew" : "english") : sidebarLanguage(settings.language, interfaceLang);
  const shownLang = language === "hebrew" ? "he" : "en";

  const narrower = props.section ? selectedRefs.length < props.section.segments.length : true;
  // books are ordered by the sidebar's language, not the interface's (ConnectionsSummary's contentLang sort; VERIFIED
  // on sefaria.org: lang2=he lists Boaz right after Yachin, then the Hebrew alphabet)
  const sidebarHebrew = language === "hebrew";
  // tm: several verses selected (not the whole section) are counted by the server for their range: a link on a range of verses is one
  const tmRange = tmCounts && selectionScope(tmCounts, selectedRefs).kind === "range" ? refOfSelection(tmCounts, selectedRefs, sectionRef) : undefined;
  const tmRangeQ = useQuery({ ...linkCountsQueryOptions(tmRange ?? sectionRef), enabled: !!tmRange });
  const tmRangeCounts = tmRange ? tmRangeQ.data : undefined;
  const summary = useMemo(
    () =>
      tm
        ? tmCounts
          ? summaryForSelection(tmCounts, selectedRefs, { catalog, baseCategory: props.baseCategory, narrowerThanSection: narrower, hebrew: sidebarHebrew }, tmRangeCounts)
          : []
        : linkSummary(selected, { catalog, baseCategory: props.baseCategory, sectionLinks, narrowerThanSection: narrower, hebrew: sidebarHebrew }),
    [tm, tmCounts, tmRangeCounts, selectedRefs, selected, catalog, props.baseCategory, sectionLinks, narrower, sidebarHebrew],
  );

  const link = hrefFor;
  const resourcesHref = link({ view: "resources" });

  // Connected texts: filter, sort, then load each link's containing section.
  const filter = view.view === "texts" ? view.filter : undefined;
  const rowLinks = useMemo(() => {
    if (!filter || tm) return [] as RelatedLink[];
    const filtered = filterLinks(filter.endsWith("|Essay") ? selected : withoutEssays(selected), [filter], lookup);
    // in the sidebar's language, as the books (the old TextList sorts by its contentLang: VERIFIED on sefaria.org.il 2026-11-10,
    // Genesis 1:1 with=Commentary: lang2=en starts "Abarbanel on Torah", lang2=he "Avi Ezer")
    return sortLinks(filtered, sidebarHebrew);
  }, [filter, tm, selected, lookup, sidebarHebrew]);

  // Each link's text needs its whole section: load them a page at a time, the next page as the list nears its end
  // (Genesis 1:1's commentary list started 235 section requests at once, and showed nothing until the last one came back)
  // back to the first page only when the list itself changes (another filter, verse or language) — not when a re-render merely
  // rebuilds the same list, which would shrink it under the reader
  const listKey = `${filter ?? ""}|${selectedRefs.join(",")}|${sidebarHebrew}`;
  const [page, setPage] = useState({ key: listKey, shown: LINKED_TEXTS_PAGE });
  const shown = page.key === listKey ? page.shown : LINKED_TEXTS_PAGE;
  const showMore = () => setPage({ key: listKey, shown: shown + LINKED_TEXTS_PAGE });
  // tm: the list comes from the server filtered, sorted and with its text, a page per request (`/api/tm/links/<selection>?name=…&text=1`)
  const tmListRef = tmCounts ? refOfSelection(tmCounts, selectedRefs, sectionRef) : sectionRef;
  const tmFilter = useMemo(() => (tm && filter && tmCounts ? filterParams(filter, lookup) : undefined), [tm, filter, tmCounts, lookup]);
  const tmPages = useQueries({
    queries: tmFilter
      ? Array.from({ length: Math.ceil(shown / LINKED_TEXTS_PAGE) }, (_, i) =>
          linkListQueryOptions({ ref: tmListRef, ...tmFilter, hebrew: sidebarHebrew, offset: i * LINKED_TEXTS_PAGE, limit: LINKED_TEXTS_PAGE, text: true }),
        )
      : [],
  });
  const tmPagesKey = tmPages.map((q) => q.dataUpdatedAt).join(",");
  // eslint-disable-next-line react-hooks/exhaustive-deps -- tmPagesKey is tmPages' content (each page's dataUpdatedAt); the array itself is new each render
  const tmListLinks = useMemo(() => tmPages.flatMap((q) => q.data?.links ?? []), [tmPagesKey]);
  const listLinks: readonly LinkWithText[] | readonly RelatedLink[] = tm ? tmListLinks : rowLinks;
  const listTotal = tm ? (tmPages[0]?.data?.total ?? 0) : rowLinks.length;
  const shownLinks: readonly (RelatedLink & Partial<Pick<LinkWithText, "text">>)[] = useMemo(() => listLinks.slice(0, shown), [listLinks, shown]);
  // the text of each linked passage: its whole section from the text API (tm: only for a link whose text the list did not carry)
  const sectionRefsToLoad = useMemo(() => [...new Set(shownLinks.filter((l) => !tm || l.text === null).map((l) => loadRefFor(l.sourceRef)))], [shownLinks, tm]);
  const passages = useQueries({ queries: sectionRefsToLoad.map((r) => textQueryOptions(r, {})) });
  const passageByRef = new Map(sectionRefsToLoad.map((r, i) => [r, passages[i]?.data] as const));
  // the list waits for its first page only; later items show their own "Loading…"
  const firstPage = new Set(shownLinks.slice(0, LINKED_TEXTS_PAGE).map((l) => loadRefFor(l.sourceRef)));
  const waiting = (filter !== undefined && listLinks.length > 0 && sectionRefsToLoad.some((r, i) => firstPage.has(r) && passages[i]?.isPending)) || (!!tmFilter && !!tmPages[0]?.isPending);

  const items: LinkedTextItem[] = shownLinks.map((l) => {
    if (l.text) {
      const side = (s: NonNullable<LinkWithText["text"]>["primary"]) => (s && s.parts.length ? { html: s.parts.join(" "), parts: s.parts, lang: s.lang, dir: s.dir } : undefined);
      return {
        id: l._id,
        sourceRef: l.sourceRef,
        sourceHeRef: l.sourceHeRef,
        href: `/${refToUrl(l.sourceRef)}`,
        primary: side(l.text.primary),
        translation: side(l.text.translation),
        number: l.category === "Commentary" ? String(l.anchorVerse) : undefined,
        loading: false,
      };
    }
    const passage = passageByRef.get(loadRefFor(l.sourceRef));
    const segs = passage ? segmentsInRef(passage, l.sourceRef) : [];
    const primary = passage?.primaryVersion;
    const translation = passage?.translationVersion;
    const pParts = partsOf(segs, "primary");
    const tParts = partsOf(segs, "translation");
    const p = pParts.join(" ");
    const t = tParts.join(" ");
    return {
      id: l._id,
      sourceRef: l.sourceRef,
      sourceHeRef: l.sourceHeRef,
      href: `/${refToUrl(l.sourceRef)}`,
      primary: p && primary ? { html: p, parts: pParts, lang: primary.actualLanguage, dir: primary.direction } : undefined,
      translation: t && translation ? { html: t, parts: tParts, lang: translation.actualLanguage, dir: translation.direction } : undefined,
      number: l.category === "Commentary" ? String(l.anchorVerse) : undefined,
      loading: !passage,
    };
  });

  const nav = (h: string) => onNavigate(h);

  // Resources rows: sheets, topics, manuscripts, readings (section data), web pages (the selection), translations.
  const onResources = view.view === "resources";
  const onTopics = view.view === "mode" && view.mode === "Topics";
  // the topic editor's parent menu: only for a moderator on Topics
  const topicTreeQ = useQuery({ ...topicTocTreeQueryOptions(), enabled: onTopics && !!viewer?.isStaff });
  const onManuscripts = view.view === "mode" && view.mode === "manuscripts";
  const onReadings = view.view === "mode" && view.mode === "Torah Readings";
  const resourcesQ = useQuery({ ...resourcesQueryOptions(sectionRef), enabled: onResources || onTopics || onManuscripts || onReadings });
  const selectionRef = selectedRefs.length === 1 ? selectedRefs[0]! : sectionRef;
  // Web pages count only once their pages are cached (visiting the view loads them), as on sefaria.org.
  const webQ = useQuery({ ...webPagesQueryOptions(selectionRef), enabled: false });
  // The translations of this verse (not of the whole section): Berakhot 2a:1 has 5, the amud 6.
  const verseVersionsQ = useQuery({ ...versionsQueryOptions(selectionRef), enabled: onResources });
  const translations = (verseVersionsQ.data ?? []).filter((v) => !v.isSource).length;
  // signed in, the Sheets count includes the reader's own sheets, private ones too (old sheetsTotalCount)
  const mySheetsQ = useQuery({ ...privateSheetsQueryOptions(uid, sectionRef), enabled: onResources && uid !== null });
  // on the text model the section's public sheets are asked apart from its other resources (never asked otherwise)
  const sectionSheetsQ = useQuery({ ...sectionSheetsQueryOptions(sectionRef), enabled: onResources && sheetsAskedApart() });
  const counts =
    resourcesQ.data && verseVersionsQ.data
      ? resourceCounts(withSheets(resourcesQ.data, sectionSheetsQ.data), selectedRefs, { webpages: webQ.data ? webQ.data.length : null, translations, mine: uid !== null && mySheetsQ.data ? { uid, sheets: mySheetsQ.data } : undefined })
      : undefined;
  const sheetsHref = `${hebrew ? "https://chiburim.sefaria.org.il" : VOICES}/sheets-with-ref/${refToUrl(selectionRef)}`;

  // The Library Assistant's findings (findings lab): one request per section to the chat service, the selection's picked out here.
  // Never waited for: the row shows once there is an answer with some, and a failed request is simply none.
  const findingsLab = useLab("findings");
  const onFindings = findingsLab && view.view === "mode" && view.mode === "Findings";
  const findingsQ = useQuery({ ...findingsQueryOptions(sectionRef), enabled: findingsLab && (onResources || onFindings) });
  const findingRefs = useMemo(() => (selectedRefs.length ? selectedRefs : (props.section?.segments.map((s) => s.ref) ?? [])), [selectedRefs, props.section]);
  const selectedFindings = useMemo(() => findingsForRefs(findingsQ.data, findingRefs), [findingsQ.data, findingRefs]);
  const findingsCount = findingsLab ? selectedFindings.length : undefined;
  // Interactive pages (Claude assets) on the passage (linked_panels lab, a Social server configured): one request per section to Social,
  // the selection's picked out here. Never waited for: the row shows once there is an answer with some; a failure is none.
  const assetsLab = useLab("linked_panels") && !!assetsApiOrigin() && !!props.onOpenAsset;
  const onAssets = assetsLab && view.view === "mode" && view.mode === "Assets";
  const assetsQ = useQuery({ ...assetsQueryOptions(sectionRef), enabled: assetsLab && (onResources || onAssets) });
  const assetRefs = useMemo(() => (selectedRefs.length ? selectedRefs : (props.section?.segments.map((s) => s.ref) ?? [])), [selectedRefs, props.section]);
  const selectedAssets = useMemo(() => assetsForRefs(assetsQ.data, assetRefs), [assetsQ.data, assetRefs]);

  const onTranslations = view.view === "mode" && view.mode === "Translations";
  const onTranslationOpen = view.view === "mode" && view.mode === "Translation Open";
  const translationsQ = useQuery({ ...allTranslationsQueryOptions(selectionRef), enabled: onTranslations || onTranslationOpen });
  const currentTranslation = props.section?.translationVersion?.versionTitle;
  const translationLanguages = useMemo(() => {
    if (!translationsQ.data) return [];
    const buckets = bucketTranslations(translationsQ.data);
    return orderLanguages(Object.keys(buckets)).map((code) => ({ code, name: languageName(code, interfaceLang), versions: currentFirst(buckets[code]!, code, currentTranslation) }));
  }, [translationsQ.data, interfaceLang, currentTranslation]);

  // About this Text, and previewing one of its source versions (Version Open).
  const onAbout = view.view === "mode" && view.mode === "About";
  const onVersionOpen = view.view === "mode" && view.mode === "Version Open";
  const indexTitle = props.section?.indexTitle ?? "";
  /** What VersionBlock reported for a click on a version: to, from (the version shown in that language), categories, book. */
  const versionClick = (v: { versionTitle: string; language?: string; isPrimary?: boolean }) => ({
    to: v.versionTitle,
    from: (v.isPrimary ?? v.language === "he") ? props.shownVersions?.he : props.shownVersions?.en,
    categories: props.section?.categories ?? [],
    book: indexTitle,
  });
  // Search in this text: the book's search path first, then the query inside it, a page at a time
  const onSidebarSearch = view.view === "mode" && view.mode === "SidebarSearch";
  const searchPathQ = useQuery({ ...searchPathQueryOptions(indexTitle), enabled: onSidebarSearch && !!indexTitle });
  // auto-correction in the book (SRC-111, master's searchInBook): decided by this book's count of the query as typed; "Search
  // instead for" lives in the sidebar's own state, not the address
  const sbQuery = props.searchQuery ?? "";
  const sbReady = onSidebarSearch && !!sbQuery && searchPathQ.data !== undefined;
  const [asTypedFor, setAsTypedFor] = useState<string | null>(null);
  const sbAsTyped = asTypedFor === sbQuery;
  const suggestionQ = useQuery({ ...autocorrectQueryOptions(sbQuery), enabled: sbReady && !sbAsTyped });
  const typedSearchQ = useInfiniteQuery({ ...textSearchQueryOptions(sbQuery, searchPathQ.data ?? ""), enabled: sbReady });
  const sbDecision = !sbReady || sbAsTyped
    ? NO_AUTOCORRECT
    : decideAutocorrect({ data: suggestionQ.data, error: suggestionQ.isError }, [typedSearchQ.isError ? "error" : typedSearchQ.data?.pages[0]?.total]);
  const sbCorrected = sbDecision.pending ? null : sbDecision.corrected;
  const searchQ = useInfiniteQuery({ ...textSearchQueryOptions(sbCorrected ?? sbQuery, searchPathQ.data ?? ""), enabled: sbReady && !sbDecision.pending });
  const searchHits = useMemo(() => (searchQ.data ? mergeTextResultsVersions(searchQ.data.pages.flatMap((p) => p.hits)) : undefined), [searchQ.data]);
  const location = useLocation();
  const onNavigation = view.view === "mode" && view.mode === "Navigation";
  const onLexiconEdit = view.view === "mode" && (view.mode === "LexiconHeadwordEdit" || view.mode === "LexiconContentEdit");
  const isDictionary = !!props.section?.categories.includes("Dictionary");
  const detailsQ = useQuery({ ...indexDetailsQueryOptions(indexTitle), enabled: (onAbout || onNavigation || onSidebarSearch || (onLexiconEdit && isDictionary)) && !!indexTitle });
  const lexiconName = lexiconNameOf(detailsQ.data);
  // the moderators' lexicon tools (#3730): which entry this is (undefined while the index loads), and its stored content
  const lexiconEntry = !onLexiconEdit ? null : !isDictionary ? null : detailsQ.isPending ? undefined : lexiconIdentity(props.section, lexiconName);
  const entryQ = useQuery({ ...lexiconEntryQueryOptions(lexiconEntry ?? { lexiconName: "", headword: "" }), enabled: !!lexiconEntry && view.view === "mode" && view.mode === "LexiconContentEdit" });
  const entryDraft = useMemo(() => (entryQ.data ? contentDraft(entryQ.data) : undefined), [entryQ.data]);
  // dictionary books: the search box looks words up instead of searching text (SRC-020)
  const dict = useDictionarySearch({ lexiconName, title: indexTitle, open: props.onGoToRef });
  const anyDict = useDictionarySearch({});
  const bookVersionsQ = useQuery({ ...bookVersionsQueryOptions(indexTitle), enabled: onAbout && !!indexTitle });
  const available = props.section?.availableVersions ?? [];
  const wantedSource = parseVersionKey(props.versionFilter);
  const sourcePreview = onVersionOpen ? available.find((v) => v.versionTitle === wantedSource?.title) : undefined;
  const sourceTextQ = useQuery({ ...textQueryOptions(selectionRef, sourcePreview ? { primary: `${sourcePreview.languageFamilyName}|${sourcePreview.versionTitle}` } : {}), enabled: onVersionOpen && !!sourcePreview });

  // Lexicon: the words selected in the text (or typed into the box). A typed search is not limited to the text's
  // categories and sends no lookup_ref; picking new words in the text clears it. CON-042, CON-043
  const onLexicon = view.view === "mode" && view.mode === "Lexicon";
  const [typedWord, setTypedWord] = useState<string | undefined>();
  useEffect(() => setTypedWord(undefined), [props.lookupWords]);
  const lookingUp = typedWord ?? props.lookupWords;
  const lookupRef = typedWord ? undefined : selectedRefs[0];
  const entityQ = useQuery({ ...entityQueryOptions(props.entity?.slug ?? ""), enabled: onLexicon && !!props.entity });
  const lexiconQ = useQuery({ ...lexiconQueryOptions(lookingUp ?? "", lookupRef), enabled: onLexicon && !!lookingUp && shouldActivateLookup(lookingUp, !!typedWord) });
  const lexiconEntries = lexiconQ.data ? (typedWord ? lexiconQ.data : entriesForCategories(lexiconQ.data, props.section?.categories)) : undefined;
  // LexiconBox: each lookup's answer reported as "Open" / "Open No Result" / <categories>/<book>
  useEffect(() => {
    if (!lexiconEntries || !lookingUp) return;
    const where = props.section ? ` / ${props.section.categories.join("/")}/${props.section.indexTitle}` : "";
    readerAnalytics.lexiconLookup(`${lexiconEntries.length === 0 ? "Open No Result" : "Open"}${where}`, lookingUp);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per lookup answer and word; lexiconEntries and the section are derived from that answer
  }, [lexiconQ.data, lookingUp]);

  // Web pages: one request per selected verse (the old client did the same), merged, sorted, grouped by site.
  const onWebPages = view.view === "webpages";
  const pageQs = useQueries({ queries: onWebPages ? selectedRefs.map((r) => webPagesQueryOptions(r)) : [] });

  if (view.view === "webpages") {
    const pages = sortPages(mergePages(pageQs.map((q) => q.data)), interfaceLang);
    const shown = view.site ? pages.filter((p) => p.siteName === view.site) : pages;
    const failed = pageQs.find((q) => q.isError);
    return (
      <ConnectionsPanel
        label="Web Pages"
        back={{ href: view.site ? hrefFor({ view: "webpages" }) : resourcesHref, label: view.site ? <InterfaceText en="Web Pages" he="דפי אינטרנט" /> : <InterfaceText en="Resources" he="קישורים וכלים" /> }}
        lang={shownLang} onLang={props.onLang} onClose={onClose}
      >
        <WebPagesView
          pages={shown}
          sites={sitesOf(pages, interfaceLang)}
          site={view.site}
          loading={pageQs.some((q) => q.isPending)}
          error={failed ? "Unable to load web pages." : undefined}
          siteHref={(name) => hrefFor({ view: "webpages", site: name })}
          onSite={(name) => onNavigate(hrefFor({ view: "webpages", site: name }))}
          refLabel={(r) => localizedRef(r, props.section, hebrew ? "he" : "en")}
        />
      </ConnectionsPanel>
    );
  }

  if (onFindings) {
    return (
      <ConnectionsPanel label="Findings" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <FindingsView
          groups={groupByMethod(selectedFindings, interfaceLang)}
          loading={findingsQ.isPending}
          selectedRefs={findingRefs}
          refHref={(r) => `/${refToUrl(r)}`}
          onOpenRef={(r) => onOpenText(r)}
        />
      </ConnectionsPanel>
    );
  }

  if (onAssets) {
    return (
      <ConnectionsPanel label="Interactive pages" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <AssetsView assets={selectedAssets} loading={assetsQ.isPending} onOpen={(a) => props.onOpenAsset?.(a)} />
      </ConnectionsPanel>
    );
  }

  if (onManuscripts || onReadings) {
    const back = { href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> };
    return (
      <ConnectionsPanel label={onManuscripts ? "Manuscripts" : "Torah Readings"} back={back} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        {!resourcesQ.data ? (
          <ViewLoad q={resourcesQ} what={RESOURCES} />
        ) : onManuscripts ? (
          <ManuscriptsView pages={manuscriptsForRefs(resourcesQ.data?.manuscripts, selectedRefs)} />
        ) : (
          <TorahReadingsView clips={mediaForRefs(resourcesQ.data?.media, selectedRefs)} />
        )}
      </ConnectionsPanel>
    );
  }

  if (onTopics) {
    const topics = topicsForRefs(resourcesQ.data?.topics, selectedRefs);
    return (
      <ConnectionsPanel label="Topics" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <TopicsView
          topics={topics}
          loading={resourcesQ.isPending}
          refLabel={localizedRef(selectionRef, props.section, hebrew ? "he" : "en")}
          topicHref={topicHref}
          lang={language === "hebrew" ? "he" : "en"}
          search={
            // moderators only, as the old TopicList (Sefaria.is_moderator = is_staff, which the server checks too)
            viewer?.isStaff ? (
              <TopicSearch
                key={selectionRef}
                createPrefix={CREATE_NEW_TOPIC[shownLang]}
                getSuggestions={async (word) => topicSuggestions(await qcNotes.fetchQuery(nameQueryOptions(word, ["Topic"], null)), word, CREATE_NEW_TOPIC[shownLang])}
                onAdd={async (slug) => {
                  addLinkToResources(qcNotes, sectionRef, await addRefTopicLink(selectionRange(selectedRefs, sectionRef), slug, interfaceLang));
                  void invalidateAfterWrite(qcNotes, { kind: "topic", slug });
                }}
                createHref={() => `${SITE_ORIGIN}${hrefFor(view)}`}
                // the old TopicEditor inline: create the topic, then add it to the selection (onCreateSuccess → post)
                renderCreate={(title, close) => (
                  <TopicCreateForm
                    initialTitle={title}
                    parents={topicTreeQ.data ? parentTopicOptions(topicTreeQ.data) : undefined}
                    hebrew={hebrew}
                    onCancel={close}
                    onCreate={async (topic) => {
                      const slug = await createTopic(topic);
                      addLinkToResources(qcNotes, sectionRef, await addRefTopicLink(selectionRange(selectedRefs, sectionRef), slug, interfaceLang));
                      void invalidateAfterWrite(qcNotes, { kind: "topic", slug });
                      close();
                    }}
                  />
                )}
              />
            ) : null
          }
        />
        <PartLoad q={resourcesQ} what={RESOURCES} />
      </ConnectionsPanel>
    );
  }

  if (onLexicon && props.entity) {
    const note = entitySourceNote(selectionRef, { en: localizedRef(selectionRef, props.section, "en"), he: localizedRef(selectionRef, props.section, "he") });
    return (
      <ConnectionsPanel label="Dictionaries" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <NamedEntityView answer={entityQ.data} text={props.entity.text} topicHref={topicHref} sourceNote={interfaceLang === "hebrew" ? note.he : note.en} />
      </ConnectionsPanel>
    );
  }

  if (onLexicon) {
    const active = !!lookingUp && shouldActivateLookup(lookingUp, !!typedWord);
    return (
      <ConnectionsPanel label="Dictionaries" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <LexiconView
          words={lookingUp}
          loading={active && lexiconQ.isPending}
          entries={active ? lexiconEntries : undefined}
          onSearch={setTypedWord}
          getCompletions={anyDict.getCompletions}
          onCitation={(ref) => (readerAnalytics.citationClicked(ref), props.onOpenRef(ref))}
          onEntry={(ref) => (readerAnalytics.dictionaryEntryClicked(ref), props.onOpenRef(ref))}
        />
      </ConnectionsPanel>
    );
  }

  if (onSidebarSearch) {
    const hitHref = (hit: SearchHit) => {
      const s = hit._source;
      return `/${refToUrl(s.ref)}?${s.isPrimary ? "vhe" : "ven"}=${versionApiToParam(`${s.languageFamilyName}|${s.version}`)}`;
    };
    return (
      <ConnectionsPanel label="Search in this text" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        {lexiconName ? <DictionarySearch getCompletions={dict.getCompletions} onSubmit={dict.openEntry} /> : <SidebarSearch
          query={props.searchQuery}
          onSearch={props.onSearchQuery}
          results={searchHits}
          banner={
            sbQuery ? (
              <AutocorrectBanner
                corrected={sbCorrected}
                original={sbQuery}
                suggested={sbDecision.pending ? null : sbDecision.suggested}
                onSearchOriginal={() => setAsTypedFor(sbQuery)}
                onSearch={(q) => props.onSearchQuery(q)}
              />
            ) : undefined
          }
          loading={searchPathQ.isPending || sbDecision.pending || searchQ.isPending}
          loadingMore={searchQ.isFetchingNextPage}
          hasMore={searchQ.hasNextPage}
          onLoadMore={() => void searchQ.fetchNextPage()}
          error={searchQ.isError || searchPathQ.isError}
          hrefFor={hitHref}
          onOpen={(hit) => props.onOpenSearchHit(hit)}
        />}
      </ConnectionsPanel>
    );
  }

  if (view.view === "mode" && view.mode === "Share") {
    // the link shares the page, not a surface's context the reader may be in (the reserved `ctx`: lib/reader/ctx.ts)
    const href = withoutCtx(location.href);
    const url = typeof window === "undefined" ? href : new URL(href, window.location.origin).href;
    return (
      <ConnectionsPanel label="Share" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <ShareView url={url} />
      </ConnectionsPanel>
    );
  }

  if (view.view === "mode" && view.mode === "Notes" && viewer) {
    const refresh = () => invalidateAfterWrite(qcNotes, { kind: "notes" });
    return (
      <ConnectionsPanel label="Notes" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <NotesView
          notes={notesQ.data}
          allNotesHref="/texts/notes"
          onSave={async (text, note) => {
            const refs = refsForSave(note, notesRefs); // an edit stays on its own verses, whatever is selected now
            if (!refs) throw new Error("This note cannot be edited here: its place is unknown.");
            await saveNote(text, refs, note?._id);
            uaEvent("Tools", "Note Save Private", refs.join("/"));
            await refresh();
          }}
          onDelete={async (id) => {
            await deleteNote(id);
            uaEvent("Tools", "Delete Note", id);
            await refresh();
          }}
        />
      </ConnectionsPanel>
    );
  }

  if (view.view === "mode" && view.mode === "Add To Sheet" && viewer) {
    const sv = (v: { versionTitle: string; direction?: string } | undefined): SheetVersion | undefined =>
      v ? { versionTitle: v.versionTitle, direction: v.direction === "rtl" ? "rtl" : "ltr" } : undefined;
    const last = notesRefs.at(-1)!;
    const citationEn = notesRefs.length === 1 ? notesRefs[0]! : `${notesRefs[0]}-${last.slice(last.lastIndexOf(":") + 1)}`;
    return (
      <ConnectionsPanel label="Add to Sheet" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <AddToSheetSection
          uid={uid}
          citation={{ en: citationEn, he: notesRefs.length === 1 && props.section?.segments.length === 1 ? props.section.heRef : citationEn }}
          citationHref={`/${refToUrl(citationEn)}`}
          refs={notesRefs}
          primary={sv(props.section?.primaryVersion)}
          translation={sv(props.section?.translationVersion)}
          hasImage={refsHaveImage(props.section, notesRefs)}
        />
      </ConnectionsPanel>
    );
  }

  if (view.view === "mode" && view.mode === "Add Connection" && viewer) {
    return (
      <ConnectionsPanel label="Add Connection" back={{ href: hrefFor({ view: "mode", mode: "Advanced Tools" }), label: <InterfaceText en="Advanced" he="כלים מתקדמים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <AddConnectionView
          refs={props.allOpenRefs?.length ? props.allOpenRefs : notesRefs}
          onAdd={async (refs, type) => {
            await addConnection(refs, type);
            uaEvent("Tools", "Add Connection", refs.join("/"));
            await invalidateAfterWrite(qcNotes, { kind: "links" }); // the old Sefaria.clearLinks()
          }}
        />
      </ConnectionsPanel>
    );
  }

  if (view.view === "mode" && view.mode === "Feedback") {
    return (
      <ConnectionsPanel label="Feedback" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <FeedbackView
          signedIn={!!viewer}
          onSubmit={(s) =>
            (readerAnalytics.feedbackSent(window.location.href), sendFeedback({ refs: selectedRefs.length ? selectedRefs : [sectionRef], type: s.type, url: window.location.href, currVersions: currVersionsOf(props.versions?.primary, props.versions?.translation), email: s.email, msg: s.msg, uid: viewer?.id ?? null }))
          }
        />
      </ConnectionsPanel>
    );
  }

  if (onNavigation) {
    const record = detailsQ.data as unknown as TocIndexRecord | undefined;
    const structures = record?.schema ? tocStructures(record, { ref: selectionRef, sectionRef }) : [];
    return (
      <ConnectionsPanel label="Table of Contents" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        {detailsQ.isPending ? <LoadingState /> : (
          <>
            {lexiconName ? <div style={{ marginBlockEnd: 16 }}><DictionarySearch getCompletions={dict.getCompletions} onSubmit={dict.openEntry} /></div> : null}
            <TocView structures={structures} onOpenRef={props.onGoToRef} placeKey={selectionRef} />
          </>
        )}
      </ConnectionsPanel>
    );
  }

  if (onAbout) {
    const category = props.baseCategory ? categoryLabel(props.baseCategory, catalog) : undefined;
    return (
      <ConnectionsPanel label="About This Text" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <AboutView
          details={detailsQ.data}
          loading={detailsQ.isPending}
          category={category}
          // the Hebrew interface shows the book in Hebrew whatever the sidebar's language (the old AboutBox's ContentText;
          // VERIFIED on sefaria.org.il 2026-11-10, lang2=en: "בראשית", the Hebrew description, "נוצר/נערך: …")
          lang={hebrew || language === "hebrew" ? "he" : "en"}
          titleHref={`/${refToUrl(indexTitle)}`}
          authorHref={topicHref}
          topicHref={topicHref}
          versions={aboutVersions(available, aboutCurrent(settings.language, props.section, props.currentSourceTitle))}
          order={versionSectionOrder(settings.language)}
          // a dictionary's About names its section, not the entry chosen (master AboutBox, #3730)
          urlRef={refToUrl(lexiconName ? sectionRef : selectionRef)}
          selectSourceHref={props.selectSourceHref}
          onSelectSource={(v) => (readerAnalytics.versionSelectClicked(versionClick(v)), props.onSelectSource(v))}
          openHref={(v) => (v.isPrimary ? props.versionOpenHref(v) : props.translationPreviewHref(v as unknown as TranslationVersion))}
          onOpen={(v) => (readerAnalytics.versionTitleClicked(versionClick(v)), onNavigate(v.isPrimary ? props.versionOpenHref(v) : props.translationPreviewHref(v as unknown as TranslationVersion)))}
          bookVersions={bookVersionsQ.data ?? []}
        />
      </ConnectionsPanel>
    );
  }

  if (onVersionOpen) {
    const segments = sourceTextQ.data?.segments ?? [];
    const html = segments.map((sg) => sg.primary).filter(Boolean).join(" ");
    const version = sourcePreview && html ? ({ ...sourcePreview, text: html } as unknown as TranslationVersion) : undefined;
    return (
      <ConnectionsPanel label="Version" back={{ href: hrefFor({ view: "mode", mode: "About" }), label: <InterfaceText en="About This Text" he="אודות ספר זה" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <TranslationOpenView
          loading={!!sourcePreview && sourceTextQ.isPending}
          version={version}
          lang={sourcePreview ? bucketLanguage(sourcePreview) : "he"}
          openHref={sourcePreview ? props.selectSourceHref(sourcePreview) : hrefFor({ view: "resources" })}
          onOpen={() => sourcePreview && (props.onOpenSource ?? props.onSelectSource)(sourcePreview)}
        />
      </ConnectionsPanel>
    );
  }

  if (onTranslationOpen) {
    const wanted = parseVersionKey(props.versionFilter);
    const previewed = translationsQ.data?.find((v) => v.versionTitle === wanted?.title);
    if (translationSheet && previewed && viewer) {
      const last = notesRefs.at(-1)!;
      const citationEn = notesRefs.length === 1 ? notesRefs[0]! : `${notesRefs[0]}-${last.slice(last.lastIndexOf(":") + 1)}`;
      return (
        <ConnectionsPanel
          label="Add to Sheet"
          back={{ href: hrefFor(view), label: <InterfaceText en={previewed.versionTitle} he={previewed.versionTitleInHebrew || previewed.versionTitle} />, onClick: (e) => (e.preventDefault(), setTranslationSheet(false)) }}
          lang={shownLang}
          onLang={props.onLang}
          onClose={onClose}
        >
          {/* the old VersionsTextList's AddToSheet: versions {[language]: this translation} only */}
          <AddToSheetSection uid={uid} citation={{ en: citationEn, he: citationEn }} citationHref={`/${refToUrl(citationEn)}`} refs={notesRefs} hasImage={refsHaveImage(props.section, notesRefs) || anyFullImage([previewed.text].flat(Infinity).filter((t): t is string => typeof t === "string"))} translation={{ versionTitle: previewed.versionTitle, direction: previewed.direction === "rtl" ? "rtl" : "ltr" }} />
        </ConnectionsPanel>
      );
    }
    return (
      <ConnectionsPanel label="Translation" back={{ href: hrefFor({ view: "mode", mode: "Translations" }), label: <InterfaceText en="Translations" he="תרגומים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <TranslationOpenView
          loading={translationsQ.isPending}
          version={previewed}
          lang={previewed ? bucketLanguage(previewed) : "en"}
          openHref={previewed ? props.translationHref(previewed) : hrefFor({ view: "resources" })}
          onOpen={() => previewed && props.onOpenTranslation(previewed)}
          onAddToSheet={viewer && previewed ? () => setTranslationSheet(true) : undefined}
        />
      </ConnectionsPanel>
    );
  }

  if (onTranslations) {
    return (
      <ConnectionsPanel label="Translations" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <TranslationsView
          languages={translationLanguages}
          loading={translationsQ.isPending}
          currentTitle={currentTranslation}
          selectHref={props.translationHref}
          onSelect={(v) => (readerAnalytics.versionSelectClicked(versionClick(v)), props.onSelectTranslation(v))}
          openHref={props.translationHref}
          onOpen={(v) => props.onOpenTranslation(v)}
          previewHref={props.translationPreviewHref}
          onPreview={(v) => (readerAnalytics.versionTitleClicked(versionClick(v)), onNavigate(props.translationPreviewHref(v)))}
          urlRef={refToUrl(selectionRef)}
        />
      </ConnectionsPanel>
    );
  }

  if (view.view === "mode" && view.mode === "Advanced Tools") {
    // the old canEditText: the version in the text's one language (never bilingual), unless locked (moderators may edit those);
    // not dictionaries. Django's /edit/<ref>/<language family>/<version title> page, coming back here
    const shown = settings.language === "hebrew" ? props.section?.primaryVersion : settings.language === "english" ? props.section?.translationVersion : undefined;
    const editable = viewer && shown && (shown.status !== "locked" || viewer.isStaff) && !props.section?.categories.includes("Dictionary");
    const editText = editable
      ? () => {
          const path = `${encodeURIComponent(shown.languageFamilyName)}/${encodeURIComponent(shown.versionTitle)}`;
          uaEvent("Tools", "Edit Text Click", `${notesRefs[0]}/${path}`);
          const next = window.location.pathname + window.location.search;
          // Django's editor comes back with a full page load: what it may change must not be painted from disk then
          void forgetBeforeEditor({ kind: "text", ref: notesRefs[0]! }).finally(() => window.location.assign(`${SITE_ORIGIN}/edit/${refToUrl(notesRefs[0]!)}/${path}?next=${encodeURIComponent(next)}`));
        }
      : undefined;
    return (
      <ConnectionsPanel label="Advanced" back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <AdvancedToolsView
          onAddTranslation={() =>
            viewer
              ? // the old addTranslation: Django's translation page, coming back here (what it changes is forgotten on disk first)
                void forgetBeforeEditor({ kind: "text", ref: notesRefs[0]! }).finally(() =>
                  window.location.assign(`${SITE_ORIGIN}/translate/${refToUrl(notesRefs[0]!)}?next=${encodeURIComponent(window.location.pathname + window.location.search)}`),
                )
              : props.onSignUp("add-translation")
          }
          onAddConnection={() => (viewer ? onNavigate(hrefFor({ view: "mode", mode: "Add Connection" })) : props.onSignUp("add-connection"))}
          onEditText={editText}
          onLexiconHeadword={viewer?.isStaff && isDictionary ? () => onNavigate(hrefFor({ view: "mode", mode: "LexiconHeadwordEdit" })) : undefined}
          onLexiconContent={viewer?.isStaff && isDictionary ? () => onNavigate(hrefFor({ view: "mode", mode: "LexiconContentEdit" })) : undefined}
        />
      </ConnectionsPanel>
    );
  }

  if (onLexiconEdit) {
    const advanced = { href: hrefFor({ view: "mode", mode: "Advanced Tools" }), label: <InterfaceText en="Advanced" he="כלים מתקדמים" /> };
    // a typed reference in a ref link: the name API's ref, else "Not a recognized Sefaria reference." (the old Sefaria.isRef)
    const resolveRef = async (text: string) => {
      const name = await qcNotes.fetchQuery(nameQueryOptions(text));
      if (!name.is_ref || !name.ref) throw new Error("Not a recognized Sefaria reference.");
      return { ref: name.ref, href: `/${refToUrl(name.ref)}` };
    };
    return (
      <ConnectionsPanel label={view.mode} back={advanced} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        {view.mode === "LexiconHeadwordEdit" ? (
          <LexiconHeadwordEdit
            identity={lexiconEntry}
            onRename={async (id, newHeadword) => {
              const { headword } = await renameLexiconHeadword(id, newHeadword);
              await invalidateAfterWrite(qcNotes, { kind: "lexicon" });
              return headword;
            }}
          />
        ) : (
          <LexiconContentEdit
            identity={lexiconEntry}
            draft={entryQ.isError ? entryQ.error.message : entryDraft}
            resolveRef={resolveRef}
            onSave={async (id, content) => {
              await saveLexiconContent(id, content);
              await invalidateAfterWrite(qcNotes, { kind: "lexicon" });
            }}
          />
        )}
      </ConnectionsPanel>
    );
  }

  if (view.view === "mode") {
    // Sidebar tools not built yet in this reader: say so, and link to the same view on sefaria.org.
    const label = view.mode;
    return (
      <ConnectionsPanel label={label} back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        <EmptyState title={<InterfaceText en={label} he={label} />}>
          <InterfaceText en="This tool is not built yet in the new reader." he="הכלי הזה עדיין לא נבנה בקורא החדש." />{" "}
          <a href={`${SITE_ORIGIN}${hrefFor(view)}`} target="_blank" rel="noopener noreferrer">
            <InterfaceText en="Open it on sefaria.org" he="פתיחה בספריא" />
          </a>
        </EmptyState>
      </ConnectionsPanel>
    );
  }

  if (view.view === "resources") {
    return (
      <ConnectionsPanel label="Resources" title={<ResourcesTitle />} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        {!sectionLinks ? (
          // a cold /api/links can take 11 s; say so, and offer a retry if it fails
          <ViewLoad q={linksQ} what={CONNECTIONS} />
        ) : (
          <>
            <ResourcesView
              lang={shownLang}
              summary={topLevelSummary(summary, essaysFor(sectionLinks, props.shownVersions))}
              catalog={catalog}
              hrefFor={hrefFor}
              onNavigate={nav}
              counts={counts}
              sheetsHref={sheetsHref}
              signedIn={!!viewer}
              moderator={!!viewer?.isStaff}
              notesCount={notesQ.data?.length ?? 0}
              findingsCount={findingsCount}
              assetsCount={assetsLab ? selectedAssets.length : undefined}
              saveToFavorites={props.save}
            />
            {/* the connections above came from /api/links; a cold /api/related (sheets, topics…) can end in a 504 after 15 s */}
            <PartLoad q={resourcesQ} what={RESOURCES} />
          </>
        )}
      </ConnectionsPanel>
    );
  }

  if (view.view === "category") {
    const label = categoryLabel(view.category, catalog);
    return (
      <ConnectionsPanel label={{ en: view.category, he: label.he }} back={{ href: resourcesHref, label: <InterfaceText en="Resources" he="קישורים וכלים" /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
        {!sectionLinks ? <ViewLoad q={linksQ} what={CONNECTIONS} /> : <CategoryView categories={categoryView(summary, view.category)} catalog={catalog} hrefFor={hrefFor} onNavigate={nav} current={view.category} lang={shownLang} />}
      </ConnectionsPanel>
    );
  }

  // Connected texts for a filter. "Back" goes to the category the filter belongs to, else to Resources.
  const name = filter!.split("|")[0]!;
  const first = listLinks[0];
  // a book with nothing on this verse still has its category (and so its colour): another verse's link knows it
  const category = first?.category ?? sectionLinks?.find((l) => l.collectiveTitle.en === name)?.category ?? name;
  const isCategoryFilter = !first || first.collectiveTitle.en !== name;
  const backView: ConnectionsView = isCategoryFilter ? { view: "resources" } : { view: "category", category: category === "Quoting Commentary" ? "Commentary" : category };
  const backLabel = backView.view === "category" ? categoryLabel(backView.category, catalog) : { en: "Resources", he: "קישורים וכלים" };
  const title = first && !isCategoryFilter ? { en: first.collectiveTitle.en, he: first.collectiveTitle.he } : categoryLabel(name, catalog);
  const hideItemTitles = category === "Commentary" && name !== "Commentary";

  if (sheetItem && viewer) {
    return (
      <ConnectionsPanel
        label="Add to Sheet"
        back={{ href: hrefFor(view), label: <InterfaceText en={title.en} he={title.he} />, onClick: (e) => (e.preventDefault(), setSheetItem(null)) }}
        lang={shownLang}
        onLang={props.onLang}
        onClose={onClose}
      >
        {/* the connected text in its default versions, as the old AddConnectionToSheetButton (versions null) */}
        <AddToSheetSection uid={uid} citation={{ en: sheetItem.sourceRef, he: sheetItem.sourceHeRef || sheetItem.sourceRef }} citationHref={`/${refToUrl(sheetItem.sourceRef)}`} refs={[sheetItem.sourceRef]} hasImage={anyFullImage([sheetItem.primary?.html, sheetItem.translation?.html])} />
      </ConnectionsPanel>
    );
  }

  return (
    <ConnectionsPanel label={title} back={{ href: link(backView), label: <InterfaceText en={backLabel.en} he={backLabel.he} /> }} lang={shownLang} onLang={props.onLang} onClose={onClose}>
      <TextList
        recent={props.recentFilters.map((f) => {
          // a commentator or book as the links name it (collective title), else a book of the catalog, else a category (upper-case)
          const fname = f.split("|")[0]!;
          const named = sectionLinks?.find((l) => l.collectiveTitle.en === fname);
          const book = named ? undefined : catalog?.books.get(fname);
          const fcat = named?.category ?? (book ? (book.primary_category ?? book.categories[0]) : undefined) ?? fname;
          return {
            key: f,
            label: named ? { en: named.collectiveTitle.en, he: named.collectiveTitle.he } : book ? { en: fname, he: book.heTitle ?? fname } : categoryLabel(fname, catalog),
            category: !named && !book,
            color: categoryColor(fcat === "Quoting Commentary" ? "Commentary" : fcat),
            href: link({ view: "texts", filter: f }),
            current: f === filter,
          };
        })}
        onRecent={(href) => (props.onRecentChip(), nav(href))}
        title={title}
        categoryTitle={isCategoryFilter}
        color={categoryColor(category)}
        items={items}
        language={language}
        vocalization={vocalizationMode(settings.vowels)}
        hideItemTitles={hideItemTitles}
        loading={linksQ.isPending || waiting}
        onNearEnd={shown < listTotal ? showMore : undefined}
        emptyMessage={<InterfaceText en={`No connections known for ${title.en} here.`} he={`אין קשרים ידועים ל${title.he}.`} />}
        onOpen={(href) => {
          const item = items.find((i) => i.href === href);
          if (item) readerAnalytics.textFromListClicked(item.sourceRef);
          if (item) onOpenText(item.sourceRef);
          else nav(href);
        }}
        onAddToSheet={viewer ? setSheetItem : undefined}
        // moderators only (Sefaria.is_moderator = is_staff; the server refuses anyone else)
        onRemove={
          viewer?.isStaff
            ? async (item) => {
                if (!window.confirm("Are you sure you want to delete this connection?")) return;
                try {
                  await deleteConnection(item.id);
                  await invalidateAfterWrite(qcNotes, { kind: "links" }); // the old onDataChange: Sefaria.clearLinks()
                  window.alert("Connection deleted.");
                } catch (e) {
                  window.alert((e as Error).message);
                }
              }
            : undefined
        }
        // a citation inside a connected text opens it after this panel; the sidebar stays (CON-038, the old onCitationClick)
        onRefClick={(ref) => (readerAnalytics.citationClicked(ref), props.onOpenRef(ref))}
        // signed in: a connected text dwelt on is recorded as secondary history (CON-036)
        onDwell={
          viewer
            ? (ref) => void syncHistory([{ ref, versions: { en: null, he: null }, book: ref.replace(/[\s,]+[\d:ab.-]+$/, ""), language: language === "hebrew" ? "hebrew" : "english", secondary: true }]).catch(() => undefined)
            : undefined
        }
      />
      {sectionLinks ? null : <PartLoad q={linksQ} what={CONNECTIONS} />}
    </ConnectionsPanel>
  );
}

/** Tools that need an account, and what the sign-up modal says for each (GUI-004, CON-011). */
const SIGN_IN_TOOLS: Partial<Record<string, SignUpKind>> = { Notes: "notes", "Add To Sheet": "add-to-sheet", "Add Connection": "add-connection" };

/**
 * The sidebar's content for the open view. Views that need an account (Notes, Add to Sheet, Add Connection, and the
 * Advanced tools Add Translation / Add Connection) show the Resources home with the sign-up modal over it — nobody is
 * signed in in this client yet — and closing the modal returns to Resources.
 */

/** How many connected texts load at a time (each needs its section). */
const LINKED_TEXTS_PAGE = 20;
export function ConnectionsPane(props: ConnectionsPaneProps) {
  const location = useLocation();
  const [asked, setAsked] = useState<SignUpKind>();
  const viewer = useViewer();
  // only a signed-out reader is asked to sign up; a signed-in reader gets the tool itself (CON-011)
  const gated = props.view.view === "mode" && !viewer ? SIGN_IN_TOOLS[props.view.mode] : undefined;
  const resources: ConnectionsView = { view: "resources" };
  // with=Findings while the findings lab is off: Resources, as if the view did not exist
  const findingsLab = useLab("findings");
  const findingsOff = !findingsLab && props.view.view === "mode" && props.view.mode === "Findings";
  // with=Assets where interactive pages are off (the lab, or no Social server): Resources, as if the view did not exist
  const assetsOn = useLab("linked_panels") && !!assetsApiOrigin() && !!props.onOpenAsset;
  const assetsOff = !assetsOn && props.view.view === "mode" && props.view.mode === "Assets";
  const kind = gated ?? asked;
  const close = () => {
    setAsked(undefined);
    if (gated) props.onNavigate(props.hrefFor(resources));
  };
  const root = useRef<HTMLDivElement>(null);
  useSidebarScroll(root, gated || findingsOff || assetsOff ? resources : props.view);
  // The filters used in this sidebar, newest first (the old panel's recentFilters: set from the address on load, each new filter put
  // in front; a recent filter's own link keeps the order: setConnectionsFilter with updateRecent false)
  const filterNow = props.view.view === "texts" ? props.view.filter : undefined;
  const [recent, setRecent] = useState<string[]>(filterNow ? [filterNow] : []);
  const fromChip = useRef(false);
  useEffect(() => {
    if (!filterNow) return;
    const chip = fromChip.current;
    fromChip.current = false;
    setRecent((prev) => (chip && prev.includes(filterNow) ? prev : [filterNow, ...prev.filter((f) => f !== filterNow)]));
  }, [filterNow]);
  const recentShown = filterNow && !recent.includes(filterNow) ? [filterNow, ...recent] : recent;
  return (
    <>
      {/* display: contents: the panel stays the flex child it was; this only gives the scroll memory its element */}
      <div ref={root} style={{ display: "contents" }}>
        <ConnectionsPaneInner {...props} view={gated || findingsOff || assetsOff ? resources : props.view} onSignUp={setAsked} recentFilters={recentShown} onRecentChip={() => (fromChip.current = true)} />
      </div>
      <SignUpModal kind={kind} onClose={close} next={location.href} />
    </>
  );
}

const GDOC_CAMPAIGN = "GDocs_Promo_AddToSheet";
// the old trackSidebarAdImpression / trackSidebarAdClick (Promotions.jsx), the campaign of GDocAdvertBox
const GDOC_SEEN = () => gtagEvent("promo_viewed", { campaignID: GDOC_CAMPAIGN, adType: "sidebar" });

/** The Add to Sheet tool's data: the reader's sheets, adding, creating (lib/user/sheets.ts). */
function AddToSheetSection({ uid, citation, citationHref, refs, primary, translation, hasImage }: { uid: number | null; citation: { en: string; he: string }; citationHref: string; refs: string[]; primary?: SheetVersion; translation?: SheetVersion; hasImage?: boolean }) {
  const he = useInterfaceLang() === "hebrew";
  const qc = useQueryClient();
  const sheets = useQuery(userSheetsQuery(uid));
  // the Google Docs promotion, until its Install Now was clicked once (gdoc_installed cookie); read after hydration
  const [gdoc, setGdoc] = useState(false);
  useEffect(() => setGdoc(!/(?:^|;\s*)gdoc_installed=/.test(document.cookie)), []);
  return (
    <AddToSheetView
      citation={citation}
      citationHref={citationHref}
      sheets={sheets.data}
      sheetHref={(id) => `${VOICES}/sheets/${id}`}
      footer={
        gdoc ? (
          <GDocAdvert
            onSeen={GDOC_SEEN}
            onInstall={() => {
              document.cookie = "gdoc_installed=1; path=/";
              gtagEvent("promo_clicked", { campaignID: GDOC_CAMPAIGN, adType: "sidebar" });
            }}
          />
        ) : null
      }
      onCreate={async (title) => {
        const sheet = await createSheet(title);
        qc.setQueryData(userSheetsQuery(uid).queryKey, (list = []) => [sheet, ...list]);
        return sheet;
      }}
      onAdd={async (sheet) => {
        // the old checkContentForImages, run before every add (the selected verses, a previewed translation, a connected text)
        if (hasImage) throw new Error(he ? IMAGE_NOT_SUPPORTED.he : IMAGE_NOT_SUPPORTED.en);
        // the whole verses, whatever words are selected in them (as sefaria.org: owner decision 2026-11-10)
        await addToSheet(sheet.id, sourcesFor(refs, primary, translation));
        uaEvent("Tools", "Add to Source Sheet Save", refs.join("/"));
        // a sheet open in the editor in another tab reloads its sources (the old refresh-editor broadcast)
        if (typeof BroadcastChannel !== "undefined") {
          const channel = new BroadcastChannel("refresh-editor");
          channel.postMessage("refresh");
          channel.close();
        }
        // the sheet just used moves to the front (updateUserSheets)
        qc.setQueryData(userSheetsQuery(uid).queryKey, (list = []) => [sheet, ...list.filter((s) => s.id !== sheet.id)]);
        // the Sheets count on Resources includes this sheet now
        void qc.invalidateQueries({ queryKey: ["user", "related-private", uid] });
      }}
    />
  );
}
