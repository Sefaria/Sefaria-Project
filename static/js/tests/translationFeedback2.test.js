/**
 * Translation feedback POC: the dialog's "OG" and "Comment Only" tabs, and the subsegment demo.
 */
jest.mock('../sefaria/sefaria', () => ({
  __esModule: true,
  default: {_ApiPromise: jest.fn(), apiRequestWithBody: jest.fn()},
}));

import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import { TranslationFeedbackModal, FEEDBACK_TABS } from '../TranslationFeedback.jsx';
import mockSefaria from '../sefaria/sefaria';

const target = {ref: 'Genesis 1:1', versionTitle: 'Test Version', actualLanguage: 'en',
                translationText: 'In the beginning1 God created'};
const segment = {ref: 'Genesis 1:1', he: 'בראשית ברא', translation: 'In the beginning1 A note God created',
                 plain: 'In the beginning God created', direction: 'ltr',
                 html: 'In the <b>beginning</b><sup class="footnote-marker">1</sup><i class="footnote">A note</i> God created'};

let container;
const flush = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

function setValue(el, value) {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
  setter.call(el, value);
  el.dispatchEvent(new Event('input', {bubbles: true}));
}

const button = (text) => Array.from(container.querySelectorAll('button')).find(b => b.textContent === text);
const tab = (label) => Array.from(container.querySelectorAll('[role=tab]')).find(b => b.textContent === label);

async function render(onSaved = jest.fn()) {
  await act(async () => {
    ReactDOM.render(<TranslationFeedbackModal target={target} onClose={jest.fn()} onSaved={onSaved} />, container);
  });
  await flush();
  return onSaved;
}

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  mockSefaria._ApiPromise.mockReset().mockResolvedValue(segment);
  mockSefaria.apiRequestWithBody.mockReset().mockResolvedValue({status: 'ok'});
  Object.defineProperty(navigator, 'clipboard', {value: {writeText: jest.fn().mockResolvedValue()}, configurable: true});
});

afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
});

test('has OG and Comment Only tabs, OG selected with today\'s form', async () => {
  await render();
  expect(FEEDBACK_TABS.map(t => t.label)).toEqual(['OG', 'Comment Only']);
  expect(tab('OG').getAttribute('aria-selected')).toBe('true');
  expect(tab('Comment Only').getAttribute('aria-selected')).toBe('false');
  expect(container.querySelector('#translationFeedbackSuggestion')).not.toBeNull();
  expect(button('Start with existing')).toBeDefined();
  expect(button('Copy')).toBeUndefined();
});

test('OG saves to /api/translation-feedback as before', async () => {
  const onSaved = await render();
  await act(async () => { setValue(container.querySelector('#translationFeedbackComment'), 'Nice'); });
  await act(async () => { container.querySelector('form').dispatchEvent(new Event('submit', {bubbles: true, cancelable: true})); });
  expect(mockSefaria.apiRequestWithBody).toHaveBeenCalledWith('/api/translation-feedback', null,
    {ref: 'Genesis 1:1', versionTitle: 'Test Version', actualLanguage: 'en', suggestion: '', comment: 'Nice'});
  expect(onSaved).toHaveBeenCalled();
});

test('Comment Only has just a comment field and a Copy button for the plain text', async () => {
  await render();
  await act(async () => { tab('Comment Only').click(); });
  expect(tab('Comment Only').getAttribute('aria-selected')).toBe('true');
  expect(container.querySelector('#translationFeedbackSuggestion')).toBeNull();
  expect(button('Start with existing')).toBeUndefined();
  expect(container.querySelectorAll('textarea').length).toBe(1);

  // Copy sits with the current translation it copies, not with the comment box
  expect(button('Copy').closest('.translationFeedbackField').textContent).toContain('Current translation');
  await act(async () => { button('Copy').click(); });
  expect(navigator.clipboard.writeText).toHaveBeenCalledWith('In the beginning God created');  // no footnote
  expect(button('Copied')).toBeDefined();
});

test('Comment Only needs a comment and saves to /api/translation-feedback2', async () => {
  const onSaved = await render();
  await act(async () => { tab('Comment Only').click(); });
  const save = button('Save');
  expect(save.disabled).toBe(true);
  await act(async () => { setValue(container.querySelector('#translationFeedbackCommentOnly'), '  "God" should be "Lord"  '); });
  expect(save.disabled).toBe(false);
  await act(async () => { container.querySelector('form').dispatchEvent(new Event('submit', {bubbles: true, cancelable: true})); });
  expect(mockSefaria.apiRequestWithBody).toHaveBeenCalledWith('/api/translation-feedback2', null,
    {ref: 'Genesis 1:1', versionTitle: 'Test Version', actualLanguage: 'en', comment: '"God" should be "Lord"'});
  expect(onSaved).toHaveBeenCalled();
});

test('arrow keys move between tabs', async () => {
  await render();
  await act(async () => {
    tab('OG').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', bubbles: true}));
  });
  expect(tab('Comment Only').getAttribute('aria-selected')).toBe('true');
});

test('Comment Only shows the translation as the reader does, with footnotes that toggle', async () => {
  await render();
  const current = () => container.querySelector('.translationFeedbackCurrent');
  expect(current().querySelector('.translationFeedbackReaderView')).toBeNull();  // OG keeps plain text
  expect(current().textContent).toBe(segment.translation);

  await act(async () => { tab('Comment Only').click(); });
  const view = current().querySelector('.segment.translationFeedbackReaderView .segmentText .contentSpan.en.translation');
  expect(view).not.toBeNull();
  expect(view.querySelector('b').textContent).toBe('beginning');
  const note = view.querySelector('i.footnote');
  expect(note.style.display).toBe('');
  await act(async () => { view.querySelector('sup.footnote-marker').click(); });
  expect(note.style.display).toBe('inline');
  await act(async () => { view.querySelector('sup.footnote-marker').click(); });
  expect(note.style.display).toBe('none');
});

describe('subsegment demo', () => {
  const parts = [
    {he: 'חלק א.', translation: 'Part one.', plain: 'Part one.', html: 'Part <b>one</b>.'},
    {he: 'חלק ב.', translation: 'Part two1 A note', plain: 'Part two',
     html: 'Part two<sup class="footnote-marker">1</sup><i class="footnote">A note</i>'},
    {he: 'חלק ג.', translation: 'Part three.', plain: 'Part three.', html: 'Part three.'},
  ];
  const submit = () => act(async () => {
    container.querySelector('form').dispatchEvent(new Event('submit', {bubbles: true, cancelable: true}));
  });
  const choose = (label) => act(async () => {
    Array.from(container.querySelectorAll('.translationFeedbackScopeOption'))
      .find(b => b.querySelector('strong').textContent === label).click();
  });
  const label = () => container.querySelector('.translationFeedbackPartLabel').textContent.trim();
  const sourceText = () => container.querySelector('.translationFeedbackSource').textContent;

  beforeEach(() => {
    mockSefaria._ApiPromise.mockReset().mockResolvedValue({...segment, subsegments: parts});
  });

  test('first asks whether to address the whole segment or its parts', async () => {
    await render();
    expect(container.querySelectorAll('[role=tab]').length).toBe(0);
    expect(container.querySelector('.translationFeedbackScopeQuestion')).not.toBeNull();
    expect(container.textContent).toContain('3 parts, one at a time');
    expect(button('Save')).toBeUndefined();
  });

  test('by subsegment: navigate with arrows, in both tabs, and save on that part only', async () => {
    await render();
    await choose('By subsegment');
    expect(label()).toBe('Subsegment 1 of 3');
    expect(sourceText()).toBe('חלק א.');
    expect(container.querySelector('[aria-label="Previous subsegment"]').disabled).toBe(true);

    await act(async () => { container.querySelector('[aria-label="Next subsegment"]').click(); });
    expect(label()).toBe('Subsegment 2 of 3');
    expect(sourceText()).toBe('חלק ב.');
    expect(container.querySelector('.translationFeedbackCurrent').textContent).toBe('Part two1 A note');

    await act(async () => { button('Start with existing').click(); });
    expect(container.querySelector('#translationFeedbackSuggestion').value).toBe('Part two1 A note');
    await act(async () => { setValue(container.querySelector('#translationFeedbackSuggestion'), 'Part 2 better'); });
    await submit();
    expect(mockSefaria.apiRequestWithBody).toHaveBeenCalledWith('/api/translation-feedback', null, {
      ref: 'Genesis 1:1', versionTitle: 'Test Version', actualLanguage: 'en',
      subsegment: {index: 1, count: 3}, suggestion: 'Part 2 better', comment: ''});
  });

  test('Comment Only on a part: reader view, Copy and save are for that part', async () => {
    await render();
    await choose('By subsegment');
    await act(async () => { container.querySelector('[aria-label="Next subsegment"]').click(); });
    await act(async () => { tab('Comment Only').click(); });
    expect(label()).toBe('Subsegment 2 of 3');  // the navigation stays with the tab
    expect(container.querySelector('.translationFeedbackReaderView i.footnote').textContent).toBe('A note');
    await act(async () => { button('Copy').click(); });
    expect(navigator.clipboard.writeText).toHaveBeenCalledWith('Part two');
    await act(async () => { setValue(container.querySelector('#translationFeedbackCommentOnly'), 'Unclear'); });
    await submit();
    expect(mockSefaria.apiRequestWithBody).toHaveBeenCalledWith('/api/translation-feedback2', null, {
      ref: 'Genesis 1:1', versionTitle: 'Test Version', actualLanguage: 'en',
      subsegment: {index: 1, count: 3}, comment: 'Unclear'});
  });

  test('each part keeps its own draft', async () => {
    await render();
    await choose('By subsegment');
    await act(async () => { setValue(container.querySelector('#translationFeedbackComment'), 'about part one'); });
    await act(async () => { container.querySelector('[aria-label="Next subsegment"]').click(); });
    expect(container.querySelector('#translationFeedbackComment').value).toBe('');
    await act(async () => { container.querySelector('[aria-label="Previous subsegment"]').click(); });
    expect(container.querySelector('#translationFeedbackComment').value).toBe('about part one');
  });

  test('whole segment: no part in the payload, and the parts are one click away', async () => {
    await render();
    await choose('Whole segment');
    expect(label()).toBe('Whole segment');
    expect(sourceText()).toBe('בראשית ברא');
    await act(async () => { setValue(container.querySelector('#translationFeedbackComment'), 'Fine'); });
    await submit();
    expect(mockSefaria.apiRequestWithBody.mock.calls[0][2].subsegment).toBeUndefined();
    await act(async () => { button('View by subsegments').click(); });
    expect(label()).toBe('Subsegment 1 of 3');
  });
});
