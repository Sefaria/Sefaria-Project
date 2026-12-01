import React, { useState } from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';
import {
  NUSACH_KEYS,
  defaultNusach,
  isNusach,
  nusachLoginPath,
  setNusach,
  siddurUrl,
  starterLinks,
} from './sefaria/siddur';

const SIDDUR_CATEGORIES = ['Liturgy', 'Siddur'];

const siddurBooks = (items = Sefaria.tocItemsByCategories(SIDDUR_CATEGORIES)) =>
  // Every book in Liturgy › Siddur, including any under subcategories, in TOC order.
  items.flatMap((item) => (item.contents ? siddurBooks(item.contents) : item.title ? [item] : []));

const SiddurPage = ({ onAuthNavigate }) => {
  const [savedNusach, setSavedNusach] = useState(isNusach(Sefaria.siddurNusach) ? Sefaria.siddurNusach : null);
  // With no nusach known the country default is shown as selected, but not saved.
  const nusach = savedNusach || defaultNusach();

  const choose = (key) => {
    setNusach(key);
    setSavedNusach(key);
  };

  const login = (e) => {
    // Through ReaderApp's auth page, with `next` running through the save-on-login view. Stop the
    // click here: the generic link handler would call openURL and replace `next` with this page.
    e.preventDefault();
    e.stopPropagation();
    onAuthNavigate && onAuthNavigate(nusachLoginPath('/login', nusach, '/siddur'), 'siddur_home');
  };

  return (
    <div className="readerNavMenu siddurPage sans-serif" key="0">
      <div className="content">
        <div className="contentInner">
          <h1 className="styledH1">
            <InterfaceText>siddur.title</InterfaceText>
          </h1>

          <section className="siddurNusachChoice">
            <h2>
              <InterfaceText>siddur.your_nusach</InterfaceText>
            </h2>
            <div className="siddurNusachOptions" role="radiogroup">
              {NUSACH_KEYS.map((key) => (
                <button
                  key={key}
                  type="button"
                  role="radio"
                  aria-checked={key === nusach}
                  className={classNames('siddurNusachOption', { selected: key === nusach })}
                  onClick={() => choose(key)}
                  data-anl-event="nusach_picked:click"
                  data-anl-text={key}
                  data-anl-feature_name="siddur_home"
                >
                  <InterfaceText>{`siddur.nusach.${key}`}</InterfaceText>
                </button>
              ))}
            </div>
          </section>

          <section className="siddurStarterLinks">
            {starterLinks(nusach).map((link) => (
              <a
                key={link.key}
                className="siddurStarterLink"
                href={siddurUrl(link.ref, nusach)}
                data-anl-event="starter_link_opened:click"
                data-anl-text={link.key}
                data-anl-feature_name="siddur_home"
              >
                <InterfaceText>{`siddur.link.${link.key}`}</InterfaceText>
              </a>
            ))}
          </section>

          {!Sefaria._uid ? (
            <p className="siddurLoginLine" data-signup-source="siddur_home">
              <a href={nusachLoginPath('/login', nusach, '/siddur')} onClick={login}>
                <InterfaceText>siddur.log_in_to_keep_nusach</InterfaceText>
              </a>
            </p>
          ) : null}

          <section className="siddurAllBooks">
            <h2>
              <InterfaceText>siddur.all_siddurim</InterfaceText>
            </h2>
            <ul>
              {siddurBooks().map((book) => (
                <li key={book.title}>
                  <a href={'/' + Sefaria.normRef(book.title)}>
                    <InterfaceText text={{ en: book.title, he: book.heTitle }} />
                  </a>
                </li>
              ))}
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
};
SiddurPage.propTypes = {
  onAuthNavigate: PropTypes.func, // ReaderApp.handleAuthNavigate
};

export { siddurBooks };
export default SiddurPage;
