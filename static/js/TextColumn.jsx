import { LoadingMessage } from './Misc';
import React from 'react';
import ReactDOM from 'react-dom';
import classNames from 'classnames';
import PropTypes from 'prop-types';
import TextRange from './TextRange';
import $ from './sefaria/sefariaJquery';
import Sefaria from './sefaria/sefaria';
import Component from 'react-class';
import { ContentText } from './ContentText';
import SiddurCustomizeModal from './SiddurCustomizeModal';
import {
  DEFAULT_OPTIONS,
  buildTree,
  flattenLeaves,
  hiddenRun,
  hiddenSegmentsFor,
  isRefHidden,
  namesFor,
  resolveHidden,
  skipHidden,
  subscribeCustomization,
} from './sefaria/siddurCustomization';

class TextColumn extends Component {
  // An infinitely scrollable column of text, composed of TextRanges for each section.
  constructor(props) {
    super(props);
    this.state = {
      showScrollPlaceholders: false,
      siddurHiddenRefs: [],
      siddurOptions: DEFAULT_OPTIONS,
      showSiddurCustomize: false,
    };
    this.debouncedAdjustHighlightedAndVisible = Sefaria.util.debounce(this.adjustHighlightedAndVisible, 100);
    this.scrollPlaceholderHeight = 90;
    this.scrollPlaceholderMargin = 30;
    this.highlightThreshhold = props.multiPanel ? 140 : 70;
  }
  componentDidMount() {
    this._isMounted = true;
    this.node = ReactDOM.findDOMNode(this);
    this.$container = $(this.node);
    this.initialScrollTopSet = false;
    this.windowMiddle = $(window).outerHeight() / (this.props.mode === 'TextAndConnections' ? 4 : 2);

    // Set on mount, so placeholders aren't rendered server side to prevent intial layout shift
    this.setState({ showScrollPlaceholders: true });

    const params = {
      content_type: Sefaria.index(this.props.bookTitle).primary_category,
      item_id: this.props.bookTitle,
    };
    gtag('event', 'select_content', params);

    this.getScrollEventTarget().addEventListener('scroll', this.handleScroll);
    this.unsubscribeSiddur = subscribeCustomization(this.props.bookTitle, (refs, options) => {
      this.setState({ siddurHiddenRefs: refs, siddurOptions: options }, this.dropHiddenSections);
      if (resolveHidden(this.props.bookTitle, refs).leafRefs.length) {
        this.loadSiddurIndex();
      }
    });
  }
  componentWillUnmount() {
    this._isMounted = false;
    this.getScrollEventTarget().removeEventListener('scroll', this.handleScroll);
    this.unsubscribeSiddur && this.unsubscribeSiddur();
  }
  loadSiddurIndex() {
    // Skipping hidden siddur sections needs the book's schema.
    this.siddurIndexPromise =
      this.siddurIndexPromise ||
      Sefaria.getIndexDetails(this.props.bookTitle)
        .then(() => this._isMounted && this.forceUpdate())
        .catch(() => {
          this.siddurIndexPromise = null;
        });
  }
  dropHiddenSections() {
    // Sections loaded before the reader hid them leave the column, except the one
    // in view, which stays put on screen (see componentDidUpdate).
    const hidden = resolveHidden(this.props.bookTitle, this.state.siddurHiddenRefs).leafRefs;
    const inView = this.props.currentlyVisibleRef;
    const kept = this.props.srefs.filter(
      (sref) => !isRefHidden(sref, hidden) || sref === inView || Sefaria.getRefFromCache(sref)?.sectionRef === inView
    );
    if (!hidden.length || !kept.length || kept.length === this.props.srefs.length) {
      return;
    }
    const anchor = this.sectionElement(inView);
    this.siddurScrollAnchor = anchor ? { ref: inView, top: anchor.getBoundingClientRect().top } : null;
    this.props.updateTextColumn(kept);
  }
  sectionElement(sectionRef) {
    return (
      sectionRef && [...this.node.querySelectorAll('.textRange.basetext')].find((el) => el.dataset.ref === sectionRef)
    );
  }
  openSiddurCustomize() {
    Sefaria.getIndexDetails(this.props.bookTitle).then(
      () => this._isMounted && this.setState({ showSiddurCustomize: true })
    );
  }
  siddurHiddenNames(data, dir) {
    // Names of the hidden sections between `data` and the nearest visible section in `dir`.
    const hidden = resolveHidden(this.props.bookTitle, this.state.siddurHiddenRefs).leafRefs;
    const indexDetails = hidden.length && Sefaria.getIndexDetailsFromCache(this.props.bookTitle);
    if (!data || !indexDetails) {
      return [];
    }
    const tree = buildTree(indexDetails.schema, this.props.bookTitle);
    return namesFor(tree, hiddenRun(data[dir], dir, flattenLeaves(tree), hidden));
  }
  neighborRef(data, dir) {
    // The section before or after `data` ("prev" | "next"), skipping sections
    // the reader has hidden in a customized siddur (see siddurCustomization.js).
    const raw = data?.[dir];
    const hidden = resolveHidden(this.props.bookTitle, this.state.siddurHiddenRefs).leafRefs;
    if (!raw || !hidden.length || !isRefHidden(raw, hidden)) {
      return raw;
    }
    const title = this.props.bookTitle;
    const indexDetails = Sefaria.getIndexDetailsFromCache(title);
    if (!indexDetails) {
      // Hold off on loading anything until we know which section comes next.
      this.loadSiddurIndex();
      return null;
    }
    return skipHidden(raw, dir, flattenLeaves(buildTree(indexDetails.schema, title)), hidden);
  }
  isWindowScroll() {
    // On singlePanel (mobile), the document is the scroll container so that mobile
    // browsers collapse their URL/nav bars during productive scrolling. On multiPanel
    // (desktop), each .textColumn is its own scroll container.
    return !this.props.multiPanel;
  }
  getScrollEventTarget() {
    return this.isWindowScroll() ? window : this.node;
  }
  getNodeDocOffsetTop() {
    const docScroll = window.pageYOffset || document.documentElement.scrollTop;
    return this.node.getBoundingClientRect().top + docScroll;
  }
  getLocalScrollTop() {
    if (this.isWindowScroll()) {
      const docScroll = window.pageYOffset || document.documentElement.scrollTop;
      return Math.max(0, docScroll - this.getNodeDocOffsetTop());
    }
    return this.node.scrollTop;
  }
  getScrollHeight() {
    return this.isWindowScroll() ? this.node.offsetHeight : this.node.scrollHeight;
  }
  getClientHeight() {
    return this.isWindowScroll() ? window.innerHeight : this.node.clientHeight;
  }
  componentDidUpdate(prevProps, prevState) {
    if (this.siddurScrollAnchor && prevProps.srefs !== this.props.srefs) {
      // Hidden sections were dropped: keep the section in view where it was.
      const { ref, top } = this.siddurScrollAnchor;
      this.siddurScrollAnchor = null;
      const delta = (this.sectionElement(ref)?.getBoundingClientRect().top ?? top) - top;
      if (delta) {
        this.isWindowScroll() ? window.scrollBy(0, delta) : (this.node.scrollTop += delta);
      }
    }

    const layoutWidth = this.$container.find('.textInner').width();
    const layoutWidthChanged = this.prevLayoutWidth && this.prevLayoutWidth !== layoutWidth;
    this.prevLayoutWidth = layoutWidth;

    if (prevProps.mode === 'Text' && this.props.mode === 'TextAndConnections') {
      // When opening mobile connections panel, scroll to highlighted
      this.scrollToHighlighted();
    } else if (this.state.showScrollPlaceholders && !prevState.showScrollPlaceholders && !this.initialScrollTopSet) {
      // After scroll placeholders are first rendered, scroll down so top placeholder
      // is out of view and scrolling up is possible.
      this.setInitialScrollPosition();
    } else if (
      this.props.srefs.length === 1 &&
      Sefaria.util.inArray(this.props.srefs[0], prevProps.srefs) === -1 &&
      !prevProps.srefs.some((r) => Sefaria.refContains(this.props.srefs[0], r))
    ) {
      // If we are switching to a single ref not in the current TextColumn,
      // treat it as a fresh open.
      this.setInitialScrollPosition();
    } else if (prevProps.srefs.length === this.props.srefs.length && !prevProps.srefs.compare(this.props.srefs)) {
      // When the highlighted segment has changed, scroll to it.
      // refs length should be equal so as not to scroll when infinite scroll changes refs
      this.scrollToHighlighted();
    } else if (
      this.props.settings.language !== prevProps.settings.language ||
      !Sefaria.areBothVersionsEqual(prevProps.currVersions, this.props.currVersions)
    ) {
      // When the content the changes but we are anchored on a line, scroll to it
      this.scrollToHighlighted(false); // Don't change focus to not steal the focus from where the text was changed from (ReaderDisplayOptionsMenu, translations box, or about box)
    } else if (layoutWidthChanged) {
      // When the width of the text column changes, keep highlighted text in place
      this.restoreScrollPositionByPercentage();
    }
  }

  handleScroll(event) {
    if (this.justScrolled) {
      this.justScrolled = false;
      return;
    }
    this.debouncedAdjustHighlightedAndVisible();
    this.adjustInfiniteScroll();
  }
  calculatePositionWithinElement(event) {
    const rect = event.target.getBoundingClientRect();
    const x = event.clientX - rect.left; //x position within the element.
    const y = event.clientY - rect.top; //y position within the element.
    return [x, y];
  }
  handleClick(event) {
    const pos = this.calculatePositionWithinElement(event);
    this.setState({ lastClickXY: pos });
  }
  handleDoubleClick(event) {
    if (event.detail > 1) {
      const pos = this.calculatePositionWithinElement(event);
      // might be problematic if there is a slight move in the double-click shaky hands. can be fixed with an error of a few px on both axes.
      if (this.state.lastClickXY[0] !== pos[0] || this.state.lastClickXY[1] !== pos[1]) {
        event.preventDefault();
      }
    }
  }

  handleTextSelection() {
    //Please note that because this function is triggered by an event listener on the document object, that will always be the event target
    // (should someone choose to add reference to the event itself in the future in this function) and not a more specific element.
    const selection = window.getSelection();
    let refs = [];
    if (selection.type === 'Range') {
      const $start = $(Sefaria.util.getSelectionBoundaryElement(true)).closest('.segment');
      const $end = $(Sefaria.util.getSelectionBoundaryElement(false)).closest('.segment');
      let $segments = this.$container.find('.segment');
      let start = $segments.index($start);
      let end = $segments.index($end);
      //if one of the endpoints isn't actually in a segment node (for example its in a title), adjust selection endpoints
      start = start === -1 ? end : start;
      end = end === -1 ? start : end;
      $segments = $segments.slice(start, end + 1);

      $segments.each(function () {
        refs.push($(this).attr('data-ref'));
      });

      if (refs.length > 0) {
        this.props.setTextListHighlight(refs);
      }
    }
    const selectedWords = Sefaria.util.getNormalizedSelectionString(); //this gets around the above issue
    if (selectedWords !== this.props.selectedWords) {
      this.props.setSelectedWords(selectedWords);
    }
  }
  handleTextLoad(ref) {
    // Called when TextRange components finish loading their content
    // This is where we handle scroll position adjustments and trigger additional loading

    // Don't adjust scroll positions while sections are still loading to prevent race conditions when mutliple section may load out of order.
    if (this.$container.find('.basetext.loading').length > 0) {
      return;
    }

    // Set initial scroll position if this is the first load
    if (!this.initialScrollTopSet) {
      this.setInitialScrollPosition();
      this.initialScrollTopSet = true;
    }

    // When content loads, check if we need to load another section below
    // This occurs when the loaded section is very short and whitespace is visible below it
    // Only check down - text load should never trigger infinite scroll up
    this.adjustInfiniteScroll(true);

    // If we were loading content at the top, restore scroll position to prevent jumping
    if (this.loadingContentAtTop) {
      this.restoreScrollPositionAfterTopLoad();
    }

    // Special case: if only one text section is loaded, scroll to highlighted segment
    const $texts = this.$container.find('.basetext');
    if ($texts.length === 1) {
      this.scrollToHighlighted();
    }
  }

  setInitialScrollPosition() {
    // Sets scroll initial scroll position when a text is loaded which is either down to
    // the highlighted segments, or is just down far enough to hide the scroll placeholder above.
    if (this.getScrollHeight() < this.getClientHeight()) {
      return;
    }

    if (this.$container.find('.segment.invisibleHighlight').length) {
      // If there is a highlight the initial position scrolls to it.
      this.scrollToHighlighted();
    } else {
      // When a text is first loaded, scroll it down a small amount so that it is
      // possible to scroll up and trigger infinite scroll up. This also hides
      // "Loading..." div which sit above the text.
      const top = this.scrollPlaceholderHeight;
      this.setScrollTop(top);
    }
  }
  scrollToHighlighted(shouldFocus = true) {
    // Scroll to the first highlighted segment
    if (!this._isMounted) {
      return;
    }
    const $container = this.$container;
    const $readerPanel = $container.closest('.readerPanel');
    const $highlighted = $container.find('.segment.invisibleHighlight').first();
    if ($highlighted.length) {
      const adjust = this.scrollPlaceholderHeight + this.scrollPlaceholderMargin;
      let top = $highlighted.position().top + adjust - this.highlightThreshhold;
      top = top > this.scrollPlaceholderHeight ? top : this.scrollPlaceholderHeight;
      this.setScrollTop(top);
      if ($readerPanel.attr('id') == $('.readerPanel:last').attr('id') && shouldFocus) {
        $highlighted.focus();
      }
    }
  }
  restoreScrollPositionAfterTopLoad() {
    // After new TextRanges load at the top, put the section that was on top before the load
    // back where it was on screen, so the prepended content doesn't push the reader away.
    // loadingContentAtTop stays set until the restore has landed, so scroll events in between
    // (e.g. a touch fling still in progress) can't trigger another load at the top.
    const anchor = this.topLoadAnchor;
    if (!this._isMounted || !anchor || !anchor.node.isConnected) {
      this.finishTopLoad();
      return;
    }
    const prependedHeight = Math.max(0, anchor.node.offsetTop - anchor.offsetTop);
    // Mobile browsers can drop a programmatic window scroll made during momentum scrolling, so
    // re-check over the next few frames and re-apply the restore if it didn't stick. Drift below
    // the tolerance is the user's own scrolling and is left alone.
    const tolerance = Math.max(100, prependedHeight / 2);
    const maxChecks = 10;
    let checks = 0;
    const applyRestore = () => {
      if (!this._isMounted || this.topLoadAnchor !== anchor || !anchor.node.isConnected) {
        this.finishTopLoad();
        return;
      }
      const drift = anchor.node.getBoundingClientRect().top - anchor.viewportTop;
      const isFirstPass = checks === 0;
      if (isFirstPass ? Math.abs(drift) >= 1 : Math.abs(drift) > tolerance) {
        this.setScrollTop(this.getLocalScrollTop() + drift);
      } else if (!isFirstPass) {
        this.finishTopLoad();
        return;
      }
      checks += 1;
      if (checks < maxChecks) {
        requestAnimationFrame(applyRestore);
      } else {
        this.finishTopLoad();
      }
    };
    applyRestore();
  }
  finishTopLoad() {
    this.topLoadAnchor = null;
    this.loadingContentAtTop = false;
  }
  restoreScrollPositionByPercentage() {
    // After the layout width of the column changes, restore the scroll to the same percentage
    // of it's scroll position it had before. This approximates keeping the currently visible
    // content in place, even thought its scroll position has changed due to the new layout.
    if (!this.prevScrollPercentage) {
      return;
    }
    const target = this.getScrollHeight() * this.prevScrollPercentage;
    this.setScrollTop(target);
  }
  setScrollTop(targetScrollTop) {
    // targetScrollTop is relative to the top of the textColumn (local frame).
    // The justScrolled flag prevents handleScroll from running when we programmatically scroll.
    this.justScrolled = true;
    if (this.isWindowScroll()) {
      window.scrollTo(0, this.getNodeDocOffsetTop() + targetScrollTop);
    } else {
      this.node.scrollTop = targetScrollTop;
    }
  }

  getLastTextRange() {
    return this.$container.find('.textRange.basetext').last();
  }

  adjustInfiniteScroll(downOnly = false) {
    // Add or remove TextRanges from the top or bottom, depending on scroll position
    if (!this._isMounted) {
      return;
    }
    if (this.getScrollHeight() <= this.getClientHeight()) {
      return;
    }

    const $lastText = this.getLastTextRange();
    if (!$lastText.length) {
      return;
    }

    const windowTop = this.getLocalScrollTop();
    const windowHeight = this.getClientHeight();
    // Measure the last section's bottom in the same frame as windowHeight.
    // In multiPanel the .textColumn is the scroller, so measure within its frame
    // (equivalent to the old .position().top, since .textColumn is position:relative).
    // In singlePanel the document scrolls, so measure viewport-relative directly --
    // there .position().top is scroll-invariant and could never satisfy the test below.
    const containerRectTop = this.isWindowScroll() ? 0 : this.node.getBoundingClientRect().top;
    const lastBottom = $lastText[0].getBoundingClientRect().bottom - containerRectTop;

    // Check if we need to load content above (user scrolled near top)
    if (windowTop < 75 && !this.loadingContentAtTop && !downOnly) {
      this.handleInfiniteScrollUp();
    }
    // Check if we need to load content below (user scrolled near bottom)
    else if (lastBottom < windowHeight + 80) {
      this.handleInfiniteScrollDown();
    }
  }

  handleInfiniteScrollUp() {
    // When user scrolls near the top, load previous sections above current content
    // This prevents the user from hitting the top and enables smooth upward scrolling

    const topRef = this.props.srefs.at(0); // Currently displayed top section

    const currentData = Sefaria.ref(topRef);
    if (!this.neighborRef(currentData, 'prev')) {
      return; // No previous content available
    }

    // Remember where the current top section is on screen, so it can be put back there once
    // the previous section has loaded above it
    const $topText = this.$container.find('.basetext').first();
    if ($topText.length) {
      this.topLoadAnchor = {
        node: $topText[0],
        offsetTop: $topText[0].offsetTop,
        viewportTop: $topText[0].getBoundingClientRect().top,
      };
    }
    this.loadingContentAtTop = true;

    this.props.updateTextColumn(this.buildPreviousRefs(currentData));
  }

  buildPreviousRefs(currentData) {
    // Only the immediately previous section: earlier sections may already be in the client
    // text cache from prefetching, but loading them too would jump the reader back further.
    return [this.neighborRef(currentData, 'prev'), ...this.props.srefs];
  }

  handleInfiniteScrollDown() {
    // When user scrolls near the bottom, load next sections below current content
    // This enables smooth downward scrolling
    const $lastText = this.getLastTextRange();
    if ($lastText.hasClass('loading')) {
      return; // Don't load more while already loading
    }

    const currentRef = this.props.srefs.at(-1); // Currently displayed bottom section
    const currentData = Sefaria.ref(currentRef);

    if (!this.neighborRef(currentData, 'next')) {
      return; // No next content available
    }

    // Build list of next sections to load
    const newRefs = this.buildNextRefs(currentData);
    this.props.updateTextColumn(newRefs);
  }

  buildNextRefs(currentData) {
    // Build a list of next sections to load, starting from the current bottom section
    // We load multiple sections at once for better performance
    const refs = this.props.srefs.slice();

    // Add the immediate next section
    const nextRef = this.neighborRef(currentData, 'next');
    refs.push(nextRef);
    let numSectionsAddToBottom = 1;

    // Try to load additional next sections (up to 10 total)
    let nextData = Sefaria.ref(nextRef);
    let laterData = nextData ? Sefaria.ref(this.neighborRef(nextData, 'next')) : null;

    while (laterData && numSectionsAddToBottom < 10) {
      refs.push(laterData.ref);
      laterData = Sefaria.ref(this.neighborRef(laterData, 'next'));
      numSectionsAddToBottom += 1;
    }

    return refs;
  }
  adjustHighlightedAndVisible() {
    // Adjust which ref is currently consider visible for header and URL,
    // and while the TextList is open, update which segment should be highlighted.
    // Keeping the highlightedRefs value in the panel ensures it will return
    // to the right location after closing other panels.
    if (!this._isMounted) {
      return;
    }

    this.prevScrollPercentage = this.getLocalScrollTop() / this.getScrollHeight();

    // When using tab to navigate (i.e. a11y) set ref to currently focused ref
    let $segment = null;
    if ($('body').hasClass('user-is-tabbing') && this.$container.find('.segment:focus').length > 0) {
      $segment = this.$container.find('.segment:focus').eq(0);
    } else {
      const $container = this.$container;
      const isWindowScroll = this.isWindowScroll();
      const containerRectTop = isWindowScroll ? 0 : $container[0].getBoundingClientRect().top;
      $container.find('.basetext .segment').each(
        function (i, segment) {
          // In multipanel, textColumn is fixed at the viewport so we measure within
          // the textColumn frame. In singlePanel, the document scrolls so we measure
          // viewport-relative directly.
          const rect = segment.getBoundingClientRect();
          const top = rect.top - containerRectTop;
          const bottom = rect.height + top;
          if (bottom > this.windowMiddle || top >= this.highlightThreshhold) {
            $segment = $(segment);
            return false;
          }
        }.bind(this)
      );
    }

    if (!$segment) {
      return;
    }

    const $section = $segment.closest('.textRange');
    const sectionRef = $section.attr('data-ref');
    this.props.setCurrentlyVisibleRef(sectionRef);

    // don't move around highlighted segment when scrolling a single panel,
    const shouldShowHighlight = this.props.hasSidebar || this.props.mode === 'TextAndConnections';
    const ref = $segment.attr('data-ref');
    this.props.setTextListHighlight(ref, shouldShowHighlight);
  }
  render() {
    let classes = classNames({ textColumn: 1, connectionsOpen: this.props.mode === 'TextAndConnections' });
    const index = Sefaria.index(Sefaria.parseRef(this.props.srefs[0]).index);
    const isDictionary = index && index.categories[0] === 'Reference';
    const siddurOptions = this.state.siddurOptions;
    const siddurHidden = resolveHidden(this.props.bookTitle, this.state.siddurHiddenRefs);
    let content = this.props.srefs.map((sref, i) => {
      const oref = Sefaria.getRefFromCache(sref);
      const isCurrentlyVisible = oref && this.props.currentlyVisibleRef === oref.sectionRef;
      // With notes on, name the hidden sections skipped after this one (or before the first, at the start of the book).
      const hintData = siddurOptions.showHints ? Sefaria.ref(sref) : null;
      const hintsBefore =
        i === 0 && hintData && !this.neighborRef(hintData, 'prev') ? this.siddurHiddenNames(hintData, 'prev') : [];
      const hintsAfter = hintData ? this.siddurHiddenNames(hintData, 'next') : [];
      return (
        <TextRange
          panelPosition={this.props.panelPosition}
          sref={sref}
          isCurrentlyVisible={isCurrentlyVisible}
          currVersions={this.props.currVersions}
          highlightedRefs={this.props.highlightedRefs}
          showHighlight={this.props.showHighlight}
          textHighlights={this.props.textHighlights}
          hideTitle={isDictionary}
          basetext={true}
          withContext={true}
          loadLinks={true}
          prefetchNextPrev={true}
          prefetchMultiple={isDictionary ? 20 : 0}
          showParashahHeaders={true}
          settings={this.props.settings}
          setOption={this.props.setOption}
          showBaseText={this.props.showBaseText}
          onSegmentClick={this.props.onSegmentClick}
          onCitationClick={this.props.onCitationClick}
          onLinkerAdminCitationClick={this.props.onLinkerAdminCitationClick}
          onNamedEntityClick={this.props.onNamedEntityClick}
          onTextLoad={this.handleTextLoad}
          filter={this.props.filter}
          panelsOpen={this.props.panelsOpen}
          layoutWidth={this.props.layoutWidth}
          unsetTextHighlight={this.props.unsetTextHighlight}
          navigatePanel={this.props.navigatePanel}
          translationLanguagePreference={this.props.translationLanguagePreference}
          hiddenSegments={hiddenSegmentsFor(sref, siddurHidden.segments)}
          hideInstructions={!siddurOptions.showInstructions}
          showHiddenHints={siddurOptions.showHints}
          hiddenBefore={hintsBefore}
          hiddenAfter={hintsAfter}
          onSiddurCustomize={this.openSiddurCustomize}
          key={sref || oref.sectionRef}
        />
      );
    });

    let pre, post, bookTitle;
    if (content.length) {
      // Add Next and Previous loading indicators
      const first = Sefaria.ref(this.props.srefs[0]);
      const last = Sefaria.ref(this.props.srefs.slice(-1)[0]);
      const hasPrev = first && first.prev;
      const noPrev = first && !this.neighborRef(first, 'prev'); // first is loaded, so we actually know there's nothing prev
      const hasNext = last && this.neighborRef(last, 'next');

      bookTitle = noPrev ? (
        <div className="bookMetaDataBox" key="bookTitle">
          <div className="title" role="heading" aria-level="1">
            <ContentText
              text={{ en: this.props.bookTitle, he: this.props.heBookTitle }}
              defaultToInterfaceOnBilingual={true}
            />
          </div>
        </div>
      ) : null;

      pre = this.state.showScrollPlaceholders ? (
        noPrev ? (
          bookTitle
        ) : (
          <LoadingMessage className="base prev" key={'prev'} />
        )
      ) : null;

      post =
        hasNext && this.state.showScrollPlaceholders ? (
          <LoadingMessage className="base next" key={'next'} />
        ) : (
          <LoadingMessage message={' '} heMessage={' '} className="base next final" key={'next'} />
        );
    }

    const stop = (e) => e.stopPropagation();
    return (
      <>
        <div
          className={classes}
          onMouseUp={this.handleTextSelection}
          onClick={this.handleClick}
          onMouseDown={this.handleDoubleClick}
        >
          {pre}
          {content}
          {post}
        </div>
        {this.state.showSiddurCustomize ? (
          <div className="siddurCustomizeHost" onClick={stop} onMouseUp={stop} onMouseDown={stop}>
            <SiddurCustomizeModal
              title={this.props.bookTitle}
              schema={Sefaria.getIndexDetailsFromCache(this.props.bookTitle).schema}
              close={() => this.setState({ showSiddurCustomize: false })}
            />
          </div>
        ) : null}
      </>
    );
  }
}
TextColumn.propTypes = {
  srefs: PropTypes.array.isRequired,
  currVersions: PropTypes.object.isRequired,
  highlightedRefs: PropTypes.array,
  basetext: PropTypes.bool,
  withContext: PropTypes.bool,
  loadLinks: PropTypes.bool,
  prefetchNextPrev: PropTypes.bool,
  openOnClick: PropTypes.bool,
  lowlight: PropTypes.bool,
  multiPanel: PropTypes.bool,
  mode: PropTypes.string,
  settings: PropTypes.object,
  interfaceLang: PropTypes.string,
  showBaseText: PropTypes.func,
  updateTextColumn: PropTypes.func,
  onSegmentClick: PropTypes.func,
  onCitationClick: PropTypes.func,
  onLinkerAdminCitationClick: PropTypes.func,
  onNamedEntityClick: PropTypes.func,
  setTextListHighlight: PropTypes.func,
  setCurrentlyVisibleRef: PropTypes.func,
  setSelectedWords: PropTypes.func,
  onTextLoad: PropTypes.func,
  panelsOpen: PropTypes.number,
  hasSidebar: PropTypes.bool,
  textHighlights: PropTypes.array,
  unsetTextHighlight: PropTypes.func,
  translationLanguagePreference: PropTypes.string,
  navigatePanel: PropTypes.func,
};

export default TextColumn;
