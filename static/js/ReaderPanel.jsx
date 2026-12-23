import React, { useState } from 'react';
import Component from 'react-class';
import classNames from 'classnames';
import ReactDOM from 'react-dom';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';
import { ReaderPanelContext } from './context';
import $ from './sefaria/sefariaJquery';
import TextColumn from './TextColumn';
import TextsPage from './TextsPage';
import UserHistoryPanel from './UserHistoryPanel';
import { ConnectionsPanel, ConnectionsPanelHeader } from './ConnectionsPanel';
import BookPage from './BookPage';
import Sheet from './sheets/Sheet';
import TopicPageAll from './TopicPageAll';
import { TopicPage, TopicCategory } from './TopicPage';
import TopicsPage from './TopicsPage';
import CollectionPage from './CollectionPage';
import EditCollectionPage from './EditCollectionPage';
import { NotificationsPanel } from './NotificationsPanel';
import { UserProfile } from './UserProfile';
import CalendarsPage from './CalendarsPage';
import { trackPreferencesOpened, trackSave } from './mySiddurAnalytics';
import MySiddurSheet, { Settings2Icon, mySiddurLabel } from './MySiddurSheet';
import MySiddurMenuNote, { markMySiddurMenuNotePending } from './MySiddurMenuNote';
import {
  hasChoice,
  isPickerSeen,
  isSiddurPersonalizationOn,
  markPickerSeen,
  nusachOfBook,
  saveChoicePath,
  setChoice,
  switchRef,
  switchUrl,
} from './sefaria/siddur';
import { withNext } from './auth/utils';
import UserStats from './UserStats';
import SettingsPage, { EmailConfirmedPage, EmailLinkPage } from './SettingsPage';
import ModeratorToolsPanel from './ModeratorToolsPanel';
import LinkerEditorPage from './LinkerEditorPage';
import PublicCollectionsPage from './PublicCollectionsPage';
import TranslationsPage from './TranslationsPage';
import { TextColumnBannerChooser } from './TextColumnBanner';
import {
  CloseButton,
  MenuButton,
  DisplaySettingsButton,
  SaveButton,
  GuideButton,
  CategoryColorLine,
  CategoryAttribution,
} from './Misc';
import { ContentText } from './ContentText';
import SheetsWithRefPage from './sheets/SheetsWithRefPage';
import { ElasticSearchQuerier } from './ElasticSearchQuerier';
import { SheetsHomePage } from './sheets/SheetsHomePage';
import { TopicsLandingPage } from './TopicLandingPage/TopicsLandingPage';
import ReaderDisplayOptionsMenu from './ReaderDisplayOptionsMenu';
import GuideOverlay from './GuideOverlay';
import { shouldUseEditor } from './sefaria/sheetsUtils';
import { DropdownMenu } from './common/DropdownMenu';

class ReaderPanel extends Component {
  constructor(props) {
    super(props);

    this.state = {
      ...this.clonePanel(props.initialState),
      initialAnalyticsTracked: false,
      width: this.props.multiPanel ? 1000 : 500, // Assume we're in a small panel not using multipanel
      backButtonSettings: null,
      data: null,
      forceGuideOverlay: false,
      mySiddurOpener: null, // My Siddur is open: 'auto' (by itself) or 'button'; null when closed
      mySiddurDismissed: false, // the reader closed or answered My Siddur in this panel
      mySiddurLeaving: false, // My Siddur's Save is on its way to the login page
    };
    this.sheetRef = React.createRef();
    this.readerContentRef = React.createRef();
  }
  conditionalSetTextData() {
    this.setState({ data: null });
    if (
      this.state.mode === 'Text' ||
      this.state.mode === 'TextAndConnections' ||
      this.state.connectionsMode === 'Advanced Tools'
    ) {
      const ref = this.state.currentlyVisibleRef;
      Sefaria.getTextFromCurrVersions(
        ref,
        this.state.currVersions,
        this.props.translationLanguagePreference,
        true
      ).then((data) => {
        this.setState({ data: data });
      });
    }
  }
  componentDidMount() {
    this.conditionalSetTextData();
    if (this.shouldAutoOpenMySiddur() && (this.props.claimMySiddur?.() ?? true)) {
      this.setState({ mySiddurOpener: 'auto' });
    }
    window.addEventListener('resize', this.setWidth);
    this.setWidth();
    if (this.props.panelPosition) {
      //Focus on the first focusable element of the newly loaded panel. Mostly for a11y
      const curPanel = $('.readerPanel')[this.props.panelPosition];
      $(curPanel).find(':focusable').first().focus();
    }
  }
  componentWillUnmount() {
    window.removeEventListener('resize', this.setWidth);
    if (this.state.mySiddurOpener) {
      this.props.onMySiddurChange?.(false);
    }
  }
  componentWillReceiveProps(nextProps) {
    if (nextProps.searchQuery && this.state.menuOpen !== 'search') {
      this.openSearch(nextProps.searchQuery);
    }
    if (this.state.menuOpen !== nextProps.initialMenu) {
      this.setState({ menuOpen: nextProps.initialMenu });
    }
    this.setState(nextProps.initialState);
  }
  componentDidUpdate(prevProps, prevState) {
    if (prevProps.layoutWidth !== this.props.layoutWidth) {
      this.setWidth();
    }
    if ($('*:focus').length == 0 && this.props.multiPanel && $('body').hasClass('user-is-tabbing')) {
      const curPanel = $('.readerPanel')[$('.readerPanel').length - 1];
      $(curPanel).find(':focusable').first().focus();
    }
    this.replaceHistory = false;
    if (this.state.displaySettingsOpen) {
      $('.readerOptionsPanel').find('.on:focusable').first().focus();
    }
    if (
      !Sefaria.areBothVersionsEqual(prevState.currVersions, this.state.currVersions) ||
      this.state.currentlyVisibleRef !== prevState.currentlyVisibleRef ||
      this.state.connectionsMode !== prevState.connectionsMode
    ) {
      this.conditionalSetTextData();
    }
    if (this.shouldLayoutUpdate(prevState)) {
      const newLayout = this.state.data.primaryDirection === 'rtl' ? 'heRight' : 'heLeft';
      this.setOption('biLayout', newLayout);
    }
    if (!!prevState.mySiddurOpener !== !!this.state.mySiddurOpener) {
      this.props.onMySiddurChange?.(!!this.state.mySiddurOpener);
    }
    if (this.shouldAutoOpenMySiddur() && (this.props.claimMySiddur?.() ?? true)) {
      this.setState({ mySiddurOpener: 'auto' });
    }
  }
  shouldLayoutUpdate(prevState) {
    //when we switch to two rtl (or ltr) texts and layout is side by side, we want the primary to be first
    const [data, prevData] = [this.state.data, prevState.data];
    return (
      this.getContentLanguageOverride() === 'bilingual' &&
      this.state.settings.biLayout !== 'stacked' &&
      data !== null &&
      (data?.primaryDirection !== prevData?.primaryDirection ||
        data?.translationDirection !== prevData?.translationDirection) &&
      data?.primaryDirection === data?.translationDirection
    );
  }
  conditionalSetState(state) {
    // Set state either in the central app or in the local component.
    // If setCentralState function is present, then this ReaderPanel's state is managed from within the ReaderApp component.
    // If it is not present, then the state for this ReaderPanel is managed from the component itself.
    if (this.props.setCentralState) {
      this.props.setCentralState(state, this.replaceHistory);
      this.replaceHistory = false;
    } else {
      this.setState(state);
    }
  }
  onError(message) {
    if (this.props.onError) {
      this.props.onError(message);
      return;
    }
    this.setState({ error: message });
  }
  getContentLanguageOverride() {
    // Determines the actual content language used inside this ReaderPanel.
    // Because it's called in the constructor, assume state isnt necessarily defined and pass
    // variables mode and menuOpen manually
    const { mode, menuOpen, connectionsMode } = this.state;
    const originalLanguage = this.state.settings.language;
    let contentLangOverride = originalLanguage;
    if (['topics', 'allTopics', 'calendars', 'collection'].includes(menuOpen)) {
      //  "story_editor",
      // Always bilingual for English interface, always Hebrew for Hebrew interface
      contentLangOverride = Sefaria.interfaceLang === 'english' ? 'bilingual' : 'hebrew';
    } else if ((mode === 'Connections' && connectionsMode !== 'TextList') || !!menuOpen) {
      // Always Hebrew for Hebrew interface, treat bilingual as English for English interface
      contentLangOverride =
        Sefaria.interfaceLang === 'hebrew' ? 'hebrew' : originalLanguage === 'bilingual' ? 'english' : originalLanguage;
    }
    return contentLangOverride;
  }
  getContentLanguageOverrideStateful() {
    // same as getContentLanguageOverride() but relies on values in this.state
    return this.getContentLanguageOverride(this.state.settings.language, this.state.mode, this.state.menuOpen);
  }
  clonePanel(panel) {
    // Todo: Move the multiple instances of this out to a utils file
    return Sefaria.util.clone(panel);
  }
  handleBaseSegmentClick(ref, showHighlight = true) {
    if (this.state.mode === 'TextAndConnections') {
      this.closeConnectionsInPanel();
    } else if (this.state.mode === 'Text') {
      Sefaria.track.event('Reader', 'Open Connections Panel', ref);
      if (this.props.multiPanel) {
        this.conditionalSetState({ showHighlight: showHighlight });
        this.props.onSegmentClick(ref);
      } else {
        this.openConnectionsInPanel(ref);
      }
    }
  }
  handleSheetSegmentClick(source) {
    const highlightedRefs = source.ref
      ? Sefaria.splitRangingRef(source.ref)
      : [`Sheet ${this.state.sheetID}:${source.node}`];
    this.conditionalSetState({ highlightedNode: source.node, highlightedRefs });
  }
  handleCitationClick(citationRef, textRef, replace, currVersions) {
    if (this.props.multiPanel) {
      this.props.onCitationClick(citationRef, textRef, replace, currVersions);
    } else {
      this.showBaseText(citationRef, replace, currVersions, [], true);
    }
  }
  handleLinkerAdminCitationClick(sourceRef, lang, charRange, spans) {
    // For ambiguous citations several spans share a charRange; prefer the option the disambiguator
    // kept (llm_ambiguous_option_valid !== false) rather than blindly taking the first.
    const span = spans?.find((s) => s.llm_ambiguous_option_valid !== false) || spans?.[0];
    if (!span) {
      return;
    }
    const connectionData = {
      linkerAdminSpan: { ...span, sourceRef, lang, charRange },
    };
    Sefaria._linkerAdminSelectedCitation = connectionData;
    this.openConnectionsPanel([sourceRef], { connectionsMode: 'LinkerAdmin', connectionData });
    const url = new URL(window.location.href);
    Sefaria.util.setLinkerAdminUrlParams(url.searchParams);
    history.replaceState(history.state, document.title, url.pathname + url.search + url.hash);
  }
  handleTextListClick(ref, replaceHistory, currVersions) {
    this.showBaseText(ref, replaceHistory, currVersions, [], false); // don't attempt to convert commentary to base ref when opening from connections panel
  }
  openConnectionsPanel(ref, additionalState) {
    /**
     * Decides whether to open a new connections panel or to open connections in the current panel
     * depending on whether we're in multi-panel mode
     */
    if (this.props.multiPanel) {
      this.props.openConnectionsPanel(ref, additionalState);
    } else {
      this.openConnectionsInPanel(ref, additionalState);
    }
  }
  openConnectionsInPanel(ref, additionalState) {
    let refs = typeof ref == 'string' ? [ref] : ref;
    this.replaceHistory = this.state.mode === 'TextAndConnections'; // Don't push history for change in Connections focus
    let newState = { highlightedRefs: refs, mode: 'TextAndConnections' };
    if (additionalState) {
      newState = { ...newState, ...additionalState };
    }
    this.conditionalSetState(newState, this.replaceHistory);
  }
  onNamedEntityClick(slug, textRef, namedEntityText) {
    // make sure text list is highlighted for segment with named entity
    this.setTextListHighlight(textRef, true);

    // decide whether to open side panel in current panel or in new panel based on whether app is multipanel
    const namedEntityState = {
      connectionsMode: 'Lexicon',
      selectedNamedEntity: slug,
      selectedNamedEntityText: namedEntityText,
    };
    if (this.props.multiPanel) {
      this.props.openNamedEntityInNewPanel(textRef, namedEntityState);
    } else {
      this.openConnectionsInPanel([textRef], namedEntityState);
    }
  }
  closeConnectionsInPanel() {
    // Return to the original text in the ReaderPanel contents
    this.conditionalSetState({ highlightedRefs: [], mode: 'Text' });
  }
  handleSheetClick(sheet, highlightedNode, highlightedRefsInSheet) {
    this.conditionalSetState({
      mode: 'Sheet',
      sheetID: typeof sheet === 'object' ? sheet.id : sheet, // latter case is for when 'sheet' passed is ID
      highlightedNode,
      highlightedRefsInSheet,
      menuOpen: null,
    });
  }
  setPreviousSettings(backButtonSettings) {
    this.setState({ backButtonSettings });
  }
  showBaseText(
    ref,
    replaceHistory,
    currVersions = { en: null, he: null },
    filter = [],
    convertCommentaryRefToBaseRef = true,
    forceOpenCommentaryPanel = false
  ) {
    /* Set the current primary text `ref`, which may be either a string or an array of strings.
     * @param {bool} `replaceHistory` - whether to replace browser history rather than push for this change
     * @param {bool} `convertCommentaryRefToBaseRef` - whether to try to convert commentary refs like "Rashi on Genesis 3:2" to "Genesis 3:2"
     * @param {bool} `forceOpenCommentaryPanel` - see `Sefaria.isCommentaryRefWithBaseText()`
     */
    if (!ref) {
      return;
    }
    this.replaceHistory = Boolean(replaceHistory);
    convertCommentaryRefToBaseRef = this.state.compare ? false : convertCommentaryRefToBaseRef;
    // console.log("showBaseText", ref, replaceHistory);
    if (this.state.mode === 'Connections' && this.props.masterPanelLanguage === 'bilingual') {
      // Connections panels are forced to be mono-lingual. When opening a text from a connections panel,
      // allow it to return to bilingual.
      this.state.settings.language = 'bilingual';
    }
    let refs;
    if (!Array.isArray(ref)) {
      const oRef = Sefaria.parseRef(ref);
      if (oRef.book === 'Sheet') {
        this.openSheet(ref);
        return;
      }
      refs = [ref];
    } else {
      refs = ref;
    }
    if (this.replaceHistory) {
      this.props.saveLastPlace(
        { mode: 'Text', refs, currVersions, settings: this.state.settings },
        this.props.panelPosition
      );
    }
    this.props.openPanelAt(
      this.props.panelPosition,
      ref,
      currVersions,
      { settings: this.state.settings },
      true,
      convertCommentaryRefToBaseRef,
      this.replaceHistory,
      false,
      forceOpenCommentaryPanel
    );
  }
  openSheet(sheetRef, replaceHistory) {
    this.replaceHistory = Boolean(replaceHistory);
    const parsedRef = Sefaria.parseRef(sheetRef);
    let [sheetID, sheetNode] = parsedRef.sections;
    sheetID = parseInt(sheetID);
    sheetNode = sheetNode ? parseInt(sheetNode) : null;
    if (this.replaceHistory) {
      // Replacing sheet history occurs after sheet data has been loaded,
      // when we have all the data we need to store history.
      this.props.saveLastPlace({ mode: 'Sheet', sheetID, settings: this.state.settings }, this.props.panelPosition);
    }
    this.conditionalSetState({
      mode: 'Sheet',
      sheetID,
      highlightedNode: sheetNode,
      menuOpen: null,
    });
  }
  updateTextColumn(refs) {
    // Change the refs in the current TextColumn, for infinite scroll up/down.
    this.replaceHistory = true;
    this.conditionalSetState({ refs: refs });
  }
  setTextListHighlight(refs, showHighlight) {
    refs = typeof refs === 'string' ? [refs] : refs;
    this.replaceHistory = true;
    if (!Sefaria.util.object_equals(refs, this.state.highlightedRefs)) {
      this.props.closeNamedEntityInConnectionPanel();
    }
    this.conditionalSetState({ highlightedRefs: refs, showHighlight: showHighlight });
    this.props.setTextListHighlight(refs);
  }
  setFocusedText(refs) {
    refs = typeof refs === 'string' ? [refs] : refs;
    this.replaceHistory = true;
    this.conditionalSetState({ highlightedRefs: refs });
    if (this.props.multiPanel) {
      this.props.setTextListHighlight(refs);
    }
  }
  updateCollectionName(name) {
    // Replace history with collection name, which may be loaded from API with slug
    // after the CollectionPage has initiall rendered.
    this.replaceHistory = true;
    this.conditionalSetState({ collectionName: name });
  }
  setSelectedWords(words) {
    words = typeof words !== 'undefined' && words.length ? words : '';
    words = words.trim();
    this.replaceHistory = false;
    if (this.props.multiPanel) {
      this.props.setSelectedWords(words);
    } else {
      this.conditionalSetState({ selectedWords: words });
    }
  }
  clearSelectedWords() {
    this.replaceHistory = false;
    if (this.props.multiPanel) {
      this.props.clearSelectedWords();
    } else {
      this.conditionalSetState({ selectedWords: '' });
    }
  }
  closeMenus() {
    let state = {
      // If there's no content to show, return to navigation
      menuOpen: this.state.refs.slice(-1)[0] ? null : 'navigation',
      navigationCategories: null,
      navigationTopicCategory: null,
    };
    this.conditionalSetState(state);
  }
  closeSheetMetaData() {
    let state = {
      menuOpen: null,
      mode: 'Sheet',
      navigationCategories: null,
      navigationTopicCategory: null,
    };
    this.conditionalSetState(state);
  }
  openMenu(menu) {
    this.conditionalSetState({
      menuOpen: menu,
      mode: 'Text',
      initialAnalyticsTracked: false,
      navigationCategories: null,
      navigationTopic: null,
      navigationTopicTitle: null,
      topicTitle: null,
    });
  }
  isSiddurText() {
    // A siddur text is showing (not a table of contents): flag on, a text open, and its book
    // tagged with a nusach. Nothing is tagged until the tagging script runs in an environment.
    return (
      isSiddurPersonalizationOn() &&
      ['Text', 'TextAndConnections'].includes(this.state.mode) &&
      !this.state.menuOpen &&
      !!nusachOfBook(this.currentBook())
    );
  }
  shouldAutoOpenMySiddur() {
    // My Siddur opens by itself the first time a reader with no choice views a siddur text, once
    // nothing else covers the page. `pageCovered` is null until ReaderApp mounts, so this never
    // happens in the server render.
    return (
      !this.state.mySiddurOpener &&
      !this.state.mySiddurDismissed &&
      this.props.pageCovered === false &&
      this.isSiddurText() &&
      !hasChoice() &&
      !isPickerSeen()
    );
  }
  openMySiddur(opener) {
    this.setState({ mySiddurOpener: opener });
  }
  mySiddurButtonNusach() {
    // The open book's nusach on every siddur text page, with or without a saved choice: it turns on the header's
    // settings-2 button and the display menu's My Siddur section. Null on anything else (flag off, a table of
    // contents, any other book).
    return this.isSiddurText() ? nusachOfBook(this.currentBook()) : null;
  }
  openMySiddurFromButton() {
    this.openMySiddur('button');
  }
  closeMySiddur() {
    this.setState({ mySiddurOpener: null, mySiddurDismissed: true });
  }
  handleMySiddurClose() {
    // ×, Escape or the overlay: the reader keeps the page, and it does not open by itself again this visit.
    markPickerSeen();
    this.closeMySiddur();
  }
  mySiddurRef() {
    // The ref the reader is actually looking at. Scrolling sets currentlyVisibleRef to the section only,
    // and the segment being read to highlightedRefs: prefer that segment while it is inside the section,
    // so a switch lands on the prayer being read, not the first prayer of a section that holds several.
    const section = this.state.currentlyVisibleRef;
    const segment = (this.state.highlightedRefs || [])[0];
    if (section && segment && segment.startsWith(section) && /^[ :]\d/.test(segment.slice(section.length))) {
      return segment;
    }
    return section || this.currentRef();
  }
  saveMySiddurChoice(nusach, book) {
    // Save to my account, logged in: save, then point out My Siddur's new place in the menu.
    // Only once the save went through: the note says "Your siddur is saved". /api/profile reports a refusal
    // as {error} with a 200.
    const saving = this.applyMySiddurChoice(nusach, book);
    trackSave(saving, book);
    saving.then(
      (response) => !response?.error && markMySiddurMenuNotePending(),
      (error) => console.error('My Siddur: the choice was not saved', error)
    );
  }
  applyMySiddurChoice(nusach, book) {
    // Save (logged in) or keep for the visit (logged out), then open the chosen siddur at the
    // reader's place if it is not the one open, through the app's own navigation. Returns the save's promise.
    const saving = setChoice(nusach, book);
    this.closeMySiddur();
    this.switchMySiddurTo(book);
    return saving;
  }
  continueWithoutSaving(nusach, book) {
    // Continue without saving: open the chosen siddur now, keep nothing for next time. Logged in, the
    // profile is left as it is; logged out, the choice lives only in this visit's session cookies
    // (there is no saving without an account). Either way the sheet doesn't open by itself again.
    markPickerSeen();
    if (Sefaria._uid) {
      this.closeMySiddur();
      this.switchMySiddurTo(book);
      return;
    }
    this.applyMySiddurChoice(nusach, book);
  }
  switchMySiddurTo(book) {
    // Open `book` at the reader's place, through the app's own navigation.
    if (book === this.currentBook()) {
      return;
    }
    switchRef(this.mySiddurRef(), book).then((result) => {
      if (!result || result.error || !this.props.openURL) {
        return;
      }
      this.props.onMySiddurSwitched?.(result.how);
      this.props.openURL(switchUrl(result, book), true);
    });
  }
  loginWithMySiddurChoice(nusach, book) {
    // Login or registration with the choice chained: login's `next` is the save-on-login view,
    // whose own `next` is where the reader lands (the switched place when the siddur changes).
    // The sheet stays up, its buttons off, while the switch is looked up, so the siddur does not
    // show again in between; then ReaderApp swaps the page for its login page in one step.
    setChoice(nusach, book);
    this.setState({ mySiddurLeaving: true });
    const goToLogin = (landing) =>
      this.props.onMySiddurLogin?.(withNext('/login', saveChoicePath(nusach, book, landing)));
    const here = Sefaria.util.currentPath();
    if (book === this.currentBook()) {
      goToLogin(here);
      return;
    }
    switchRef(this.mySiddurRef(), book).then(
      (result) => goToLogin(result && !result.error ? switchUrl(result, book) : here),
      () => goToLogin(here)
    );
  }
  setNavigationCategories(categories) {
    this.conditionalSetState({ navigationCategories: categories });
  }
  setNavigationTopic(topic, topicTitle) {
    this.conditionalSetState({
      menuOpen: 'topics',
      navigationTopicCategory: topic,
      navigationTopicTitle: topicTitle,
      navigationTopic: null,
      topicTitle: null,
      navigationCategories: null,
    });
  }
  setCollectionTag(tag) {
    this.conditionalSetState({ collectionTag: tag });
  }
  setFilter(filter, updateRecent) {
    // Sets the current filter for Connected Texts (TextList)
    // If updateRecent is true, include the current setting in the list of recent filters.
    if (this.props.setConnectionsFilter) {
      this.props.setConnectionsFilter(filter, updateRecent);
    } else {
      if (updateRecent && filter) {
        if (Sefaria.util.inArray(filter, this.state.recentFilters) !== -1) {
          this.state.recentFilters.toggle(filter);
        }
        this.state.recentFilters = [filter].concat(this.state.recentFilters);
      }
      filter = filter ? [filter] : [];
      this.conditionalSetState({
        recentFilters: this.state.recentFilters,
        filter: filter,
        connectionsMode: 'TextList',
      });
    }
  }
  setVersionFilter(filter, prevConnectionsMode) {
    if (this.props.setVersionFilter) {
      this.props.setVersionFilter(filter, prevConnectionsMode);
    } else {
      const filtInd = Sefaria.util.inArray(filter, this.state.recentVersionFilters);
      if (filtInd === -1) {
        this.state.recentVersionFilters = [filter].concat(this.state.recentVersionFilters);
      }
      filter = filter ? [filter] : [];
      this.conditionalSetState({
        recentVersionFilters: this.state.recentVersionFilters,
        versionFilter: filter,
        connectionsMode: 'Translation Open',
      });
    }
  }
  setWebPagesFilter(filter) {
    this.conditionalSetState({ webPagesFilter: filter, connectionsMode: 'WebPagesList' });
  }
  setTopic(navigationTopic, topicTitle) {
    this.conditionalSetState({
      menuOpen: 'topics',
      navigationTopicCategory: null,
      topicTestVersion: this.props.topicTestVersion,
      navigationTopic,
      topicTitle,
    });
  }
  openCompareTextTOC(title) {
    // Opens the book TOC in a compare panel
    console.log('openCompareTextTOC');
    this.conditionalSetState({
      menuOpen: 'book toc',
      compare: true,
      bookRef: title,
      previousCategories: this.state.navigationCategories,
    });
  }
  toggleLanguage() {
    if (this.state.settings.language === 'hebrew') {
      this.setOption('language', 'english');
      if (Sefaria.site) {
        Sefaria.track.event('Reader', 'Change Language', 'english');
      }
    } else {
      this.setOption('language', 'hebrew');
      if (Sefaria.site) {
        Sefaria.track.event('Reader', 'Change Language', 'hebrew');
      }
    }
  }
  openSearch(query) {
    this.conditionalSetState({
      menuOpen: 'search',
      searchQuery: query,
    });
  }
  showGuide() {
    // Force the guide overlay to show
    this.setState({ forceGuideOverlay: true });
  }
  closeGuideOverlay() {
    // Reset the force guide overlay state when guide is closed
    this.setState({ forceGuideOverlay: false });
  }
  getGuideType() {
    /**
     * CENTRAL GUIDE MAPPING - This is the one place to update when adding new guides
     *
     * This function determines which guide (if any) should be shown based on current state.
     * When adding a new guide:
     * 1. Add a new entry to the GUIDE_MAPPINGS array below
     * 2. Ensure the guideType matches what you'll use in the guide data/API
     * 3. Define the condition function that determines when this guide should show
     *
     * @returns {string|null} The guide type to show, or null if no guide should be shown
     */

    // Global conditions that apply to ALL guides
    // Don't show on mobile or in resource panels
    if (!this.props.multiPanel || this.props.panelPosition !== 0) {
      return null;
    }

    // Define all available guides and their conditions
    // ORDER MATTERS: First matching condition will be used
    const GUIDE_MAPPINGS = [
      {
        guideType: 'editor',
        condition: (state, props) => {
          if (state.mode !== 'Sheet') return false;
          return shouldUseEditor(state.sheetID);
        },
      },
      // Add new guides here following the same pattern:
      // {
      //   guideType: "reader",
      //   condition: (state, props) => /* your condition */
      // },
    ];

    // Check each guide mapping and return the first match
    for (const mapping of GUIDE_MAPPINGS) {
      if (mapping.condition(this.state, this.props)) {
        return mapping.guideType;
      }
    }

    // No guide should be shown
    return null;
  }
  setDisplaySettingsOpen(bool) {
    this.conditionalSetState({ displaySettingsOpen: bool });
  }
  getLayoutCategory() {
    const category = this.currentCategory();
    return category === 'Tanakh' || category === 'Talmud' ? 'layout' + category : 'layoutDefault';
  }
  setOption(option, value) {
    if (option === 'fontSize') {
      const step = 1.15;
      const size = this.state.settings.fontSize;
      value = value === 'smaller' ? size / step : size * step;
    } else if (option === 'layout') {
      option = this.getLayoutCategory();
    }

    this.state.settings[option] = value;
    let state = { settings: this.state.settings };
    if (option !== 'fontSize') {
      state.displaySettingsOpen = false;
    }
    if (option === 'language') {
      $.cookie('contentLang', value, { path: '/' });
      this.replaceHistory = true;
      this.props.setDefaultOption && this.props.setDefaultOption(option, value);
    }
    $.cookie(option, value, { path: '/' });
    this.conditionalSetState(state);
  }
  setConnectionsMode(mode, connectionData = null) {
    let loginRequired = {
      'Add Connection': 1,
    };
    if (mode == 'Add Connection' && this.props.allOpenRefs.length == 1) {
      this.props.openComparePanel(true);
      return;
    }
    Sefaria.track.event('Tools', mode + ' Click'); // TODO Shouldn't be tracking clicks here, this function is called programmatically
    if (!Sefaria._uid && mode in loginRequired) {
      Sefaria.track.event('Tools', 'Prompt Login');
      mode = 'Login';
    }
    let state = { connectionsMode: mode };
    if (mode === 'Resources') {
      this.setFilter();
    }
    state['connectionData'] = connectionData ? connectionData : null;
    this.conditionalSetState(state);
  }
  setConnectionsCategory(category) {
    this.setFilter(category, false); // Set filter so that basetext shows link dots according to this category
    this.conditionalSetState({ connectionsCategory: category, connectionsMode: 'ConnectionsList' });
  }
  editNote(note) {
    this.conditionalSetState({
      connectionsMode: 'Edit Note',
      noteBeingEdited: note,
    });
  }
  setWidth() {
    this.setState({ width: $(ReactDOM.findDOMNode(this)).width() });
    //console.log("Setting panel width", this.width);
  }
  setCurrentlyVisibleRef(ref) {
    this.replaceHistory = true;
    //var ref = this.state.highlightedRefs.length ? Sefaria.normRef(this.state.highlightedRefs) : ref;
    this.conditionalSetState({
      currentlyVisibleRef: ref,
    });
  }
  setLinkerEditorBook(book) {
    this.replaceHistory = false;
    this.conditionalSetState({ linkerEditorBook: book });
  }
  setSettingsTab(tab) {
    this.replaceHistory = false;
    this.conditionalSetState({ settingsTab: tab });
  }
  setDeveloperProjectId(projectId) {
    this.replaceHistory = false;
    this.conditionalSetState({ developerProjectId: projectId });
  }
  setTab(tab, replaceHistoryIfReaderAppUpdated = false) {
    // There is a race condition such that when navigating to a new page that has a TabView component, sometimes TabView
    // mounts before ReaderApp's componentDidUpdate gets called, which results in setTab calling conditionalSetState
    // before the previous page's history state has been pushed to the history object. If this happens, we want
    // this.replaceHistory to be false so that we don't override the previous page's history.
    // If history.state.panels[0].mode is undefined, we know that conditionalSetState has been called already, and we
    // can replace the history state. Otherwise, we want to push the history state, so we set replaceHistory to false.
    this.replaceHistory = replaceHistoryIfReaderAppUpdated
      ? history.state
        ? !history.state.panels[0].mode
        : true // on page load history state may not yet exist -- in that case force update
      : false;
    this.conditionalSetState({ tab: tab });
  }
  onSetTopicSort(topicSort) {
    this.conditionalSetState({ topicSort });
  }
  currentMode() {
    return this.state.mode;
  }
  currentRef() {
    // Returns a string of the current ref, the first if there are many
    return this.state.refs && this.state.refs.length
      ? this.state.refs[0]
      : this.state.highlightedRefs && this.state.highlightedRefs
        ? this.state.highlightedRefs[0]
        : null;
  }
  currentBook() {
    let data = this.state.data;
    if (data) {
      return data.indexTitle;
    } else {
      let pRef = Sefaria.parseRef(this.currentRef());
      return 'index' in pRef ? pRef.index : 'book' in pRef ? pRef.book : null;
    }
  }
  currentCategory() {
    if (this.state.mode == 'Sheet') {
      return 'Sheets';
    } else {
      const book = this.currentBook();
      return Sefaria.index(book) ? Sefaria.index(book)['primary_category'] : null;
    }
  }
  currentLayout() {
    if (this.state.settings.language == 'bilingual') {
      return this.state.width > 500 ? this.state.settings.biLayout : 'stacked';
    }
    // dont allow continuous mode in sidebar since it's currently not possible to control layout from sidebar
    if (this.state.mode === 'Connections') {
      return 'segmented';
    }
    const option = this.getLayoutCategory();
    return this.state.settings[option];
  }
  handleKeyPress(e) {
    // While My Siddur is open, Escape is the sheet's: it closes the sheet, never the panel.
    if (e.keyCode === 27 && !this.state.mySiddurOpener) {
      this.props.closePanel(e);
    }
  }
  backFromExtendedNotes() {
    let bookRef = this.state.bookRef ? this.state.bookRef : this.currentBook();
    this.props.backFromExtendedNotes(bookRef, this.state.currVersions);
  }
  whereIsElementInViewport(element) {
    const elementbbox = element.getBoundingClientRect();
    const vh = Math.max(document.documentElement.clientHeight || 0, window.innerHeight || 0);
    if (elementbbox.top >= 200 && elementbbox.bottom < vh) {
      return 'in viewport';
    }
    if (elementbbox.bottom >= vh / 2 && element) {
      return 'past half';
    }
  }
  getHighlightedByScrollPos() {
    let segmentToHighlight = null;

    const segments = this.readerContentRef.current.querySelectorAll('.sheetItem');

    for (let segment of segments) {
      const elementLoc = this.whereIsElementInViewport(segment);
      if (elementLoc === 'in viewport' || elementLoc === 'past half') {
        segmentToHighlight = segment;
        break;
      }
    }

    return segmentToHighlight;
  }
  openSidePanel() {
    const highlighted = this.getHighlightedByScrollPos();
    highlighted.click();
  }
  getPanelType() {
    const { menuOpen, tab, navigationTopic, navigationTopicCategory } = this.state;
    if (menuOpen === 'topics') {
      if (navigationTopicCategory) {
        return 'Topic Navigation';
      } else if (navigationTopic) {
        return `${menuOpen}_${tab}`;
      } else {
        return 'Topic Landing';
      }
    }
  }
  getPanelName() {
    const { menuOpen, navigationTopic, navigationTopicCategory } = this.state;
    if (menuOpen === 'topics') {
      return navigationTopicCategory || navigationTopic || 'Explore by Topic';
    }
  }
  getPanelNumber() {
    // TODO update for commentary panels
    return this.props.panelPosition + 1;
  }
  getAnalyticsData() {
    return {
      panel_type: this.getPanelType(),
      panel_number: this.getPanelNumber(),
      content_lang: this.getContentLanguageOverrideStateful(),
      panel_name: this.getPanelName(),
    };
  }
  render() {
    if (this.state.error) {
      return (
        <div ref={this.readerContentRef} className="readerContent">
          <div className="readerError">
            <span className="int-en">
              Something went wrong! Please use the back button or the menus above to get back on track.
            </span>
            <span className="int-he">
              ארעה תקלה במערכת. אנא חזרו לתפריט הראשי או אחורנית על ידי שימוש בכפתורי התפריט או החזור.
            </span>
            <div className="readerErrorText">
              <span className="int-en">Error Message: </span>
              <span className="int-he">שגיאה: </span>
              {this.state.error}
            </div>
          </div>
        </div>
      );
    }

    let items = [];
    let menu = null;
    const style = { fontSize: this.state.settings.fontSize + '%' };
    const readerPanelContextData = {
      language: this.getContentLanguageOverride(),
      isMenuOpen: this.state.displaySettingsOpen,
      setIsMenuOpen: this.setDisplaySettingsOpen,
      setOption: this.setOption,
      textsData: this.state.data,
      layout: this.currentLayout(),
      panelMode: this.state.mode,
      aliyotShowStatus: this.state.settings.aliyotTorah,
      vowelsAndCantillationState: this.state.settings.vowels,
      punctuationState: this.state.settings.punctuationTalmud,
      width: this.state.width,
      panelPosition: this.props.panelPosition,
    };
    const contextContentLang = { language: this.getContentLanguageOverrideStateful() };

    if (this.state.mode === 'Text' || this.state.mode === 'TextAndConnections') {
      const oref = Sefaria.parseRef(this.state.refs[0]);
      const showHighlight = this.state.showHighlight || this.state.highlightedRefs.length > 1;
      const index = oref && oref.index ? Sefaria.index(oref.index) : null;
      const [textColumnBookTitle, heTextColumnBookTitle] = index ? [index.title, index.heTitle] : [null, null];
      items.push(
        <TextColumn
          panelPosition={this.props.panelPosition}
          srefs={this.state.refs.slice()}
          currVersions={this.state.currVersions}
          highlightedRefs={this.state.highlightedRefs}
          currentlyVisibleRef={this.state.currentlyVisibleRef}
          showHighlight={showHighlight}
          basetext={true}
          bookTitle={textColumnBookTitle}
          heBookTitle={heTextColumnBookTitle}
          withContext={true}
          loadLinks={true}
          prefetchNextPrev={true}
          multiPanel={this.props.multiPanel}
          mode={this.state.mode}
          settings={Sefaria.util.clone(this.state.settings)}
          hasSidebar={this.props.hasSidebar}
          interfaceLang={this.props.interfaceLang}
          setOption={this.setOption}
          showBaseText={this.showBaseText}
          updateTextColumn={this.updateTextColumn}
          onSegmentClick={this.handleBaseSegmentClick}
          onCitationClick={this.handleCitationClick}
          onLinkerAdminCitationClick={this.handleLinkerAdminCitationClick}
          onNamedEntityClick={this.onNamedEntityClick}
          setTextListHighlight={this.setTextListHighlight}
          setCurrentlyVisibleRef={this.setCurrentlyVisibleRef}
          setSelectedWords={this.setSelectedWords}
          selectedWords={this.state.selectedWords}
          panelsOpen={this.props.panelsOpen}
          layoutWidth={this.props.layoutWidth}
          filter={this.state.filter}
          textHighlights={this.state.textHighlights}
          unsetTextHighlight={this.props.unsetTextHighlight}
          translationLanguagePreference={this.props.translationLanguagePreference}
          navigatePanel={this.props.navigatePanel}
          key={`${textColumnBookTitle ? textColumnBookTitle : 'empty'}-TextColumn`}
        />
      );
    }
    if (this.state.mode === 'Sheet') {
      menu = (
        <Sheet
          panelPosition={this.props.panelPosition}
          id={this.state.sheetID}
          key={'sheet-' + this.state.sheetID}
          multiPanel={this.props.multiPanel}
          highlightedNode={this.state.highlightedNode}
          highlightedRefs={this.state.highlightedRefs}
          highlightedRefsInSheet={this.state.highlightedRefsInSheet}
          scrollToHighlighted={this.state.scrollToHighlighted}
          onSegmentClick={this.handleSheetSegmentClick}
          openSheet={this.openSheet}
          setSelectedWords={this.setSelectedWords}
          contentLang={this.state.settings.language}
          style={style}
          historyObject={this.props.getHistoryObject(this.state, false)}
          toggleSignUpModal={this.props.toggleSignUpModal}
          editorSaveState={this.props.editorSaveState}
          setEditorSaveState={this.props.setEditorSaveState}
          showGuide={this.getGuideType() && this.showGuide.bind(this)}
        />
      );
    }

    if (this.state.mode === 'Connections' || this.state.mode === 'TextAndConnections') {
      const langMode = this.props.masterPanelLanguage || this.state.settings.language;
      let data = this.state.data;
      const canEditText =
        data &&
        ((langMode === 'hebrew' && data.heVersionStatus !== 'locked') ||
          (langMode === 'english' && data.versionStatus !== 'locked') ||
          (Sefaria.is_moderator && langMode !== 'bilingual'));
      items.push(
        <ConnectionsPanel
          panelPosition={this.props.panelPosition}
          selectVersion={this.props.selectVersion}
          srefs={this.state.mode === 'Connections' ? this.state.refs.slice() : this.state.highlightedRefs.slice()}
          filter={this.state.filter || []}
          mode={this.state.connectionsMode || 'Resources'}
          recentFilters={this.state.recentFilters}
          connectionsCategory={this.state.connectionsCategory}
          connectionData={this.state.connectionData}
          interfaceLang={this.props.interfaceLang}
          contentLang={this.state.settings.language}
          title={this.currentBook()}
          currentlyVisibleRef={this.state.currentlyVisibleRef}
          currVersions={this.state.currVersions}
          fullPanel={this.props.multiPanel}
          multiPanel={this.props.multiPanel}
          allOpenRefs={this.props.allOpenRefs}
          canEditText={canEditText}
          setFilter={this.setFilter}
          scrollPosition={this.state.sideScrollPosition || 0}
          setSideScrollPosition={this.props.setSideScrollPosition}
          toggleSignUpModal={this.props.toggleSignUpModal}
          setConnectionsMode={this.setConnectionsMode}
          setConnectionsCategory={this.setConnectionsCategory}
          webPagesFilter={this.state.webPagesFilter}
          setWebPagesFilter={this.setWebPagesFilter}
          nodeRef={this.state.nodeRef}
          closeConectionsInPanel={this.closeConnectionsInPanel}
          handleSheetClick={this.handleSheetClick}
          openNav={this.openMenu.bind(null, 'navigation')}
          editNote={this.editNote}
          noteBeingEdited={this.state.noteBeingEdited}
          onTextClick={this.handleTextListClick}
          onCitationClick={this.handleCitationClick}
          openComparePanel={this.props.openComparePanel}
          closePanel={this.props.closePanel}
          selectedWords={this.state.selectedWords}
          sidebarSearchQuery={this.state.sidebarSearchQuery}
          onSidebarSearchClick={this.props.onSidebarSearchClick}
          selectedNamedEntity={this.state.selectedNamedEntity}
          selectedNamedEntityText={this.state.selectedNamedEntityText}
          clearSelectedWords={this.clearSelectedWords}
          clearNamedEntity={this.props.clearNamedEntity}
          setSidebarSearchQuery={this.props.setSidebarSearchQuery}
          masterPanelLayout={this.props.masterPanelLayout}
          masterPanelLanguage={this.props.masterPanelLanguage}
          masterPanelMode={this.props.masterPanelMode}
          versionFilter={this.state.versionFilter}
          recentVersionFilters={this.state.recentVersionFilters}
          setVersionFilter={this.setVersionFilter}
          viewExtendedNotes={this.props.viewExtendedNotes.bind(null, 'Connections')}
          checkIntentTimer={this.props.checkIntentTimer}
          navigatePanel={this.props.navigatePanel}
          translationLanguagePreference={this.props.translationLanguagePreference}
          setPreviousSettings={this.setPreviousSettings}
          filterRef={this.state.filterRef}
          backButtonSettings={this.state.backButtonSettings}
          key="connections"
        />
      );
    }

    if (this.state.menuOpen === 'navigation') {
      const openNav = this.state.compare ? this.props.openComparePanel : this.openMenu.bind(null, 'navigation');
      const openTextTOC = this.state.compare ? this.openCompareTextTOC : null;

      menu = (
        <TextsPage
          key={
            this.state.navigationCategories
              ? this.state.navigationCategories.join('-')
              : this.state.navigationTopicCategory
                ? this.state.navigationTopicCategory
                : 'navHome'
          }
          compare={this.state.compare}
          multiPanel={this.props.multiPanel}
          categories={this.state.navigationCategories || []}
          settings={this.state.settings}
          setCategories={this.setNavigationCategories}
          openTextTOC={openTextTOC}
          setOption={this.setOption}
          toggleLanguage={this.toggleLanguage}
          onCompareBack={this.props.closePanel}
          openSearch={this.openSearch}
          initialWidth={this.state.width}
          toggleSignUpModal={this.props.toggleSignUpModal}
        />
      );
    } else if (this.state.menuOpen === 'sheetsWithRef') {
      menu = (
        <SheetsWithRefPage
          srefs={this.state.sheetsWithRef}
          searchState={this.state['searchState']}
          updateSearchState={this.props.updateSearchState}
          updateAppliedFilter={this.props.updateSearchFilter}
          updateAppliedOptionField={this.props.updateSearchOptionField}
          updateAppliedOptionSort={this.props.updateSearchOptionSort}
          registerAvailableFilters={this.props.registerAvailableFilters}
          resetSearchFilters={this.props.resetSearchFilters}
          onResultClick={this.handleSheetClick}
        />
      );
    } else if (this.state.menuOpen === 'book toc') {
      const onCompareBack = () => {
        this.conditionalSetState({
          menuOpen: 'navigation',
          navigationCategories: this.state.previousCategories,
        });
      };
      menu = (
        <BookPage
          tab={this.state.tab}
          setTab={this.setTab}
          mode={this.state.menuOpen}
          multiPanel={this.props.multiPanel}
          close={this.closeMenus}
          title={this.state.bookRef}
          currVersions={this.state.currVersions}
          settingsLanguage={this.state.settings.language == 'hebrew' ? 'he' : 'en'}
          toggleLanguage={this.toggleLanguage}
          category={Sefaria.index(this.state.bookRef).primary_category}
          currentRef={this.state.bookRef}
          compare={this.state.compare}
          onCompareBack={onCompareBack}
          narrowPanel={!this.props.multiPanel}
          key={this.state.bookRef}
          selectVersion={this.props.selectVersion}
          showBaseText={this.showBaseText}
          viewExtendedNotes={this.props.viewExtendedNotes.bind(null, 'toc')}
        />
      );
    } else if (this.state.menuOpen === 'extended notes' && this.state.mode !== 'Connections') {
      menu = (
        <BookPage
          tab={this.state.tab}
          setTab={this.setTab}
          mode={this.state.menuOpen}
          interfaceLang={this.props.interfaceLang}
          close={this.closeMenus}
          title={this.state.bookRef ? this.state.bookRef : this.currentBook()}
          currVersions={this.state.currVersions}
          settingsLanguage={this.state.settings.language == 'hebrew' ? 'he' : 'en'}
          category={
            Sefaria.index(this.state.bookRef)
              ? Sefaria.index(this.state.bookRef).primary_category
              : this.currentCategory()
          }
          currentRef={this.state.bookRef ? this.state.bookRef : this.state.currentlyVisibleRef}
          narrowPanel={!this.props.multiPanel}
          selectVersion={this.props.selectVersion}
          showBaseText={this.showBaseText}
          backFromExtendedNotes={this.state.mode === 'Connections' ? this.closeMenus : this.backFromExtendedNotes}
        />
      );
    } else if (this.state.menuOpen === 'search' && this.state.searchQuery) {
      menu = (
        <ElasticSearchQuerier
          query={this.state.searchQuery}
          disableAutocorrect={!!this.state.searchDisableAutocorrect}
          onDisableAutocorrect={() => this.conditionalSetState({ searchDisableAutocorrect: true })}
          tab={this.state.tab}
          setTab={this.setTab}
          searchState={this.state['searchState']}
          resetSearchFilters={this.props.resetSearchFilters}
          settings={Sefaria.util.clone(this.state.settings)}
          panelsOpen={this.props.panelsOpen}
          onResultClick={this.props.onSearchResultClick}
          openURL={this.props.openURL}
          toggleLanguage={this.toggleLanguage}
          close={this.props.closePanel}
          onQueryChange={this.props.onQueryChange}
          updateAppliedFilter={this.props.updateSearchFilter}
          updateAppliedOptionField={this.props.updateSearchOptionField}
          updateAppliedOptionSort={this.props.updateSearchOptionSort}
          registerAvailableFilters={this.props.registerAvailableFilters}
          compare={this.state.compare}
        />
      );
    } else if (this.state.menuOpen === 'topics') {
      if (this.state.navigationTopicCategory) {
        menu = (
          <TopicCategory
            topic={this.state.navigationTopicCategory}
            topicTitle={this.state.navigationTopicTitle}
            setTopic={this.setTopic}
            setNavTopic={this.setNavigationTopic}
            interfaceLang={this.props.interfaceLang}
            compare={this.state.compare}
            initialWidth={this.state.width}
            openSearch={this.openSearch}
          />
        );
      } else if (this.state.navigationTopic) {
        menu = (
          <TopicPage
            tab={this.state.tab}
            setTab={this.setTab}
            onSetTopicSort={this.onSetTopicSort}
            topicSort={this.state.topicSort}
            topic={this.state.navigationTopic}
            topicTitle={this.state.topicTitle}
            interfaceLang={this.props.interfaceLang}
            setTopic={this.setTopic}
            setNavTopic={this.setNavigationTopic}
            openTopics={this.openMenu.bind(null, 'topics')}
            showBaseText={this.props.onNavTextClick || this.showBaseText}
            openNav={this.openMenu.bind(null, 'navigation')}
            openSearch={this.openSearch}
            close={this.closeMenus}
            multiPanel={this.props.multiPanel}
            navHome={this.openMenu.bind(null, 'navigation')}
            toggleSignUpModal={this.props.toggleSignUpModal}
            translationLanguagePreference={this.props.translationLanguagePreference}
            topicTestVersion={this.props.topicTestVersion}
            key={'TopicPage'}
          />
        );
      } else {
        if (Sefaria.activeModule === Sefaria.LIBRARY_MODULE) {
          menu = <TopicsLandingPage openTopic={this.props.openTopic} />;
        } else if (Sefaria.activeModule === Sefaria.VOICES_MODULE) {
          menu = (
            <TopicsPage
              key={'TopicsPage'}
              setNavTopic={this.setNavigationTopic}
              multiPanel={this.props.multiPanel}
              initialWidth={this.state.width}
            />
          );
        }
      }
    } else if (this.state.menuOpen === 'allTopics') {
      menu = (
        <TopicPageAll
          interfaceLang={this.props.interfaceLang}
          topicLetter={this.state.navigationTopicLetter}
          intiialWidth={this.state.width}
          setTopic={this.setTopic}
          openNav={this.openMenu.bind(null, 'navigation')}
          close={this.closeMenus}
          multiPanel={this.props.multiPanel}
          toggleLanguage={this.toggleLanguage}
          navHome={this.openMenu.bind(null, 'navigation')}
          key={'TopicPageAll'}
        />
      );
    } else if (this.state.menuOpen === 'notifications') {
      menu = (
        <NotificationsPanel
          setUnreadNotificationsCount={this.props.setUnreadNotificationsCount}
          interfaceLang={this.props.interfaceLang}
        />
      );
    } else if (this.state.menuOpen === 'collection') {
      menu = (
        <CollectionPage
          name={this.state.collectionName}
          setTab={this.setTab}
          tab={this.state.tab}
          slug={this.state.collectionSlug}
          tag={this.state.collectionTag}
          setCollectionTag={this.setCollectionTag}
          width={this.state.width}
          searchInCollection={this.props.searchInCollection}
          toggleLanguage={this.toggleLanguage}
          toggleSignUpModal={this.props.toggleSignUpModal}
          updateCollectionName={this.updateCollectionName}
          navHome={this.openMenu.bind(null, 'navigation')}
          multiPanel={this.props.multiPanel}
          initialWidth={this.state.width}
          interfaceLang={this.props.interfaceLang}
        />
      );
    } else if (this.state.menuOpen === 'collectionsPublic') {
      menu = <PublicCollectionsPage multiPanel={this.props.multiPanel} initialWidth={this.state.width} />;
    } else if (this.state.menuOpen === 'translationsPage') {
      menu = <TranslationsPage translationsSlug={this.state.translationsSlug} />;
    } else if (this.state.menuOpen === 'editCollection') {
      menu = <EditCollectionPage initialData={this.state.collectionData} />;
    } else if (this.state.menuOpen === 'developerEmailConfirmed') {
      menu = <EmailConfirmedPage link={this.state.developerEmailLink} />;
    } else if (this.state.menuOpen === 'developerEmailLink') {
      menu = <EmailLinkPage link={this.state.developerEmailLink} />;
    } else if (this.state.menuOpen === 'user_stats') {
      menu = <UserStats />;
    } else if (this.state.menuOpen === 'settings') {
      menu = (
        <SettingsPage
          tab={this.state.settingsTab}
          projectId={this.state.developerProjectId}
          accountSettings={this.state.accountSettings}
          initialDeveloper={this.state.developer}
          setTab={this.setSettingsTab.bind(this)}
          setProjectId={this.setDeveloperProjectId.bind(this)}
        />
      );
    } else if (this.state.menuOpen === 'modtools') {
      menu = <ModeratorToolsPanel interfaceLang={this.props.interfaceLang} />;
    } else if (this.state.menuOpen === 'linkerEditor') {
      menu = (
        <LinkerEditorPage
          interfaceLang={this.props.interfaceLang}
          initialBook={this.state.linkerEditorBook}
          onBookChange={this.setLinkerEditorBook.bind(this)}
        />
      );
    } else if (['saved', 'history', 'notes'].includes(this.state.menuOpen)) {
      menu = (
        <UserHistoryPanel
          menuOpen={this.state.menuOpen}
          openMenu={this.openMenu}
          openNav={this.openMenu.bind(null, 'navigation')}
          openDisplaySettings={this.openDisplaySettings}
          toggleLanguage={this.toggleLanguage}
          compare={this.state.compare}
          toggleSignUpModal={this.props.toggleSignUpModal}
        />
      );
    } else if (this.state.menuOpen === 'voices') {
      menu = (
        <SheetsHomePage
          setNavTopic={this.setNavigationTopic}
          setTopic={this.setTopic}
          multiPanel={this.props.multiPanel}
          menuOpen={this.state.menuOpen}
          openMenu={this.openMenu}
          openNav={this.openMenu.bind(null, 'navigation')}
          openDisplaySettings={this.openDisplaySettings}
          toggleLanguage={this.toggleLanguage}
          compare={this.state.compare}
          toggleSignUpModal={this.props.toggleSignUpModal}
        />
      );
    } else if (this.state.menuOpen === 'profile') {
      menu = (
        <UserProfile
          profile={this.state.profile}
          tab={this.state.tab}
          setTab={this.setTab}
          toggleSignUpModal={this.props.toggleSignUpModal}
          multiPanel={this.props.multiPanel}
          navHome={this.openMenu.bind(null, 'navigation')}
        />
      );
    } else if (this.state.menuOpen === 'calendars') {
      menu = <CalendarsPage multiPanel={this.props.multiPanel} initialWidth={this.state.width} />;
    }

    let classes = { readerPanel: 1, serif: 1, narrowColumn: this.state.width < 730 };
    classes[readerPanelContextData.language] = 1;
    classes[this.currentLayout()] = 1;
    classes[this.state.settings.color] = 1;
    if (readerPanelContextData.language !== 'bilingual' || !this.state.data?.text?.length) {
      let isPrimaryShown = readerPanelContextData.language === 'hebrew' || !this.state.data?.text?.length;
      let primaryOrTranslation = isPrimaryShown ? 'primary' : 'translation';
      let direction = this.state.data?.[`${primaryOrTranslation}Direction`];
      classes[direction] = 1;
    }
    classes = classNames(classes);

    const sheet = Sefaria.sheets.loadSheetByID(this.state.sheetID);
    const sheetTitle = sheet ? sheet.title.stripHtmlConvertLineBreaks() : null;

    const hideReaderControls =
      this.state.mode === 'TextAndConnections' ||
      this.state.mode === 'Sheet' ||
      this.state.menuOpen ||
      this.props.hideNavHeader;
    return (
      <ReaderPanelContext.Provider value={readerPanelContextData}>
        <div
          ref={this.readerContentRef}
          className={classes}
          onKeyDown={this.handleKeyPress}
          role="region"
          id={'panel-' + this.props.panelPosition}
          data-anl-batch={JSON.stringify(this.getAnalyticsData())}
        >
          {hideReaderControls ? null : (
            <ReaderControls
              showBaseText={this.showBaseText}
              hasSidebar={this.state.hasSidebar}
              toggleSheetEditMode={this.toggleSheetEditMode}
              currentRef={this.state.currentlyVisibleRef}
              highlightedRefs={this.state.highlightedRefs}
              sheetID={this.state.sheetID}
              sheetTitle={sheetTitle}
              currentMode={this.currentMode.bind(this)}
              currentCategory={this.currentCategory}
              currVersions={this.state.currVersions}
              multiPanel={this.props.multiPanel}
              settings={this.state.settings}
              setOption={this.setOption}
              setConnectionsMode={this.setConnectionsMode}
              setConnectionsCategory={this.setConnectionsCategory}
              openMenu={this.openMenu}
              closeMenus={this.closeMenus}
              onTextTitleClick={this.handleBaseSegmentClick}
              onSheetTitleClick={this.handleSheetSegmentClick}
              openMobileNavMenu={this.props.openMobileNavMenu}
              onError={this.onError}
              openConnectionsPanel={this.openConnectionsPanel}
              connectionsMode={
                this.state.filter.length && this.state.connectionsMode === 'Connections'
                  ? 'Connection Text'
                  : this.state.connectionsMode
              }
              connectionsCategory={this.state.connectionsCategory}
              closePanel={this.props.closePanel}
              toggleLanguage={this.toggleLanguage}
              interfaceLang={this.props.interfaceLang}
              mySiddurNusach={this.mySiddurButtonNusach()}
              mySiddurBook={this.currentBook()}
              openMySiddur={this.openMySiddurFromButton}
              toggleSignUpModal={this.props.toggleSignUpModal}
              historyObject={this.props.getHistoryObject(this.state, this.props.hasSidebar)}
              connectionData={this.state.connectionData}
              translationLanguagePreference={this.props.translationLanguagePreference}
              setTranslationLanguagePreference={this.props.setTranslationLanguagePreference}
              data={this.state.data}
              backButtonSettings={this.state.backButtonSettings}
              showGuide={this.getGuideType() && this.showGuide.bind(this)} // Sending null (false) if the guide shouldn't show so we don't show the guide button
            />
          )}

          {items.length > 0 && !menu ? (
            <div className="readerContent" style={style}>
              {items}
            </div>
          ) : null}

          {menu}
          {this.state.mySiddurOpener ? (
            <MySiddurSheet
              currentBook={this.currentBook()}
              loggedIn={!!Sefaria._uid}
              onSave={this.saveMySiddurChoice}
              onContinue={this.continueWithoutSaving}
              onLogin={this.loginWithMySiddurChoice}
              onClose={this.handleMySiddurClose}
              leaving={this.state.mySiddurLeaving}
            />
          ) : null}
          {/* Guide overlay - currently only shows on the sheets editor but can be extended for other guide types */}
          {(() => {
            const guideType = this.getGuideType();
            return (
              guideType && (
                <GuideOverlay
                  onClose={this.closeGuideOverlay.bind(this)}
                  guideType={guideType}
                  forceShow={this.state.forceGuideOverlay}
                />
              )
            );
          })()}
        </div>
      </ReaderPanelContext.Provider>
    );
  }
}
ReaderPanel.propTypes = {
  pageCovered: PropTypes.bool, // something (the promo modal) covers the page; null while unknown
  onMySiddurLogin: PropTypes.func, // ReaderApp.handleMySiddurLogin(path): My Siddur's login page
  claimMySiddur: PropTypes.func, // true for the one panel that may open My Siddur by itself; ReaderApp decides
  onMySiddurChange: PropTypes.func, // (open): My Siddur opened or closed, so ReaderApp holds the promo back
  onMySiddurSwitched: PropTypes.func, // (how): My Siddur switched siddur
  initialState: PropTypes.object,
  interfaceLang: PropTypes.string,
  setCentralState: PropTypes.func,
  onSegmentClick: PropTypes.func,
  onCitationClick: PropTypes.func,
  openNamedEntityInNewPanel: PropTypes.func,
  onNavTextClick: PropTypes.func,
  onSearchResultClick: PropTypes.func,
  openURL: PropTypes.func, // ReaderApp.openURL: routes any in-app path (ref, /texts/…, /topics/…) without a page load
  onUpdate: PropTypes.func,
  onError: PropTypes.func,
  closePanel: PropTypes.func,
  closeMenus: PropTypes.func,
  setConnectionsFilter: PropTypes.func,
  setSideScrollPosition: PropTypes.func,
  setDefaultOption: PropTypes.func,
  selectVersion: PropTypes.func,
  viewExtendedNotes: PropTypes.func,
  backFromExtendedNotes: PropTypes.func,
  unsetTextHighlight: PropTypes.func,
  onQueryChange: PropTypes.func,
  updateSearchFilter: PropTypes.func,
  updateSearchOptionField: PropTypes.func,
  updateSearchOptionSort: PropTypes.func,
  registerAvailableFilters: PropTypes.func,
  searchInCollection: PropTypes.func,
  openComparePanel: PropTypes.func,
  setUnreadNotificationsCount: PropTypes.func,
  highlightedRefs: PropTypes.array,
  multiPanel: PropTypes.bool,
  masterPanelLanguage: PropTypes.string,
  masterPanelLayout: PropTypes.string,
  panelsOpen: PropTypes.number,
  allOpenRefs: PropTypes.array,
  hasSidebar: PropTypes.bool,
  layoutWidth: PropTypes.number,
  setTextListHighlight: PropTypes.func,
  setSelectedWords: PropTypes.func,
  analyticsInitialized: PropTypes.bool,
  setVersionFilter: PropTypes.func,
  saveLastPlace: PropTypes.func,
  checkIntentTimer: PropTypes.func,
  toggleSignUpModal: PropTypes.func.isRequired,
  getHistoryRef: PropTypes.func,
  profile: PropTypes.object,
  masterPanelMode: PropTypes.string,
  masterPanelSheetId: PropTypes.number,
  translationLanguagePreference: PropTypes.string,
  setTranslationLanguagePreference: PropTypes.func.isRequired,
  topicTestVersion: PropTypes.string,
};

// Books whose "Change translation" button has already been reported as shown since the page loaded, in any panel.
// The button is redrawn often (language toggle, menus, the mobile connections panel), so its own lifetime can't be used.
const booksWithTranslationButtonShown = new Set();

class ReaderControls extends Component {
  // The Header of a Reader panel when looking at a text
  // contains controls for display, navigation etc.
  constructor(props) {
    super(props);
    this.state = {
      lastData: null, // see getDerivedStateFromProps
      versionTooltip: null, // the full version line, while it is hovered and cut off with "…"
    };
    this.versionRef = React.createRef();
  }
  // `data` is null for a moment each time a section loads. Until the new text arrives, the version title and the
  // "Change translation" link stay as they were for the last one.
  static getDerivedStateFromProps({ data }) {
    return data ? { lastData: data } : null;
  }
  // A version name that doesn't fit ends in "…"; hovering it shows the whole name in the page's tooltip.
  // Measured on hover, the only time it's needed, so window and panel resizes need no tracking.
  // Screen readers already get the whole name from the text. Escape hides the tooltip (WCAG 1.4.13).
  showVersionTooltip = (e) => {
    if (e?.pointerType === 'touch') {
      return; // a tap has no hover to end, so the tooltip would stay
    }
    const el = this.versionRef.current;
    if (el?.scrollWidth > el?.clientWidth + 1) {
      // Category attribution and version title, as separate words
      const text = [...el.children]
        .map((child) => child.textContent.trim())
        .filter(Boolean)
        .join(' ');
      this.setState({ versionTooltip: text });
      document.addEventListener('keydown', this.hideVersionTooltipOnEscape, true);
    }
  };
  hideVersionTooltip = () => {
    document.removeEventListener('keydown', this.hideVersionTooltipOnEscape, true);
    if (this.state.versionTooltip) {
      this.setState({ versionTooltip: null });
    }
  };
  hideVersionTooltipOnEscape = (e) => {
    if (e.key === 'Escape') {
      e.stopPropagation(); // runs first (capture), so the panel's own Escape doesn't close the panel
      this.hideVersionTooltip();
    }
  };
  openTextConnectionsPanel(e) {
    e.preventDefault();
    if (!this.props.hasSidebar) {
      //Prevent click on title from opening connections panel if its already open
      Sefaria.track.event('Reader', 'Open Connections Panel from Header', this.props.currentRef);
      this.props.onTextTitleClick(this.props.currentRef, false);
    }
  }
  openSheetConnectionsPanel(e) {
    e.preventDefault();
    this.props.onSheetTitleClick(0);
  }
  shouldShowVersion(props) {
    props = props || this.props;
    // maybe one day sheets will have versions (e.g Nachama) but for now, let's ignore that possibility
    return !props.sheetID && (props.settings.language === 'english' || props.settings.language === 'bilingual');
  }
  getTranslation() {
    /**
     * The translation on screen: its title for the header (the short one when there is one), and whether the text has
     * another translation to change to. null when there is no translation, or the text is merged from several versions.
     */
    const data = this.state.lastData;
    if (!data || data.sources) {
      return null;
    }
    const translations = Object.values(data.available_versions || {}).filter((version) => !version.isSource);
    const version = translations.find((version) => version.versionTitle === data.versionTitle);
    if (!version) {
      return null;
    }
    const en = version.shortVersionTitle || version.versionTitle;
    return {
      title: this.props.settings.language === 'hebrew' ? version.shortVersionTitleInHebrew || en : en,
      hasOthers: translations.length > 1,
    };
  }
  // Sends element_shown once per book: the analytics tracker listens higher up, so stopping the event here keeps
  // a book that was already reported from reaching it
  onTranslationButtonShown = (e) => {
    const book = this.state.lastData.indexTitle;
    if (booksWithTranslationButtonShown.has(book)) {
      e.stopPropagation();
    }
    booksWithTranslationButtonShown.add(book);
  };
  // A ref callback, because React has no prop for the tracker's custom scrollIntoView event
  listenForTranslationButtonShown = (el) => {
    el?.addEventListener('scrollIntoView', this.onTranslationButtonShown);
  };
  openTranslations() {
    this.props.openConnectionsPanel([this.props.currentRef], { connectionsMode: 'Translations' });
  }
  componentWillUnmount() {
    if (this.state.runningQuery) {
      this.state.runningQuery.cancel();
    }
    document.removeEventListener('keydown', this.hideVersionTooltipOnEscape, true);
  }
  stopPropagation(e) {
    e.stopPropagation();
  }
  render() {
    let title = this.props.currentRef || '';
    let heTitle = '';
    let sectionString = '';
    let heSectionString = '';
    let categoryAttribution = null;
    const data = this.props.data;

    if (this.props.sheetID) {
      if (this.props.sheetTitle === null) {
        title = heTitle = Sefaria._('common.loading');
      } else {
        title = heTitle = Sefaria.sheets.getSheetTitle(this.props.sheetTitle);
      }
    } else if (data) {
      sectionString = data.ref.replace(data.indexTitle, '');
      heSectionString = data.heRef.replace(data.heIndexTitle, '');
      title = data.indexTitle;
      heTitle = data.heIndexTitle;
      categoryAttribution = data && Sefaria.categoryAttribution(data.categories);
    }

    const mode = this.props.currentMode();
    const hideHeader = !this.props.multiPanel && mode === 'Connections';
    const connectionsHeader = this.props.multiPanel && mode === 'Connections';
    const translation = this.getTranslation();
    let displayVersionTitle = translation?.title;
    if (categoryAttribution && displayVersionTitle) {
      displayVersionTitle = `(${displayVersionTitle})`;
    }
    const { lastData } = this.state;
    const isSiddur = Sefaria.isSiddur(lastData?.categories);
    const changeTranslationLabel = Sefaria._('reader_controls.change_translation');
    const changeTranslationShortLabel = Sefaria._('reader_controls.change_translation_short');
    const url = this.props.sheetID
      ? '/sheets/' + this.props.sheetID
      : data
        ? '/' + Sefaria.normRef(data.book)
        : Sefaria.normRef(this.props.currentRef);
    const readerTextTocClasses = classNames({
      readerTextToc: 1,
      attributed: !!categoryAttribution || this.shouldShowVersion(),
      connected: this.props.hasSidebar,
    });

    let centerContent = connectionsHeader ? (
      <div className="readerTextToc">
        <ConnectionsPanelHeader
          connectionsMode={this.props.connectionsMode}
          previousCategory={this.props.connectionsCategory}
          previousMode={this.props.connectionData?.previousMode}
          multiPanel={this.props.multiPanel}
          setConnectionsMode={this.props.setConnectionsMode}
          setConnectionsCategory={this.props.setConnectionsCategory}
          closePanel={this.props.closePanel}
          toggleLanguage={this.props.toggleLanguage}
          interfaceLang={this.props.interfaceLang}
          backButtonSettings={this.props.backButtonSettings}
        />
      </div>
    ) : (
      <div
        className={readerTextTocClasses}
        onClick={this.props.sheetID ? this.openSheetConnectionsPanel : this.openTextConnectionsPanel}
      >
        {/* The h1 is the heading. The title and the version line are announced when they change; the
            "Change translation" button is in neither, so it isn't read as part of the heading or announced */}
        <div className={'readerTextTocBox' + (this.props.sheetID ? ' sheetBox' : '')}>
          <a
            href={url}
            data-target-module={this.props.sheetID ? Sefaria.VOICES_MODULE : Sefaria.LIBRARY_MODULE}
            aria-label={'Show Connection Panel contents for ' + title}
          >
            <div className="readerControlsTitle" aria-live="polite">
              {this.props.sheetID ? <img src={'/static/img/sheet.svg'} className="sheetTocIcon" alt="" /> : null}
              {this.props.sheetID ? (
                <h1 style={{ direction: Sefaria.hebrew.isHebrew(title) ? 'rtl' : 'ltr' }}>{title}</h1>
              ) : (
                <h1>
                  <ContentText
                    text={{ en: `${title}${sectionString}`, he: `${heTitle}${heSectionString}` }}
                    defaultToInterfaceOnBilingual
                  />
                </h1>
              )}
            </div>
          </a>
          <div className="readerTextVersionRow">
            <span
              className={classNames('readerTextVersionTip', { 'tooltip-toggle': !!this.state.versionTooltip })}
              aria-live="polite"
              data-tooltip={this.state.versionTooltip || undefined}
              onPointerEnter={this.showVersionTooltip}
              onPointerLeave={this.hideVersionTooltip}
            >
              <span className="readerTextVersionLine" dir="auto" ref={this.versionRef}>
                {categoryAttribution && <CategoryAttribution categories={data.categories} linked={false} />}
                {this.shouldShowVersion() && displayVersionTitle && (
                  <span className="readerTextVersion">
                    <span className="en">{displayVersionTitle}</span>
                  </span>
                )}
              </span>
            </span>
            {this.shouldShowVersion() && displayVersionTitle && !isSiddur && translation.hasOthers && (
              // Replaces the "Want to change the translation?" banner.
              // Mobile shows the short label; the button's name is always the full one.
              // The key gives each book a new button, so the analytics tracker checks again whether it is on screen.
              <button
                key={lastData.indexTitle}
                ref={this.listenForTranslationButtonShown}
                type="button"
                className="changeTranslationLink"
                aria-label={changeTranslationLabel}
                data-anl-event="element_clicked:click|element_shown:scrollIntoView"
                data-anl-flow="reader"
                data-anl-element_type="link"
                data-anl-element_value="change_translation"
                data-anl-item_type="translation"
                data-anl-item_id={lastData.versionTitle} // the full title, as in onClick_select_version
                data-anl-book={lastData.indexTitle}
                data-anl-category={lastData.categories?.[0]} // e.g. Tanakh for Rashi on Genesis
                onClick={(e) => {
                  e.stopPropagation(); // don't also open the connections panel from the title area
                  this.openTranslations();
                }}
              >
                <span className="changeTranslationLong" aria-hidden="true">
                  {changeTranslationLabel}
                </span>
                <span className="changeTranslationShort" aria-hidden="true">
                  {changeTranslationShortLabel}
                </span>
              </button>
            )}
          </div>
        </div>
      </div>
    );

    let leftControls =
      hideHeader || connectionsHeader ? null : (
        <div className="leftButtons">
          {this.props.multiPanel ? <CloseButton onClick={this.props.closePanel} /> : null}
          {this.props.multiPanel ? null : <MenuButton onClick={this.props.openMobileNavMenu} />}
          {this.props.multiPanel ? null : <MySiddurMenuNote anchorSelector=".readerNavMenuMenuButton" />}
          <SaveButton placeholder={true} />
        </div>
      );

    // Siddur text pages (My Siddur on): one settings-2 button replaces the bookmark and the A/Aleph. It opens the
    // same display menu, with a My Siddur section at the bottom whose Change opens the sheet (Mickey's mockup,
    // 2026-12-14). A hidden bookmark keeps the title centred against the left buttons.
    const onSiddurPage = !!this.props.mySiddurNusach;
    const displaySettingsButton = onSiddurPage ? (
      <DisplaySettingsButton
        icon={<Settings2Icon className="mySiddurSettingsIcon" />}
        altText={Sefaria._('my_siddur.preferences')}
        className="mySiddurSettingsButton"
      />
    ) : (
      <DisplaySettingsButton />
    );
    let displaySettingsMenu = (
      <ReaderDisplayOptionsMenu
        mySiddur={
          onSiddurPage
            ? {
                label: mySiddurLabel(this.props.mySiddurNusach, this.props.mySiddurBook),
                onChange: this.props.openMySiddur,
              }
            : null
        }
      />
    );
    let rightControls =
      hideHeader || connectionsHeader ? null : (
        <div className="rightButtons">
          {this.props.showGuide && <GuideButton onShowGuide={this.props.showGuide} tooltip={true} />}
          {onSiddurPage ? (
            <SaveButton placeholder={true} />
          ) : (
            <SaveButton
              historyObject={this.props.historyObject}
              tooltip={true}
              toggleSignUpModal={this.props.toggleSignUpModal}
            />
          )}
          <DropdownMenu
            positioningClass="readerDropdownMenu"
            buttonComponent={displaySettingsButton}
            onOpen={onSiddurPage ? trackPreferencesOpened : null}
          >
            {displaySettingsMenu}
          </DropdownMenu>
        </div>
      );
    let banner =
      hideHeader || connectionsHeader ? null : (
        <TextColumnBannerChooser setTranslationLanguagePreference={this.props.setTranslationLanguagePreference} />
      );
    const classes = classNames({
      readerControls: 1,
      connectionsHeader: mode == 'Connections',
      fullPanel: this.props.multiPanel,
      sheetReaderControls: !!this.props.sheetID,
    });

    let readerControls = hideHeader ? null : (
      <header className={classes}>
        <div className="readerControlsInner">
          {leftControls}
          {centerContent}
          {rightControls}
        </div>
      </header>
    );
    return (
      <div className="readerControlsOuter">
        {connectionsHeader ? null : <CategoryColorLine category={this.props.currentCategory()} />}
        {readerControls}
        {banner}
      </div>
    );
  }
}
ReaderControls.propTypes = {
  settings: PropTypes.object.isRequired,
  showBaseText: PropTypes.func.isRequired,
  setOption: PropTypes.func.isRequired,
  setConnectionsMode: PropTypes.func.isRequired,
  setConnectionsCategory: PropTypes.func.isRequired,
  openMenu: PropTypes.func.isRequired,
  openMobileNavMenu: PropTypes.func.isRequired,
  closeMenus: PropTypes.func.isRequired,
  currentMode: PropTypes.func.isRequired,
  currentCategory: PropTypes.func.isRequired,
  onError: PropTypes.func.isRequired,
  closePanel: PropTypes.func,
  toggleLanguage: PropTypes.func,
  mySiddurBook: PropTypes.string, // the open book, for My Siddur's menu label
  currentRef: PropTypes.string,
  currVersions: PropTypes.object,
  connectionsMode: PropTypes.string,
  connectionsCategory: PropTypes.string,
  multiPanel: PropTypes.bool,
  openSidePanel: PropTypes.func.isRequired,
  interfaceLang: PropTypes.string,
  toggleSignUpModal: PropTypes.func.isRequired,
  historyObject: PropTypes.object,
  setTranslationLanguagePreference: PropTypes.func.isRequired,
  backButtonSettings: PropTypes.object,
  showTips: PropTypes.func,
  mySiddurNusach: PropTypes.string, // set on siddur text pages: the open book's nusach (settings-2 button, My Siddur section)
  openMySiddur: PropTypes.func,
};

export { ReaderControls };
export default ReaderPanel;
