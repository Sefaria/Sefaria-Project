// Superlang POC: which language-control concept is active.
// Client-only state (URL ?superlang=<id>, then localStorage), so the server render and the first
// client render always show today's UI and hydrate cleanly; the concept swaps in after mount.
import { useEffect, useState } from 'react';

export const CONCEPT_IDS = ['today', 'a1', 'a2', 'b1', 'b2'];
const STORAGE_KEY = 'superlang.concept';

let current = 'today';
let initialized = false;

// Read ?superlang= when the bundle loads: ReaderApp rewrites the URL on mount, before any effect runs.
let urlConcept = null;
if (typeof window !== 'undefined') {
  try {
    urlConcept = new URLSearchParams(window.location.search).get('superlang');
  } catch (e) {
    urlConcept = null;
  }
}
const listeners = new Set();

const valid = (id) => (CONCEPT_IDS.includes(id) ? id : 'today');

const markBody = (id) => {
  if (typeof document !== 'undefined' && document.body) {
    document.body.setAttribute('data-superlang', id);
  }
};

export function initConcept() {
  if (initialized || typeof window === 'undefined') {
    return current;
  }
  initialized = true;
  let id = urlConcept;
  if (!id) {
    try {
      id = window.localStorage.getItem(STORAGE_KEY);
    } catch (e) {
      id = null;
    }
  }
  current = valid(id);
  try {
    window.localStorage.setItem(STORAGE_KEY, current);
  } catch (e) {
    // Private mode: the concept lasts for this page only.
  }
  markBody(current);
  return current;
}

export function getConcept() {
  return current;
}

export function setConcept(id) {
  current = valid(id);
  try {
    window.localStorage.setItem(STORAGE_KEY, current);
  } catch (e) {
    // ignore
  }
  markBody(current);
  listeners.forEach((fn) => fn(current));
}

export function useConcept() {
  const [concept, setLocal] = useState('today');
  useEffect(() => {
    setLocal(initConcept());
    listeners.add(setLocal);
    return () => listeners.delete(setLocal);
  }, []);
  return concept;
}
