import React, { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from './sefaria/sefaria';

/*
 * Translation feedback POC.
 *
 * Double-clicking the *translation* side of a segment (the `.contentSpan.translation` rendered by
 * VersionContent) opens a modal about that whole segment: it shows the source (Hebrew) text and
 * the current translation, and lets the reader suggest a new translation for the segment and/or
 * leave a comment. "Start with existing" copies the current translation into the suggestion box so
 * the reader only has to edit what they would change. Double-clicks on the primary (source) text are
 * ignored, and the browser's own double-click selection is left untouched, so the existing selection
 * behavior (selected-words lookup, segment highlight) keeps working.
 *
 * The dialog has two tabs. "OG" is the form described above and goes to /translation-feedback.
 * "Comment Only" takes just a comment (its Copy button copies the translation as plain text, with
 * footnotes and formatting removed) and goes to /translation-feedback2, where an LLM scores the
 * comment and rewrites the segment.
 */

const MAX_SUGGESTION_LEN = 10000;
const MAX_COMMENT_LEN = 5000;

export const normalizeSpace = (text) => (text || '').split(/\s+/).filter(Boolean).join(' ');

export function getTranslationFeedbackTarget(event) {
  // Returns {ref, versionTitle, actualLanguage, translationText} when `event` is a double-click on
  // the translation of a segment, else null.
  const target = event.target;
  if (!target || !target.closest || typeof window === 'undefined') { return null; }
  const span = target.closest('.contentSpan.translation');
  if (!span) { return null; }
  const segment = span.closest('.segment[data-ref]');
  const versionTitle = segment && segment.getAttribute('data-translation-vtitle');
  if (!versionTitle) { return null; }
  if (target.closest('sup, a[data-ref]')) { return null; } // footnote markers and citation links keep their own behavior
  return {
    ref: segment.getAttribute('data-ref'),
    versionTitle,
    actualLanguage: segment.getAttribute('data-translation-lang') || null,
    translationText: normalizeSpace(span.textContent),
  };
}

export const segmentTextsUrl = ({ref, versionTitle, actualLanguage}) => {
  const params = new URLSearchParams({ref, versionTitle});
  if (actualLanguage) { params.set('actualLanguage', actualLanguage); }
  return `/api/translation-feedback/segment?${params.toString()}`;
};

const stopPropagation = (e) => e.stopPropagation();

export const FEEDBACK_TABS = [
  {id: 'og', label: 'OG'},
  {id: 'comment', label: 'Comment Only'},
  {id: 'style3', label: 'Style 3'},
];

export function highlightHtml(html, start, end) {
  // `html` with the characters [start, end) of its text content wrapped in <mark class="tf3Highlight">,
  // one mark per text node so tags are never broken. Offsets count every text node, including hidden
  // footnote text, which is what the server's visible text counts too.
  if (typeof document === 'undefined' || start == null || end == null || end <= start) { return html; }
  const root = document.createElement('div');
  root.innerHTML = html;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) { nodes.push(walker.currentNode); }
  let pos = 0;
  nodes.forEach(node => {
    const len = node.data.length;
    const s = Math.max(start, pos);
    const e = Math.min(end, pos + len);
    if (s < e) {
      const frag = document.createDocumentFragment();
      if (s > pos) { frag.appendChild(document.createTextNode(node.data.slice(0, s - pos))); }
      const mark = document.createElement('mark');
      mark.className = 'tf3Highlight';
      mark.textContent = node.data.slice(s - pos, e - pos);
      frag.appendChild(mark);
      if (e < pos + len) { frag.appendChild(document.createTextNode(node.data.slice(e - pos))); }
      node.parentNode.replaceChild(frag, node);
    }
    pos += len;
  });
  return root.innerHTML;
}

export function selectionOffsets(container, selection) {
  // {start, end, text} of `selection` in the text content of `container`, or null when the selection
  // is empty or not inside the container.
  if (!container || !selection || selection.isCollapsed || !selection.rangeCount) { return null; }
  const range = selection.getRangeAt(0);
  if (!container.contains(range.startContainer) || !container.contains(range.endContainer)) { return null; }
  const text = range.toString();
  if (!text.trim()) { return null; }
  const before = document.createRange();
  before.selectNodeContents(container);
  before.setEnd(range.startContainer, range.startOffset);
  const start = before.toString().length;
  return {start, end: start + text.length, text};
}

export async function copyToClipboard(text) {
  // navigator.clipboard needs a secure context; fall back to a hidden textarea + execCommand.
  if (typeof navigator !== 'undefined' && navigator.clipboard && navigator.clipboard.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  (document.querySelector('dialog[open]') || document.body).appendChild(area);
  area.select();
  try {
    if (!document.execCommand('copy')) { throw new Error('Copy failed'); }
  } finally {
    area.remove();
  }
}

export function handleReaderViewClick(e) {
  // Footnotes behave as in the reader (TextRange.onFootnoteClick): a click on the marker shows or
  // hides the note after it. Other links open in a new tab so the dialog stays open.
  const sup = e.target.closest && e.target.closest('sup');
  if (sup && e.currentTarget.contains(sup)) {
    e.preventDefault();
    const note = sup.nextElementSibling;
    if (note && note.matches('i.footnote')) {
      note.style.display = note.style.display === 'inline' ? 'none' : 'inline';
    }
    return;
  }
  const link = e.target.closest && e.target.closest('a[href]');
  if (link && e.currentTarget.contains(link)) {
    e.preventDefault();
    window.open(link.href, '_blank', 'noopener');
  }
}

export const TranslationReaderView = ({html, direction, highlight, onHighlight}) => {
  // The same markup the reader renders for a segment's translation (TextSegment > VersionContent),
  // so the reader's styles for formatting and footnotes apply. `html` comes sanitized from the server.
  // With onHighlight (Style 3), selecting text highlights it: the selection is reported as offsets
  // into the text and drawn as a <mark>.
  const contentRef = useRef(null);
  const lang = direction === 'rtl' ? 'he' : 'en';
  const onMouseUp = () => {
    if (!onHighlight || typeof window === 'undefined') { return; }
    const selection = window.getSelection();
    const offsets = selectionOffsets(contentRef.current, selection);
    if (!offsets) { return; }
    selection.removeAllRanges();
    onHighlight(offsets);
  };
  const shownHtml = highlight ? highlightHtml(html, highlight.start, highlight.end) : html;
  return (
    <div className={`segment translationFeedbackReaderView${onHighlight ? ' highlightable' : ''}`}
         onClick={handleReaderViewClick} onMouseUp={onMouseUp}>
      <p className="segmentText">
        <span ref={contentRef} className={`contentSpan ${lang} translation`} lang={lang}
              dir={direction === 'rtl' ? 'rtl' : 'ltr'} dangerouslySetInnerHTML={{__html: shownHtml}} />
      </p>
    </div>
  );
};
TranslationReaderView.propTypes = {
  html: PropTypes.string.isRequired,
  direction: PropTypes.string,
  highlight: PropTypes.shape({start: PropTypes.number, end: PropTypes.number}),
  onHighlight: PropTypes.func,
};

const EMPTY_DRAFT = {suggestion: '', comment: '', commentOnly: '', comment3: '', highlight: null};

export const TranslationFeedbackModal = ({target, onClose, onSaved}) => {
  const dialogRef = useRef(null);
  const suggestionRef = useRef(null);
  const [tab, setTab] = useState('og');
  const [heText, setHeText] = useState(null);           // null while loading
  const [translation, setTranslation] = useState(target.translationText || '');
  const [plainTranslation, setPlainTranslation] = useState(null);  // no footnotes or markup, for Copy
  const [translationHtml, setTranslationHtml] = useState(null);    // as the reader shows it (Comment Only tab)
  const [translationDirection, setTranslationDirection] = useState('ltr');
  // Subsegment demo (sefaria/helper/translation_subsegments.py): when the server splits this segment
  // into parts, the reader first chooses the whole segment or one part at a time.
  const [subsegments, setSubsegments] = useState(null);
  const [scope, setScope] = useState(null);              // 'whole' | 'parts'; null until chosen
  const [partIndex, setPartIndex] = useState(0);
  // One draft per part (and one for the whole segment), so feedback typed for one part never moves to another.
  const [drafts, setDrafts] = useState({});
  const [copied, setCopied] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) { return; }
    if (dialog.showModal && !dialog.open) { dialog.showModal(); }
    // If the browser closes the dialog itself (e.g. Escape), sync our state.
    const onNativeClose = () => onClose();
    dialog.addEventListener('close', onNativeClose);
    return () => {
      dialog.removeEventListener('close', onNativeClose);
      if (dialog.open) { dialog.close(); }
    };
  }, []);

  useEffect(() => {
    // Source text isn't necessarily on the page (English-only mode), so ask the server for both.
    let cancelled = false;
    Promise.resolve(Sefaria._ApiPromise(segmentTextsUrl(target))).then(data => {
      if (cancelled) { return; }
      if (!data || data.error) { setHeText(''); return; }
      setHeText(data.he || '');
      if (data.translation) { setTranslation(data.translation); }
      if (data.plain) { setPlainTranslation(data.plain); }
      if (data.html) { setTranslationHtml(data.html); }
      if (data.direction) { setTranslationDirection(data.direction); }
      if (Array.isArray(data.subsegments) && data.subsegments.length > 1) { setSubsegments(data.subsegments); }
    }, () => { if (!cancelled) { setHeText(''); } });
    return () => { cancelled = true; };
  }, []);

  // Style 3 always works on the whole segment: no subsegment choice or navigation there.
  const partsApply = tab !== 'style3';
  const choosingScope = partsApply && !!subsegments && scope === null;
  const byParts = partsApply && !!subsegments && scope === 'parts';
  const part = byParts ? subsegments[partIndex] : null;
  const shown = part ?
    {he: part.he, translation: part.translation, plain: part.plain, html: part.html} :
    {he: heText, translation, plain: plainTranslation, html: translationHtml};

  const draftKey = tab === 'style3' ? 'style3' : byParts ? `part${partIndex}` : 'whole';
  const {suggestion, comment, commentOnly, comment3, highlight} = {...EMPTY_DRAFT, ...drafts[draftKey]};
  const setDraftField = (field) => (value) =>
    setDrafts(d => ({...d, [draftKey]: {...(d[draftKey] || EMPTY_DRAFT), [field]: value}}));
  const setSuggestion = setDraftField('suggestion');
  const setComment = setDraftField('comment');
  const setCommentOnly = setDraftField('commentOnly');
  const setComment3 = setDraftField('comment3');
  const setHighlight = setDraftField('highlight');

  const unchanged = normalizeSpace(suggestion) === normalizeSpace(shown.translation);
  const hasSuggestion = suggestion.trim().length > 0 && !unchanged;
  const canSave = !saving && !choosingScope && (
    tab === 'comment' ? commentOnly.trim().length > 0 :
    tab === 'style3' ? comment3.trim().length > 0 :
    (hasSuggestion || comment.trim().length > 0));

  const startWithExisting = () => {
    setSuggestion(shown.translation);
    if (suggestionRef.current) { suggestionRef.current.focus(); }
  };

  const copyPlain = async () => {
    setError(null);
    try {
      await copyToClipboard(shown.plain || normalizeSpace(shown.translation));
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch (err) {
      setError('Could not copy the text. Please select and copy it by hand.');
    }
  };

  const chooseScope = (value) => {
    setScope(value);
    setPartIndex(0);
    setError(null);
    setCopied(false);
  };

  const goToPart = (index) => {
    setPartIndex(index);
    setError(null);
    setCopied(false);
  };

  const switchTab = (id) => {
    setTab(id);
    setError(null);
  };

  const onTabKeyDown = (e) => {
    // Left/Right arrows move between tabs (WAI-ARIA tabs pattern).
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') { return; }
    e.preventDefault();
    const i = FEEDBACK_TABS.findIndex(t => t.id === tab);
    const next = FEEDBACK_TABS[(i + (e.key === 'ArrowRight' ? 1 : FEEDBACK_TABS.length - 1)) % FEEDBACK_TABS.length];
    switchTab(next.id);
    const button = dialogRef.current && dialogRef.current.querySelector(`#translationFeedbackTab-${next.id}`);
    if (button) { button.focus(); }
  };

  const save = async (e) => {
    e.preventDefault();
    if (!canSave) { return; }
    setSaving(true);
    setError(null);
    const where = {
      ref: target.ref,
      versionTitle: target.versionTitle,
      actualLanguage: target.actualLanguage,
      ...(byParts ? {subsegment: {index: partIndex, count: subsegments.length}} : {}),
    };
    try {
      if (tab === 'comment') {
        await Sefaria.apiRequestWithBody('/api/translation-feedback2', null, {...where, comment: commentOnly.trim()});
      } else if (tab === 'style3') {
        await Sefaria.apiRequestWithBody('/api/translation-feedback3', null, {
          ...where,
          comment: comment3.trim(),
          ...(highlight ? {highlight: {start: highlight.start, end: highlight.end}} : {}),
        });
      } else {
        await Sefaria.apiRequestWithBody('/api/translation-feedback', null, {
          ...where,
          suggestion: hasSuggestion ? suggestion.trim() : '',
          comment: comment.trim(),
        });
      }
      onSaved();
    } catch (err) {
      setSaving(false);
      setError(err.message || 'Something went wrong. Please try again.');
    }
  };

  const onKeyDown = (e) => {
    e.stopPropagation();
    if (e.key === 'Escape') { e.preventDefault(); onClose(); }
  };

  const onDialogClick = (e) => {
    e.stopPropagation();
    if (e.target === dialogRef.current) { onClose(); } // click on the backdrop
  };

  const refField = (
    <div className="translationFeedbackField">
      <label>Ref</label>
      <div className="readOnlyValue">{target.ref}</div>
      <div className="translationFeedbackMeta">{target.versionTitle}</div>
    </div>
  );

  const scopeChoice = (
    <div className="translationFeedbackScope">
      {refField}
      <p className="translationFeedbackScopeQuestion">
        This passage is long. Do you want to give feedback on the whole segment, or on one part of it at a time?
      </p>
      <div className="translationFeedbackScopeOptions">
        <button type="button" className="translationFeedbackScopeOption" onClick={() => chooseScope('whole')}>
          <strong>Whole segment</strong>
          <span>Review the passage as a whole</span>
        </button>
        <button type="button" className="translationFeedbackScopeOption" onClick={() => chooseScope('parts')}>
          <strong>By subsegment</strong>
          <span>{subsegments ? subsegments.length : 0} parts, one at a time</span>
        </button>
      </div>
    </div>
  );

  const partNavigation = subsegments ? (
    <div className="translationFeedbackParts">
      {byParts ? <>
        <button type="button" className="translationFeedbackPartArrow" aria-label="Previous subsegment"
                disabled={partIndex === 0} onClick={() => goToPart(partIndex - 1)}>‹</button>
        <span className="translationFeedbackPartLabel" aria-live="polite">
          Subsegment {partIndex + 1} of {subsegments.length}
        </span>
        <button type="button" className="translationFeedbackPartArrow" aria-label="Next subsegment"
                disabled={partIndex === subsegments.length - 1} onClick={() => goToPart(partIndex + 1)}>›</button>
        <button type="button" className="translationFeedbackScopeSwitch" onClick={() => chooseScope('whole')}>
          Whole segment instead
        </button>
      </> : <>
        <span className="translationFeedbackPartLabel">Whole segment</span>
        <button type="button" className="translationFeedbackScopeSwitch" onClick={() => chooseScope('parts')}>
          View by subsegments
        </button>
      </>}
    </div>
  ) : null;

  return (
    // Stop events here so they don't reach TextColumn's selection / click handlers.
    <div onMouseUp={stopPropagation} onMouseDown={stopPropagation} onDoubleClick={stopPropagation}>
      <dialog ref={dialogRef} className="translationFeedbackDialog" onClick={onDialogClick} onKeyDown={onKeyDown}
              aria-labelledby="translationFeedbackTitle">
        <form className="translationFeedbackForm" onSubmit={save}>
          <h2 id="translationFeedbackTitle">Translation Feedback</h2>
          <div className="translationFeedbackTabs" role="tablist" aria-label="Kind of feedback" onKeyDown={onTabKeyDown}>
            {FEEDBACK_TABS.map(t => (
              <button key={t.id} type="button" role="tab" id={`translationFeedbackTab-${t.id}`}
                      aria-selected={tab === t.id} aria-controls="translationFeedbackPanel"
                      tabIndex={tab === t.id ? 0 : -1}
                      className={`translationFeedbackTab${tab === t.id ? ' active' : ''}`}
                      onClick={() => switchTab(t.id)}>{t.label}</button>
            ))}
          </div>
          {choosingScope ? scopeChoice : <>
          {partsApply ? partNavigation : null}
          <div id="translationFeedbackPanel" role="tabpanel" aria-labelledby={`translationFeedbackTab-${tab}`}>
          {refField}
          <div className="translationFeedbackField">
            <label>Source</label>
            {shown.he === null ?
              <div className="readOnlyValue translationFeedbackLoading">Loading…</div> :
              shown.he ?
                <div className="readOnlyValue translationFeedbackSource" dir="rtl" lang="he">{shown.he}</div> :
                <div className="readOnlyValue translationFeedbackLoading">Source text unavailable</div>}
          </div>
          <div className="translationFeedbackField">
            {tab !== 'og' ?
              <div className="translationFeedbackLabelRow">
                <label>Current translation</label>
                <button type="button" className="translationFeedbackStartButton" onClick={copyPlain}
                        disabled={heText === null}
                        title="Copy the translation as plain text, without footnotes or formatting">
                  {copied ? 'Copied' : 'Copy'}
                </button>
              </div> :
              <label>Current translation</label>}
            {tab !== 'og' && shown.html ?
              <div className="readOnlyValue translationFeedbackCurrent">
                <TranslationReaderView key={draftKey} html={shown.html} direction={translationDirection}
                                       highlight={tab === 'style3' ? highlight : null}
                                       onHighlight={tab === 'style3' ? setHighlight : null} />
              </div> :
              <div className="readOnlyValue translationFeedbackCurrent">{shown.translation}</div>}
            {tab === 'style3' ?
              <div className="translationFeedbackHighlightBar">
                {highlight ? <>
                  <span className="translationFeedbackHighlightText">Highlighted: <mark>{highlight.text}</mark></span>
                  <button type="button" className="translationFeedbackScopeSwitch" onClick={() => setHighlight(null)}>
                    Clear highlight
                  </button>
                </> : <span className="translationFeedbackHelp">
                  Select words in the translation to highlight what your comment is about (optional).
                </span>}
              </div> : null}
          </div>
          {tab === 'style3' ?
          <div className="translationFeedbackField">
            <label htmlFor="translationFeedbackComment3">Comment</label>
            <div className="translationFeedbackHelp">Tell us what could be better about this translation{highlight ? ', especially the words you highlighted' : ''}.</div>
            <textarea id="translationFeedbackComment3" rows={6} value={comment3} maxLength={MAX_COMMENT_LEN}
                      autoFocus onChange={e => setComment3(e.target.value)} />
          </div> :
          tab === 'comment' ?
          <div className="translationFeedbackField">
            <label htmlFor="translationFeedbackCommentOnly">Comment</label>
            <div className="translationFeedbackHelp">Tell us what could be better about this translation. You can copy it and quote the part you mean.</div>
            <textarea id="translationFeedbackCommentOnly" rows={6} value={commentOnly} maxLength={MAX_COMMENT_LEN}
                      autoFocus onChange={e => setCommentOnly(e.target.value)} />
          </div> :
          <>
          <div className="translationFeedbackField">
            <div className="translationFeedbackLabelRow">
              <label htmlFor="translationFeedbackSuggestion">Change Suggestion <span className="optional">(optional)</span></label>
              <button type="button" className="translationFeedbackStartButton" onClick={startWithExisting}
                      disabled={!shown.translation}>Start with existing</button>
            </div>
            <div className="translationFeedbackHelp">If you think we could have done better with this passage, write your version</div>
            <textarea id="translationFeedbackSuggestion" ref={suggestionRef} rows={4} value={suggestion}
                      maxLength={MAX_SUGGESTION_LEN} autoFocus onChange={e => setSuggestion(e.target.value)} />
            {suggestion.trim() && unchanged ?
              <div className="translationFeedbackHelp">No changes yet: edit the text to make a suggestion.</div> : null}
          </div>
          <div className="translationFeedbackField">
            <label htmlFor="translationFeedbackComment">Comment</label>
            <div className="translationFeedbackHelp">If you make a suggestion, describe your reasoning. If you have general feedback, let us know what’s on your mind!</div>
            <textarea id="translationFeedbackComment" rows={4} value={comment} maxLength={MAX_COMMENT_LEN}
                      onChange={e => setComment(e.target.value)} />
          </div>
          </>}
          </div>
          </>}
          {error ? <div className="translationFeedbackError">{error}</div> : null}
          <div className="translationFeedbackButtons">
            <button type="button" className="button small white" onClick={onClose}>Cancel</button>
            {choosingScope ? null :
              <button type="submit" className="button small" disabled={!canSave}>{saving ? 'Saving…' : 'Save'}</button>}
          </div>
        </form>
      </dialog>
    </div>
  );
};
TranslationFeedbackModal.propTypes = {
  target: PropTypes.shape({
    ref: PropTypes.string.isRequired,
    versionTitle: PropTypes.string.isRequired,
    actualLanguage: PropTypes.string,
    translationText: PropTypes.string,
  }).isRequired,
  onClose: PropTypes.func.isRequired,
  onSaved: PropTypes.func.isRequired,
};

export const TranslationFeedbackToast = ({onDone}) => {
  useEffect(() => {
    const t = setTimeout(onDone, 4000);
    return () => clearTimeout(t);
  }, []);
  return <div className="translationFeedbackToast" role="status">Thanks for helping serve the Jewish People</div>;
};
TranslationFeedbackToast.propTypes = {
  onDone: PropTypes.func.isRequired,
};


/*
 * Reader marks: for each segment of a loaded section, the undecided suggestions for the
 * translation shown (displayed under the segment) and whether that translation was replaced from
 * an accepted suggestion (a small badge). One request per section, cached; saving new feedback
 * fires FEEDBACK_CHANGED_EVENT so mounted sections refetch.
 */
export const FEEDBACK_CHANGED_EVENT = 'translationFeedbackChanged';
const marksCache = {};

export const segmentMarksUrl = (ref) => `/api/translation-feedback/marks?${new URLSearchParams({ref}).toString()}`;

export function fetchSegmentMarks(ref, {fresh = false} = {}) {
  if (fresh || !marksCache[ref]) {
    marksCache[ref] = Promise.resolve(Sefaria._ApiPromise(segmentMarksUrl(ref)))
      .then(data => (data && data.segments) || {}, () => { delete marksCache[ref]; return {}; });
  }
  return marksCache[ref];
}

export function notifyFeedbackChanged(ref) {
  Object.keys(marksCache).forEach(key => delete marksCache[key]);
  if (typeof window !== 'undefined') { window.dispatchEvent(new CustomEvent(FEEDBACK_CHANGED_EVENT, {detail: {ref}})); }
}

export function marksForSegment(marks, ref, versionTitle) {
  // {pending: [...newest first], changed: {...} | null} for one segment's shown translation, or null
  const entry = marks && ref && versionTitle ? marks[ref] : null;
  if (!entry) { return null; }
  const pending = (entry.pending || []).filter(p => p.versionTitle === versionTitle);
  const changed = (entry.changed || []).filter(c => c.versionTitle === versionTitle)[0] || null;
  return pending.length || changed ? {pending, changed} : null;
}

const fmtDate = (epoch) => epoch ? new Date(epoch * 1000).toLocaleDateString(undefined, {year: 'numeric', month: 'short', day: 'numeric'}) : '';
const stopClick = (e) => e.stopPropagation();

export const SegmentFeedbackMarks = ({pending, changed}) => {
  const [expanded, setExpanded] = useState(false);
  if (!pending.length && !changed) { return null; }
  const shown = expanded ? pending : pending.slice(0, 1);
  return (
    // Clicks here shouldn't open the connections panel or start a translation-feedback double-click.
    <div className="segmentFeedbackMarks" onClick={stopClick} onDoubleClick={stopClick} onMouseUp={stopClick} dir="ltr">
      {changed ?
        <div className="segmentFeedbackChanged" title={`This translation was updated from a reader's suggestion${changed.at ? ' on ' + fmtDate(changed.at) : ''}.`}>
          <span className="segmentFeedbackIcon" aria-hidden="true">✎</span>
          Updated from a reader's suggestion{changed.at ? ` · ${fmtDate(changed.at)}` : ''}
        </div> : null}
      {shown.map(p => (
        <div className="segmentFeedbackPending" key={p.id}>
          <div className="segmentFeedbackPendingLabel">
            Suggested translation{p.part ? ` of subsegment ${p.part}` : ''} <span className="segmentFeedbackStatus">pending review</span>
            {p.created ? <span className="segmentFeedbackDate"> · {fmtDate(p.created)}</span> : null}
          </div>
          <div className="segmentFeedbackPendingText">{p.suggestion}</div>
        </div>
      ))}
      {pending.length > 1 ?
        <button type="button" className="segmentFeedbackMore" onClick={() => setExpanded(!expanded)}>
          {expanded ? 'Show fewer suggestions' : `+${pending.length - 1} more ${pending.length - 1 === 1 ? 'suggestion' : 'suggestions'}`}
        </button> : null}
    </div>
  );
};
SegmentFeedbackMarks.propTypes = {
  pending: PropTypes.arrayOf(PropTypes.shape({
    id: PropTypes.string.isRequired,
    suggestion: PropTypes.string.isRequired,
    created: PropTypes.number,
  })).isRequired,
  changed: PropTypes.shape({at: PropTypes.number}),
};

