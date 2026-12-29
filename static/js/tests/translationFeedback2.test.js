/**
 * Translation feedback POC: the dialog's "OG" and "Comment Only" tabs.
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
