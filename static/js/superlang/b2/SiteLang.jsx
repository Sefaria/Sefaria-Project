// headerLang / mobileHeaderLang: the plain words "English | עברית" where the globe was.
// The current language is marked; choosing the other opens a small confirm card written in both languages.
import React, { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import Sefaria from '../../sefaria/sefaria';
import { useDismiss } from './util';
import { Logo } from './icons';

const LANG = {
  english: {
    code: 'en',
    dir: 'ltr',
    word: 'English',
    // Shown in this language when it is the one on offer.
    title: 'Sefaria in English',
    desc: 'sefaria.org — menus, buttons and pages in English, reading left to right.',
    note: 'Texts keep the languages you chose for them. Those are set on each text, at the top of its columns.',
    go: 'Switch to English',
    // Shown in this language when it is the current one.
    lead: 'Switching the site to Hebrew',
    stay: 'Stay in English',
    mini: { name: 'Sefaria Library', links: ['Texts', 'Topics', 'Donate'] },
  },
  hebrew: {
    code: 'he',
    dir: 'rtl',
    word: 'עברית',
    title: 'ספריא בעברית',
    desc: 'sefaria.org.il — תפריטים, כפתורים ודפים בעברית, מימין לשמאל.',
    note: 'הטקסטים שומרים על השפות שבחרתם עבורם. אותן קובעים בכל טקסט, בראש העמודות שלו.',
    go: 'מעבר לעברית',
    lead: 'מעבר לממשק באנגלית',
    stay: 'להישאר בעברית',
    mini: { name: 'ספריא', links: ['מקורות', 'נושאים', 'תרומה'] },
  },
};

const switchHref = (lang) => {
  const path = typeof window === 'undefined' ? '/' : Sefaria.util.currentPath();
  return `/interface/${lang}?next=${encodeURIComponent(path)}`;
};

const SwitchCard = ({ id, current, other, onStay, primaryRef }) => {
  const cur = LANG[current];
  const off = LANG[other];
  const go = (e) => {
    e.preventDefault();
    window.location.href = switchHref(other);
  };
  return (
    <section id={id} className="sl-b2-switchCard" role="dialog" aria-labelledby={`${id}-title`} dir={cur.dir}>
      <span className="sl-b2-switchCard-arrow" aria-hidden="true" />
      <p className="sl-b2-switchCard-lead" lang={cur.code}>
        {cur.lead}
      </p>
      <div className="sl-b2-switchCard-body" lang={off.code} dir={off.dir}>
        <h2 id={`${id}-title`}>{off.title}</h2>
        <p className="sl-b2-switchCard-desc">{off.desc}</p>
        <div className="sl-b2-mini" aria-hidden="true">
          <Logo size={9} />
          <span className="sl-b2-mini-name">{off.mini.name}</span>
          {off.mini.links.map((l) => (
            <span key={l} className="sl-b2-mini-link">
              {l}
            </span>
          ))}
          <span className="sl-b2-mini-fill" />
          <span className="sl-b2-mini-pill sl-b2-mini-pill-a" />
          <span className="sl-b2-mini-pill sl-b2-mini-pill-b" />
          <span className="sl-b2-mini-lang">{off.word}</span>
        </div>
        <p className="sl-b2-switchCard-note">{off.note}</p>
        <div className="sl-b2-switchCard-actions">
          <a ref={primaryRef} className="sl-b2-btnPrimary" href={switchHref(other)} hrefLang={off.code} onClick={go}>
            {off.go}
          </a>
          <button type="button" className="sl-b2-btnQuiet" lang={cur.code} dir={cur.dir} onClick={onStay}>
            {cur.stay}
          </button>
        </div>
      </div>
    </section>
  );
};

const SiteLang = ({ interfaceLang, mobile }) => {
  const current = (Sefaria.interfaceLang || interfaceLang) === 'hebrew' ? 'hebrew' : 'english';
  const other = current === 'hebrew' ? 'english' : 'hebrew';
  const [open, setOpen] = useState(false);
  const boxRef = useRef(null);
  const triggerRef = useRef(null);
  const primaryRef = useRef(null);
  const id = mobile ? 'sl-b2-switchCard-m' : 'sl-b2-switchCard';
  useDismiss(open, () => setOpen(false), boxRef, triggerRef);
  useEffect(() => {
    if (open) {
      primaryRef.current?.focus();
    }
  }, [open]);
  const stay = () => {
    setOpen(false);
    triggerRef.current?.focus();
  };
  return (
    // languageToggle: the header forces display:flex on every descendant except these.
    <div className={`sl-b2-siteLang languageToggle${mobile ? ' sl-b2-siteLang-mobile' : ''}`} ref={boxRef}>
      <nav aria-label={current === 'hebrew' ? 'שפת האתר' : 'Site language'} className="sl-b2-siteLang-nav">
        <span className="sl-b2-siteLang-current" aria-current="true" lang={LANG[current].code}>
          {LANG[current].word}
        </span>
        <span className="sl-b2-siteLang-sep" aria-hidden="true" />
        <button
          ref={triggerRef}
          type="button"
          className="sl-b2-siteLang-other"
          lang={LANG[other].code}
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-controls={open ? id : undefined}
          onClick={() => setOpen(!open)}
        >
          {LANG[other].word}
        </button>
      </nav>
      {open && <SwitchCard id={id} current={current} other={other} onStay={stay} primaryRef={primaryRef} />}
    </div>
  );
};
SiteLang.propTypes = {
  interfaceLang: PropTypes.string,
  mobile: PropTypes.bool,
};

export const HeaderLang = (props) => <SiteLang interfaceLang={props.interfaceLang} />;
HeaderLang.propTypes = { interfaceLang: PropTypes.string };

export const MobileHeaderLang = (props) => <SiteLang interfaceLang={props.interfaceLang} mobile />;
MobileHeaderLang.propTypes = { interfaceLang: PropTypes.string };
