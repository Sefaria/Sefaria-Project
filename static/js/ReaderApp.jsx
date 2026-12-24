/* global ReactDOM */
import React from 'react';
import classNames from 'classnames';
import extend from 'extend';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';
import { Header } from './Header';
import ReaderPanel from './ReaderPanel';
import { CONNECTION_MODE_STRING_IDS } from './constants';
import $ from './sefaria/sefariaJquery';
import EditCollectionPage from './EditCollectionPage';
import SearchState from './sefaria/searchState';
import SearchAnalytics from './sefaria/searchAnalytics';
import DeveloperAnalytics from './developerSettingsAnalytics';
import {
  ReaderPanelContext,
  AdContext,
  StrapiDataProvider,
  PageCoverProvider,
  ExampleComponent,
  StrapiDataContext,
  LibraryAssistantContext,
} from './context';
import { classifyPanels } from './sefaria/pageTypes';
import {
  ContestLandingPage,
  PBSC2020LandingPage,
  PBSC2021LandingPage,
  PoweredByPage,
  RambanLandingPage,
  EducatorsPage,
  DonatePage,
  WordByWordPage,
  JobsPage,
  TeamMembersPage,
  ProductsPage,
  SheetsLandingPage,
  NewsletterPage,
  MobileAppPage,
} from './StaticPages';
import UpdatesPanel from './UpdatesPanel';
import { chatbotApiBaseUrl } from './chatbotApi';
import { SignUpModal, InterruptingMessage, Banner, CookiesNotification } from './Misc';
import Button from './common/Button';
import GoogleOneTap from './auth/GoogleOneTap';
import { Promotions } from './Promotions';
import Component from 'react-class';
import { io } from 'socket.io-client';
import { SignUpModalKind } from './sefaria/signupModalContent';
import Bookshelf from './sefaria/bookshelf';
import { BookshelfOverlay } from './Bookshelf';
import { shouldUseEditor } from './sefaria/sheetsUtils';
import { BannerImpressionProbe } from './BannerImpressionProbe';
import AuthPage from './auth/AuthPage';
import SignupOptions from './auth/SignupOptions';
import CurrentlyLearningPrompts from './currentlyLearning/Prompts';
import { isAuthPath, withNext, nextFromPath, resolveInitialAuthState } from './auth/utils.js';
import { resumePendingAuthAttempt, takeSignupSource } from './auth/authAnalytics.js';
import { trackNavClick } from './uiAnalytics';

// The signup source of the Library Assistant's sign-up options (its login prompt, once a
// logged-out visitor's free answers are used up).
const CHATBOT_SIGNUP_SOURCE = 'rate_limit_login_button';

class ReaderApp extends Component {
  constructor(props) {
    super(props);
    // TODO clean up generation of initial panels objects
    // Currently these get generated in reader/views.py then regenerated again in ReaderApp.
    this.MIN_PANEL_WIDTH = 360.0;
    this._aboutSidebarPaths = new Set((Sefaria._siteSettings.ABOUT_SIDEBAR_PAGES || []).map((p) => '/' + p.path));
    let panels = [];
    const searchType = SearchState.moduleToSearchType(Sefaria.activeModule);
    if (props.initialMenu) {
      // If a menu is specified in `initialMenu`, make a panel for it
      panels[0] = {
        mode: 'Menu',
        menuOpen: props.initialMenu,
        searchQuery: props.initialQuery,
        searchDisableAutocorrect: props.initialSearchDisableAutocorrect,
        tab: props.initialSearchTab,
        topicSort: props.initialTopicSort,
        searchState: new SearchState({
          type: searchType,
          appliedFilters: props.initialSearchFilters,
          field: props.initialSearchField,
          appliedFilterAggTypes: props.initialSearchFilterAggTypes,
          sortType: props.initialSearchSortType,
        }),
        sheetsWithRef: props.sheetsWithRef,
        navigationCategories: props.initialNavigationCategories,
        navigationTopicCategory: props.initialNavigationTopicCategory,
        navigationTopic: props.initialTopic,
        navigationTopicTitle: props.initialNavigationTopicTitle,
        navigationTopicLetter: props.initialNavigationTopicLetter,
        topicTitle: props.initialTopicTitle,
        topicTestVersion: props.topicTestVersion,
        profile: props.initialProfile,
        collectionName: props.initialCollectionName,
        collectionSlug: props.initialCollectionSlug,
        collectionTag: props.initialCollectionTag,
        translationsSlug: props.initialTranslationsSlug,
        collectionData: props.initialCollectionData,
        linkerEditorBook: props.initialLinkerEditorBook,
        settingsTab: props.initialSettingsTab,
        developerProjectId: props.initialDeveloperProjectId,
        accountSettings: props.initialAccountSettings,
        developer: props.initialDeveloper,
        developerEmailLink: props.initialDeveloperEmailLink,
      };
    }

    const defaultPanelSettings = this.getDefaultPanelSettings();

    const initialPanels = props.initialPanels || [];
    panels = panels.concat(initialPanels.map(this.clonePanel));

    panels = panels
      .map((panel) => {
        if (!Object.prototype.hasOwnProperty.call(panel, 'settings') && !!panel.currVersions) {
          // If a panel doesn't have its own settings, but it does have a text version set
          // make sure the settings show the language of the version set.
          if (panel.currVersions.he && panel.currVersions.en) {
            panel.settings = { language: 'bilingual' };
          } else if (panel.currVersions.he) {
            panel.settings = { language: 'hebrew' };
          } else if (panel.currVersions.en) {
            panel.settings = { language: 'english' };
          }
        }
        panel.settings = extend(Sefaria.util.clone(defaultPanelSettings), panel.settings || {});

        if (panel.mode.endsWith('AndConnections')) {
          panel.highlightedRefs = panel.refs;
        }
        if (panel.menuOpen === 'book toc') {
          // TODO figure out how to delete this
          panel.tab = props.initialTab; // why is book toc initial menu false?
        }
        return panel;
      })
      .map((panel) => this.makePanelState(panel));

    const defaultVersions = Sefaria.util.clone(props.initialDefaultVersions) || {};
    const layoutOrientation = props.interfaceLang == 'hebrew' ? 'rtl' : 'ltr';
    const { showAuth, authPath } = resolveInitialAuthState(props.initialPath, props.authResetUid);

    this.state = {
      panels: panels,
      headerMode: props.headerMode,
      defaultVersions: defaultVersions,
      defaultPanelSettings: Sefaria.util.clone(defaultPanelSettings),
      layoutOrientation: layoutOrientation,
      path: props.initialPath,
      panelCap: props.initialPanelCap,
      initialAnalyticsTracked: false,
      showSignUpModal: false,
      translationLanguagePreference: props.translationLanguagePreference,
      editorSaveState: 'saved',
      notificationCount: props.notificationCount || 0,
      showAuth,
      // The Library Assistant settings tab switched the assistant off: hide the widget now, without a reload.
      assistantTurnedOff: false,
      authPath,
      // A direct/typed-URL/bookmarked arrival at /register has no clicked element and
      // legitimately has no attributable source, unless the button that led here kept one.
      authSource: showAuth ? takeSignupSource() : null,
      // A logged-in user's "Hide Ask button" choice; null when logged out. Updated when they flip it,
      // so a remounted <lc-chatbot> gets the current value, not the one from page load.
      chatbotHideLauncher: props.chatbot_hide_launcher ?? null,
    };
  }
  setEditorSaveState = (nextState) => {
    this.setState({ editorSaveState: nextState });
  };
  // Called by the Library Assistant settings tab once the on/off setting is saved. Off hides the widget at once; on
  // only clears the flag, because a token for the widget arrives with the next page load.
  setAssistantTurnedOff(turnedOff) {
    this.setState({ assistantTurnedOff: !!turnedOff });
  }
  handleAuthNavigate = (path, source = null, view = null, { closePanels = false } = {}) => {
    // Hide the sign up modal and show the auth page, with the given path and source, on the
    // given view (AuthPage's initialView; its choose card when null). `closePanels` closes the panels as on a fresh
    // /login, so a reader who comes from a text on mobile gets the site header there; Back returns to the text, since
    // its history entry keeps the panels.
    const authState = { showAuth: true, authPath: path, authSource: source, authView: view, showSignUpModal: false };
    this.setState(closePanels ? { ...authState, panels: [] } : authState);
  };
  authNext() {
    // Where to return after logging in. If the auth page is already open, keep its own `next`
    // rather than nesting /login?next=... inside a new one.
    return this.state.showAuth ? nextFromPath(this.state.authPath) : Sefaria.util.currentPath();
  }
  handleChatbotEmailSignup = () => {
    // Email in the Library Assistant's sign-up options: the email sign-up form, in-page.
    this.handleAuthNavigate(withNext('/register', this.authNext()), CHATBOT_SIGNUP_SOURCE, 'email');
  };
  makePanelState(state) {
    // Return a full representation of a single panel's state, given a partial representation in `state`
    var panel = {
      mode: state.mode, // "Text", "TextAndConnections", "Connections", "Sheet", "Menu"
      refs: state.refs || [], // array of ref strings
      filter: state.filter || [],
      versionFilter: state.versionFilter || [],
      connectionsMode: state.connectionsMode || 'Resources',
      connectionsCategory: state.connectionsCategory || null,
      currVersions: state.currVersions || { en: null, he: null },
      highlightedRefs: state.highlightedRefs || [],
      highlightedNode: state.highlightedNode || null,
      scrollToHighlighted: state.scrollToHighlighted || false,
      currentlyVisibleRef: state.refs && state.refs.length ? state.refs[0] : null,
      recentFilters: state.recentFilters || state.filter || [],
      recentVersionFilters: state.recentVersionFilters || state.versionFilter || [],
      menuOpen: state.menuOpen || null, // "navigation", "display", "search", "sheets", "book toc"
      navigationCategories: state.navigationCategories || [],
      navigationTopicCategory: state.navigationTopicCategory || '',
      sheetID: state.sheetID || null,
      sheetsWithRef: state.sheetsWithRef || null,
      nodeRef: state.nodeRef || null,
      navigationTopic: state.navigationTopic || null,
      navigationTopicTitle: state.navigationTopicTitle || null,
      navigationTopicLetter: state.navigationTopicLetter || null,
      topicTitle: state.topicTitle || null,
      collectionName: state.collectionName || null,
      collectionSlug: state.collectionSlug || null,
      collectionTag: state.collectionTag || null,
      translationsSlug: state.translationsSlug || null,
      collectionData: state.collectionData || null,
      settingsTab: state.settingsTab || 'account',
      developerProjectId: state.developerProjectId || null,
      accountSettings: state.accountSettings || null,
      developer: state.developer || null,
      developerEmailLink: state.developerEmailLink || null,
      searchQuery: state.searchQuery || null,
      // Set by "Search instead for <query>": search the query exactly as typed.
      searchDisableAutocorrect: state.searchDisableAutocorrect || false,
      showHighlight: state.showHighlight || null,
      searchState: state.searchState || new SearchState({ type: SearchState.moduleToSearchType(Sefaria.activeModule) }),
      compare: state.compare || false,
      openSidebarAsConnect: state.openSidebarAsConnect || false,
      bookRef: state.bookRef || null,
      settings: state.settings
        ? Sefaria.util.clone(state.settings)
        : Sefaria.util.clone(this.getDefaultPanelSettings()),
      displaySettingsOpen: false,
      initialAnalyticsTracked: state.initialAnalyticsTracked || false,
      selectedWords: state.selectedWords || '',
      sidebarSearchQuery: state.sidebarSearchQuery || null,
      selectedNamedEntity: state.selectedNamedEntity || null,
      selectedNamedEntityText: state.selectedNamedEntityText || null,
      textHighlights: state.textHighlights || null,
      profile: state.profile || null,
      tab: state.tab || null,
      topicSort: state.topicSort || null,
      webPagesFilter: state.webPagesFilter || null,
      sideScrollPosition: state.sideScrollPosition || null,
      topicTestVersion: state.topicTestVersion || null,
      filterRef: state.filterRef || null,
      connectionData: state.connectionData || null,
      linkerEditorBook: state.linkerEditorBook || null,
    };
    // if version is not set for the language you're in, see if you can retrieve it from cache
    if (
      this.state &&
      panel.refs.length &&
      ((panel.settings.language === 'hebrew' && !panel.currVersions.he) ||
        (panel.settings.language !== 'hebrew' && !panel.currVersions.en))
    ) {
      const oRef = Sefaria.ref(panel.refs[0]);
      if (oRef) {
        const lang = panel.settings.language === 'hebrew' ? 'he' : 'en';
        panel.currVersions[lang] = this.getCachedVersion(oRef.indexTitle, lang);
      }
    }
    return panel;
  }
  componentDidMount() {
    this.updateHistoryState(true); // make sure initial page state is in history, (passing true to replace)
    window.addEventListener('popstate', this.handlePopState);
    window.addEventListener('resize', this.setPanelCap);
    window.addEventListener('beforeprint', this.handlePrint);
    window.addEventListener('pagehide', this.flushPendingHistorySavesOnPageHide);
    Sefaria.flushPendingHistory = this.flushPendingHistorySaves; // recent reading shown in-app includes places not yet saved
    document.addEventListener('copy', this.handleCopyEvent);
    this.setPanelCap();
    if (this.props.headerMode) {
      // Handle in app links on static pages outside of react container
      $('a')
        .not($(ReactDOM.findDOMNode(this)).find('a'))
        .on('click', this.handleInAppLinkClick);
    }
    //Add a default handler on all (link) clicks that is set to fire first
    // and check if we need to just ignore other handlers because someone is doing ctrl+click or something.
    // (because its set to capture, or the event going down the dom stage, and the listener is the document element- it should fire before other handlers. Specifically
    // handleInAppLinkClick that disables modifier keys such as cmd, alt, shift)
    document.addEventListener('click', this.handleInAppClickWithModifiers, { capture: true });
    document.addEventListener('sefaria:bootstrap-url', this.handleBootstrapUrlEvent);
    document.addEventListener('sefaria:settings-updated', this.handleSettingsUpdatedEvent);
    document.addEventListener('chatbot:launcher_visibility', this.handleChatbotLauncherVisibility);

    // Handle right-clicks on links with data-target-module to ensure correct domain
    document.addEventListener('contextmenu', this.handleModuleLinkRightClick);
    // Save all initial panels to recently viewed
    this.state.panels.map(this.saveLastPlace);
    Bookshelf.mergeAfterLogin();
    this.noteBookshelfBook();
    if (Sefaria._uid) {
      // A logged in user is automatically a returning visitor
      Sefaria.markUserAsReturningVisitor();
      Sefaria.mergeAnonHistory(); // what they read before logging in or signing up
    } else if (Sefaria.isNewVisitor()) {
      // Initialize entries for first-time visitors to determine if they are new or returning presently or in the future
      Sefaria.markUserAsNewVisitor();
    }

    resumePendingAuthAttempt();
    if (sessionStorage.getItem('sa.reader_app_mounted') === null) {
      sessionStorage.setItem('sa.reader_app_mounted', 'true');
      sa_event('reader_app_mounted');
      gtag('event', 'reader_app_mounted');
      if (Sefaria._debug) console.log('sa: reader app has loaded!');
    }
    if (localStorage.getItem('sa.intersection_observer_api_checked') === null) {
      if (!('IntersectionObserver' in window)) {
        sa_event('intersection_observer_not_supported');
        gtag('event', 'intersection_observer_not_supported');
      }
      localStorage.setItem('sa.intersection_observer_api_checked', 'true');
    }
  }
  componentWillUnmount() {
    window.removeEventListener('popstate', this.handlePopState);
    window.removeEventListener('resize', this.setPanelCap);
    window.removeEventListener('beforeprint', this.handlePrint);
    window.removeEventListener('pagehide', this.flushPendingHistorySavesOnPageHide);
    Sefaria.flushPendingHistory = () => {};
    document.removeEventListener('copy', this.handleCopyEvent);
    document.removeEventListener('sefaria:bootstrap-url', this.handleBootstrapUrlEvent);
    document.removeEventListener('sefaria:settings-updated', this.handleSettingsUpdatedEvent);
    document.removeEventListener('chatbot:launcher_visibility', this.handleChatbotLauncherVisibility);
    document.removeEventListener('contextmenu', this.handleModuleLinkRightClick);
  }
  componentDidUpdate(prevProps, prevState) {
    this.noteBookshelfBook();
    $('.content').off('scroll.scrollPosition').on('scroll.scrollPosition', this.setScrollPositionInHistory); // when .content may have rerendered

    if (this.justPopped) {
      //console.log("Skipping history update - just popped")
      this.justPopped = false;
      return;
    }

    // Set initial page view (deferred from analytics.js instanciation)
    if (!this.state.initialAnalyticsTracked) {
      this.trackPageview();
    }
    // If a new panel has been added, and the panels extend beyond the viewable area, check horizontal scroll
    if (this.state.panels.length > this.state.panelCap && this.state.panels.length > prevState.panels.length) {
      const elem = document.getElementById('panelWrapBox');
      const viewExtent =
        this.state.layoutOrientation === 'ltr' // How far (px) current view extends into viewable area
          ? elem.scrollLeft + this.state.windowWidth
          : elem.scrollWidth - elem.scrollLeft;
      const lastCompletelyVisible = Math.floor(viewExtent / this.MIN_PANEL_WIDTH); // # of last visible panel - base 1
      const leftover = viewExtent % this.MIN_PANEL_WIDTH; // Leftover viewable pixels after last fully visible panel

      let newPanelPosition; // # of newly inserted panel - base 1
      for (let i = 0; i < this.state.panels.length; i++) {
        if (!prevState.panels[i] || this.state.panels[i] != prevState.panels[i]) {
          newPanelPosition = i + 1;
          break;
        }
      }
      if (newPanelPosition > lastCompletelyVisible) {
        let scrollBy = 0; // Pixels to scroll by
        let panelOffset = 0; // Account for partial panel scroll
        if (leftover > 0) {
          // If a panel is half scrolled, bring it fully into view
          scrollBy += this.MIN_PANEL_WIDTH - leftover;
          panelOffset += 1;
        }
        scrollBy += (newPanelPosition - lastCompletelyVisible - panelOffset) * this.MIN_PANEL_WIDTH;
        elem.scrollLeft =
          this.state.layoutOrientation === 'ltr' ? elem.scrollLeft + scrollBy : elem.scrollLeft - scrollBy;
      }
    }

    this.setContainerMode();
    // Pass this.replaceHistory flag to updateHistoryState - it will be reset there
    this.updateHistoryState(this.replaceHistory);
  }

  handlePopState(event) {
    const state = event.state;
    // console.log("Pop - " + window.location.pathname);
    // console.log(event.state);
    if (state) {
      this.justPopped = true;

      // history does not preserve custom objects
      if (state.panels) {
        for (let p of state.panels) {
          p.searchState = p.searchState && new SearchState(p.searchState);
        }
      } else {
        state.panels = [];
      }

      // Going back INTO the search page (currently elsewhere, restored state is
      // search) will remount it and start a new analytics flow -- label its
      // source. Popping within the search page itself doesn't remount, so it
      // must not set the hint (it would mislabel some later flow).
      if (state.panels[0]?.menuOpen === 'search' && this.state.panels[0]?.menuOpen !== 'search') {
        SearchAnalytics.setNextFlowSource('back_click');
      }
      // Likewise for Developer Settings: going back into its tab (from another page, or from another settings tab)
      // starts a new flow there. Popping between its own steps keeps the tab, so it sets nothing.
      const onDeveloperTab = (p) => p?.menuOpen === 'settings' && p?.settingsTab === 'developer';
      if (onDeveloperTab(state.panels[0]) && !onDeveloperTab(this.state.panels[0])) {
        DeveloperAnalytics.setNextSource('back_click');
      }

      // need to clone state and panels; if we don't clone them, when we run setState, it will make it so that
      // this.state.panels refers to the same object as history.state.panels, which cause back button bugs
      const newState = { ...state };
      newState.panels = newState.panels.map((panel) => this.clonePanel(panel));

      this.setState(newState, () => {
        if (newState.scrollPosition) {
          $('.content').scrollTop(event.state.scrollPosition).trigger('scroll');
        }
      });

      this.setContainerMode();
    }
  }
  trackPageview() {
    var panels = this.state.panels;
    var textPanels = panels.filter((panel) => (panel.refs.length || panel.bookRef) && panel.mode !== 'Connections');
    var connectionPanels = panels.filter((panel) => panel.mode == 'Connections');

    // Set Page Type
    // Todo: More specificity for sheets - browsing, reading, writing
    const pageType = !panels.length ? 'Static' : panels[0].menuOpen || panels[0].mode;
    Sefaria.track.setPageType(pageType);

    // Number of panels as e.g. "2" meaning 2 text panels or "3.2" meaning 3 text panels and 2 connection panels
    if (connectionPanels.length == 0) {
      Sefaria.track.setNumberOfPanels(textPanels.length.toString());
    } else {
      Sefaria.track.setNumberOfPanels(`${textPanels.length}.${connectionPanels.length}`);
    }

    // refs - per text panel
    var refs = textPanels.map((panel) => (panel.refs.length ? panel.refs.slice(-1)[0] : panel.bookRef));
    Sefaria.track.setRef(refs.join(' | '));

    // Book name (Index record primary name) - per text panel
    var bookNames = refs.map((ref) => Sefaria.parseRef(ref).index).filter((b) => !!b);
    Sefaria.track.setBookName(bookNames.join(' | '));

    // Indexes - per text panel
    var indexes = bookNames.map((b) => Sefaria.index(b)).filter((i) => !!i);

    // categories - per text panel
    var primaryCats = indexes.map((i) =>
      i.dependence === 'Commentary' ? i.categories[0] + ' Commentary' : i.categories[0]
    );
    Sefaria.track.setPrimaryCategory(primaryCats.join(' | '));

    var secondaryCats = indexes.map((i) => {
      var cats = i.categories.filter((cat) => cat != 'Commentary').slice(1);
      return cats.length >= 1 ? cats[0] : '';
    });
    Sefaria.track.setSecondaryCategory(secondaryCats.join(' | '));

    // panel content languages - per text panel
    var contentLanguages = textPanels.map((panel) => panel.settings.language);
    Sefaria.track.setContentLanguage(contentLanguages.join(' | '));

    // Set Versions - per text panel
    var versionTitles = textPanels.map((p) =>
      p.currVersions.en
        ? `${p.currVersions.en.versionTitle}(en)`
        : p.currVersions.he
          ? `${p.currVersions.he.versionTitle}(he)`
          : 'default version'
    );
    Sefaria.track.setVersionTitle(versionTitles.join(' | '));

    // Set Sidebar usages
    // todo: handle toolbar selections
    var sidebars = connectionPanels.map((panel) => (panel.filter.length ? panel.filter.join('+') : 'all'));
    Sefaria.track.setSidebars(sidebars.join(' | '));

    // After setting the dimensions, post the hit
    var url = window.location.pathname + window.location.search;
    // Sefaria.track.pageview(url);

    if (!this.state.initialAnalyticsTracked) {
      this.setState({ initialAnalyticsTracked: true });
    }
  }
  shouldHistoryUpdate() {
    // Compare the current state to the state last pushed to history,
    // Return true if the change warrants pushing to history.
    if (!!history.state?.showAuth !== !!this.state.showAuth) {
      return true;
    }
    if (this.state.showAuth && history.state?.authPath !== this.state.authPath) {
      return true;
    }

    if (
      !history.state ||
      (!history.state.panels && !!this.state.panels) ||
      (history.state.panels && history.state.panels.length !== this.state.panels.length)
    ) {
      // If there's no history or the number or basic state of panels has changed
      return true;
    }

    const prevPanels = history.state.panels || [];
    const nextPanels = this.state.panels || [];

    for (let i = 0; i < prevPanels.length; i++) {
      // Cycle through each panel, compare previous state to next state, looking for differences
      const prev = prevPanels[i];
      const next = nextPanels[i];
      if (!prev || !next) {
        return true;
      }
      // history does not preserve custom objects
      const prevSearchState = new SearchState(prev.searchState);
      const nextSearchState = new SearchState(next.searchState);

      if (
        prev.mode !== next.mode ||
        prev.menuOpen !== next.menuOpen ||
        (prev.menuOpen === 'book toc' && prev.bookRef !== next.bookRef) ||
        (next.mode === 'Text' && prev.refs.slice(-1)[0] !== next.refs.slice(-1)[0]) ||
        (next.mode === 'Text' && !prev.highlightedRefs.compare(next.highlightedRefs)) ||
        (next.mode === 'TextAndConnections' &&
          prev.highlightedRefs.slice(-1)[0] !== next.highlightedRefs.slice(-1)[0]) ||
        ((next.mode === 'Connections' || next.mode === 'TextAndConnections') &&
          prev.filter &&
          !prev.filter.compare(next.filter)) ||
        (['Translation Open', 'Version Open'].includes(next.mode) &&
          prev.versionFilter &&
          !prev.versionFilter(next.versionFilter)) ||
        (next.mode === 'Connections' && !prev.refs.compare(next.refs)) ||
        next.currentlyVisibleRef !== prev.currentlyVisibleRef ||
        next.connectionsMode !== prev.connectionsMode ||
        JSON.stringify(next.connectionData) !== JSON.stringify(prev.connectionData) ||
        !Sefaria.areBothVersionsEqual(prev.currVersions, next.currVersions) ||
        prev.searchQuery != next.searchQuery ||
        !!prev.searchDisableAutocorrect !== !!next.searchDisableAutocorrect ||
        prev.tab !== next.tab ||
        prev.settingsTab !== next.settingsTab ||
        (next.menuOpen === 'settings' && prev.developerProjectId !== next.developerProjectId) ||
        prev.topicSort !== next.topicSort ||
        prev.collectionName !== next.collectionName ||
        prev.collectionTag !== next.collectionTag ||
        prev.linkerEditorBook !== next.linkerEditorBook ||
        !prevSearchState.isEqual({ other: nextSearchState, fields: ['appliedFilters', 'field', 'sortType'] }) ||
        prev.settings.language != next.settings.language ||
        prev.navigationTopicCategory !== next.navigationTopicCategory ||
        prev.highlightedNode !== next.highlightedNode || // necessary for Sheets because the Resources Panel was removed. `currentlyVisibleRef` gets set on Resources Panel
        prev.settings.aliyotTorah != next.settings.aliyotTorah ||
        prev.navigationTopic != next.navigationTopic
      ) {
        return true;
      } else if (prev.navigationCategories !== next.navigationCategories) {
        // Handle array comparison, !== could mean one is null or both are arrays
        if (!prev.navigationCategories || !next.navigationCategories) {
          return true; // They are not equal and one is null
        } else if (!prev.navigationCategories.compare(next.navigationCategories)) {
          return true; // both are set, compare arrays
        }
      }

      // Update history when sheet title becomes available (was showing placeholder)
      if (
        next.mode === 'Sheet' &&
        Sefaria.sheets.loadSheetByID(next.sheetID)?.title && // sheet data now in cache
        document.title === Sefaria.getPageTitle('', 'sheet')
      ) {
        // title is still placeholder
        return true;
      }
    }
    return false;
  }
  clonePanel(panel, prepareForSerialization) {
    return Sefaria.util.clone(panel, prepareForSerialization);
  }

  makeHistoryState() {
    // Returns an object with state, title and url params for the current state
    if (this.state.showAuth) {
      const { authPath, authSource } = this.state;
      return { state: { showAuth: true, authPath, authSource, panels: [] }, url: authPath, title: document.title };
    }

    var histories = [];
    const states = this.state.panels.map((panel) => this.clonePanel(panel, true));
    const shortLang = Sefaria._getShortInterfaceLang();

    // List of modes that the ConnectionsPanel may have which can be represented in a URL.
    const sidebarModes = new Set([
      'Sheets',
      'Notes',
      'Translations',
      'Translation Open',
      'Version Open',
      'About',
      'AboutSheet',
      'Navigation',
      'WebPages',
      'extended notes',
      'Topics',
      'Torah Readings',
      'manuscripts',
      'Lexicon',
      'SidebarSearch',
      'Guide',
      'LinkerAdmin',
    ]);
    const addTab = (url) => {
      if (state.tab && state.menuOpen !== 'search') {
        return url + `&tab=${state.tab}`;
      } else {
        return url;
      }
    };
    for (var i = 0; i < states.length; i++) {
      // Walk through each panel, create a history object as though for this panel alone
      var state = states[i];
      var hist = { url: '' };

      if (state.menuOpen) {
        hist.menuPage = true;
        switch (state.menuOpen) {
          case 'navigation': {
            var cats = state.navigationCategories ? state.navigationCategories.join('/') : '';
            const navTitle = cats ? state.navigationCategories.map(Sefaria._).join(', ') : '';
            hist.title = Sefaria.getPageTitle(navTitle, cats ? '' : 'home');
            hist.url = 'texts' + (cats ? '/' + cats : '');
            hist.mode = 'navigation';
            break;
          }
          case 'voices':
            hist.title = Sefaria.getPageTitle('', 'home');
            hist.url = '';
            hist.mode = 'voices';
            break;
          case 'sheetsWithRef': {
            const sheetsWithTitle = 'Sheets with ' + state.sheetsWithRef[shortLang];
            hist.title = Sefaria.getPageTitle(sheetsWithTitle);
            const encodedSheetsWithRef = state.sheetsWithRef.en ? encodeURIComponent(state.sheetsWithRef.en) : '';
            hist.url =
              'sheets-with-ref' +
              (state.sheetsWithRef.en
                ? `/${encodedSheetsWithRef}` + state.searchState.makeURL({ prefix: 's', isStart: false })
                : '');
            hist.mode = 'sheetsWithRef';
            break;
          }
          case 'book toc':
            var bookTitle = state.bookRef;
            hist.title = Sefaria.getPageTitle(bookTitle);
            hist.url = Sefaria.util.encodeTitleForUrl(bookTitle);
            hist.mode = 'book toc';
            break;
          case 'extended notes':
            var bookTitle =
              state.mode === 'Connections' ? Sefaria.parseRef(state.currentlyVisibleRef).index : state.bookRef;
            hist.currVersions = state.currVersions;
            // The panel-number suffix is added by the merge loop below, which rewrites every `=`
            // for the panel's position, so this literal stays unsuffixed.
            hist.url = `${Sefaria.util.encodeTitleForUrl(bookTitle)}&notes=1`;
            hist.mode = 'extended notes';
            break;
          case 'search': {
            const query = state.searchQuery ? encodeURIComponent(state.searchQuery) : '';
            const searchTitle = state.searchQuery ? state.searchQuery.stripHtml() : 'common.search';
            hist.title = Sefaria.getPageTitle(searchTitle);
            const prefix = state.searchState.type === 'text' ? 't' : 's';
            // `tab` is taken on search URLs (it means the text/sheet search type),
            // so the active results tab (sources/books/authors/topics) is `search_tab`.
            const searchTab = state.tab ? `&search_tab=${encodeURIComponent(state.tab)}` : '';
            const disableAutocorrect = state.searchDisableAutocorrect ? '&disable_autocorrect=1' : '';
            hist.url =
              'search' +
              (state.searchQuery
                ? `&q=${query}&tab=${state.searchState.type}` +
                  searchTab +
                  disableAutocorrect +
                  state.searchState.makeURL({ prefix: prefix, isStart: false })
                : '');
            hist.mode = 'search';
            break;
          }
          case 'topics':
            if (state.navigationTopic) {
              hist.url = state.topicTestVersion
                ? `topics/${state.topicTestVersion}/${state.navigationTopic}`
                : `topics/${state.navigationTopic}`;
              hist.url = hist.url + (state.topicSort ? `&sort=${state.topicSort}` : '');
              hist.title = Sefaria.getPageTitle(state.topicTitle[shortLang], 'topic');
              hist.mode = 'topic';
            } else if (state.navigationTopicCategory) {
              hist.title = Sefaria.getPageTitle(state.navigationTopicTitle[shortLang], 'topic');
              hist.url = 'topics/category/' + state.navigationTopicCategory;
              hist.mode = 'topicCat';
            } else {
              hist.url = 'topics';
              hist.title = Sefaria.getPageTitle('common.topics');
              hist.mode = 'topics';
            }
            break;
          case 'allTopics': {
            hist.url = 'topics/all/' + state.navigationTopicLetter;
            const allTopicsTitle =
              Sefaria._('reader_app.explore_jewish_texts_by_topic') + ' - ' + state.navigationTopicLetter;
            hist.title = Sefaria.getPageTitle(allTopicsTitle);
            hist.mode = 'topics';
            break;
          }
          case 'profile':
            hist.title = Sefaria.getPageTitle(state.profile.full_name);
            hist.url = `profile/${state.profile.slug}`;
            hist.mode = 'profile';
            break;
          case 'notifications':
            hist.title = Sefaria.getPageTitle('common.notifications');
            hist.url = 'notifications';
            hist.mode = 'notifications';
            break;
          case 'collection':
            hist.url = 'collections/' + state.collectionSlug;
            if (states[i].collectionTag) {
              hist.url += '&tag=' + state.collectionTag.replace('#', '%23');
            }
            hist.title = Sefaria.getPageTitle(state.collectionName, 'collection');
            hist.mode = 'collection';
            break;
          case 'editCollection':
            if (state.collectionData && state.collectionData.slug) {
              hist.url = 'collections/' + state.collectionData.slug + '/settings';
              hist.title = Sefaria.getPageTitle('edit_collection_page.edit_collection');
            } else {
              hist.url = 'collections/new';
              hist.title = Sefaria.getPageTitle('user_profile.create_collection');
            }
            hist.mode = 'editCollection';
            break;
          case 'collectionsPublic':
            hist.title = Sefaria.getPageTitle('', 'collections');
            hist.url = 'collections';
            hist.mode = 'collcetionsPublic';
            break;
          case 'translationsPage':
            hist.url = 'translations/' + state.translationsSlug;
            hist.title = Sefaria.getHebrewTitle(state.translationsSlug);
            hist.mode = 'translations';
            break;
          case 'calendars':
            hist.title = Sefaria.getPageTitle('header.learning_schedules');
            hist.url = 'calendars';
            hist.mode = 'calendars';
            break;
          case 'settings':
            if (state.settingsTab === 'library-assistant') {
              hist.title = Sefaria.getPageTitle('assistant_settings.page.title');
              hist.url = 'settings/library-assistant';
            } else if (state.settingsTab === 'developer') {
              /* Blind-pass N11 (Penina, 2026-12-09): the tab titles use the settings tabs' own strings, so they're in
                 Hebrew in the Hebrew interface. */
              hist.title = Sefaria.getPageTitle('developer.frame.developer_tab.label');
              hist.url =
                'settings/developer' + (state.developerProjectId ? '/projects/' + state.developerProjectId : '');
            } else {
              hist.title = Sefaria.getPageTitle('developer.frame.account_tab.label');
              hist.url = 'settings/account';
            }
            hist.mode = 'settings';
            break;
          case 'sheets':
            hist.url = '';
            hist.mode = 'sheets';
            hist.title = Sefaria.getPageTitle('', 'home');
            break;
          case 'updates':
            hist.title = Sefaria.getPageTitle('New Additions to the Library');
            hist.url = 'updates';
            hist.mode = 'updates';
            break;
          case 'modtools':
            hist.title = Sefaria._('reader_app.moderator_tools');
            hist.url = 'modtools';
            hist.mode = 'modtools';
            break;
          case 'linkerEditor':
            hist.title = Sefaria._('Linker Editor');
            hist.url = 'linker-editor';
            hist.mode = 'linkerEditor';
            if (state.linkerEditorBook) {
              hist.url += '&book=' + encodeURIComponent(state.linkerEditorBook);
            }
            break;
          case 'developerEmailConfirmed':
            hist.title = Sefaria.getPageTitle('developer.frame.developer_tab.label'); // N11: reuses the tab's string (Penina, 2026-12-09)
            hist.url = 'settings/developer/email-confirmed';
            hist.mode = 'developerEmailConfirmed';
            break;
          case 'developerEmailLink':
            hist.title = Sefaria.getPageTitle('Email confirmation');
            hist.url =
              'settings/developer/confirm-email/' + (state.developerEmailLink ? state.developerEmailLink.key : '');
            hist.mode = 'developerEmailLink';
            break;
          case 'user_stats':
            hist.title = Sefaria.getPageTitle('user_stats.torah_tracker');
            hist.url = 'torahtracker';
            hist.mode = 'user_stats';
            break;
          case 'saved':
            hist.title = Sefaria.getPageTitle('user_history_panel.my_saved_content');
            hist.url = 'saved';
            hist.mode = 'saved';
            break;
          case 'history':
            hist.title = Sefaria.getPageTitle('user_history_panel.my_reading_history');
            hist.url = 'history';
            hist.mode = 'history';
            break;
          case 'notes':
            hist.title = Sefaria.getPageTitle('my_notes_panel.my_notes');
            hist.url = 'texts/notes';
            hist.mode = 'notes';
            break;
        }
        hist.url = addTab(hist.url);
      } else if (state.mode === 'Text') {
        var highlighted = state.highlightedRefs.length ? Sefaria.normRefList(state.highlightedRefs) : null;

        if (
          highlighted &&
          (Sefaria.refContains(highlighted, state.currentlyVisibleRef) ||
            Sefaria.refContains(state.currentlyVisibleRef, highlighted))
        ) {
          var htitle = highlighted;
        } else {
          var htitle = state.currentlyVisibleRef;
        }
        hist.title = Sefaria.getPageTitle(Sefaria._r(htitle));
        hist.url = Sefaria.normRef(htitle);
        hist.currVersions = state.currVersions;
        hist.mode = 'Text';
        if (Sefaria.titleIsTorah(htitle)) {
          hist.aliyot = state.settings.aliyotTorah == 'aliyotOff' ? 0 : 1;
        }
      } else if (state.mode === 'Connections') {
        var ref = Sefaria.normRefList(state.refs);
        if (state.filterRef) {
          hist.filterRef = state.filterRef;
        }
        if (state.connectionsMode === 'WebPagesList') {
          hist.sources = 'WebPage:' + state.webPagesFilter;
        } else {
          var filter = state.filter.length
            ? state.filter
            : sidebarModes.has(state.connectionsMode)
              ? [state.connectionsMode]
              : ['all'];
          filter = state.connectionsMode === 'ConnectionsList' ? filter.map((x) => x + ' ConnectionsList') : filter; // "Reflect ConnectionsList
          hist.sources = filter.join('+');
        }
        if (['Translation Open', 'Version Open'].includes(state.connectionsMode) && state.versionFilter.length) {
          hist.versionFilter = state.versionFilter[0];
        }
        if (state.connectionsMode === 'SidebarSearch') {
          state.refs = states[i - 1].refs;
          if (state.sidebarSearchQuery) {
            hist.sidebarSearchQuery = state.sidebarSearchQuery;
          }
        }
        if (state.connectionsMode === 'Lexicon') {
          if (state.selectedWords.length) {
            hist.selectedWords = state.selectedWords;
          }
          if (state.selectedNamedEntity) {
            hist.selectedNamedEntity = state.selectedNamedEntity;
          }
          if (state.selectedNamedEntityText) {
            hist.selectedNamedEntityText = state.selectedNamedEntityText;
          }
        }
        const shouldShowSource = hist.sources !== 'all' && !hist.sources.includes('ConnectionsList');
        const connectionsTitle = shouldShowSource
          ? Sefaria._r(ref) +
            Sefaria._('reader_app.with') +
            Sefaria._(CONNECTION_MODE_STRING_IDS[hist.sources] || hist.sources)
          : Sefaria._r(ref);
        hist.title = Sefaria.getPageTitle(connectionsTitle);
        hist.url = Sefaria.normRef(ref); // + "?with=" + sources;
        hist.mode = 'Connections';
      } else if (state.mode === 'TextAndConnections') {
        var highlighted = state.highlightedRefs.length ? Sefaria.normRefList(state.highlightedRefs) : null;
        var filter = state.filter.length
          ? state.filter
          : sidebarModes.has(state.connectionsMode)
            ? [state.connectionsMode]
            : ['all'];
        hist.sources = filter.join('+');
        if (
          highlighted &&
          (Sefaria.refContains(highlighted, state.currentlyVisibleRef) ||
            Sefaria.refContains(state.currentlyVisibleRef, highlighted))
        ) {
          var htitle = highlighted;
        } else {
          var htitle = state.currentlyVisibleRef;
        }
        if (['Translation Open', 'Version Open'].includes(state.connectionsMode) && state.versionFilter.length) {
          hist.versionFilter = state.versionFilter[0];
        }
        const shouldShowSourceInTitle = hist.sources !== 'all' && !hist.sources.includes('ConnectionsList');
        const textAndConnectionsTitle = shouldShowSourceInTitle
          ? Sefaria._r(htitle) +
            Sefaria._('reader_app.with') +
            Sefaria._(CONNECTION_MODE_STRING_IDS[hist.sources] || hist.sources)
          : Sefaria._r(htitle);
        hist.title = Sefaria.getPageTitle(textAndConnectionsTitle);
        hist.url = Sefaria.normRef(htitle); // + "?with=" + sources;
        hist.currVersions = state.currVersions;
        hist.mode = 'TextAndConnections';
        if (Sefaria.titleIsTorah(htitle)) {
          hist.aliyot = state.settings.aliyotTorah == 'aliyotOff' ? 0 : 1;
        }
      } else if (state.mode === 'Sheet') {
        const sheet = Sefaria.sheets.loadSheetByID(state.sheetID);
        const sheetTitle = sheet ? sheet.title.stripHtml() : '';
        hist.title = Sefaria.getPageTitle(sheetTitle, 'sheet');
        const sheetURLSlug = state.highlightedNode ? state.sheetID + '.' + state.highlightedNode : state.sheetID;
        const filter = state.filter.length
          ? state.filter
          : sidebarModes.has(state.connectionsMode)
            ? [state.connectionsMode]
            : ['all'];
        hist.sources = filter.join('+');
        hist.url = i == 0 ? 'sheets/' + sheetURLSlug : 'sheet&s=' + sheetURLSlug;
        hist.mode = 'Sheet';
      }

      if (!hist.menuPage) {
        hist.lang = state.settings.language ? state.settings.language.substring(0, 2) : 'bi';
      }
      histories.push(hist);
    }

    if (!histories.length) {
      // If there were no panels, we're in headerMode over a static page
      histories[0] = {
        title: document.title,
        url: window.location.pathname.slice(1),
        mode: 'Header',
      };
      if (window.location.search != '') {
        // Replace initial ? of query string with & which logic below expects
        histories[0].url += '&' + window.location.search.slice(1);
      }
    }

    // Now merge all history objects into one
    var title = histories.length ? histories[0].title : 'Sefaria';

    var url = '/' + (histories.length ? histories[0].url : '');
    url += Sefaria.util.getUrlVersionsParams(histories[0].currVersions, 0);
    if (histories[0].mode === 'TextAndConnections') {
      url += '&with=' + histories[0].sources;
    }
    if (histories[0].lang) {
      url += '&lang=' + histories[0].lang;
    }
    if ('aliyot' in histories[0]) {
      url += '&aliyot=' + histories[0].aliyot;
    }
    if (Sefaria._debug_mode === 'linker') {
      url += '&debug_mode=linker';
    }
    // SettingsPage keeps the settings, not history: Back must not bring back stale values, and API keys stay out of history.
    // Null rather than absent, because ReaderPanel merges a restored state into the one it has.
    states.forEach((panelState) => {
      panelState.accountSettings = null;
      panelState.developer = null;
    });
    hist = { state: { panels: states, showAuth: false }, url: url, title: title, mode: histories[0].mode };
    let isMobileConnectionsOpen = histories[0].mode === 'TextAndConnections';
    for (var i = 1; i < histories.length || (isMobileConnectionsOpen && i === 1); i++) {
      let isMultiPanelConnectionsOpen =
        (histories[i - 1].mode === 'Text' && histories[i].mode === 'Connections') ||
        (histories[i - 1].mode === 'Sheet' && histories[i].mode === 'Connections');
      if (isMultiPanelConnectionsOpen || isMobileConnectionsOpen) {
        if (i == 1) {
          var sheetAndCommentary = histories[i - 1].mode === 'Sheet' ? true : false;
          var connectionsHistory = isMultiPanelConnectionsOpen ? histories[1] : histories[0];
          // short form for two panels text+commentary - e.g., /Genesis.1?with=Rashi
          hist.url = sheetAndCommentary ? '/' + histories[0].url : '/' + connectionsHistory.url; // Rewrite the URL
          hist.url += Sefaria.util.getUrlVersionsParams(histories[0].currVersions, 0);
          if (histories[0].lang) {
            hist.url += '&lang=' + histories[0].lang;
          }
          if ('aliyot' in histories[0]) {
            hist.url += '&aliyot=' + histories[0].aliyot;
          }
          if (connectionsHistory.versionFilter) {
            hist.url += '&vside=' + Sefaria.util.encodeVtitle(connectionsHistory.versionFilter);
          }
          if (connectionsHistory.selectedWords) {
            hist.url += '&lookup=' + encodeURIComponent(connectionsHistory.selectedWords);
          }
          if (connectionsHistory.selectedNamedEntity) {
            hist.url += '&namedEntity=' + connectionsHistory.selectedNamedEntity;
          }
          if (connectionsHistory.sidebarSearchQuery) {
            hist.url += '&sbsq=' + encodeURIComponent(connectionsHistory.sidebarSearchQuery);
          }
          if (connectionsHistory.selectedNamedEntityText) {
            hist.url += '&namedEntityText=' + encodeURIComponent(connectionsHistory.selectedNamedEntityText);
          }
          if (Sefaria._debug_mode) {
            hist.url += '&debug_mode=linker';
          }
          hist.url += '&with=' + connectionsHistory.sources;

          hist.title = sheetAndCommentary ? histories[0].title : connectionsHistory.title;
        } else {
          var replacer = '&p' + i + '=';
          hist.url = hist.url.replace(RegExp(replacer + '.*'), '');
          hist.url += replacer + histories[i].url;
          hist.url += Sefaria.util.getUrlVersionsParams(histories[i - 1].currVersions, i);
          if (histories[i - 1].lang) {
            hist.url += '&lang' + i + '=' + histories[i - 1].lang;
          }
          if ('aliyot' in histories[i - 1]) {
            hist.url += '&aliyot' + i + '=' + histories[i - 1].aliyot;
          }
          if (histories[i].versionFilter) {
            hist.url += '&vside' + i + '=' + Sefaria.util.encodeVtitle(histories[i].versionFilter);
          }
          if (histories[i].selectedWords) {
            hist.url += `&lookup${i}=${encodeURIComponent(histories[i].selectedWords)}`;
          }
          if (histories[i].sidebarSearchQuery) {
            hist.url += `&sbsq${i}=${encodeURIComponent(histories[i].sidebarSearchQuery)}`;
          }
          if (histories[i].selectedNamedEntity) {
            hist.url += `&namedEntity${i}=${histories[i].selectedNamedEntity}`;
          }
          if (histories[i].selectedNamedEntityText) {
            hist.url += `&namedEntityText${i}=${encodeURIComponent(histories[i].selectedNamedEntityText)}`;
          }
          hist.url += '&w' + i + '=' + histories[i].sources; //.replace("with=", "with" + i + "=").replace("?", "&");
          hist.title += Sefaria._('reader_app.and') + histories[i].title; // TODO this doesn't trim title properly
        }
      } else {
        var next = '&p=' + histories[i].url;
        next = next.replace('?', '&').replace(/=/g, i + 1 + '=');
        hist.url += next;
        hist.url += Sefaria.util.getUrlVersionsParams(histories[i].currVersions, i + 1);
        hist.title += Sefaria._('reader_app.and') + histories[i].title;
      }
      if (!isMobileConnectionsOpen) {
        if (histories[i].lang) {
          hist.url += '&lang' + (i + 1) + '=' + histories[i].lang;
        }
        if ('aliyot' in histories[i]) {
          hist.url += '&aliyot' + (i + 1) + '=' + histories[i].aliyot;
        }
      }
    }
    // Replace question marks that can be included in titles
    // (not using encodeURIComponent for this can run twice and encode the % of the first running)
    hist.url = hist.url.replace(/\?/g, '%3F');
    // Replace the first only & with a ?
    hist.url = hist.url.replace(/&/, '?');

    return hist;
  }
  updateHistoryState(shouldReplace) {
    // IMPORTANT: reset replaceHistory flag first, before any early returns such as !this.shouldHistoryUpdate() or return;
    //
    // The this.replaceHistory system works as follows:
    // 1. Various ReaderPanel methods set this.replaceHistory = true when they want
    //    the NEXT history update to use replaceState instead of pushState
    //    (e.g., tab changes, collection name updates, connection focus changes)
    // 2. componentDidUpdate calls updateHistoryState(this.replaceHistory)
    // 3. We MUST reset this.replaceHistory = false immediately to prevent it from
    //    "sticking" and affecting ALL future history updates
    // 4. We use the shouldReplace parameter for this specific update
    this.replaceHistory = false;

    if (!this.shouldHistoryUpdate()) {
      return;
    }
    let currentUrl = window.location.pathname + window.location.search;
    let hist = this.makeHistoryState();
    if (window.location.hash.length) {
      currentUrl += window.location.hash;
      hist.url += window.location.hash;
    }

    if (shouldReplace) {
      history.replaceState(hist.state, hist.title, hist.url);
      // console.log("Replace History - " + hist.url + " | " + currentUrl);
      if (currentUrl !== hist.url) {
        this.checkScrollIntentAndTrack();
      }
      //console.log(hist);
    } else {
      if (currentUrl === hist.url) {
        return;
      } // Never push history with the same URL
      history.pushState(hist.state, hist.title, hist.url);
      // console.log("Push History - " + hist.url);
      this.trackPageview();
    }

    $('title').html(hist.title);

    this.setPaddingForScrollbar(); // Called here to save duplicate calls to shouldHistoryUpdate
  }
  _refState() {
    // Return a single flat list of all the refs across all panels
    return [].concat(...this.state.panels.map((p) => p.refs || []));
  }
  // These two methods to check scroll intent have similar implementations on the panel level.  Refactor?
  // Dec 2018 - somewhat refactored
  checkScrollIntentAndTrack() {
    // Record current state of panel refs, and check if it has changed after some delay.  If it remains the same, track analytics.
    const initialRefs = this._refState();
    this.scrollIntentTimer = this.checkIntentTimer(this.scrollIntentTimer, () => {
      if (initialRefs.compare(this._refState())) {
        this.trackPageview();
      }
      this.scrollIntentTimer = null;
    });
  }
  checkPanelScrollIntentAndSaveRecent(state, n) {
    // Saves the place panel `n` moved to (`state`) once the reader has stayed on it for a few seconds, so places
    // scrolled past aren't saved. A place still waiting is saved right away when the reader moves on to another
    // book or sheet, leaves the page, or looks at their recent reading (flushPendingHistorySaves).
    this.panelScrollIntentTimer = this.panelScrollIntentTimer || [];
    this.pendingHistoryPanels = this.pendingHistoryPanels || [];
    const pending = this.pendingHistoryPanels[n];
    if (pending && this.historyBookKey(pending) !== this.historyBookKey(state)) {
      this.savePendingHistory(n);
    }
    this.pendingHistoryPanels[n] = state;
    this.panelScrollIntentTimer[n] = this.checkIntentTimer(this.panelScrollIntentTimer[n], () =>
      this.savePendingHistory(n)
    );
  }
  historyBookKey(panel) {
    // The book or sheet `panel` is in, to tell when the reader moves to another one.
    if (panel.mode === 'Sheet') {
      return `Sheet ${panel.sheetID}`;
    }
    return panel.refs?.length ? Sefaria.parseRef(panel.refs[0]).index : null;
  }
  savePendingHistory(n, { beacon = false } = {}) {
    // Saves panel `n`'s place that is waiting out its intent delay, if any. The panel may have moved on since
    // (e.g. to the homepage), so the place saved is the one recorded when the delay started.
    const panel = this.pendingHistoryPanels?.[n];
    if (!panel) {
      return;
    }
    clearTimeout(this.panelScrollIntentTimer[n]);
    this.panelScrollIntentTimer[n] = null;
    this.pendingHistoryPanels[n] = null;
    this.saveLastPlace(panel, n, false, { beacon });
  }
  flushPendingHistorySaves({ beacon = false } = {}) {
    // Saves every place still waiting out its intent delay. On pagehide, with a beacon so the request survives the
    // unload.
    (this.pendingHistoryPanels || []).forEach((panel, n) => this.savePendingHistory(n, { beacon }));
  }
  flushPendingHistorySavesOnPageHide() {
    this.flushPendingHistorySaves({ beacon: true });
  }
  checkIntentTimer(timer, cb, intentDelay) {
    intentDelay = intentDelay || 3000; // Number of milliseconds to demonstrate intent
    if (timer) {
      clearTimeout(timer);
    }
    return window.setTimeout(cb, intentDelay);
  }
  setScrollPositionInHistory(e) {
    const $scrollContainer = $(e.target);
    this.scrollPositionTimer = this.checkIntentTimer(
      this.scrollPositionTimer,
      () => {
        const scrollTop = $scrollContainer.scrollTop();
        const state = history.state;
        if (scrollTop === state.scrollPosition) {
          return;
        }
        state.scrollPosition = scrollTop;
        history.replaceState(state, window.location.href);
      },
      300
    );
  }
  getDefaultPanelSettings() {
    if (this.state && this.state.defaultPanelSettings) {
      return this.state.defaultPanelSettings;
    } else if (this.props.initialSettings) {
      return this.props.initialSettings;
    } else {
      return {
        language: 'bilingual',
        layoutDefault: 'segmented',
        layoutTalmud: 'continuous',
        layoutTanakh: 'segmented',
        aliyotTorah: 'aliyotOff',
        vowels: 'all',
        punctuationTalmud: 'punctuationOn',
        biLayout: 'stacked',
        color: 'light',
        fontSize: 62.5,
      };
    }
  }
  setContainerMode() {
    // Applies CSS classes to the React container and body so that the App can function as a
    // header only on top of a static page. Full-viewport mode is needed whenever a ReaderPanel
    // is open, OR a non-panel full-app view is active (e.g. auth) — extend hasNonPanelView
    // for future views of that kind rather than open-coding more state checks below.
    if (this.props.headerMode) {
      const hasPanels = this.state.panels?.length;
      const hasNonPanelView = this.state.showAuth;
      if (hasPanels || hasNonPanelView) {
        $('#s2').removeClass('headerOnly');
        $('body').css({ overflow: 'hidden' }).addClass('inApp').removeClass('hasBannerMessage');
      } else {
        $('#s2').addClass('headerOnly');
        $('body').css({ overflow: 'auto' }).removeClass('inApp');
      }
    }
  }
  setPanelCap() {
    // In multi panel mode, set the maximum number of visible panels depending on the window width.
    this.setWindowWidth();
    var panelCap = Math.floor($(window).outerWidth() / this.MIN_PANEL_WIDTH);
    this.setState({ panelCap: panelCap });
  }
  setWindowWidth() {
    // console.log("Setting window width: " + $(window).outerWidth());
    this.setState({ windowWidth: $(window).outerWidth() });
  }
  setPaddingForScrollbar() {
    // Scrollbars take up spacing, causing the centering of panels to be slightly off
    // compared to the header. This functions sets appropriate padding to compensate.
    var width = Sefaria.util.getScrollbarWidth();
    // These are the divs that actually scroll
    var $container = $(ReactDOM.findDOMNode(this)).find('.textColumn, .sheetsInPanel');
    if (this.state.panels.length > 1) {
      $container.css({ paddingRight: '', paddingLeft: '' });
    } else {
      $container.css({ paddingRight: 0, paddingLeft: width });
    }
  }

  toggleSignUpModal(modalContentKind = SignUpModalKind.Default) {
    if (this.state.showSignUpModal) {
      this.setState({ showSignUpModal: false });
    } else {
      this.setState({
        showSignUpModal: true,
        modalContentKind: modalContentKind,
      });
    }
  }

  handleNavigationClick(ref, currVersions, options) {
    this.openPanel(ref, currVersions, options);
  }
  handleSegmentClick(n, ref) {
    // Handle a click on a text segment `ref` in from panel in position `n`
    // Update or add panel after this one to be a TextList
    const refs = typeof ref == 'string' ? [ref] : ref;
    this.setTextListHighlight(n, refs);
    if (this.currentlyConnecting()) {
      return;
    }
    this.openTextListAt(n + 1, refs);
    if (
      $('.readerPanel')[n + 1] &&
      window.getSelection().isCollapsed &&
      window.getSelection().anchorNode.nodeType !== 3
    ) {
      //Focus on the first focusable element of the newly loaded panel if text not selected and not actively typing
      // in editor. Exists for a11y
      var curPanel = $('.readerPanel')[n + 1];
      $(curPanel).find(':focusable').first().focus();
    }
  }
  closeConnectionPanel(n) {
    if (this.state.panels.length > n + 1 && this.state.panels[n + 1].mode === 'Connections') {
      this.closePanel(n + 1);
    }
  }
  closeNamedEntityInConnectionPanel(n) {
    if (this.state.panels.length > n + 1 && this.state.panels[n + 1].selectedNamedEntity) {
      this.setPanelState(n + 1, { connectionsMode: 'Resources' });
      this.clearNamedEntity(n + 1);
    }
  }
  handleCitationClick(n, citationRef, textRef, replace, currVersions) {
    // Handle clicking on the citation `citationRef` which was found inside of `textRef` in panel `n`.
    // If `replace`, replace a following panel with this citation, otherwise open a new panel after.
    if (this.state.panels.length > n + 1 && (replace || this.state.panels[n + 1].mode === 'Connections')) {
      this.closePanel(n + 1);
    }
    if (textRef) {
      this.setTextListHighlight(n, textRef);
    }
    this.openPanelAt(n, citationRef, currVersions, { scrollToHighlighted: !!replace }, false);
  }
  openNamedEntityInNewPanel(n, textRef, namedEntityState) {
    //this.setTextListHighlight(n, [textRef]);
    this.openTextListAt(n + 1, [textRef], namedEntityState);
  }
  clearSelectedWords(n) {
    this.setPanelState(n, { selectedWords: '' });
  }
  clearNamedEntity(n) {
    this.setPanelState(n, { selectedNamedEntity: null, selectedNamedEntityText: null });
  }
  setSidebarSearchQuery(n, query) {
    this.setPanelState(n, { sidebarSearchQuery: query });
  }
  handleCompareSearchClick(n, ref, currVersions, options) {
    // Handle clicking a search result in a compare panel, so that clicks don't clobber open panels
    this.replacePanel(n, ref, currVersions, options);
  }
  handleSidebarSearchClick(n, ref, currVersions, options) {
    const refs = typeof ref == 'string' ? [ref] : ref;
    const new_opts = {
      scrollToHighlighted: true,
      refs: refs,
      highlightedRefs: refs,
      showHighlight: true,
      currentlyVisibleRef: refs,
    };
    this.replacePanel(n - 1, ref, currVersions, new_opts, false);
  }
  getHTMLLinkParentOfEventTarget(event) {
    //get the lowest level parent element of an event target that is an HTML link tag. Or Null.
    return this.getEventTargetByCondition(event, (element) => element.nodeName === 'A');
  }
  getEventTargetByCondition(event, condition, eventTarget = null) {
    /**
     * Searches the parents of an event target for an element to meets a certain condition
     * `condition` is a function of form condition(element) => bool.
     * If `eventTarget` is passed, it will be used as the starting point of the search instead of `event.target`
     * Returns the first element in parent hierarchy where `condition` returns true
     * If no element returns true, returns null.
     */
    let parent = eventTarget || event.target;
    const outmost = event.currentTarget;
    while (parent) {
      if (condition(parent)) {
        return parent;
      } else if (parent.parentNode === outmost) {
        return null;
      }
      parent = parent.parentNode;
    }
  }
  alertUnsavedChangesConfirmed() {
    // If the user has unsaved changes, we want to prevent the default action of the click
    // and show a confirmation dialog instead.
    const ok = window.confirm('You have unsaved changes that may be lost. Continue?');
    if (!ok) {
      return false;
    }
    return true;
  }
  handleInAppClickWithModifiers(e) {
    //Make sure to respect ctrl/cmd etc modifier keys when a click on a link happens
    const linkTarget = this.getHTMLLinkParentOfEventTarget(e);
    if (linkTarget) {
      // We want the absolute target of the event to be a link tag, not the "currentTarget".
      // Dont trigger if user is attempting to open a link with a modifier key (new tab, new window)
      if (e.metaKey || e.shiftKey || e.ctrlKey || e.altKey) {
        //the ctrl/cmd, shift and alt/options keys in Windows and MacOS
        // Report a search-result click before the event is killed below. This listener is on
        // `document` in the CAPTURE phase, so the stopImmediatePropagation() a few lines down
        // stops the event before it ever reaches the link — and before React's delegated
        // bubble-phase listener, where every onClick in the app runs. Nothing after this point
        // gets a chance to report, so the search result card cannot do it itself. No-ops
        // unless a search flow is active and the link carries the card's analytics attributes.
        SearchAnalytics.reportModifiedResultLinkClick(linkTarget);
        // Update href for links with data-target-module to ensure correct subdomain
        this.updateModuleLinkHref(linkTarget);
        // in this case we want to stop other handlers from running and just go to target href
        e.stopImmediatePropagation();
        return;
      }
    }
  }
  handleAppClick(event) {
    const linkTarget = this.getHTMLLinkParentOfEventTarget(event);
    if (linkTarget) {
      this.handleInAppLinkClick(event);
    }
    if (this.eventIsAnalyticsEvent(event)) {
      this.handleAnalyticsEvent(event);
    }
  }
  handleInAppLinkClick(e) {
    //Allow global navigation handling in app via link elements
    // If a default has been prevented, assume a custom handler is already in place
    if (e.isDefaultPrevented()) {
      return;
    }
    // Don't trigger from v1 Sheet Builder which has conflicting CSS
    if (typeof sjs !== 'undefined') {
      return;
    }
    // https://github.com/STRML/react-router-component/blob/master/lib/CaptureClicks.js
    // Get the <a> element.
    const linkTarget = this.getHTMLLinkParentOfEventTarget(e);
    // Ignore clicks from non-a elements.
    if (!linkTarget) {
      return;
    }
    // Ignore the click if the element has a target.
    if (linkTarget.target && linkTarget.target !== '_self') {
      return;
    }

    let href = linkTarget.getAttribute('href');
    if (!href) {
      return;
    }

    const moduleTarget = linkTarget.getAttribute('data-target-module'); // the module to open the URL in: currently either Sefaria.VOICES_MODULE or Sefaria.LIBRARY_MODULE or null
    // which CTA led to /register, for sign-up funnel analytics — closest(), not getAttribute(),
    // so a plain wrapper element can carry this for components that don't expose it as a prop
    const signupSource = linkTarget.closest('[data-signup-source]')?.getAttribute('data-signup-source') || null;

    //on mobile just replace panel w/ any link
    if (!this.props.multiPanel) {
      const handled = this.openURL(href, true, false, moduleTarget, signupSource);
      if (handled) {
        // Any in-app navigation away from the search page ends its analytics
        // flow. Result clicks don't reach here (SearchResultCard handles them
        // and ends the flow itself), so this exit is an abandonment. No-ops
        // when no search flow is active. Guarded on lastOpenURLNavigatedInApp
        // so links openURL merely opened in a new tab -- and cancelled
        // unsaved-changes prompts -- leave the flow running: the search page
        // is still on screen and the user can keep searching.
        if (this.lastOpenURLNavigatedInApp()) {
          SearchAnalytics.endFlow('abandoned');
        }
        e.preventDefault();
      }
      return;
    }
    //All links within sheet content should open in a new panel
    const isSheet = !!linkTarget.closest('.sheetItem');
    const replacePanel = !isSheet;
    const isTranslationsPage = !!linkTarget.closest('.translationsPage');
    const handled = this.openURL(href, replacePanel, isTranslationsPage, moduleTarget, signupSource);
    if (handled) {
      // See the mobile branch above -- ends any active search analytics flow,
      // but only when this page actually navigated somewhere.
      if (this.lastOpenURLNavigatedInApp()) {
        SearchAnalytics.endFlow('abandoned');
      }
      e.preventDefault();
    }
  }
  handleBootstrapUrlEvent(event) {
    if (!event || !event.detail) {
      return;
    }
    const detail = event.detail;
    const url = typeof detail === 'string' ? detail : detail.url;
    if (!url) {
      return;
    }
    try {
      new URL(url, window.location.href);
    } catch {
      return;
    }
    const replaceHistory = typeof detail === 'object' ? detail.replaceHistory : false;
    this.bootstrapUrl(url, { replaceHistory: replaceHistory });
  }
  // The Library Assistant's "Hide Ask button" switch: save a logged-in user's choice to their
  // account, so every device starts with it (passed back as <lc-chatbot hide-launcher>).
  // Logged out, the assistant keeps it in that browser on its own.
  handleChatbotLauncherVisibility = (event) => {
    if (!Sefaria._uid || typeof event?.detail?.hidden !== 'boolean') return;
    this.setState({ chatbotHideLauncher: event.detail.hidden });
    Sefaria.editProfileAPI({ settings: { library_assistant_floating_button_hidden: event.detail.hidden } });
  };
  handleSettingsUpdatedEvent(event) {
    const detail = event?.detail;
    if (!detail) return;
    if (detail.translationLanguagePreference !== undefined) {
      this.setState({ translationLanguagePreference: detail.translationLanguagePreference });
    }
    if (detail.readingHistory !== undefined) {
      Sefaria.is_history_enabled = detail.readingHistory;
    }
    if (detail.textualCustom !== undefined) {
      Sefaria.updateCalendars(detail.textualCustom, detail.diaspora);
    }
  }
  _getPathAndRefFromUrl(href) {
    let url;
    try {
      url = new URL(href, window.location.href);
    } catch {
      return false;
    }
    const hostname = url.hostname || '';
    if (hostname && hostname !== window.location.hostname && hostname.indexOf('sefaria.org') === -1) {
      return false;
    }
    const path = decodeURI(url.pathname);
    const ref = path.slice(1).replace(/%3F/g, '?');
    return { path, ref, search: url.search };
  }
  bootstrapUrl(href, options) {
    if (this.shouldAlertBeforeCloseEditor()) {
      if (!this.alertUnsavedChangesConfirmed()) {
        return true;
      }
    }
    const opts = options || {};
    const result = this._getPathAndRefFromUrl(href);
    if (!result) {
      return false;
    }
    const { path, ref, search } = result;
    if (Sefaria.isRef(ref)) {
      // Route bot refs through the same path as Header search ref navigation.
      this.handleNavigationClick(Sefaria.humanRef(ref), null, { replaceHistory: opts.replaceHistory });
      return true;
    }
    return this.openURL(path + search, true);
  }

  updateModuleLinkHref(link) {
    /*
    Update href for a link with data-target-module to ensure correct subdomain.
    Used by both modifier key clicks and right-clicks.
    */
    if (!link) {
      return;
    }
    const moduleTarget = link.getAttribute('data-target-module');
    if (moduleTarget) {
      const href = link.getAttribute('href');
      const fullUrl = Sefaria.util.fullURL(href, moduleTarget);
      link.setAttribute('href', fullUrl);
    }
  }

  handleModuleLinkRightClick(e) {
    /*
    Handle right-clicks on links with data-target-module to ensure correct subdomain
    Especially for library links when in the sheets module (see Parsha Topic pages)
    */
    const link = e.target.closest('a[data-target-module]');
    this.updateModuleLinkHref(link);
  }

  openURL(href, replace = true, overrideContentLang = false, moduleTarget = null, signupSource = null) {
    // Records whether this call actually navigated the current page somewhere else in the
    // app, as opposed to being "handled" by opening a new tab or by the user cancelling.
    // Callers that need to know (see handleInAppLinkClick) read it via
    // lastOpenURLNavigatedInApp(); openURL's own return value stays a plain "handled?".
    this._lastOpenURLNavigatedInApp = false;

    if (this.shouldAlertBeforeCloseEditor()) {
      if (!this.alertUnsavedChangesConfirmed()) {
        return true; // user cancelled -- current page is unchanged
      }
    }

    href = Sefaria.util.fullURL(href, moduleTarget);

    // Attempts to open `href` in app, return true if successful.
    let url;
    try {
      url = new URL(href);
    } catch {
      return false;
    }
    // Open non-Sefaria urls in new tab/window
    // TODO generalize to any domain of current deploy.
    if (!Sefaria.isSefariaURL(url) || (!!moduleTarget && moduleTarget !== Sefaria.activeModule)) {
      window.open(url, '_blank');
      return true; // new tab -- current page is unchanged
    }
    const path = decodeURI(url.pathname);
    if (Sefaria.activeModule === Sefaria.VOICES_MODULE) {
      if (this._aboutSidebarPaths.has(path)) {
        window.open(Sefaria.util.fullURL(path, Sefaria.LIBRARY_MODULE), '_blank', 'noopener,noreferrer');
        return true; // new tab -- current page is unchanged
      }
    }
    // Everything below either navigates this page within the app or returns false.
    this._lastOpenURLNavigatedInApp = true;
    const params = url.searchParams;
    if (overrideContentLang && params.get('lang')) {
      let lang = params.get('lang');
      lang = lang === 'bi' ? 'bilingual' : lang === 'en' ? 'english' : 'hebrew';
      this.setDefaultOption('language', lang);
    }
    const openPanel = replace ? this.openPanel : this.openPanelAtEnd;

    if (isAuthPath(path)) {
      this.handleAuthNavigate(withNext(path, this.authNext()), signupSource);
      return true;
    }

    if (this.state.showAuth) {
      this.setState({ showAuth: false });
    }

    if (path === '/') {
      this.showRoot();
    } else if (path === '/texts') {
      this.showLibrary();
    } else if (path === '/history') {
      if (!Sefaria._uid && Sefaria.activeModule === Sefaria.LIBRARY_MODULE) {
        // The library's history page is for logged-in readers
        this.handleAuthNavigate(withNext('/login', path), signupSource);
        return true;
      }
      this.showHistory();
    } else if (path === '/saved') {
      this.showSaved();
    } else if (path === '/texts/notes') {
      this.showNotes();
    } else if (path.match(/\/texts\/.+/)) {
      this.showLibrary(path.replace(/^\/texts\//, '').split('/'));
    } else if (path === '/collections') {
      this.showCollections();
    } else if (path === '/my/profile') {
      this.openProfile(Sefaria.slug, params.get('tab'));
    } else if (path === '/notifications') {
      this.showNotifications();
    } else if (path === '/calendars') {
      this.showCalendars();
    } else if (path === '/torahtracker') {
      this.showUserStats();
    } else if (path === '/linker-editor') {
      this.showLinkerEditor(params.get('book'));
    } else if (path.match(/^\/sheets\/\d+/)) {
      openPanel('Sheet ' + path.replace(/^\/sheets\//, ''));
    } else if (path === '/topics') {
      this.showTopics();
    } else if (path.match(/^\/topics\/category\/[^/]/)) {
      this.openTopicCategory(path.replace(/^\/topics\/category\//, ''));
    } else if (path.match(/^\/topics\/all\/[^/]/)) {
      this.openAllTopics(path.replace(/^\/topics\/all\//, ''));
    } else if (path.match(/^\/topics\/[^/]+/)) {
      this.openTopic(path.replace(/^\/topics\//, ''), params.get('tab'));
    } else if (path.match(/^\/profile\/.+/)) {
      this.openProfile(path.replace(/^\/profile\//, ''), params.get('tab'));
    } else if (path.match(/^\/collections\/.+/) && !path.endsWith('/settings') && !path.endsWith('/new')) {
      this.openCollection(path.replace(/^\/collections\//, ''), params.get('tag'));
    } else if (path.match(/^\/translations\/.+/)) {
      let slug = path.replace(/^\/translations\//, '');
      this.openTranslationsPage(slug);
    } else if (Sefaria.isRef(path.slice(1).replace(/%3F/g, '?'))) {
      const ref = path.slice(1).replace(/%3F/g, '?');
      const currVersions = {
        en: Sefaria.util.getObjectFromUrlParam(params.get('ven')),
        he: Sefaria.util.getObjectFromUrlParam(params.get('vhe')),
      };
      const options = { showHighlight: ref.indexOf('-') !== -1 }; // showHighlight when ref is ranged
      openPanel(Sefaria.humanRef(ref), currVersions, options);
    } else {
      this._lastOpenURLNavigatedInApp = false;
      return false;
    }
    return true;
  }
  /**
   * True if the most recent openURL() call navigated this page somewhere else in the app.
   * False when openURL returned true only because it opened a new tab (external link,
   * cross-module link) or because the user cancelled out of an unsaved-changes prompt --
   * in those cases the current page is still on screen.
   */
  lastOpenURLNavigatedInApp() {
    return !!this._lastOpenURLNavigatedInApp;
  }
  unsetTextHighlight(n) {
    this.setPanelState(n, { textHighlights: null });
  }
  _getSearchState(state) {
    return !!state && state['searchState'];
  }
  updateQuery(n, query) {
    const state = this.state.panels[n];
    const updates = {
      searchQuery: query,
      searchDisableAutocorrect: false,
      searchState: state.searchState.update({ filtersValid: false }),
    };
    this.setPanelState(n, updates);
  }
  updateSearchState(n, searchState) {
    this.setPanelState(n, { searchState: searchState });
  }
  updateAvailableFilters(n, availableFilters, filterRegistry, orphanFilters, aggregationsToUpdate) {
    const state = this.state.panels[n];
    const searchState = this._getSearchState(state);
    this.setPanelState(n, {
      searchState: searchState
        ? searchState.update({
            type: searchState.type,
            availableFilters,
            filterRegistry,
            orphanFilters,
            filtersValid: true,
            aggregationsToUpdate,
          })
        : new SearchState({
            type: SearchState.moduleToSearchType(Sefaria.activeModule),
            availableFilters,
            filterRegistry,
            orphanFilters,
            filtersValid: true,
          }),
    });
  }
  resetSearchFilters(n) {
    const state = this.state.panels[n];
    const searchState = this._getSearchState(state);
    searchState.availableFilters.forEach((filterNode) => {
      if (!filterNode.isUnselected()) {
        filterNode.setUnselected(true);
      }
    });
    this.setPanelState(n, {
      searchState: searchState.update({
        appliedFilters: [],
        appliedFilterAggTypes: [],
        filterRegistry: {},
        filtersValid: false,
      }),
    });
  }
  updateSearchFilter(n, searchState, filterNode) {
    if (filterNode.isUnselected()) {
      filterNode.setSelected(true);
    } else {
      filterNode.setUnselected(true);
    }
    const update = Sefaria.search.getAppliedSearchFilters(searchState.availableFilters);
    this.setPanelState(n, {
      searchState: searchState.update(update),
    });
  }
  updateSearchOptionField(n, field) {
    const state = this.state.panels[n];
    const searchState = this._getSearchState(state);
    this.setPanelState(n, {
      searchState: searchState.update({ field, filtersValid: false }),
    });
  }
  updateSearchOptionSort(n, sortType) {
    const state = this.state.panels[n];
    const searchState = this._getSearchState(state);
    this.setPanelState(n, {
      searchState: searchState.update({ sortType }),
    });
  }
  setPanelState(n, state, replaceHistory) {
    // Set replaceHistory flag - this will be consumed and reset by updateHistoryState
    this.replaceHistory = Boolean(replaceHistory);
    //console.log(state)
    // When the driving panel changes language, carry that to the dependent panel
    // However, when carrying a language change to the Tools Panel, do not carry over an incorrect version
    // state is not always a full panel state. make sure it has necessary fields needed to run saveLastPlace()
    state = {
      ...this.state.panels[n],
      ...state,
    };
    if (this.didPanelRefChange(this.state.panels[n], state)) {
      this.checkPanelScrollIntentAndSaveRecent(state, n);
    }
    this.state.panels[n] = extend(this.state.panels[n], state);
    let new_state = { panels: this.state.panels };
    if (this.didDefaultPanelSettingsChange(state)) {
      new_state['defaultPanelSettings'] = Sefaria.util.clone(state.settings);
    }
    this.setState(new_state);
  }
  didDefaultPanelSettingsChange(state) {
    if ('settings' in state) {
      let defaultSettings = this.getDefaultPanelSettings();
      let defaultKeys = Object.keys(defaultSettings);
      for (let i of defaultKeys) {
        //console.log(i); // logs 3, 5, 7
        if (state.settings[i] != defaultSettings[i]) {
          return true;
        }
      }
    } else {
      return false;
    }
  }
  didPanelRefChange(prevPanel, nextPanel) {
    // Returns true if nextPanel represents a change in current ref (including version change) from prevPanel.
    if (!prevPanel && !!nextPanel) {
      return true;
    }
    if (!!prevPanel && !nextPanel) {
      return true;
    }
    if (!prevPanel && !nextPanel) {
      return false;
    }
    if (prevPanel.mode === 'Connections' && nextPanel.mode === 'Text') {
      return false;
    } // special case. when opening new panel from commentary, ref is already logged in history
    if (prevPanel.mode === 'Text' && nextPanel.mode === 'Sheet') {
      return true;
    }
    if (prevPanel.mode === 'Sheet' && nextPanel.mode === 'Text') {
      return true;
    }
    if (nextPanel.mode === 'Text') {
      if (
        nextPanel.menu ||
        nextPanel.mode == 'Connections' ||
        !nextPanel.refs ||
        nextPanel.refs.length == 0 ||
        !prevPanel.refs ||
        prevPanel.refs.length == 0
      ) {
        return false;
      }
      if (nextPanel.refs.compare(prevPanel.refs)) {
        if (!Sefaria.areBothVersionsEqual(nextPanel.currVersions, prevPanel.currVersions)) {
          return true;
        }
        //console.log('didPanelRefChange?', nextPanel.highlightedRefs, prevPanel.highlightedRefs);
        return !(nextPanel.highlightedRefs || []).compare(prevPanel.highlightedRefs || []);
      } else {
        return true;
      }
    } else if (nextPanel.mode === 'Sheet') {
      if (prevPanel.sheetID !== nextPanel.sheetID) {
        return true;
      }
      return prevPanel.highlightedNode !== nextPanel.highlightedNode;
    } else {
      return true;
    }
  }
  _getPanelLangOnVersionChange(panel, versionLanguage, isConnectionsPanel) {
    let panelLang;
    if (
      panel.settings.language === 'bilingual' ||
      (!!panel.currVersions['he'] && !!panel.currVersions['en']) ||
      (versionLanguage === 'he' && panel.settings.language === 'english') ||
      (versionLanguage === 'en' && panel.settings.language === 'hebrew')
    ) {
      // if lang of version isn't visible, display it
      panelLang = 'bilingual';
    } else if (versionLanguage === 'he') {
      panelLang = 'hebrew';
    } else {
      panelLang = 'english';
    }
    if (isConnectionsPanel) {
      panelLang = panelLang !== 'bilingual' ? panelLang : versionLanguage === 'he' ? 'hebrew' : 'english';
    }
    return panelLang;
  }
  _getDependentPanel(n) {
    /**
     * Given panel `n`, return dependent panel, if it exists. A dependent panel is the master panel if panel
     * `n` is a connections panel and vice versa if panel `n` is a master panel.
     * Returns null if no dependent panel exists
     **/
    let dependentPanel = null;
    let isDependentPanelConnections = false;
    if (this.state.panels.length > n + 1 && this.state.panels[n + 1].mode === 'Connections') {
      dependentPanel = this.state.panels[n + 1];
      isDependentPanelConnections = true;
    } else if (n - 1 >= 0 && this.state.panels[n].mode === 'Connections') {
      dependentPanel = this.state.panels[n - 1];
    }
    return { dependentPanel, isDependentPanelConnections };
  }
  selectVersion(n, versionTitle, versionLanguage, languageFamilyName) {
    // Set the version for panel `n`.
    const panel = this.state.panels[n];
    const oRef = Sefaria.ref(panel.refs[0]);
    if (versionTitle && versionLanguage) {
      panel.currVersions[versionLanguage] = { versionTitle, languageFamilyName };
      this.setCachedVersion(oRef.indexTitle, versionLanguage, versionTitle, languageFamilyName);
      Sefaria.track.event('Reader', 'Choose Version', `${oRef.indexTitle} / ${versionTitle} / ${versionLanguage}`);
    } else {
      panel.currVersions[versionLanguage] = null;
      Sefaria.track.event(
        'Reader',
        'Choose Version',
        `${oRef.indexTitle} / default version / ${panel.settings.language}`
      );
    }
    panel.settings.language = this._getPanelLangOnVersionChange(panel, versionLanguage, panel.mode === 'Connections');
    const { dependentPanel, isDependentPanelConnections } = this._getDependentPanel(n);

    // make sure object reference changes for setState()
    panel.currVersions = { ...panel.currVersions };
    if (this.props.multiPanel) {
      //there is no dependentPanel in mobile
      dependentPanel.currVersions = { ...panel.currVersions };

      dependentPanel.settings.language = this._getPanelLangOnVersionChange(
        dependentPanel,
        versionLanguage,
        isDependentPanelConnections
      );
    }
    this.setState({ panels: this.state.panels });
  }
  navigatePanel(n, ref, currVersions = { en: null, he: null }) {
    // Sets the ref on panel `n` and cascades to any attached panels (Text + Connections)
    const panel = this.state.panels[n];
    // next few lines adapted from ReaderPanel.showBaseText()
    let refs, currentlyVisibleRef, highlightedRefs;
    if (ref.constructor === Array) {
      // When called with an array, set highlight for the whole spanning range
      refs = ref;
      currentlyVisibleRef = Sefaria.humanRef(ref);
      let splitArray = refs.map((ref) => Sefaria.splitRangingRef(ref));
      highlightedRefs = [].concat.apply([], splitArray);
    } else {
      refs = [ref];
      currentlyVisibleRef = ref;
      highlightedRefs = panel.mode === 'TextAndConnections' ? [ref] : [];
    }
    let updatePanelObj = { refs, currentlyVisibleRef, highlightedRefs };
    const { dependentPanel } = this._getDependentPanel(n);
    if (dependentPanel) {
      Object.assign(dependentPanel, updatePanelObj);
    }
    Object.assign(panel, updatePanelObj);
    this.setState({ panels: this.state.panels });
  }
  viewExtendedNotes(n, method, title, versionLanguage, versionTitle, languageFamilyName) {
    const panel = this.state.panels[n];
    panel.bookRef = title;
    panel.currVersions = { en: null, he: null }; // ensure only 1 version is set
    panel.currVersions[versionLanguage] = { versionTitle, languageFamilyName };
    if (method === 'toc') {
      panel.menuOpen = 'extended notes';
    } else if (method === 'Connections') {
      panel.connectionsMode = 'extended notes';
    }
    this.setState({ panels: this.state.panels });
  }
  backFromExtendedNotes(n, bookRef, currVersions) {
    const panel = this.state.panels[n];
    panel.menuOpen = 'book toc';
    panel.bookRef = bookRef;
    panel.currVersions = currVersions;
    this.setState({ panels: this.state.panels });
  }
  // this.state.defaultVersion is a depth 2 dictionary - keyed: bookname, language
  getCachedVersion(indexTitle, language) {
    if (!indexTitle || !this.state.defaultVersions[indexTitle]) {
      return null;
    }
    return language ? this.state.defaultVersions[indexTitle][language] || null : this.state.defaultVersions[indexTitle];
  }
  setCachedVersion(indexTitle, language, versionTitle, languageFamilyName) {
    this.state.defaultVersions[indexTitle] = this.state.defaultVersions[indexTitle] || {};
    this.state.defaultVersions[indexTitle][language] = { versionTitle, languageFamilyName }; // Does this need a setState?  I think not.
  }
  setDefaultOption(option, value) {
    if (value !== this.state.defaultPanelSettings[option]) {
      this.state.defaultPanelSettings[option] = value;
      this.setState(this.state);
    }
  }
  openPanel(ref, currVersions, options, replaceHistory = false) {
    // Opens a text panel, replacing all panels currently open.
    // options can contain {
    //  'textHighlights': array of strings to highlight in focused segment. used when clicking on search query result
    // }
    this.state.panels = []; // temporarily clear panels directly in state, set properly with setState in openPanelAt
    this.openPanelAt(0, ref, currVersions, options, undefined, true, replaceHistory);
  }
  openPanelAt(
    n,
    ref,
    currVersions,
    options,
    replace,
    convertCommentaryRefToBaseRef = true,
    replaceHistory = false,
    saveLastPlace = true,
    forceOpenCommentaryPanel = false
  ) {
    /* Open a new panel or replace existing panel. If book level, Open book toc
     * @param {int} n: Open new panel after `n` with the new ref
     * @param {string} ref: ref to use for new panel.  `ref` can refer to book, actual ref, or sheet.
     * @param {Object} currVersions: Object with properties `en` and `he`
     * @param {Object} options: options to use for new panel
     * @param {bool} replace: whether to replace existing panel at `n`, otherwise insert new panel at `n`
     * @param {bool} convertCommentaryRefToBaseRef: if true and ref is commentary ref (Rashi on Genesis 3:3:1), open Genesis 3:3 with Rashi's comments in the sidebar
     * @param {bool} replaceHistory: can be true when openPanelAt is called from showBaseText in cases of ref normalizing in TextRange when we want to replace history with normalized ref
     * @param {bool} saveLastPlace: whether to save user history now, rather than once the reader stays on the place.
     * @param {bool} forceOpenCommentaryPanel: If true, the commentary side panel will open regardless of the ref's depth.
     *                                       If false, side panel will only open if ref is depth 3 or greater; see `Sefaria.isCommentaryRefWithBaseText()`
     */
    this.replaceHistory = Boolean(replaceHistory);
    const parsedRef = Sefaria.parseRef(ref);
    const index = Sefaria.index(ref); // Do we have to worry about normalization, as in Header.subimtSearch()?
    let panel, connectionPanel;
    if (index) {
      panel = this.makePanelState({ menuOpen: 'book toc', bookRef: index.title });
    } else if (parsedRef.book === 'Sheet') {
      const [sheetID, sheetNode] = parsedRef.sections;
      panel = this.makePanelState({
        mode: 'Sheet',
        sheetID: parseInt(sheetID),
        highlightedNode: parseInt(sheetNode),
        refs: null,
        ...options,
      });
    } else {
      // Text
      let filter = [];
      let filterRef;
      if (convertCommentaryRefToBaseRef && Sefaria.isCommentaryRefWithBaseText(ref, forceOpenCommentaryPanel)) {
        // getBaseRefAndFilter breaks up the ref "Rashi on Genesis 1:1:4" into filter "Rashi" and ref "Genesis 1:1",
        // so `filterRef` is needed to store the entire "Rashi on Genesis 1:1:4"
        filterRef = Sefaria.humanRef(ref);
        ({ ref, filter } = Sefaria.getBaseRefAndFilter(ref));
      }
      let refs, currentlyVisibleRef, highlightedRefs;
      if (Array.isArray(ref)) {
        // When called with an array, set highlight for the whole spanning range of the array
        refs = ref;
        currentlyVisibleRef = Sefaria.normRef(ref);
        const splitArray = refs.map((ref) => Sefaria.splitRangingRef(ref));
        highlightedRefs = [].concat.apply([], splitArray);
      } else {
        refs = [ref];
        currentlyVisibleRef = ref;
        highlightedRefs = [];
      }
      let panelProps = {
        refs,
        currVersions,
        highlightedRefs,
        filter,
        filterRef,
        recentFilters: filter,
        currentlyVisibleRef,
        mode: 'Text',
        ...options,
      };
      if (filter.length > 0) {
        // there will be a filter such as ["Rashi"] if convertCommentaryRefToBaseRef is true
        [panel, connectionPanel] = this.makePanelWithConnectionsState(panelProps);
      } else {
        panel = this.makePanelState(panelProps);
      }
      panel.currentlyVisibleRef = Sefaria.humanRef(panelProps.currentlyVisibleRef);
    }

    const newPanels = this.state.panels.slice();
    newPanels.splice(replace ? n : n + 1, replace ? 1 : 0, panel);
    if (connectionPanel) {
      newPanels.push(connectionPanel);
    }
    this.setState({ panels: newPanels });
    if (saveLastPlace) {
      this.saveLastPlace(panel, n + 1, !!connectionPanel);
    } else if (!replaceHistory) {
      // Saved once the reader stays on it, as when they scroll to a place. (With replaceHistory, the caller saved it.)
      this.checkPanelScrollIntentAndSaveRecent(panel, replace ? n : n + 1);
    }
  }
  makePanelWithConnectionsState(panelProps) {
    // in the case of multipanel, create two panels based on panelProps
    let connectionPanel; // in mobile, connectionPanel will remain undefined
    if (this.props.multiPanel) {
      const connectionPanelProps = {
        ...panelProps,
        mode: 'Connections',
        connectionsMode: 'TextList',
        connectionsCategory: 'Commentary',
      };
      connectionPanel = this.makePanelState(connectionPanelProps);
    } else {
      panelProps = {
        ...panelProps,
        mode: 'TextAndConnections',
        connectionsMode: 'TextList',
        connectionsCategory: 'Commentary',
        highlightedRefs: panelProps.refs,
      };
    }
    const panel = this.makePanelState(panelProps);
    panel.showHighlight = true;
    return [panel, connectionPanel];
  }

  openPanelAtEnd(ref, currVersions) {
    this.openPanelAt(this.state.panels.length + 1, ref, currVersions);
  }
  replacePanel(n, ref, currVersions, options, convertCommentaryRefToBaseRef = true) {
    // Opens a text in in place of the panel currently open at `n`.
    this.openPanelAt(n, ref, currVersions, options, true, convertCommentaryRefToBaseRef);
  }
  openComparePanel(n, connectAfter) {
    const comparePanel = this.makePanelState({
      menuOpen: 'navigation',
      compare: true,
      openSidebarAsConnect: typeof connectAfter !== 'undefined' ? connectAfter : false,
    });
    Sefaria.track.event('Reader', 'Other Text Click');
    this.state.panels[n] = comparePanel;
    this.setState({ panels: this.state.panels });
  }
  openTextListAt(n, refs, textListState) {
    // Open a connections panel at position `n` for `refs`
    // Replace panel there if already a connections panel, otherwise splice new panel into position `n`
    // `refs` is an array of ref strings
    // `textListState` is an object of initial state to pass to the new panel. if `undefined`, no-op
    const newPanels = this.state.panels.slice();
    let panel = newPanels[n] || {};
    const parentPanel =
      (n >= 1 && newPanels[n - 1].mode === 'Text') || (n >= 1 && newPanels[n - 1].mode === 'Sheet')
        ? newPanels[n - 1]
        : null;

    if (panel.mode !== 'Connections') {
      // No connections panel is open yet, splice in a new one
      this.saveLastPlace(parentPanel, n, true);
      newPanels.splice(n, 0, {});
      panel = newPanels[n];
      panel.filter = [];
      panel.versionFilter = [];
    }
    panel.refs = refs;
    panel.menuOpen = null;
    panel.mode = panel.mode || 'Connections';
    panel.settings = panel.settings ? panel.settings : Sefaria.util.clone(this.getDefaultPanelSettings());
    panel.settings.language = panel.settings.language === 'hebrew' ? 'hebrew' : 'english'; // Don't let connections panels be bilingual
    if (parentPanel) {
      panel.filter = parentPanel.filter;
      panel.versionFilter = parentPanel.versionFilter;
      panel.connectionsMode = parentPanel.openSidebarAsConnect ? 'Add Connection' : panel.connectionsMode;
      panel.recentFilters = parentPanel.recentFilters;
      panel.recentVersionFilters = parentPanel.recentVersionFilters;
      panel.currVersions = parentPanel.currVersions;
    }
    if (textListState) {
      panel = { ...panel, ...textListState };
    }
    newPanels[n] = this.makePanelState(panel);
    this.setState({ panels: newPanels });
  }
  setTextListHighlight(n, refs) {
    // Set the textListHighlight for panel `n` to `refs`
    refs = typeof refs === 'string' ? [refs] : refs;
    this.state.panels[n].highlightedRefs = refs;
    this.setState({ panels: this.state.panels });
    // If a connections panel is opened after n, update its refs as well.
    const next = this.state.panels[n + 1];
    if (next && next.mode === 'Connections' && !next.menuOpen) {
      this.openTextListAt(n + 1, refs);
    }
  }
  setConnectionsFilter(n, filter, updateRecent) {
    // Set the filter for connections panel at `n`, carry data onto the panel's basetext as well.
    const connectionsPanel = this.state.panels[n];
    const basePanel = this.state.panels[n - 1];
    if (filter) {
      if (updateRecent) {
        if (Sefaria.util.inArray(filter, connectionsPanel.recentFilters) !== -1) {
          connectionsPanel.recentFilters.toggle(filter);
        }
        connectionsPanel.recentFilters = [filter].concat(connectionsPanel.recentFilters);
      }
      connectionsPanel.filter = [filter];
      const filterAndSuffix = filter.split('|');
      connectionsPanel.connectionsMode =
        filterAndSuffix.length === 2 && filterAndSuffix[1] === 'Essay' ? 'EssayList' : 'TextList';
    } else {
      connectionsPanel.filter = [];
      connectionsPanel.connectionsMode = 'ConnectionsList';
    }
    if (basePanel) {
      basePanel.filter = connectionsPanel.filter;
      basePanel.recentFilters = connectionsPanel.recentFilters;
    }
    this.setState({ panels: this.state.panels });
  }
  setSideScrollPosition(n, pos) {
    const connectionsPanel = this.state.panels[n];
    connectionsPanel.sideScrollPosition = pos;
    this.setState({ panels: this.state.panels });
  }
  setVersionFilter(n, filter, prevConnectionsMode) {
    const connectionsPanel = this.state.panels[n];
    const basePanel = this.state.panels[n - 1];
    if (filter) {
      if (
        prevConnectionsMode !== 'About' &&
        Sefaria.util.inArray(filter, connectionsPanel.recentVersionFilters) === -1
      ) {
        connectionsPanel.recentVersionFilters = [filter].concat(connectionsPanel.recentVersionFilters);
      }
      connectionsPanel.versionFilter = [filter];
      connectionsPanel.connectionsMode = prevConnectionsMode === 'About' ? 'Version Open' : 'Translation Open';
    } else {
      connectionsPanel.versionFilter = [];
      connectionsPanel.connectionsMode = 'Translations';
    }
    if (basePanel) {
      basePanel.versionFilter = connectionsPanel.versionFilter;
      basePanel.recentVersionFilters = connectionsPanel.recentVersionFilters;
    }
    this.setState({ panels: this.state.panels });
  }
  setSelectedWords(n, words) {
    //console.log(this.state.panels[n].refs);
    const next = this.state.panels[n + 1];
    if (next && !next.menuOpen) {
      this.state.panels[n + 1].selectedWords = words;
      this.setState({ panels: this.state.panels });
    }
  }
  setUnreadNotificationsCount(n) {
    this.setState({ notificationCount: n });
  }

  shouldAlertBeforeCloseEditor() {
    const sheetId = this.state.panels[0]?.sheetID;
    return (
      !!(
        sheetId &&
        this.state.panels[0].mode === 'Sheet' &&
        this.state.editorSaveState &&
        this.state.editorSaveState !== 'saved'
      ) && shouldUseEditor(sheetId)
    );
  }
  closePanel(n) {
    // currently we assume that the editor is always the first panel,
    // TODO: enforce this assumption
    if (n === 0 && this.shouldAlertBeforeCloseEditor()) {
      if (!this.alertUnsavedChangesConfirmed()) {
        return false;
      }
    }
    // Removes the panel in position `n`, as well as connections panel in position `n+1` if it exists.
    if (this.state.panels.length === 1 && n === 0) {
      this.state.panels = [];
    } else {
      // If this is a Connection panel, we need to unset the filter in the base panel
      if (n > 0 && this.state.panels[n] && this.state.panels[n].mode === 'Connections') {
        const parent = this.state.panels[n - 1];
        parent.filter = [];
        parent.highlightedRefs = [];
      }
      this.state.panels.splice(n, 1);
      if (this.state.panels[n] && (this.state.panels[n].mode === 'Connections' || this.state.panels[n].compare)) {
        // Close connections panel or compare panel when text panel is closed
        if (this.state.panels.length === 1) {
          this.state.panels = [];
        } else {
          this.state.panels.splice(n, 1);
        }
      }
    }
    const state = { panels: this.state.panels };
    if (state.panels.length === 0) {
      this.showRoot();
    } else {
      this.setState(state);
    }
  }
  convertToTextList(n) {
    console.log('convert');
    var base = this.state.panels[n - 1];
    this.closePanel(n);
    if (base.mode == 'Sheet') {
      const sheet = Sefaria.sheets.loadSheetByID(base.sheetID);
      if (!sheet) {
        return;
      }
      for (var i in sheet.sources) {
        if (sheet.sources[i].node == base.highlightedNode) {
          this.openTextListAt(n, [sheet.sources[i].ref]);
        }
      }
    } else {
      this.openTextListAt(n, base.highlightedRefs);
    }
  }
  showLibrary(categories) {
    let state = { menuOpen: 'navigation', navigationCategories: categories, mode: 'Menu' };
    state = this.makePanelState(state);
    if (!Sefaria._siteSettings.TORAH_SPECIFIC) {
      state.settings.language = 'english';
    }
    this.setSinglePanelState(state);
  }
  showVoices() {
    let state = { menuOpen: 'voices', mode: 'Menu' };
    state = this.makePanelState(state);
    this.setSinglePanelState(state);
  }
  showRoot() {
    if (Sefaria.activeModule === 'voices') {
      this.showVoices();
    } else {
      this.showLibrary();
    }
  }
  showSearch(searchQuery) {
    // Label the flow the search page is about to start: this path is only reached from the
    // header search bar (desktop + mobile nav menu). Only when a flow is actually about to
    // start, though — searching from the nav bar while the search page is already open keeps
    // the same panel (setSinglePanelState below leaves the panel key unchanged), so the page
    // is re-rendered with new props rather than remounted and no new flow begins: the visit
    // continues under the same flow_id with a new search_id. Setting the hint anyway would
    // leave it uncollected and mislabel the *next* flow, which could be an unrelated deep link.
    if (this.state.panels?.[0]?.menuOpen !== 'search') {
      SearchAnalytics.setNextFlowSource('nav_bar');
    }
    const hasSearchState = !!this.state.panels && this.state.panels.length && !!this.state.panels[0].searchState;
    const searchState = hasSearchState
      ? this.state.panels[0].searchState.update({ filtersValid: false })
      : new SearchState({ type: SearchState.moduleToSearchType(Sefaria.activeModule) });
    this.setSinglePanelState({ mode: 'Menu', menuOpen: 'search', searchQuery, searchState });
  }
  searchInCollection(searchQuery, collection) {
    const appliedFilters = [collection];
    const appliedFilterAggTypes = ['collections'];
    const searchState = new SearchState({ type: 'sheet', appliedFilters, appliedFilterAggTypes });
    this.setSinglePanelState({ mode: 'Menu', menuOpen: 'search', searchQuery, searchState });
  }
  showSaved() {
    this.setSinglePanelState({ menuOpen: 'saved' });
  }
  showNotes() {
    this.setSinglePanelState({ menuOpen: 'notes' });
  }
  showHistory() {
    this.setSinglePanelState({ menuOpen: 'history' });
  }
  showTopics() {
    this.setSinglePanelState({ menuOpen: 'topics', navigationTopicCategory: null, navigationTopic: null });
  }
  showNotifications() {
    this.setSinglePanelState({ menuOpen: 'notifications' });
  }
  showCalendars() {
    this.setSinglePanelState({ menuOpen: 'calendars' });
  }
  showUserStats() {
    this.setSinglePanelState({ menuOpen: 'user_stats' });
  }
  showLinkerEditor(book) {
    this.setSinglePanelState({ menuOpen: 'linkerEditor', linkerEditorBook: book || null });
  }
  showCollections() {
    this.setSinglePanelState({ menuOpen: 'collectionsPublic' });
  }
  setSinglePanelState(state) {
    // Sets state to be a single panel with properties of `state`
    state = this.makePanelState(state);
    this.setState({ panels: [state], headerMode: false });
  }
  openTopic(slug) {
    Sefaria.getTopic(slug).then((topic) => {
      this.setSinglePanelState({
        menuOpen: 'topics',
        navigationTopic: slug,
        topicTitle: topic.primaryTitle,
        topicTestVersion: this.props.topicTestVersion,
      });
    });
  }
  openTopicCategory(slug) {
    this.setSinglePanelState({
      menuOpen: 'topics',
      navigationTopicCategory: slug,
      navigationTopicTitle: Sefaria.topicTocCategoryTitle(slug),
      navigationTopic: null,
    });
  }
  openAllTopics(letter) {
    this.setSinglePanelState({ menuOpen: 'allTopics', navigationTopicLetter: letter });
  }
  openProfile(slug, tab) {
    tab = tab || 'sheets';
    Sefaria.profileAPI(slug).then((profile) => {
      this.setSinglePanelState({ menuOpen: 'profile', profile, tab: tab });
    });
  }
  openCollection(slug, tag) {
    this.setSinglePanelState({ menuOpen: 'collection', collectionSlug: slug, collectionTag: tag });
  }
  openTranslationsPage(slug) {
    this.setSinglePanelState({ menuOpen: 'translationsPage', translationsSlug: slug });
  }
  toggleMobileNavMenu() {
    if (!this.state.mobileNavMenuOpen) {
      trackNavClick('header', 'menu', 'mobile_menu');
    }
    this.setState({ mobileNavMenuOpen: !this.state.mobileNavMenuOpen });
  }
  toggleLanguageInFirstPanel() {
    if (this.state.panels[0].settings.language === 'hebrew') {
      this.state.panels[0].settings.language = 'english';
    } else {
      this.state.panels[0].settings.language = 'hebrew';
    }
    this.setState({ panels: this.state.panels });
  }
  getHistoryObject(panel, hasSidebar) {
    // get rave to send to /api/profile/user_history
    let ref, sheet_owner, sheet_title;
    if (panel.mode === 'Sheet') {
      const sheet = Sefaria.sheets.loadSheetByID(panel.sheetID);
      if (!sheet) {
        return null;
      }
      ref = `Sheet ${sheet.id}${panel.highlightedNode ? `:${panel.highlightedNode}` : ''}`;
      sheet_owner = sheet.ownerName;
      sheet_title = sheet.title;
    } else {
      ref =
        hasSidebar && panel.highlightedRefs && panel.highlightedRefs.length
          ? Sefaria.normRef(panel.highlightedRefs)
          : panel.currentlyVisibleRef || panel.refs.slice(-1)[0]; // Will currentlyVisibleRef ever not be available?
    }
    const currVersions = panel.currVersions;
    const parsedRef = Sefaria.parseRef(ref);
    return {
      ref,
      versions: currVersions,
      book: parsedRef.book,
      language: panel.settings.language,
      sheet_owner,
      sheet_title,
    };
  }
  setTranslationLanguagePreference(lang) {
    let suggested = true;
    if (lang === null) {
      suggested = false;
      $.removeCookie('translation_language_preference', { path: '/' });
      $.removeCookie('translation_language_preference_suggested', { path: '/' });
    } else {
      $.cookie('translation_language_preference', lang, { path: '/' });
      $.cookie('translation_language_preference_suggested', JSON.stringify(1), { path: '/' });
    }
    Sefaria.track.event('Reader', 'Set Translation Language Preference', lang);
    Sefaria.editProfileAPI({
      settings: { translation_language_preference: lang, translation_language_preference_suggested: suggested },
    });
    this.setState({ translationLanguagePreference: lang });
  }
  doesPanelHaveSidebar(n) {
    return this.state.panels.length > n + 1 && this.state.panels[n + 1].mode == 'Connections';
  }
  noteBookshelfBook() {
    // Bookshelf POC: count each time a book is opened in the main text panel (not moves within it).
    const panel = this.state.panels.find((p) => p.mode === 'Text' || p.mode === 'TextAndConnections');
    const ref = panel && (panel.currentlyVisibleRef || (panel.refs && panel.refs[0]));
    const book = ref ? Sefaria.parseRef(ref).book : null;
    if (book !== this._bookshelfBook) {
      this._bookshelfBook = book;
      Bookshelf.noteBookOpened(book);
    }
  }
  saveLastPlace(panel, n, openingSidebar, { beacon = false } = {}) {
    // if panel is sheet, panel.refs isn't set
    if ((panel.mode !== 'Sheet' && !panel.refs.length) || panel.mode === 'Connections') {
      return;
    }
    // History records the segment at the reading line, which TextColumn keeps in highlightedRefs whether or not
    // the sidebar is open, so it's read as if the sidebar were open.
    const historyObject = this.getHistoryObject(panel, true);
    Sefaria.saveUserHistory(historyObject, { beacon });
    if (Sefaria.is_history_enabled) {
      Bookshelf.noteHistory(historyObject);
    }
  }
  currentlyConnecting() {
    // returns true if there is currently an "Add Connections" Panel open
    for (var i = 0; i < this.state.panels.length; i++) {
      //console.log(this.state.panels[i].connectionsMode)
      if (this.state.panels[i].connectionsMode === 'Add Connection') {
        return true;
      }
    }
    return false;
  }
  getDisplayString(mode) {
    const learningStatus = ['book toc', 'Text', 'TextAndConnections'];
    const topicStatus = ['topicCat', 'topic'];
    if (mode.includes('sheet')) {
      return 'learning the Sheet';
    } else if (topicStatus.includes(mode)) {
      return 'viewing the topic';
    } else if (learningStatus.includes(mode)) {
      return 'learning';
    } else {
      return 'currently viewing';
    }
  }
  generateCurrentlyReading() {
    const currentHistoryState = this.makeHistoryState();
    const inBeitMidrash = [
      'navigation',
      'book toc',
      'topics',
      'topic',
      'topicCat',
      'Text',
      'TextAndConnections',
      'Sheet',
    ];
    currentHistoryState.title = currentHistoryState.title.match(/[^|]*/)[0];
    if (inBeitMidrash.includes(currentHistoryState.mode)) {
      return {
        title: currentHistoryState.title,
        url: currentHistoryState.url,
        mode: currentHistoryState.mode,
        display: this.getDisplayString(currentHistoryState.mode),
      };
    } else {
      return null;
    }
  }

  handlePrint(e) {
    gtag('event', 'print');
  }

  handleGACopyEvents(e, selectedEls, textOnly) {
    const activePanelIndex = e.target.closest('.readerPanel').id.split('-')[1];
    const activePanel = this.state.panels[activePanelIndex];

    const book = activePanel['currentlyVisibleRef']
      ? Sefaria.parseRef(activePanel['currentlyVisibleRef'])['book']
      : null;
    const category = book && Sefaria.index(book) ? Sefaria.index(book)['primary_category'] : null;

    let params = {
      length: textOnly.length,
      panelType: activePanel['menuOpen'] || activePanel['mode'],
      book: book,
      category: category,
    };

    gtag('event', 'copy_text', params);

    // check if selection is spanning or bilingual
    if (book) {
      const selectedEnEls = selectedEls.querySelectorAll('.en');
      const selectedHeEls = selectedEls.querySelectorAll('.he');
      if (selectedEnEls.length > 0 && selectedHeEls.length > 0) {
        gtag('event', 'bilingual_copy_text', params);
      }
      if (selectedEnEls.length > 1 || selectedHeEls.length > 1) {
        gtag('event', 'spanning_copy_text', params);
      }
    }
  }

  handleCopyEvent(e) {
    // Custom processing of Copy/Paste
    const tagsToIgnore = ['INPUT', 'TEXTAREA', 'LC-CHATBOT'];
    if (tagsToIgnore.includes(e.srcElement.tagName)) {
      // If the selection is from an input or textarea tag, don't do anything special
      return;
    }
    const selection = document.getSelection();
    const closestReaderPanel = (this.state.panels.length > 0 && e.target.closest('.readerPanel')) || null;
    let textOnly = selection.toString();
    let html = textOnly;
    let selectedEls;

    if (selection.rangeCount) {
      const container = document.createElement('div');
      for (let i = 0, len = selection.rangeCount; i < len; ++i) {
        container.appendChild(selection.getRangeAt(i).cloneContents());
      }

      // Set content direction & add line breaks for each contentSpan
      let contentSpans = container.querySelectorAll('.contentSpan');
      if (closestReaderPanel && !closestReaderPanel.classList.contains('continuous')) {
        contentSpans.forEach((el) => {
          el.outerHTML = `<div dir="${Sefaria.hebrew.isHebrew(el.innerText) ? 'rtl' : 'ltr'}">${el.innerHTML}</div>`;
        });
      }

      if (closestReaderPanel && closestReaderPanel.classList.contains('hebrew')) {
        container.setAttribute('dir', 'rtl');
      }

      // Collapse all nodes with poetry classes. This is needed for specifically pasting into Google Docs in Chrome to work.
      const poetryElsToCollapse = container.querySelectorAll('.poetry');
      poetryElsToCollapse.forEach((poetryEl) => {
        poetryEl.outerHTML = poetryEl.innerHTML;
      });

      // Remove extra breaks for continuous mode
      if (closestReaderPanel && closestReaderPanel.classList.contains('continuous')) {
        let elsToRemove = container.querySelectorAll('br');
        elsToRemove.forEach((el) => el.remove());

        // each of these are divs which by default creates line breaks for various html/txt renderers on paste. We want to collapse them.
        const classesToCollapse = ['segment', 'rangeSpan', 'segmentText', 'contentSpan'];
        classesToCollapse.map((cls) => {
          let elsToCollapse = container.getElementsByClassName(cls);
          while (elsToCollapse.length > 0) {
            elsToCollapse[0].outerHTML = elsToCollapse[0].innerHTML;
          }
        });
      }

      // These interfere with the copying and pasting of text and users do not want them there. This code removes them.
      const classesToRemove = ['segmentNumber', 'linkCount', 'clearFix', 'footnote-marker'];
      classesToRemove.map((cls) => {
        let elsToRemove = container.getElementsByClassName(cls);
        while (elsToRemove.length > 0) {
          elsToRemove[0].parentNode.removeChild(elsToRemove[0]);
        }
      });

      // Remove hidden footnotes
      let hiddenFootnotes = container.querySelectorAll(".footnote:not([style*='display: inline'])");
      for (let footnote of hiddenFootnotes) {
        footnote.parentNode.removeChild(footnote);
      }

      // Add footnote marker and appropriate space for open footnotes
      let footnotes = container.querySelectorAll('.footnote');
      footnotes.forEach((el) => el.prepend(' *'));

      // Links to Strip
      const linksToStrip = 'a.namedEntityLink, a.refLink';
      let elsToStrip = container.querySelectorAll(linksToStrip);
      elsToStrip.forEach((el) => (el.outerHTML = el.innerText));

      // Collapse all spans that are not rangeSpan. This is also needed for specifically pasting into Google Docs in Chrome to work.
      let SourceTextSpans = container.querySelectorAll('span:not(.rangeSpan)');
      SourceTextSpans.forEach((el) => (el.outerHTML = el.innerText));

      html = container.outerHTML;
      textOnly = Sefaria.util.htmlToText(html);
      selectedEls = container;
    }

    // ga tracking
    if (closestReaderPanel) {
      this.handleGACopyEvents(e, selectedEls, textOnly);
    }

    const clipdata = e.clipboardData || window.clipboardData;
    clipdata.setData('text/plain', textOnly);
    clipdata.setData('text/html', html);
    e.preventDefault();
  }
  rerender() {
    this.forceUpdate();
    this.setContainerMode();
  }

  getUserContext() {
    const returnNullIfEmpty = (value) => {
      if (Array.isArray(value)) {
        if (value.length === 0) {
          return null;
        } else {
          return value;
        }
      }
    };

    const refs = this.state.panels
      .map(
        (panel) =>
          panel.currentlyVisibleRef ||
          panel.bookRef ||
          returnNullIfEmpty(panel.navigationCategories) ||
          panel.navigationTopic ||
          panel.navigationTopicCategory
      )
      .flat();
    const books = refs.map((ref) => Sefaria.parseRef(ref).book);
    const triggers = refs
      .map((ref) => Sefaria.refCategories(ref))
      .concat(books)
      .concat(refs)
      .flat()
      .filter((ref) => !!ref);
    const deDupedTriggers = [...new Set(triggers.map(JSON.stringify))].map(JSON.parse).map((x) => x.toLowerCase());
    const context = {
      isDebug: this.props._debug,
      isLoggedIn: Sefaria._uid,
      interfaceLang: Sefaria.interfaceLang,
      dt: Sefaria.util.epoch_time(new Date()) * 1000,
      keywordTargets: refs ? deDupedTriggers : [],
      // The KINDS of page open across all panels (a union, like keywordTargets above), for
      // sidebar ads that target a page type rather than a keyword. A topic panel showing a
      // specific topic classifies to nothing here — whether it's an author page needs fetched
      // topic data, so TopicPage supplies the answer via Promotions' pageTypeOverride prop.
      pageTypes: classifyPanels(this.state.panels),
    };
    return context;
  }

  render() {
    var panelStates = this.state.panels;
    var evenWidth;
    var widths;
    var unit;
    var wrapBoxScroll = false;

    if (panelStates.length <= this.state.panelCap || !this.state.panelCap) {
      evenWidth = 100.0 / panelStates.length;
      unit = '%';
    } else {
      evenWidth = this.MIN_PANEL_WIDTH;
      unit = 'px';
      wrapBoxScroll = true;
    }

    if (
      panelStates.length === 2 &&
      (panelStates[0].mode === 'Text' || panelStates[0].mode === 'Sheet') &&
      (panelStates[1].mode === 'Connections' || panelStates[1].menuOpen === 'search' || panelStates[1].compare)
    ) {
      widths = [68.0, 32.0];
      unit = '%';
    } else if (
      panelStates.length === 3 &&
      (panelStates[0].mode === 'Text' || panelStates[0].mode === 'Sheet') &&
      panelStates[1].mode === 'Connections' &&
      (panelStates[2].mode === 'Text' || panelStates[2].mode === 'Sheet')
    ) {
      widths = [37.0, 26.0, 37.0];
      unit = '%';
    } else if (
      panelStates.length === 3 &&
      (panelStates[0].mode === 'Text' || panelStates[0].mode === 'Sheet') &&
      (panelStates[1].mode === 'Text' || panelStates[1].mode === 'Sheet') &&
      panelStates[2].mode === 'Connections'
    ) {
      widths = [37.0, 37.0, 26.0];
      unit = '%';
    } else {
      widths = panelStates.map((panel) => evenWidth);
    }

    const isLibraryModule = Sefaria.activeModule === Sefaria.LIBRARY_MODULE;
    const chatbotHiddenByRemoteConfig = this.props.remoteConfig?.chatbot?.hide === 1;
    // On phones the widget itself becomes a full-screen sheet, opened from its own button or the mobile menu.
    // A logged-out visitor has no chatbot_user_token; chatbot_enabled alone decides. Not on the
    // login and registration screens, which logged-out visitors reach from the assistant itself;
    // it comes back once they leave them.
    const displayChatbot =
      this.props.chatbot_enabled &&
      isLibraryModule &&
      !this.state.showAuth &&
      !chatbotHiddenByRemoteConfig &&
      !this.state.assistantTurnedOff;
    const header = (
      <Header
        multiPanel={this.props.multiPanel}
        onRefClick={this.handleNavigationClick}
        showSearch={this.showSearch}
        openURL={this.openURL}
        headerMode={this.state.headerMode}
        openTopic={this.openTopic}
        firstPanel={this.state.panels?.[0]}
        mobileNavMenuOpen={this.state.mobileNavMenuOpen}
        onMobileMenuButtonClick={this.toggleMobileNavMenu}
        toggleLanguage={this.toggleLanguageInFirstPanel}
        translationLanguagePreference={this.state.translationLanguagePreference}
        setTranslationLanguagePreference={this.setTranslationLanguagePreference}
        module={Sefaria.activeModule}
        notificationCount={this.state.notificationCount}
        libraryAssistant={displayChatbot}
      />
    );

    var panels = [];
    var allOpenRefs = panelStates
      .filter((panel) => panel.mode == 'Text' && !panel.menuOpen)
      .map((panel) => Sefaria.humanRef(panel.highlightedRefs.length ? panel.highlightedRefs : panel.refs));

    for (var i = 0; i < panelStates.length; i++) {
      const panel = this.clonePanel(panelStates[i]);
      var offset = widths.reduce(function (prev, curr, index, arr) {
        return index < i ? prev + curr : prev;
      }, 0);
      var width = widths[i];
      var style =
        this.state.layoutOrientation == 'ltr'
          ? { width: width + unit, left: offset + unit }
          : { width: width + unit, right: offset + unit };
      var onSegmentClick = this.props.multiPanel ? this.handleSegmentClick.bind(null, i) : null;
      var onCitationClick = this.handleCitationClick.bind(null, i);
      var openNamedEntityInNewPanel = this.openNamedEntityInNewPanel.bind(null, i);
      var onCloseConnectionClick = this.closeConnectionPanel.bind(null, i);
      var closeNamedEntityInConnectionPanel = this.closeNamedEntityInConnectionPanel.bind(null, i);
      var onSearchResultClick = i > 0 ? this.handleCompareSearchClick.bind(null, i) : this.handleNavigationClick;
      var onSidebarSearchClick = this.handleSidebarSearchClick.bind(null, i);
      var unsetTextHighlight = this.unsetTextHighlight.bind(null, i);
      var updateQuery = this.updateQuery.bind(null, i);
      var updateAvailableFilters = this.updateAvailableFilters.bind(null, i);
      const updateSearchState = this.updateSearchState.bind(null, i);
      var updateSearchFilter = this.updateSearchFilter.bind(null, i);
      const resetSearchFilters = this.resetSearchFilters.bind(null, i);
      var updateSearchOptionField = this.updateSearchOptionField.bind(null, i);
      var updateSearchOptionSort = this.updateSearchOptionSort.bind(null, i);
      var openConnectionsPanel = this.openTextListAt.bind(null, i + 1);
      var setTextListHighlight = this.setTextListHighlight.bind(null, i);
      var setSelectedWords = this.setSelectedWords.bind(null, i);
      var clearSelectedWords = this.clearSelectedWords.bind(null, i);
      var clearNamedEntity = this.clearNamedEntity.bind(null, i);
      var setSidebarSearchQuery = this.setSidebarSearchQuery.bind(null, i);
      var openComparePanel = this.openComparePanel.bind(null, i);
      var closePanel = panel.compare ? this.convertToTextList.bind(null, i) : this.closePanel.bind(null, i);
      var setPanelState = this.setPanelState.bind(null, i);
      var setConnectionsFilter = this.setConnectionsFilter.bind(this, i);
      var setSideScrollPosition = this.setSideScrollPosition.bind(this, i);
      var setVersionFilter = this.setVersionFilter.bind(this, i);
      var selectVersion = this.selectVersion.bind(null, i);
      var viewExtendedNotes = this.viewExtendedNotes.bind(this, i);
      var backFromExtendedNotes = this.backFromExtendedNotes.bind(this, i);
      var navigatePanel = this.navigatePanel.bind(null, i);

      var ref = panel.refs && panel.refs.length ? panel.refs[0] : null;
      var oref = ref ? Sefaria.parseRef(ref) : null;
      var title = oref && oref.indexTitle ? oref.indexTitle : 0;
      // Keys must be constant as text scrolls, but changing as new panels open in new positions
      // Use a combination of the panel number and text title
      var key = i + title;
      var classes = classNames({ readerPanelBox: 1, sidebar: panel.mode == 'Connections' });
      panels.push(
        <div className={classes} style={style} key={key}>
          <ReaderPanel
            openPanelAt={this.openPanelAt}
            onAuthNavigate={this.handleAuthNavigate}
            updateSearchState={updateSearchState}
            resetSearchFilters={resetSearchFilters}
            panelPosition={i}
            initialState={panel}
            interfaceLang={this.props.interfaceLang}
            chatbotProps={{
              chatbot_user_token: this.props.chatbot_user_token,
              chatbot_version: this.props.chatbot_version,
              chatbot_api_base_url: this.props.chatbot_api_base_url,
              onAssistantToggled: (on) => this.setAssistantTurnedOff(!on),
            }}
            setCentralState={setPanelState}
            multiPanel={this.props.multiPanel}
            onSegmentClick={onSegmentClick}
            onCitationClick={onCitationClick}
            openNamedEntityInNewPanel={openNamedEntityInNewPanel}
            closeConnectionPanel={onCloseConnectionClick}
            closeNamedEntityInConnectionPanel={closeNamedEntityInConnectionPanel}
            onSearchResultClick={onSearchResultClick}
            onSidebarSearchClick={onSidebarSearchClick}
            onNavigationClick={this.handleNavigationClick}
            openURL={this.openURL}
            openConnectionsPanel={openConnectionsPanel}
            openComparePanel={openComparePanel}
            setTextListHighlight={setTextListHighlight}
            setConnectionsFilter={setConnectionsFilter}
            setSideScrollPosition={setSideScrollPosition}
            setVersionFilter={setVersionFilter}
            setSelectedWords={setSelectedWords}
            selectVersion={selectVersion}
            viewExtendedNotes={viewExtendedNotes}
            backFromExtendedNotes={backFromExtendedNotes}
            setDefaultOption={this.setDefaultOption}
            unsetTextHighlight={unsetTextHighlight}
            onQueryChange={updateQuery}
            updateSearchFilter={updateSearchFilter}
            updateSearchOptionField={updateSearchOptionField}
            updateSearchOptionSort={updateSearchOptionSort}
            registerAvailableFilters={updateAvailableFilters}
            searchInCollection={this.searchInCollection}
            setUnreadNotificationsCount={this.setUnreadNotificationsCount}
            closePanel={closePanel}
            panelsOpen={panelStates.length}
            allOpenRefs={allOpenRefs}
            hasSidebar={this.doesPanelHaveSidebar(i)}
            masterPanelLayout={panel.mode === 'Connections' ? panelStates[i - 1].settings.biLayout : ''}
            masterPanelLanguage={
              panel.mode === 'Connections' ? panelStates[i - 1].settings.language : panel.settings.language
            }
            masterPanelMode={panel.mode === 'Connections' ? panelStates[i - 1].mode : null}
            layoutWidth={width}
            analyticsInitialized={this.state.initialAnalyticsTracked}
            saveLastPlace={this.saveLastPlace}
            checkIntentTimer={this.checkIntentTimer}
            openMobileNavMenu={this.toggleMobileNavMenu}
            toggleSignUpModal={this.toggleSignUpModal}
            getHistoryObject={this.getHistoryObject}
            clearSelectedWords={clearSelectedWords}
            clearNamedEntity={clearNamedEntity}
            setSidebarSearchQuery={setSidebarSearchQuery}
            translationLanguagePreference={this.state.translationLanguagePreference}
            setTranslationLanguagePreference={this.setTranslationLanguagePreference}
            navigatePanel={navigatePanel}
            topicTestVersion={this.props.topicTestVersion}
            openTopic={this.openTopic}
            editorSaveState={this.state.editorSaveState}
            setEditorSaveState={this.setEditorSaveState}
          />
        </div>
      );
    }
    var boxClasses = classNames({ wrapBoxScroll: wrapBoxScroll });
    var boxWidth = wrapBoxScroll ? this.state.windowWidth + 'px' : '100%';
    var boxStyle = this.state.beitMidrashStatus ? { width: `calc(${boxWidth} - 330px)` } : { width: boxWidth };
    panels = panels.length ? (
      <div id="panelWrapBox" className={boxClasses} style={boxStyle}>
        {panels}
      </div>
    ) : null;

    const signUpModal = (
      <SignUpModal
        onClose={this.toggleSignUpModal}
        show={this.state.showSignUpModal}
        modalContentKind={this.state.modalContentKind}
      />
    );

    var classDict = { readerApp: 1, multiPanel: this.props.multiPanel, singlePanel: !this.props.multiPanel };
    var interfaceLangClass = `interface-${this.props.interfaceLang}`;
    classDict[interfaceLangClass] = true;
    var classes = classNames(classDict);
    const chatBotApiBaseUrl = chatbotApiBaseUrl(this.props);

    return (
      // The Strapi context is put at the highest level of scope so any component or children within ReaderApp can use the static content received
      // InterruptingMessage modals and Banners will always render if available but stay hidden initially
      <StrapiDataProvider>
        <AdContext.Provider value={this.getUserContext()}>
          <LibraryAssistantContext.Provider value={!!displayChatbot}>
            <PageCoverProvider>
              <div id="readerAppWrap">
                <Button href="#main" className="skip-link">
                  {Sefaria._('reader_app.skip_to_main_content')}
                </Button>
                <InterruptingMessage />
                <Banner onClose={this.setContainerMode} />
                <GoogleOneTap googleClientId={Sefaria.googleClientId} />
                <div className={classes} onClick={this.handleInAppLinkClick}>
                  {header}
                  <main id="main" role="main">
                    {this.state.showAuth ? (
                      <AuthPage
                        initialPath={this.state.authPath}
                        authSource={this.state.authSource}
                        initialView={this.state.authView}
                        resetValid={this.props.authResetValid}
                        onNavigate={this.handleAuthNavigate}
                      />
                    ) : (
                      <div className="panelContainer">{panels}</div>
                    )}
                    {displayChatbot && (
                      <lc-chatbot
                        user-id={this.props.chatbot_user_token || undefined}
                        api-base-url={chatBotApiBaseUrl}
                        origin={this.props.chatbot_origin}
                        is-moderator={this.props.is_moderator || undefined}
                        placement="right"
                        default-open={true}
                        mode="floating" //this simply defines the initial mode which can be toggled by the user
                        max-input-chars={this.props.chatbot_max_input_chars}
                        max-prompts={this.props.chatbot_max_prompts}
                        interface-lang={Sefaria._getShortInterfaceLang()}
                        anon-free-answers={this.props.chatbot_anon_free_answers ?? undefined}
                        // A logged-in user's saved "Hide Ask button" choice; absent when logged out
                        hide-launcher={
                          this.state.chatbotHideLauncher == null ? undefined : String(this.state.chatbotHideLauncher)
                        }
                        design-system-preview={this.props.design_system_preview || undefined}
                      >
                        {!Sefaria._uid && (
                          // Shown in the assistant's login prompt (its signup-options slot). They stay in
                          // this page's DOM, so Sefaria's own sign-in code and styles work as usual.
                          <div slot="signup-options">
                            <SignupOptions
                              source={CHATBOT_SIGNUP_SOURCE}
                              featureName={CHATBOT_SIGNUP_SOURCE}
                              next={this.authNext()}
                              onEmailClick={this.handleChatbotEmailSignup}
                            />
                          </div>
                        )}
                      </lc-chatbot>
                    )}
                  </main>
                  {signUpModal}
                  <BookshelfOverlay />
                  <CookiesNotification />
                  {Sefaria.activeModule === Sefaria.LIBRARY_MODULE && (
                    // The panels are laid out right to left in Hebrew, so the first is always the main one.
                    <CurrentlyLearningPrompts panel={this.state.panels[0]} openURL={this.openURL} />
                  )}
                </div>
                <BannerImpressionProbe />
              </div>
            </PageCoverProvider>
          </LibraryAssistantContext.Provider>
        </AdContext.Provider>
      </StrapiDataProvider>
    );
  }
}
ReaderApp.propTypes = {
  multiPanel: PropTypes.bool,
  headerMode: PropTypes.bool, // is the App serving only as a header on top of another page?
  interfaceLang: PropTypes.string,
  initialRefs: PropTypes.array,
  initialFilter: PropTypes.array,
  initialMenu: PropTypes.string,
  initialCollection: PropTypes.string,
  initialCollectionData: PropTypes.object,
  initialQuery: PropTypes.string,
  initialSearchTab: PropTypes.string,
  initialSearchDisableAutocorrect: PropTypes.bool,
  initialSearchFilters: PropTypes.array,
  initialSearchField: PropTypes.string,
  initialSearchSortType: PropTypes.string,
  initialSearchFilterAggTypes: PropTypes.array,
  initialTopic: PropTypes.string,
  initialProfile: PropTypes.object,
  initialNavigationCategories: PropTypes.array,
  initialSettings: PropTypes.object,
  initialPanels: PropTypes.array,
  initialDefaultVersions: PropTypes.object,
  initialPath: PropTypes.string,
  initialPanelCap: PropTypes.number,
  topicTestVersion: PropTypes.string,
  initialLinkerEditorBook: PropTypes.string,
  sheetsWithRef: PropTypes.object, //properties 'he' and 'en' for english and hebrew spelling of ref
};
ReaderApp.defaultProps = {
  multiPanel: true,
  headerMode: false, // is the App serving only as a header on top of another page?
  interfaceLang: 'english',
  initialRefs: [],
  initialFilter: null,
  initialMenu: null,
  initialCollection: null,
  initialQuery: null,
  initialTopic: null,
  initialProfile: null,
  initialNavigationCategories: [],
  initialPanels: [],
  initialDefaultVersions: {},
  initialPanelCap: 2,
  initialPath: '/',
  topicTestVersion: null,
  initialLinkerEditorBook: null,
};

const sefariaSetup = Sefaria.setup;
const { unpackDataFromProps, loadServerData } = Sefaria;
export {
  ReaderApp,
  sefariaSetup,
  unpackDataFromProps,
  loadServerData,
  EditCollectionPage,
  ContestLandingPage,
  PBSC2020LandingPage,
  PBSC2021LandingPage,
  PoweredByPage,
  RambanLandingPage,
  EducatorsPage,
  DonatePage,
  WordByWordPage,
  JobsPage,
  TeamMembersPage,
  ProductsPage,
  SheetsLandingPage,
  NewsletterPage,
  MobileAppPage,
  UpdatesPanel,
};
