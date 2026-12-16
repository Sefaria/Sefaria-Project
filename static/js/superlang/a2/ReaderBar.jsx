// readerBar: the language bar under the reader's title. Replaces the "Want to change the translation?" banner
// and the "A" menu (readerDisplay renders nothing). Every chip says its current setting and changes one thing.
// Desktop: Show, Translation | Layout, Text size, Vowels, Cantillation, Aliyot (Punctuation on Talmud).
// Narrow pane: layout, size and aliyot fold into "Aa". Phone: three pills; Translation opens a bottom sheet.
// The bar does not hide on scroll: it is now the only home of these settings, and it is one 50px row.
import React, { useContext, useEffect, useLayoutEffect, useRef, useState } from 'react';
import Sefaria from '../../sefaria/sefaria';
import { ReaderPanelContext } from '../../context';
import { a2, useA2 } from './state';
import { makeModel } from './model';
import { AaChip, LayoutSeg, ShowChip, SizeButtons, Toggles, TranslationChip } from './chips';
import { TranslationSheet } from './Translations';
import { cx, t, uiDir } from './ui';

// Today's banner chooser also asks visitors to set a translation language; keep that one question.
const prefSuggestionPending = () => {
  try {
    return (
      !!Sefaria.translation_language_preference_suggestion &&
      !/(?:^|;\s*)translation_language_preference_suggested=/.test(document.cookie)
    );
  } catch (e) {
    return false;
  }
};

export const ReaderDisplay = () => null;

export function ReaderBar(props) {
  const ctx = useContext(ReaderPanelContext);
  const { settings, setOption, data, multiPanel } = props;
  const shared = useA2();
  const phone = !multiPanel;
  const [sheet, setSheet] = useState(false);
  const [askPref] = useState(prefSuggestionPending);
  const [folded, setFolded] = useState(false);
  const outerRef = useRef(null);
  const innerRef = useRef(null);
  const need = useRef(0);
  const foldedRef = useRef(folded);
  foldedRef.current = folded;

  // Remember what the reader shows, so the book page's reading chips start from it.
  useEffect(() => {
    if (settings?.language) {
      a2.readingLang = settings.language;
    }
  }, [settings?.language]);

  const m = makeModel({
    surface: 'reader',
    language: settings.language,
    setLanguage: (l) => setOption('language', l),
    settings,
    setOption,
    versions: data?.available_versions || [],
    srcTitle: data?.heVersionTitle,
    trTitle: data?.versionTitle || props.currVersions?.en?.versionTitle,
    category: data?.primary_category || props.currentCategory,
    book: data?.book || props.currentBook,
    width: ctx.width,
    panelMode: ctx.panelMode,
    data,
    layout: ctx.layout,
  });

  // Fold when the full bar does not fit; unfold once the pane is as wide as the full bar was.
  const check = () => {
    const outer = outerRef.current;
    const inner = innerRef.current;
    if (!outer || !inner) {
      return;
    }
    const avail = outer.clientWidth - 24;
    if (!foldedRef.current) {
      need.current = inner.scrollWidth;
      if (need.current > avail) {
        setFolded(true);
      }
    } else if (avail >= need.current) {
      setFolded(false);
    }
  };
  useLayoutEffect(() => {
    if (!phone) {
      check();
    }
  });
  useEffect(() => {
    if (phone || typeof ResizeObserver === 'undefined' || !outerRef.current) {
      return undefined;
    }
    const ro = new ResizeObserver(() => check());
    ro.observe(outerRef.current);
    return () => ro.disconnect();
  }, [phone]);

  const title = Sefaria.interfaceLang === 'hebrew' ? data?.heRef || props.currentRef : data?.ref || props.currentRef;
  const translationsOpen = phone ? sheet : shared.translationsOpen > 0;
  const previewRef =
    data && data.textDepth >= 2 && !data.isSpanning && data.sectionRef ? `${data.sectionRef}:1` : props.currentRef;

  return (
    <>
      {askPref ? props.fallback : null}
      <div
        ref={outerRef}
        role="toolbar"
        aria-label={t(`Language and display for ${title}`, `שפה ותצוגה של ${title}`)}
        dir={uiDir()}
        className={cx('sl-a2-bar', 'sl-a2-readerbar', phone && 'sl-a2-phonebar', folded && 'sl-a2-folded')}
      >
        <div className="sl-a2-barinner" ref={innerRef}>
          <ShowChip m={m} short={phone} pill={phone} />
          {m.hasTranslation ? (
            <TranslationChip
              m={m}
              pill={phone}
              open={translationsOpen}
              aria-haspopup={phone ? 'dialog' : undefined}
              aria-expanded={translationsOpen}
              onClick={(e) => {
                e.stopPropagation();
                if (phone) {
                  setSheet(true);
                } else {
                  props.openTranslations();
                }
              }}
            />
          ) : null}
          {phone ? (
            <AaChip m={m} pill items={['layout', 'size', 'vowels', 'cantillation', 'aliyot', 'punctuation']} />
          ) : (
            <>
              <span className="sl-a2-div" aria-hidden="true" />
              {folded ? null : <LayoutSeg m={m} />}
              {folded ? null : <SizeButtons m={m} />}
              <Toggles m={m} only={folded ? ['vowels', 'cantillation', 'punctuation'] : null} />
              {folded ? <AaChip m={m} items={['layout', 'size', 'aliyot']} /> : null}
            </>
          )}
        </div>
      </div>
      {sheet ? (
        <TranslationSheet
          m={m}
          previewRef={previewRef}
          currentRef={props.currentRef}
          panelPosition={ctx.panelPosition || 0}
          onClose={() => setSheet(false)}
        />
      ) : null}
    </>
  );
}
