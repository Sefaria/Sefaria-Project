// Concept a2 chips: each says its current setting and changes one thing.
import React from 'react';
import Sefaria from '../../sefaria/sefaria';
import { AaMark, AlefA, Chevron, Chip, LayoutIcon, PopChip, RadioList, Segmented, ToggleChip, cx, isHe, t } from './ui';
import { showLabel, shortTitle } from './model';

// Show: Source / Translation / Source and translation, each naming its language.
export function ShowChip({ m, short, pill, ariaPrefix }) {
  const label = showLabel(m.language, short);
  const titleId = `sl-a2-show-${m.surface}`;
  return (
    <PopChip
      panelLabel={t('Show', 'מה להציג')}
      panelClassName="sl-a2-showpanel"
      renderChip={(p) => (
        <Chip pill={pill} aria-label={`${ariaPrefix || t('Show', 'הצגה')}: ${label}`} {...p}>
          <AlefA />
          <span className="sl-a2-chiplabel">{label}</span>
          <Chevron up={p.open} />
        </Chip>
      )}
    >
      {(close) => (
        <>
          <div id={titleId} className="sl-a2-menutitle">
            {m.surface === 'book' ? t('Start reading in', 'להתחיל לקרוא ב') : t('Show', 'מה להציג')}
          </div>
          <RadioList
            labelledBy={titleId}
            value={m.language}
            onChange={(v) => {
              m.setLanguage(v);
              close();
            }}
            options={m.showOptions.map((o) => ({
              ...o,
              aside:
                o.aside === 'both' ? (
                  <AlefA size={14} />
                ) : (
                  <span lang={o.asideLang} className={`sl-a2-glyph-${o.asideLang}`}>
                    {o.aside}
                  </span>
                ),
            }))}
          />
        </>
      )}
    </PopChip>
  );
}

// Translation: "[EN] Revised JPS, 2023 ▾". What it opens depends on the surface.
export const TranslationChip = React.forwardRef(function TranslationChip({ m, pill, open, ...rest }, ref) {
  const title = shortTitle(m.trV) || t('Translation', 'תרגום');
  return (
    <Chip
      ref={ref}
      pill={pill}
      open={open}
      className="sl-a2-trchip"
      aria-label={`${t('Translation', 'תרגום')}: ${title}`}
      {...rest}
    >
      <span className="sl-a2-badge" lang="en">
        {(m.trCode || 'en').toUpperCase()}
      </span>
      <span className="sl-a2-chiplabel sl-a2-trtitle" dir="auto">
        {title}
      </span>
      <Chevron up={open} />
    </Chip>
  );
});

export const LayoutSeg = ({ m }) =>
  m.layout.shown ? (
    <Segmented
      label={t('Layout', 'פריסה')}
      className="sl-a2-layoutseg"
      value={m.layout.value}
      onChange={m.layout.set}
      options={m.layout.options.map((o) => ({ ...o, content: <LayoutIcon option={o.value} /> }))}
    />
  ) : null;

export const SizeButtons = ({ m }) => {
  const glyph = isHe() ? 'א' : 'A';
  return (
    <div role="group" aria-label={t('Text size', 'גודל הטקסט')} className="sl-a2-seg sl-a2-size">
      <button
        type="button"
        className="sl-a2-segbtn sl-a2-sizesm"
        aria-label={Sefaria._('font_size_button.decrease_font_size')}
        title={Sefaria._('font_size_button.decrease_font_size')}
        onClick={m.size.smaller}
      >
        {glyph}
      </button>
      <button
        type="button"
        className="sl-a2-segbtn sl-a2-sizelg"
        aria-label={Sefaria._('font_size_button.increase_font_size')}
        title={Sefaria._('font_size_button.increase_font_size')}
        onClick={m.size.larger}
      >
        {glyph}
      </button>
    </div>
  );
};

// Vowels, cantillation, aliyot, punctuation. Hebrew names are pointed, in the Hebrew serif.
export function Toggles({ m, only, pill }) {
  const he = isHe();
  const items = [
    ['vowels', t('Vowels', 'נִקּוּד'), he],
    ['cantillation', t('Cantillation', 'טְעָמִים'), he],
    ['aliyot', t('Aliyot', 'עליות'), false],
    ['punctuation', t('Punctuation', 'פיסוק'), false],
  ].filter(([k]) => (!only || only.includes(k)) && m[k].shown);
  return items.map(([k, label, pointed]) => (
    <ToggleChip
      key={k}
      pill={pill}
      on={m[k].on}
      label={label}
      lang={he ? 'he' : undefined}
      className={pointed ? 'sl-a2-pointed' : undefined}
      onClick={m[k].toggle}
    />
  ));
}

// "Aa": the controls that don't fit (layout and size on narrow panes; everything on phones).
export function AaChip({ m, pill, items = ['layout', 'size'], align = 'end' }) {
  const hasLayout = items.includes('layout') && m.layout.shown;
  const toggles = items.filter((k) => ['vowels', 'cantillation', 'aliyot', 'punctuation'].includes(k));
  const label = toggles.length
    ? t('Display: layout, text size and marks', 'תצוגה: פריסה, גודל טקסט וסימנים')
    : t('More display options: layout and text size', 'עוד אפשרויות תצוגה: פריסה וגודל טקסט');
  return (
    <PopChip
      align={align}
      panelLabel={label}
      panelClassName="sl-a2-aapanel"
      renderChip={(p) => (
        <Chip pill={pill} aria-label={label} className="sl-a2-aachip" {...p}>
          <AaMark />
          <Chevron up={p.open} />
        </Chip>
      )}
    >
      {hasLayout ? (
        <div className="sl-a2-row">
          <span className="sl-a2-rowlabel">{t('Layout', 'פריסה')}</span>
          <LayoutSeg m={m} />
        </div>
      ) : null}
      {items.includes('size') ? (
        <div className="sl-a2-row">
          <span className="sl-a2-rowlabel">{t('Text size', 'גודל הטקסט')}</span>
          <SizeButtons m={m} />
        </div>
      ) : null}
      {toggles.length ? (
        <div className={cx('sl-a2-row', 'sl-a2-togglerow')}>
          <Toggles m={m} only={toggles} />
        </div>
      ) : null}
    </PopChip>
  );
}
