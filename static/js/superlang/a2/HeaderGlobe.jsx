// headerLang: the globe shows the site language ("English ▾" / "עברית ▾") and only switches the site.
// Shown to everyone (today it is logged-out only). The preferred translation language moved to the
// Translations sidebar; text languages live in the bar under each text's title.
import React from 'react';
import Sefaria from '../../sefaria/sefaria';
import { AlefA, Chevron, GlobeIcon, PopChip, RadioList, t } from './ui';

const SITES = [
  { value: 'english', title: 'English', domain: 'sefaria.org', lang: 'en' },
  { value: 'hebrew', title: 'עברית', domain: 'sefaria.org.il', lang: 'he' },
];

export const goToSiteLanguage = (lang) => {
  if (lang === Sefaria.interfaceLang) {
    return;
  }
  const next = Sefaria.util.currentPath();
  window.location.href = `/interface/${lang}?next=${encodeURIComponent(next)}`;
};

export function SiteLanguageMenu({ onDone }) {
  const current = Sefaria.interfaceLang;
  return (
    <div className="sl-a2-sitemenu">
      <div className="sl-a2-panelhead">
        <div id="sl-a2-site-label" className="sl-a2-paneltitle">
          {t('Site language', 'שפת האתר')}
        </div>
        <div className="sl-a2-panelsub">
          {t('Menus, buttons and pages on Sefaria', 'תפריטים, כפתורים ודפים בספריא')}
        </div>
      </div>
      <RadioList
        labelledBy="sl-a2-site-label"
        value={current}
        onChange={(lang) => {
          onDone?.();
          goToSiteLanguage(lang);
        }}
        options={SITES.map((s) => ({
          value: s.value,
          title: s.title,
          lang: s.lang,
          aside: (
            <span dir="ltr" lang="en">
              {s.domain}
            </span>
          ),
        }))}
      />
      <div className="sl-a2-panelnote">
        <AlefA size={11} />
        <span>
          {t(
            'Text and translation languages are set on each text, in the bar under its title.',
            'שפת המקור והתרגום נקבעות בכל טקסט, בסרגל שמתחת לכותרת שלו.'
          )}
        </span>
      </div>
    </div>
  );
}

export default function HeaderGlobe({ fallback }) {
  if (!Sefaria._siteSettings.TORAH_SPECIFIC) {
    return fallback;
  }
  const site = SITES.find((s) => s.value === Sefaria.interfaceLang) || SITES[0];
  return (
    <PopChip
      className="sl-a2-globe"
      align="end"
      panelLabel={t('Site language', 'שפת האתר')}
      renderChip={({ open, ...p }) => (
        <button
          type="button"
          className={`sl-a2-globebtn${open ? ' sl-a2-on' : ''}`}
          aria-label={`${t('Site language', 'שפת האתר')}: ${site.title}`}
          {...p}
        >
          <GlobeIcon />
          <span lang={site.lang}>{site.title}</span>
          <Chevron up={open} />
        </button>
      )}
    >
      {(close) => <SiteLanguageMenu onDone={close} />}
    </PopChip>
  );
}
