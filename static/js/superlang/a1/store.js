// Concept a1 state shared by its slots: one "Language & display" panel for the whole app.
// Slots register what they know (the header its first panel, the book page its book, each reader its text),
// the triggers open the panel, and whichever slot hosts the panel renders it from here.
import { useEffect, useRef, useState } from 'react';

const state = {
  open: false,
  page: 'main', // 'main' | 'translations'
  scope: { kind: 'auto' }, // 'auto' follows the header's first panel; { kind: 'text', panel: n } is one reader panel
  trigger: null, // element to give focus back to on close
};

// Registered contexts: header (slot props), book (bookLang props), text[panelPosition] (readerDisplay props + context)
const contexts = { header: null, book: null, text: {} };

// Book title -> the Show choice ('hebrew'|'english'|'bilingual') to apply when the reader opens that book.
// Needed because a book page and its reader share one language setting: a book page in Hebrew that should
// open its text in translation keeps the choice here until the text opens.
export const pendingStart = {};

// Two channels: 'ui' (open, page, scope) reaches everyone, including the triggers; 'ctx' (a slot re-registered)
// reaches only the panel. Triggers also register, so letting 'ctx' re-render them would loop.
const listeners = new Map();
let hosts = [];
let tick = 0;

const emit = (channel = 'ui') => {
  tick += 1;
  listeners.forEach((channels, fn) => channels.includes(channel) && fn(tick));
};

export const getState = () => state;
export const getContexts = () => contexts;

export function openPanel(scope, trigger) {
  state.open = true;
  state.page = 'main';
  state.scope = scope || { kind: 'auto' };
  state.trigger = trigger || null;
  emit();
}

export function closePanel() {
  const trigger = state.trigger;
  state.open = false;
  state.page = 'main';
  state.trigger = null;
  emit();
  if (trigger && typeof trigger.focus === 'function' && trigger.isConnected) {
    trigger.focus();
  }
}

export function setPage(page) {
  state.page = page;
  emit();
}

export const refresh = () => emit('ctx');

// Re-render on changes to the a1 store: 'ui' only by default, also 'ctx' for the panel itself.
export function useA1(withContexts = false) {
  const [, setTick] = useState(0);
  useEffect(() => {
    listeners.set(setTick, withContexts ? ['ui', 'ctx'] : ['ui']);
    return () => listeners.delete(setTick);
  }, [withContexts]);
  return state;
}

// Keep this slot's latest props registered under kind/key while it is mounted.
export function useRegister(kind, key, value) {
  const owner = useRef({});
  useEffect(() => {
    const entry = { ...value, _owner: owner.current };
    if (kind === 'text') {
      contexts.text[key] = entry;
    } else {
      contexts[kind] = entry;
    }
    if (state.open) {
      emit('ctx');
    }
  });
  useEffect(
    () => () => {
      if (kind === 'text') {
        if (contexts.text[key]?._owner === owner.current) {
          delete contexts.text[key];
        }
      } else if (contexts[kind]?._owner === owner.current) {
        contexts[kind] = null;
      }
      if (state.open) {
        emit('ctx');
      }
    },
    [kind, key]
  );
}

// Several slots can host the panel (the header, or the reader when the phone hides the header).
// Exactly one does: the mounted host with the lowest priority number.
export function useIsHost(priority) {
  const token = useRef(null);
  if (!token.current) {
    token.current = { priority };
  }
  useA1();
  useEffect(() => {
    hosts = [...hosts, token.current].sort((a, b) => a.priority - b.priority);
    emit();
    return () => {
      hosts = hosts.filter((h) => h !== token.current);
      emit();
    };
  }, []);
  return hosts[0] === token.current;
}

const TEXT_MODES = ['Text', 'TextAndConnections'];

// What the panel is about right now: { kind: 'all' | 'book' | 'text', ctx }.
export function resolveScope() {
  const { scope } = state;
  if (scope.kind === 'text' && contexts.text[scope.panel]) {
    return { kind: 'text', ctx: contexts.text[scope.panel] };
  }
  const firstText = () => {
    const keys = Object.keys(contexts.text)
      .map(Number)
      .sort((a, b) => a - b);
    return keys.length ? contexts.text[keys[0]] : null;
  };
  const fp = contexts.header?.firstPanel;
  if (fp) {
    if (fp.menuOpen === 'book toc' && contexts.book) {
      return { kind: 'book', ctx: contexts.book };
    }
    if (!fp.menuOpen && TEXT_MODES.includes(fp.mode) && firstText()) {
      return { kind: 'text', ctx: firstText() };
    }
    return { kind: 'all', ctx: null };
  }
  // No header mounted (the phone hides it while reading): use what is on screen.
  if (firstText()) {
    return { kind: 'text', ctx: firstText() };
  }
  if (contexts.book) {
    return { kind: 'book', ctx: contexts.book };
  }
  return { kind: 'all', ctx: null };
}
