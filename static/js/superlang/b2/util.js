// Shared helpers for concept b2 ("Running Heads"). Nothing here touches window/document at module load.
import { useEffect } from 'react';
import Sefaria from '../../sefaria/sefaria';

export const isHebrewUI = () => Sefaria.interfaceLang === 'hebrew';

// Interface string: English or Hebrew by the site's interface language.
export const t = (en, he) => (isHebrewUI() ? he : en);

export const uiDir = () => (isHebrewUI() ? 'rtl' : 'ltr');

// A language's name in its own script ("Français"), falling back to the code.
export const nativeName = (code) => {
  if (!code) {
    return '';
  }
  if (code === 'he') {
    return 'עברית';
  }
  const name = Sefaria.translateISOLanguageCode(code, true);
  return name ? name.charAt(0).toUpperCase() + name.slice(1) : code;
};

// A language's name in the interface language ("French" / "צרפתית").
export const uiName = (code) => (code ? Sefaria.translateISOLanguageName(code) : '');

const versionList = (data) => {
  const v = data?.available_versions || data?.versions || [];
  return Array.isArray(v) ? v : Object.values(v);
};

export const findVersion = (data, versionTitle, isSource) =>
  versionList(data).find(
    (v) => v.versionTitle === versionTitle && (isSource ? v.isSource || v.isPrimary : !v.isSource)
  ) || null;

// A version's short name in the column's own language: source columns in Hebrew, translations as titled.
export const versionName = (version, fallback, sourceColumn) => {
  if (!version) {
    return fallback || '';
  }
  if (sourceColumn) {
    return (
      version.shortVersionTitleInHebrew ||
      version.versionTitleInHebrew ||
      version.shortVersionTitle ||
      version.versionTitle ||
      fallback
    );
  }
  return version.shortVersionTitle || version.versionTitle || fallback;
};

// The language code of the translation on screen: an explicit [xx] suffix, the version's actualLanguage, or 'en'.
export const translationCode = (data) => {
  const v = findVersion(data, data?.versionTitle, false);
  const m = (data?.versionTitle || '').match(/\[([a-z]{2,3})\]$/);
  return (m && m[1]) || v?.actualLanguage || v?.language || 'en';
};

const flatFirst = (x) => {
  let s = x;
  while (Array.isArray(s)) {
    s = s.find((y) => (Array.isArray(y) ? y.length : !!y)) ?? s[0];
  }
  return typeof s === 'string' ? s : '';
};

export const hasText = (x) => !!flatFirst(x);

// What marks the source text has: vowels (nikkud) and/or cantillation (te'amim).
export const marksIn = (data) => {
  const sample = flatFirst(data?.he);
  const vowels = /[\u05b0-\u05bc\u05c1\u05c2\u05c7]/.test(sample);
  const cantillation = /[\u0591-\u05af]/.test(sample);
  return { vowels: vowels || cantillation, cantillation };
};

export const TORAH_BOOKS = ['Genesis', 'Exodus', 'Leviticus', 'Numbers', 'Deuteronomy'];
export const hasAliyot = (book) =>
  !!book && (TORAH_BOOKS.includes(book) || TORAH_BOOKS.some((b) => book === `Onkelos ${b}`));

// Close a popover on Escape (returning focus to its trigger) and on a click outside `boxRef`.
export const useDismiss = (open, close, boxRef, triggerRef) => {
  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        close();
        triggerRef?.current?.focus();
      }
    };
    const onDown = (e) => {
      if (boxRef.current && !boxRef.current.contains(e.target)) {
        close();
      }
    };
    document.addEventListener('keydown', onKey, true);
    document.addEventListener('mousedown', onDown);
    document.addEventListener('touchstart', onDown);
    return () => {
      document.removeEventListener('keydown', onKey, true);
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('touchstart', onDown);
    };
  }, [open]);
};

// Strip a version's HTML (footnotes included) to one plain line.
export const plainLine = (html) => {
  const s = flatFirst(html);
  if (!s || typeof DOMParser === 'undefined') {
    return s || '';
  }
  const doc = new DOMParser().parseFromString(`<div>${s.replace(/<br\s*\/?>/gi, ' ')}</div>`, 'text/html');
  doc.querySelectorAll('i.footnote, sup.footnote-marker, .footnote').forEach((n) => n.remove());
  return (doc.body.textContent || '').replace(/\s+/g, ' ').trim();
};
