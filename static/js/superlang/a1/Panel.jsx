// The one "Language & display" panel: docked beside the page on desktop (pushing it over), a bottom sheet on phones.
// Same skeleton everywhere: a white section scoped to where you are, then the grey site-language band.
import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import PropTypes from 'prop-types';
import Sefaria from '../../sefaria/sefaria';
import { app } from '../app';
import { closePanel, getContexts, getState, refresh, resolveScope, setPage, useA1, useIsHost } from './store';
import { BackIcon, CloseIcon, GlobeIcon, Mark } from './controls';
import { AllTextsSection, BookSection, TextSection, bookTranslation, textTitle, textTranslation } from './Sections';
import { VersionPicker, previewLabel, useTranslationsWithText } from './Translations';
import { heUI, setTranslationPreferenceFor, t } from './util';

const PANEL_ID = 'sl-a1-panel';
const TITLE_ID = 'sl-a1-panel-title';

const isPhone = () => Sefaria.getBreakpoint() === Sefaria.breakpoints.MOBILE;

/* ---------- Site language: always the bottom band ---------- */

const SITES = [
  { lang: 'english', name: 'English', domain: 'sefaria.org', htmlLang: 'en' },
  { lang: 'hebrew', name: 'עברית', domain: 'sefaria.org.il', htmlLang: 'he' },
];

const SiteBand = () => {
  const here = Sefaria.interfaceLang;
  const sites = heUI() ? [...SITES].reverse() : SITES;
  const next = () => window.location.pathname + window.location.search + window.location.hash;
  return (
    <div className="sl-a1-site">
      <div className="sl-a1-siteHead">
        <GlobeIcon />
        <div>
          <div id="sl-a1-site-label" className="sl-a1-siteTitle">
            {t('Site language', 'שפת האתר')}
          </div>
          <div className="sl-a1-siteSub">{t('Menus, buttons and pages', 'תפריטים, כפתורים ודפי האתר')}</div>
        </div>
      </div>
      <ul className="sl-a1-siteCards" aria-labelledby="sl-a1-site-label">
        {sites.map((s) => {
          const current = s.lang === here;
          return (
            <li key={s.lang}>
              <a
                href={`/interface/${s.lang}?next=${encodeURIComponent(next())}`}
                lang={s.htmlLang}
                aria-current={current ? 'true' : undefined}
                className={`sl-a1-siteCard ${current ? 'sl-a1-siteCardOn' : ''}`}
                onClick={(e) => current && e.preventDefault()}
              >
                <span className="sl-a1-radio" aria-hidden="true" />
                <span>
                  <span className="sl-a1-siteName">{s.name}</span>
                  <span className="sl-a1-siteDomain" dir="ltr">
                    {s.domain}
                  </span>
                </span>
              </a>
            </li>
          );
        })}
      </ul>
    </div>
  );
};

/* ---------- Version choice ---------- */

const hasSidebar = (n) =>
  !!document
    .getElementById(`panel-${n + 1}`)
    ?.closest('.readerPanelBox')
    ?.classList.contains('sidebar');

// Switch the reader panel to version `v` (a translation, so the 'en' slot).
const selectInReader = (text, v) => {
  const n = text.panelPosition || 0;
  const choose = () => app.selectVersion(n, v.versionTitle, 'en', v.languageFamilyName);
  setTranslationPreferenceFor(text.currentRef, v.versionTitle);
  if (!text.multiPanel || hasSidebar(n)) {
    choose();
  } else {
    // ReaderApp.selectVersion expects a sidebar beside a desktop text panel (it updates both).
    // Open Resources › Translations first, then choose once that panel exists.
    text.openTranslations();
    setTimeout(choose, 0);
  }
};

/* ---------- Pages ---------- */

const TranslationsPage = ({ scope, loaded }) => {
  const pref = getContexts().header?.translationLanguagePreference ?? app.getTranslationLanguagePreference();
  const setPref = (lang) => app.setTranslationLanguagePreference(lang);
  let current = null;
  let onSelect = () => {};
  let eyebrow = '';
  if (scope.kind === 'text') {
    const tr = textTranslation(scope.ctx.data);
    current = tr ? { versionTitle: tr.version.versionTitle, lang: tr.lang } : null;
    onSelect = (v) => selectInReader(scope.ctx, v);
    eyebrow = t('This text', 'טקסט זה');
  } else if (scope.kind === 'book') {
    const tr = bookTranslation(scope.ctx.title, loaded?.byLang, pref);
    current = tr ? { versionTitle: tr.version.versionTitle, lang: tr.lang } : null;
    onSelect = (v) => {
      setTranslationPreferenceFor(scope.ctx.title, v.versionTitle);
      refresh();
    };
    eyebrow = t('This book', 'ספר זה');
  }
  const label = previewLabel(loaded);
  return (
    <VersionPicker
      byLang={loaded?.byLang}
      current={current}
      eyebrow={label ? `${eyebrow} · ${t('Previewing', 'תצוגה מקדימה:')} ${label}` : eyebrow}
      onSelect={onSelect}
      preference={pref}
      setPreference={setPref}
      idPrefix="sl-a1-panel"
    />
  );
};
TranslationsPage.propTypes = { scope: PropTypes.object.isRequired, loaded: PropTypes.object };

const scopeHeading = (scope) => {
  if (scope.kind === 'text') {
    return { eyebrow: t('This text', 'טקסט זה'), title: textTitle(scope.ctx) };
  }
  if (scope.kind === 'book') {
    return { eyebrow: t('This book', 'ספר זה'), title: heUI() ? scope.ctx.heTitle : scope.ctx.title };
  }
  return { eyebrow: t('All texts', 'כל הטקסטים'), title: t('Reading defaults', 'ברירות מחדל לקריאה') };
};

const Panel = () => {
  const s = useA1(true);
  const scope = resolveScope();
  const ctxs = getContexts();
  const sheet = isPhone();
  const root = useRef(null);
  const [top, setTop] = useState(60);

  // Translations come from the text on screen, or the book's first section.
  const transRef =
    scope.kind === 'text'
      ? scope.ctx.currentRef
      : scope.kind === 'book'
        ? scope.ctx.indexDetails?.firstSectionRef
        : null;
  const wantTranslations = scope.kind === 'book' || s.page === 'translations';
  const loaded = useTranslationsWithText(transRef, wantTranslations && !!transRef);

  // Docked: push the page over (#main gets a margin in CSS) and let the reader re-measure its panels.
  useEffect(() => {
    if (sheet) {
      return undefined;
    }
    const measure = () => {
      const header = document.querySelector('.header .headerInner');
      setTop(header ? Math.max(0, Math.round(header.getBoundingClientRect().bottom)) : 0);
    };
    measure();
    document.body.classList.add('sl-a1-docked');
    window.dispatchEvent(new Event('resize'));
    window.addEventListener('resize', measure);
    return () => {
      window.removeEventListener('resize', measure);
      document.body.classList.remove('sl-a1-docked');
      window.dispatchEvent(new Event('resize'));
    };
  }, [sheet]);

  // Focus moves into the panel when it opens and when its page changes.
  useEffect(() => {
    root.current?.querySelector('[data-sl-a1-focus]')?.focus();
  }, [s.page, sheet]);

  // A scope that went away (e.g. the text closed) drops back to the page's own scope.
  useEffect(() => {
    if (s.page === 'translations' && scope.kind === 'all') {
      setPage('main');
    }
  });

  const onKeyDown = (e) => {
    e.stopPropagation(); // keep keys away from the reader panel underneath (Escape there closes the text)
    if (e.key === 'Escape') {
      e.preventDefault();
      closePanel();
      return;
    }
    if (sheet && e.key === 'Tab') {
      const items = [...root.current.querySelectorAll('button:not([disabled]), a[href], input, select')].filter(
        (el) => el.offsetParent !== null
      );
      const first = items[0];
      const last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  };

  const heading = scopeHeading(scope);
  const onSub = s.page === 'translations' && scope.kind !== 'all';
  const closeButton = (
    <button
      type="button"
      className="sl-a1-iconBtn"
      aria-label={t('Close language and display', 'סגירת שפה ותצוגה')}
      onClick={closePanel}
      data-sl-a1-focus={sheet && !onSub ? true : undefined}
    >
      <CloseIcon />
    </button>
  );

  let head;
  if (onSub) {
    head = (
      <div className="sl-a1-head">
        <button
          type="button"
          className="sl-a1-iconBtn"
          aria-label={t(`Back to ${heading.title} settings`, `חזרה להגדרות ${heading.title}`)}
          onClick={() => setPage('main')}
          data-sl-a1-focus
        >
          <BackIcon />
        </button>
        <h2 id={TITLE_ID} className="sl-a1-headTitle">
          {t('Translation', 'תרגום')}
        </h2>
        {closeButton}
      </div>
    );
  } else if (sheet) {
    head = (
      <div className="sl-a1-head sl-a1-headSheet">
        <div className="sl-a1-headScope">
          <div className="sl-a1-eyebrow">{heading.eyebrow}</div>
          <h2 id={TITLE_ID} className="sl-a1-sheetTitle">
            {heading.title}
          </h2>
        </div>
        {closeButton}
      </div>
    );
  } else {
    head = (
      <div className="sl-a1-head">
        <Mark className="sl-a1-headMark" />
        <h2 id={TITLE_ID} className="sl-a1-headTitle" tabIndex={-1} data-sl-a1-focus>
          {t('Language & display', 'שפה ותצוגה')}
        </h2>
        {closeButton}
      </div>
    );
  }

  const openTranslations = () => setPage('translations');
  let body;
  if (onSub) {
    body = <TranslationsPage scope={scope} loaded={loaded} />;
  } else if (scope.kind === 'text') {
    body = <TextSection text={scope.ctx} openTranslations={openTranslations} />;
  } else if (scope.kind === 'book') {
    body = <BookSection book={scope.ctx} loaded={loaded} openTranslations={openTranslations} />;
  } else {
    body = <AllTextsSection header={ctxs.header} />;
  }

  const classes = `sl-a1-panel ${sheet ? 'sl-a1-sheet' : 'sl-a1-dock'} ${onSub ? 'sl-a1-onSub' : ''} ${
    sheet && !onSub ? 'sl-a1-sheetMain' : ''
  }`;
  const inner = (
    <>
      {sheet ? <div className="sl-a1-grip" aria-hidden="true" /> : null}
      {head}
      <div className={`sl-a1-body ${onSub ? 'sl-a1-bodySub' : ''}`}>{body}</div>
      <SiteBand />
    </>
  );
  const common = {
    ref: root,
    id: PANEL_ID,
    className: classes,
    dir: heUI() ? 'rtl' : 'ltr',
    lang: heUI() ? 'he' : 'en',
    'aria-labelledby': TITLE_ID,
    onKeyDown,
    onClick: (e) => e.stopPropagation(),
  };
  if (sheet) {
    return (
      <div className="sl-a1-sheetWrap" onClick={(e) => e.stopPropagation()}>
        <div className="sl-a1-scrim" aria-hidden="true" onClick={closePanel} />
        <section role="dialog" aria-modal="true" {...common}>
          {inner}
        </section>
      </div>
    );
  }
  return (
    <aside {...common} style={{ top }}>
      {inner}
    </aside>
  );
};

// Renders the panel into <body> if this slot is the chosen host and the panel is open.
export const PanelHost = ({ priority }) => {
  const isHost = useIsHost(priority);
  if (!isHost || !getState().open || typeof document === 'undefined') {
    return null;
  }
  return createPortal(<Panel />, document.body);
};
PanelHost.propTypes = { priority: PropTypes.number.isRequired };
