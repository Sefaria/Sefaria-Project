/* Testing done using Jest */
// useDialogKeys: focus moves into a dialog and back, Tab stays inside it, Escape closes it.
import React, { useRef } from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import { useDialogKeys } from '../common/useDialogKeys';

const Dialog = ({ onEscape }) => {
  const cancelRef = useRef(null);
  useDialogKeys(cancelRef, onEscape);
  return (
    <div role="alertdialog">
      <button id="confirm">Confirm</button>
      <button id="cancel" ref={cancelRef}>
        Cancel
      </button>
    </div>
  );
};

let container;
let opener;
const key = (k, init = {}) => {
  const event = new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true, ...init });
  act(() => {
    document.activeElement.dispatchEvent(event);
  });
  return event;
};
const open = (onEscape = jest.fn()) => {
  act(() => {
    ReactDOM.render(
      <>
        <button id="opener">Open</button>
        <Dialog onEscape={onEscape} />
      </>,
      container
    );
  });
  return onEscape;
};
const close = () => act(() => void ReactDOM.unmountComponentAtNode(container));

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  opener = document.createElement('button');
  document.body.appendChild(opener);
  opener.focus();
});
afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
  opener.remove();
});

describe('useDialogKeys', () => {
  it('moves focus to the given element when the dialog opens', () => {
    open();
    expect(document.activeElement.id).toBe('cancel');
  });

  it('calls onEscape on Escape', () => {
    const onEscape = open();
    key('Escape');
    expect(onEscape).toHaveBeenCalledTimes(1);
  });

  it('keeps Tab inside the dialog, wrapping from the last control to the first and back', () => {
    open();
    const forward = key('Tab');
    expect(forward.defaultPrevented).toBe(true);
    expect(document.activeElement.id).toBe('confirm');
    const back = key('Tab', { shiftKey: true });
    expect(back.defaultPrevented).toBe(true);
    expect(document.activeElement.id).toBe('cancel');
  });

  it('leaves Tab alone between the controls', () => {
    open();
    document.getElementById('confirm').focus();
    expect(key('Tab').defaultPrevented).toBe(false);
  });

  it('returns focus to where it was when the dialog closes', () => {
    open();
    close();
    expect(document.activeElement).toBe(opener);
  });

  it('stops listening once closed', () => {
    const onEscape = open();
    close();
    key('Escape');
    expect(onEscape).not.toHaveBeenCalled();
  });

  it('calls the onEscape of the latest render, not the one from when it opened', () => {
    const first = open(jest.fn());
    const latest = open(jest.fn());
    key('Escape');
    expect(first).not.toHaveBeenCalled();
    expect(latest).toHaveBeenCalledTimes(1);
  });
});
