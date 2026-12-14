import React from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../../sefaria/sefaria';
import Glyph from './Glyph';
import Popover, { CardChoice, Check, DialogHead } from './Popover';
import { L, cellsFor, describeText, interfaceHref, summarizeText } from './common';

const SITES = [
  { lang: 'english', mark: 'A', name: 'English', domain: 'sefaria.org', hreflang: 'en' },
  { lang: 'hebrew', mark: 'א', name: 'עברית', domain: 'sefaria.org.il', hreflang: 'he' },
];

export const SitePill = ({ size = 'md' }) => (
  <Glyph
    register="site"
    en={Sefaria.interfaceLang !== 'hebrew'}
    he={Sefaria.interfaceLang === 'hebrew'}
    split="heRight"
    size={size}
  />
);
SitePill.propTypes = { size: PropTypes.string };

const siteLabel = () =>
  L(
    `Site language: ${Sefaria.interfaceLang === 'hebrew' ? 'Hebrew' : 'English'}`,
    `שפת האתר: ${Sefaria.interfaceLang === 'hebrew' ? 'עברית' : 'אנגלית'}`
  );

// Languages a translation preference can name, English first, then by name.
const translationLanguages = () =>
  Object.entries(Sefaria.ISOMap || {})
    .filter(([, v]) => v.showTranslations)
    .map(([code, v]) => ({ code, name: v.nativeName || v.name, en: v.name }))
    .sort((a, b) => (a.code === 'en' ? -1 : b.code === 'en' ? 1 : a.en.localeCompare(b.en)));

const goToSite = (e, lang) => {
  e.preventDefault();
  if (lang === Sefaria.interfaceLang) return;
  window.location.href = interfaceHref(lang);
};

// The first panel's text state, as the header line shows it.
function pageTextLine(firstPanel, defaultPanelSettings) {
  const settings = firstPanel?.settings || {};
  if (firstPanel && !firstPanel.menuOpen && ['Text', 'TextAndConnections'].includes(firstPanel.mode)) {
    const layout = settings.biLayout || 'stacked';
    return {
      label: L('This text:', 'טקסט זה:'),
      language: settings.language,
      split: settings.language === 'bilingual' ? layout : 'heRight',
      target: '.sl-b1-tileBtn--reader',
      link: L('Text display options', 'אפשרויות תצוגת הטקסט'),
      desc: describeText(settings.language, layout),
    };
  }
  if (firstPanel?.menuOpen === 'book toc' && Sefaria.interfaceLang !== 'hebrew') {
    return {
      label: L('This book:', 'ספר זה:'),
      language: settings.language,
      split: 'heRight',
      target: '.sl-b1-tileBtn--book',
      link: L('Book language options', 'אפשרויות שפת הספר'),
    };
  }
  const language = defaultPanelSettings?.language || settings.language || 'bilingual';
  return {
    label: L('Texts open as:', 'טקסטים נפתחים כ:'),
    language,
    split: language === 'bilingual' ? defaultPanelSettings?.biLayout || 'stacked' : 'heRight',
  };
}

/** Site language: two site cards, the translation-language preference, and this page's text setting. */
export const SitePanel = ({
  titleId,
  close,
  onBack,
  showClose,
  firstPanel,
  defaultPanelSettings,
  translationLanguagePreference,
  setTranslationLanguagePreference,
}) => {
  const line = pageTextLine(firstPanel, defaultPanelSettings);
  const openTarget = () => {
    if (onBack) {
      onBack();
      return;
    }
    close(false);
    setTimeout(() => {
      const btn = document.querySelector(`.readerPanel ${line.target}, ${line.target}`);
      if (btn) btn.click();
    }, 0);
  };
  const languages = translationLanguages();
  const prefId = `${titleId}-pref`;
  return (
    <>
      <DialogHead
        titleId={titleId}
        title={L('Site language', 'שפת האתר')}
        subtitle={L('Menus, buttons and page direction', 'תפריטים, כפתורים וכיוון הדף')}
        glyph={onBack ? null : <SitePill />}
        close={showClose ? () => close(true) : null}
        onBack={onBack}
      />
      <div className="sl-b1-siteCards">
        {SITES.map((s) => {
          const current = Sefaria.interfaceLang === s.lang;
          return (
            <a
              key={s.lang}
              href={interfaceHref(s.lang)}
              hrefLang={s.hreflang}
              aria-current={current ? 'true' : undefined}
              className={classNames('sl-b1-siteCard', { 'is-current': current })}
              onClick={(e) => goToSite(e, s.lang)}
            >
              {current ? <Check className="sl-b1-cardCheck" /> : null}
              <span className={`sl-b1-siteMark sl-b1-siteMark--${s.hreflang}`} aria-hidden="true">
                {s.mark}
              </span>
              <span className="sl-b1-siteName" lang={s.hreflang}>
                {s.name}
              </span>
              <span className="sl-b1-siteDomain" dir="ltr">
                {s.domain}
              </span>
            </a>
          );
        })}
      </div>
      <div className="sl-b1-section">
        <label htmlFor={prefId} className="sl-b1-fieldLabel">
          {L('Preferred translation language', 'שפת תרגום מועדפת')}
        </label>
        <div className="sl-b1-prefRow">
          <select
            id={prefId}
            className="sl-b1-select"
            value={translationLanguagePreference || ''}
            onChange={(e) => setTranslationLanguagePreference(e.target.value || null)}
          >
            <option value="">{L('No preference', 'ללא העדפה')}</option>
            {languages.map((l) => (
              <option key={l.code} value={l.code}>
                {l.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="sl-b1-textBtn"
            disabled={!translationLanguagePreference}
            onClick={() => setTranslationLanguagePreference(null)}
          >
            {L('Reset', 'איפוס')}
          </button>
        </div>
      </div>
      <div className="sl-b1-section sl-b1-pageLine">
        <Glyph register="text" {...cellsFor(line.language)} split={line.split} size="md" />
        <div className="sl-b1-pageLineText">
          <div className="sl-b1-pageLineState">
            {line.label} {summarizeText(line.language)}
          </div>
          {line.target ? (
            <button type="button" className="sl-b1-linkBtn" onClick={openTarget}>
              {line.link}
            </button>
          ) : null}
        </div>
      </div>
    </>
  );
};
SitePanel.propTypes = {
  titleId: PropTypes.string.isRequired,
  close: PropTypes.func.isRequired,
  onBack: PropTypes.func,
  showClose: PropTypes.bool,
  firstPanel: PropTypes.object,
  defaultPanelSettings: PropTypes.object,
  translationLanguagePreference: PropTypes.string,
  setTranslationLanguagePreference: PropTypes.func.isRequired,
};

/** headerLang: the site pill where the globe was, for everyone. */
export const HeaderLang = (props) => (
  <Popover
    fixed
    buttonLabel={siteLabel()}
    buttonClassName="sl-b1-tileBtn--site"
    buttonContent={<SitePill />}
    panelClassName="sl-b1-panel--site"
  >
    {({ close, titleId }) => <SitePanel {...props} close={close} titleId={titleId} />}
  </Popover>
);

/** mobileHeaderLang: the site pill (bottom sheet), plus the library's text-language tile where today has its toggle. */
export const MobileHeaderLang = (props) => {
  const language = props.firstPanel?.settings?.language === 'hebrew' ? 'hebrew' : 'english';
  const pick = (value) => {
    if (value !== language) props.toggleLanguage();
  };
  return (
    <div className="sl-b1-mobileHeaderLang">
      {props.hasLanguageToggle ? (
        <Popover
          sheet
          buttonLabel={L(
            `Text titles: ${language === 'hebrew' ? 'Hebrew' : 'English'}`,
            `שמות הטקסטים: ${language === 'hebrew' ? 'עברית' : 'אנגלית'}`
          )}
          buttonClassName="sl-b1-tileBtn--text"
          buttonContent={<Glyph register="text" {...cellsFor(language)} split="heRight" size="sm" />}
        >
          {({ close, titleId }) => (
            <>
              <DialogHead
                titleId={titleId}
                title={L('Text titles', 'שמות הטקסטים')}
                subtitle={L('Titles and descriptions in the library', 'כותרות ותיאורים בספרייה')}
                close={() => close(true)}
              />
              <CardChoice
                value={language}
                onChange={(v) => {
                  pick(v);
                  close(true);
                }}
                options={[
                  {
                    value: 'english',
                    label: 'English',
                    lang: 'en',
                    art: <Glyph register="text" en he={false} size="lg" />,
                  },
                  {
                    value: 'hebrew',
                    label: 'עברית',
                    lang: 'he',
                    art: <Glyph register="text" en={false} he size="lg" />,
                  },
                ]}
              />
            </>
          )}
        </Popover>
      ) : null}
      <Popover
        sheet
        buttonLabel={siteLabel()}
        buttonClassName="sl-b1-tileBtn--site"
        buttonContent={<SitePill />}
        panelClassName="sl-b1-panel--site"
      >
        {({ close, titleId }) => <SitePanel {...props} close={close} titleId={titleId} showClose />}
      </Popover>
    </div>
  );
};
MobileHeaderLang.propTypes = {
  firstPanel: PropTypes.object,
  hasLanguageToggle: PropTypes.bool,
  toggleLanguage: PropTypes.func,
};
