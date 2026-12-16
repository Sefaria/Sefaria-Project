// readerDisplay: what stays in the reader header (text size, Aliyot).
// readerBar: the running heads, one per text column, laid over the columns they name.
import React, { useContext, useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { ReaderPanelContext } from '../../context';
import {
  findVersion,
  hasAliyot,
  hasText,
  isHebrewUI,
  marksIn,
  nativeName,
  t,
  translationCode,
  uiDir,
  uiName,
  useDismiss,
  versionName,
} from './util';
import { Check, Chevron, EyeOff, Paragraph, Plus, Segments, SideBySide, Stack, Swap } from './icons';

/* ---------- readerDisplay ---------- */

const SizeButtons = ({ setOption }) => (
  <>
    <button
      type="button"
      className="sl-b2-size sl-b2-size-down"
      aria-label={t('Smaller text', 'הקטנת הטקסט')}
      onClick={() => setOption('fontSize', 'smaller')}
    >
      A
    </button>
    <button
      type="button"
      className="sl-b2-size sl-b2-size-up"
      aria-label={t('Larger text', 'הגדלת הטקסט')}
      onClick={() => setOption('fontSize', 'larger')}
    >
      A
    </button>
  </>
);

const AliyotButton = ({ settings, setOption }) => {
  const on = settings.aliyotTorah === 'aliyotOn';
  return (
    <button
      type="button"
      className="sl-b2-pill"
      aria-pressed={on}
      onClick={() => setOption('aliyotTorah', on ? 'aliyotOff' : 'aliyotOn')}
    >
      {t('Aliyot', 'עליות')}
    </button>
  );
};

const PhoneTools = ({ setOption, settings, aliyot }) => {
  const [open, setOpen] = useState(false);
  const boxRef = useRef(null);
  const triggerRef = useRef(null);
  useDismiss(open, () => setOpen(false), boxRef, triggerRef);
  return (
    <div className="sl-b2-phoneTools" ref={boxRef}>
      <button
        ref={triggerRef}
        type="button"
        className="sl-b2-phoneTools-btn"
        aria-label={t('Text size', 'גודל הטקסט')}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        A<small>A</small>
      </button>
      {open && (
        <div className="sl-b2-popover" role="group" aria-label={t('Text size', 'גודל הטקסט')} dir={uiDir()}>
          <SizeButtons setOption={setOption} />
          {aliyot && <AliyotButton settings={settings} setOption={setOption} />}
        </div>
      )}
    </div>
  );
};

export const ReaderTools = ({ setOption, settings, multiPanel, data, currentBook, sheetID }) => {
  if (sheetID) {
    return null;
  }
  const aliyot = hasAliyot(data?.book || currentBook);
  if (!multiPanel) {
    return <PhoneTools setOption={setOption} settings={settings} aliyot={aliyot} />;
  }
  return (
    <div className="sl-b2-tools" role="group" aria-label={t('Text display', 'תצוגת הטקסט')}>
      <span className="sl-b2-tools-rule" aria-hidden="true" />
      <SizeButtons setOption={setOption} />
      {aliyot && <AliyotButton settings={settings} setOption={setOption} />}
    </div>
  );
};
ReaderTools.propTypes = {
  setOption: PropTypes.func,
  settings: PropTypes.object,
  multiPanel: PropTypes.bool,
  data: PropTypes.object,
  currentBook: PropTypes.string,
  sheetID: PropTypes.any,
};

/* ---------- shared column model ---------- */

const MARKS = [
  { v: 'none', glyph: 'אור', en: 'Letters only', he: 'אותיות בלבד' },
  { v: 'partial', glyph: 'אוֹר', en: 'Vowels', he: 'ניקוד' },
  { v: 'all', glyph: 'א֑וֹר', en: 'Vowels + cantillation', he: 'ניקוד וטעמים' },
];

const useColumnsModel = (props) => {
  const ctx = useContext(ReaderPanelContext) || {};
  const { data, settings, setOption, openTranslations, openConnectionsPanel, currentRef } = props;
  const language = settings?.language || 'bilingual';
  const hasTranslation = hasText(data?.text);
  const hasSource = hasText(data?.he) || !hasTranslation;
  const code = data ? translationCode(data) : 'en';
  const translationDir = data?.translationDirection || 'ltr';
  const sourceDir = data?.primaryDirection || 'rtl';
  const sourceOn = hasSource && (language !== 'english' || !hasTranslation);
  const translationOn = hasTranslation && language !== 'hebrew';
  const marks = marksIn(data);
  const vowels = settings?.vowels || 'all';
  const marksValue = vowels === 'all' && !marks.cantillation ? 'partial' : vowels;
  const marksOptions = MARKS.filter((m) => m.v !== 'all' || marks.cantillation);
  const sourceName = data ? versionName(findVersion(data, data.heVersionTitle, true), data.heVersionTitle, true) : '';
  const translationName = data
    ? versionName(findVersion(data, data.versionTitle, false), props.displayVersionTitle?.en || data.versionTitle)
    : '';
  const talmud = data?.primary_category === 'Talmud';
  return {
    ctx,
    data,
    language,
    code,
    translationDir,
    sourceDir,
    hasSource,
    hasTranslation,
    sourceOn,
    translationOn,
    marks,
    marksValue,
    marksOptions,
    sourceName,
    translationName,
    talmud,
    punctuationOn: settings?.punctuationTalmud !== 'punctuationOff',
    setLanguage: (lang) => setOption('language', lang),
    setOption,
    openTranslations: () => openTranslations?.(),
    openSourceVersions: () => openConnectionsPanel?.([currentRef], { connectionsMode: 'About' }),
  };
};

/* ---------- desktop heads ---------- */

const MarksChoice = ({ m }) => {
  const onKeyDown = (e) => {
    const i = m.marksOptions.findIndex((o) => o.v === m.marksValue);
    // The group reads right to left: ArrowLeft moves on.
    const step = { ArrowLeft: 1, ArrowDown: 1, ArrowRight: -1, ArrowUp: -1 }[e.key];
    if (step) {
      e.preventDefault();
      const next = m.marksOptions[(i + step + m.marksOptions.length) % m.marksOptions.length];
      m.setOption('vowels', next.v);
      e.currentTarget.querySelector(`[data-v="${next.v}"]`)?.focus();
    }
  };
  return (
    <div
      role="radiogroup"
      aria-label={t('Hebrew marks', 'ניקוד וטעמים')}
      className="sl-b2-marks"
      dir="rtl"
      onKeyDown={onKeyDown}
    >
      {m.marksOptions.map((o) => {
        const on = m.marksValue === o.v;
        return (
          <button
            key={o.v}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            data-v={o.v}
            data-tip={t(o.en, o.he)}
            aria-label={t(o.en, o.he)}
            lang="he"
            className={`sl-b2-marks-opt${on ? ' is-on' : ''}`}
            onClick={() => m.setOption('vowels', o.v)}
          >
            {o.glyph}
          </button>
        );
      })}
    </div>
  );
};

const PunctuationToggle = ({ m }) => (
  <button
    type="button"
    className="sl-b2-pill sl-b2-pill-he"
    lang="he"
    aria-pressed={m.punctuationOn}
    data-tip={t('Punctuation', 'פיסוק')}
    onClick={() => m.setOption('punctuationTalmud', m.punctuationOn ? 'punctuationOff' : 'punctuationOn')}
  >
    פיסוק
  </button>
);

const SourceHead = ({ m, canHide, compact }) => (
  <div className={`sl-b2-head sl-b2-head-source${compact ? ' is-compact' : ''}`} dir="rtl" lang="he">
    <div className="sl-b2-head-text">
      <div className="sl-b2-head-label">
        מקור
        {!isHebrewUI() && (
          <span lang="en" className="sl-b2-head-gloss">
            {' '}
            · SOURCE
          </span>
        )}
      </div>
      <button
        type="button"
        className="sl-b2-head-version sl-b2-he"
        aria-haspopup="dialog"
        aria-label={t(`Source: ${m.sourceName}. Show versions`, `מקור: ${m.sourceName}. הצגת מהדורות`)}
        onClick={m.openSourceVersions}
      >
        <span className="sl-b2-head-versionName">{m.sourceName}</span>
        <Chevron />
      </button>
    </div>
    <div className="sl-b2-head-tools">
      {m.marks.vowels && <MarksChoice m={m} />}
      {m.talmud && <PunctuationToggle m={m} />}
      {canHide && (
        <button
          type="button"
          className="sl-b2-iconBtn"
          aria-label={t('Hide the source column', 'הסתרת עמודת המקור')}
          data-tip={t('Hide', 'הסתרה')}
          onClick={() => m.setLanguage('english')}
        >
          <EyeOff />
        </button>
      )}
    </div>
  </div>
);

const translationLabel = (code) =>
  isHebrewUI() ? `${nativeName(code)} · תרגום` : `Translation · ${nativeName(code)}`.toUpperCase();

const TranslationHead = ({ m, canHide, compact }) => (
  <div
    className={`sl-b2-head sl-b2-head-translation${compact ? ' is-compact' : ''}`}
    dir={m.translationDir}
    lang={m.code}
  >
    <div className="sl-b2-head-text">
      <div className="sl-b2-head-label">{translationLabel(m.code)}</div>
      <button
        type="button"
        className="sl-b2-head-version"
        aria-haspopup="dialog"
        aria-label={t(
          `Translation: ${m.translationName}. Choose a translation`,
          `תרגום: ${m.translationName}. בחירת תרגום`
        )}
        onClick={m.openTranslations}
      >
        <span className="sl-b2-head-versionName">{m.translationName}</span>
        <Chevron />
      </button>
    </div>
    {canHide && (
      <div className="sl-b2-head-tools">
        <button
          type="button"
          className="sl-b2-iconBtn"
          aria-label={t(`Hide the ${uiName(m.code)} column`, `הסתרת עמודת ה${uiName(m.code)}`)}
          data-tip={t('Hide', 'הסתרה')}
          onClick={() => m.setLanguage('hebrew')}
        >
          <EyeOff />
        </button>
      </div>
    )}
  </div>
);

const SlimHead = ({ which, m }) => {
  const source = which === 'source';
  const label = source ? 'עברית' : nativeName(m.code);
  return (
    <button
      type="button"
      className={`sl-b2-slim sl-b2-slim-${which}`}
      lang={source ? 'he' : m.code}
      aria-label={
        source ? t('Show the source column', 'הצגת עמודת המקור') : t(`Show the ${uiName(m.code)} column`, 'הצגת התרגום')
      }
      onClick={() => m.setLanguage('bilingual')}
    >
      <Plus />
      <span>{label}</span>
    </button>
  );
};

const NoTranslation = ({ m }) => (
  <button type="button" className="sl-b2-slim" onClick={m.openTranslations}>
    <Plus />
    <span>{t('Find a translation', 'חיפוש תרגום')}</span>
  </button>
);

// Where the reader's text columns sit, relative to the bar, so each head can stand over its column.
const useColumnRects = (barRef, deps) => {
  const [rects, setRects] = useState(null);
  const schedule = useRef(() => {});
  useEffect(() => {
    const bar = barRef.current;
    const panel = bar?.closest('.readerPanel');
    if (!panel) {
      return undefined;
    }
    let raf = 0;
    const measure = () => {
      raf = 0;
      const b = bar.getBoundingClientRect();
      const rel = (el) => {
        const r = el?.getBoundingClientRect();
        return r && r.width > 40 ? { left: Math.round(r.left - b.left), width: Math.round(r.width) } : null;
      };
      const seg = panel.querySelector('.textColumn .textRange.basetext .segment, .textColumn .segment');
      let segRect = rel(seg);
      if (!segRect || segRect.width < 200) {
        const range = rel(panel.querySelector('.textColumn .textRange'));
        segRect = range ? { left: range.left + 30, width: range.width - 60 } : null;
      }
      const next = {
        barW: Math.round(b.width),
        seg: segRect,
        primary: rel(seg?.querySelector('.contentSpan.primary')),
        translation: rel(seg?.querySelector('.contentSpan.translation')),
      };
      setRects((prev) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
    };
    schedule.current = () => {
      if (!raf) {
        raf = requestAnimationFrame(measure);
      }
    };
    schedule.current();
    const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => schedule.current());
    ro?.observe(panel);
    const mo = new MutationObserver(() => schedule.current());
    mo.observe(panel, { childList: true, subtree: true });
    return () => {
      cancelAnimationFrame(raf);
      ro?.disconnect();
      mo.disconnect();
    };
  }, []);
  useEffect(() => {
    schedule.current();
    const id = setTimeout(() => schedule.current(), 350);
    return () => clearTimeout(id);
  }, deps);
  return rects;
};

const sideOptions = (data) => {
  const p = data?.primaryDirection || 'rtl';
  const tr = data?.translationDirection || 'ltr';
  if (p !== tr) {
    return ['heRight', 'heLeft'];
  }
  return p === 'rtl' ? ['heRight'] : ['heLeft'];
};

const DesktopHeads = (props) => {
  const m = useColumnsModel(props);
  const barRef = useRef(null);
  const layout = m.ctx.layout;
  const bilingual = m.sourceOn && m.translationOn;
  const rects = useColumnRects(barRef, [layout, m.language, m.data?.ref, props.settings?.fontSize]);
  const sides = sideOptions(m.data);
  const canSideBySide = (m.ctx.width || 1000) > 600;
  const side = bilingual && (layout === 'heLeft' || layout === 'heRight');
  const lastSide = useRef(sides[0]);
  if (side) {
    lastSide.current = layout;
  }

  const barW = rects?.barW || 0;
  const span = rects?.seg || (barW ? { left: Math.max(30, (barW - 700) / 2), width: Math.min(700, barW - 60) } : null);

  const layoutGroup = bilingual && canSideBySide && (
    <div className="sl-b2-layoutGroup" role="group" aria-label={t('Column layout', 'סידור העמודות')}>
      {side && sides.length > 1 && (
        <button
          type="button"
          className="sl-b2-squareBtn"
          aria-label={
            layout === 'heRight'
              ? t('Swap sides: source on the left', 'החלפת צדדים: המקור משמאל')
              : t('Swap sides: source on the right', 'החלפת צדדים: המקור מימין')
          }
          data-tip={t('Swap sides', 'החלפת צדדים')}
          onClick={() => m.setOption('biLayout', layout === 'heRight' ? 'heLeft' : 'heRight')}
        >
          <Swap />
        </button>
      )}
      {side ? (
        <button
          type="button"
          className="sl-b2-squareBtn"
          aria-label={t('Stack the source above the translation', 'המקור מעל התרגום')}
          data-tip={t('Stack', 'זה מעל זה')}
          onClick={() => m.setOption('biLayout', 'stacked')}
        >
          <Stack />
        </button>
      ) : (
        <button
          type="button"
          className="sl-b2-squareBtn"
          aria-label={t('Put the columns side by side', 'העמודות זו לצד זו')}
          data-tip={t('Side by side', 'זו לצד זו')}
          onClick={() => m.setOption('biLayout', sides.includes(lastSide.current) ? lastSide.current : sides[0])}
        >
          <SideBySide />
        </button>
      )}
    </div>
  );

  const monoLayout = !bilingual && (
    <div className="sl-b2-layoutGroup" role="group" aria-label={t('Text layout', 'פריסת הטקסט')}>
      {layout === 'continuous' ? (
        <button
          type="button"
          className="sl-b2-squareBtn"
          aria-label={t('Show the text verse by verse', 'הצגת הטקסט בפסקאות נפרדות')}
          data-tip={t('Verse by verse', 'פסקאות נפרדות')}
          onClick={() => m.setOption('layout', 'segmented')}
        >
          <Segments />
        </button>
      ) : (
        <button
          type="button"
          className="sl-b2-squareBtn"
          aria-label={t('Show the text as a paragraph', 'הצגת הטקסט כפסקה')}
          data-tip={t('As a paragraph', 'כפסקה')}
          onClick={() => m.setOption('layout', 'continuous')}
        >
          <Paragraph />
        </button>
      )}
    </div>
  );

  let content = null;
  if (!m.data || !span) {
    content = null;
  } else if (side && rects?.primary && rects?.translation) {
    const sourceLeft = rects.primary.left < rects.translation.left;
    const leftRect = sourceLeft ? rects.primary : rects.translation;
    const rightRect = sourceLeft ? rects.translation : rects.primary;
    const mid = Math.round((leftRect.left + leftRect.width + rightRect.left) / 2);
    const gap = 26;
    const leftStyle = { left: leftRect.left, width: mid - gap - leftRect.left };
    const rightStyle = { left: mid + gap, width: rightRect.left + rightRect.width - mid - gap };
    const source = <SourceHead m={m} canHide />;
    const translation = <TranslationHead m={m} canHide />;
    content = (
      <>
        <div className="sl-b2-slot" style={leftStyle}>
          {sourceLeft ? source : translation}
        </div>
        <div className="sl-b2-slot sl-b2-slot-mid" style={{ left: mid - gap, width: gap * 2 }}>
          {layoutGroup}
        </div>
        <div className="sl-b2-slot" style={rightStyle}>
          {sourceLeft ? translation : source}
        </div>
      </>
    );
  } else if (bilingual) {
    // Stacked: one row naming both columns, the source first.
    content = (
      <div className="sl-b2-slot sl-b2-row" style={{ left: span.left, width: span.width }} dir={uiDir()}>
        <SourceHead m={m} canHide compact />
        <span className="sl-b2-row-rule" aria-hidden="true" />
        <TranslationHead m={m} canHide compact />
        {layoutGroup}
      </div>
    );
  } else {
    // One column: its head, and a slim head where the hidden column would be.
    const visible = m.sourceOn ? <SourceHead m={m} /> : <TranslationHead m={m} />;
    const hidden = m.sourceOn ? 'translation' : 'source';
    const slim =
      hidden === 'translation' && !m.hasTranslation ? <NoTranslation m={m} /> : <SlimHead which={hidden} m={m} />;
    const pref = props.settings?.biLayout;
    // Physical side of the hidden column: heLeft puts the source on the left.
    const hiddenOnLeft =
      pref === 'heLeft' ? hidden === 'source' : pref === 'heRight' ? hidden === 'translation' : isHebrewUI();
    content = (
      <div className="sl-b2-slot sl-b2-row sl-b2-row-mono" style={{ left: span.left, width: span.width }} dir="ltr">
        {hiddenOnLeft && slim}
        <div className="sl-b2-row-main">{visible}</div>
        {!hiddenOnLeft && slim}
        {monoLayout}
      </div>
    );
  }
  return (
    <div className="sl-b2-bar" ref={barRef} dir="ltr">
      {content}
    </div>
  );
};

/* ---------- phone heads ---------- */

const PhoneHeads = (props) => {
  const m = useColumnsModel(props);
  if (!m.data) {
    return <div className="sl-b2-phoneBar" aria-hidden="true" />;
  }
  const toggleTranslation = () => {
    if (m.translationOn && m.sourceOn) {
      m.setLanguage('hebrew');
    } else if (!m.translationOn) {
      m.setLanguage('bilingual');
    }
  };
  const toggleSource = () => {
    if (m.sourceOn && m.translationOn) {
      m.setLanguage('english');
    } else if (!m.sourceOn) {
      m.setLanguage('bilingual');
    }
  };
  const i = m.marksOptions.findIndex((o) => o.v === m.marksValue);
  const curMarks = m.marksOptions[Math.max(0, i)];
  const nextMarks = m.marksOptions[(i + 1) % m.marksOptions.length];
  return (
    <div className="sl-b2-phoneBar" role="group" aria-label={t('Columns', 'עמודות')} dir={uiDir()}>
      {m.hasTranslation ? (
        <>
          <button
            type="button"
            className={`sl-b2-toggle${m.translationOn ? ' is-on' : ''}`}
            aria-pressed={m.translationOn}
            aria-disabled={(m.translationOn && !m.sourceOn) || undefined}
            lang={m.code}
            dir={m.translationDir}
            onClick={toggleTranslation}
          >
            {m.translationOn ? <Check /> : <Plus />}
            <span className="sl-b2-toggle-text">
              <span className="sl-b2-toggle-name">{nativeName(m.code)}</span>
              <span className="sl-b2-toggle-version">{m.translationName}</span>
            </span>
          </button>
          <button
            type="button"
            className="sl-b2-iconBtn sl-b2-phoneBar-more"
            aria-label={t('Choose a translation', 'בחירת תרגום')}
            aria-haspopup="dialog"
            onClick={m.openTranslations}
          >
            <Chevron />
          </button>
        </>
      ) : (
        <NoTranslation m={m} />
      )}
      <span className="sl-b2-phoneBar-fill" />
      {m.marks.vowels && m.sourceOn && (
        <button
          type="button"
          className="sl-b2-marksCycle"
          lang="he"
          aria-label={t(
            `Hebrew marks: ${curMarks.en}. Change to ${nextMarks.en}`,
            `ניקוד וטעמים: ${curMarks.he}. מעבר ל${nextMarks.he}`
          )}
          onClick={() => m.setOption('vowels', nextMarks.v)}
        >
          {curMarks.glyph}
        </button>
      )}
      <button
        type="button"
        className={`sl-b2-toggle${m.sourceOn ? ' is-on' : ''}`}
        aria-pressed={m.sourceOn}
        aria-disabled={(m.sourceOn && !m.translationOn) || undefined}
        lang="he"
        onClick={toggleSource}
      >
        {m.sourceOn ? <Check /> : <Plus />}
        <span className="sl-b2-toggle-name sl-b2-he">מקור</span>
      </button>
    </div>
  );
};

export const RunningHeads = (props) => {
  if (props.sheetID || (props.mode && props.mode !== 'Text')) {
    return null;
  }
  return props.multiPanel ? <DesktopHeads {...props} /> : <PhoneHeads {...props} />;
};
RunningHeads.propTypes = {
  settings: PropTypes.object,
  setOption: PropTypes.func,
  multiPanel: PropTypes.bool,
  mode: PropTypes.string,
  data: PropTypes.object,
  displayVersionTitle: PropTypes.object,
  openTranslations: PropTypes.func,
  openConnectionsPanel: PropTypes.func,
  currentRef: PropTypes.string,
  sheetID: PropTypes.any,
};
