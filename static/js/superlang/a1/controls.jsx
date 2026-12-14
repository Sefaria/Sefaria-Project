import React, { useRef } from 'react';
import PropTypes from 'prop-types';

// Inline icons (stroke = currentColor), aria-hidden.
const svg = (size, children, extra = {}) => (
  <svg
    aria-hidden="true"
    focusable="false"
    width={size}
    height={size}
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    strokeWidth="1.8"
    strokeLinecap="round"
    strokeLinejoin="round"
    {...extra}
  >
    {children}
  </svg>
);
export const CloseIcon = () => svg(18, <path d="M5 5l14 14M19 5L5 19" />);
export const BackIcon = () => svg(20, <path d="M15 6l-6 6 6 6" />, { className: 'sl-a1-flip' });
export const ForwardIcon = () => svg(18, <path d="M9 6l6 6-6 6" />, { className: 'sl-a1-flip' });
export const DownIcon = () => svg(18, <path d="M6 9l6 6 6-6" />);
export const SearchIcon = () =>
  svg(
    16,
    <>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M16 16l4.5 4.5" />
    </>
  );
export const CheckIcon = () => svg(14, <path d="M5 12.5l4.5 4.5L19 7.5" />, { strokeWidth: 3 });
export const GlobeIcon = () =>
  svg(
    22,
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18" />
      <path d="M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z" />
    </>,
    { strokeWidth: 1.6 }
  );

// Layout pictures: heavy strokes are the source (Hebrew), light strokes the translation.
const HEAVY = 2.4;
const LIGHT = 1.2;
const LAYOUT_PATHS = {
  stacked: [
    ['M3 4h18M3 8h18', HEAVY],
    ['M3 13h18M3 17h13', LIGHT],
  ],
  heLeft: [
    ['M2 4h8M2 8h8M2 12h8M2 16h6', HEAVY],
    ['M14 4h8M14 8h8M14 12h8M14 16h6', LIGHT],
  ],
  heRight: [
    ['M2 4h8M2 8h8M2 12h8M2 16h6', LIGHT],
    ['M14 4h8M14 8h8M14 12h8M16 16h6', HEAVY],
  ],
  segmented: [['M3 3h18M3 6.5h11M3 12h18M3 15.5h14', 1.6]],
  continuous: [['M3 3h18M3 7h18M3 11h18M3 15h18M3 19h9', 1.6]],
};
export const LayoutIcon = ({ option }) => (
  <svg
    aria-hidden="true"
    focusable="false"
    width="24"
    height="18"
    viewBox="0 0 24 20"
    fill="none"
    stroke="currentColor"
  >
    {(LAYOUT_PATHS[option] || []).map(([d, w]) => (
      <path key={d} d={d} strokeWidth={w} strokeLinecap="round" />
    ))}
  </svg>
);
LayoutIcon.propTypes = { option: PropTypes.string.isRequired };

// A row of mutually exclusive buttons (radiogroup). Arrow keys move the choice, as in a native radio group.
export const Segmented = ({ labelId, label, options, value, onChange, className = '' }) => {
  const refs = useRef([]);
  const onKeyDown = (e) => {
    const dir = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!dir) {
      return;
    }
    e.preventDefault();
    const rtl = e.currentTarget.closest('[dir]')?.getAttribute('dir') === 'rtl';
    const step = rtl && (e.key === 'ArrowRight' || e.key === 'ArrowLeft') ? -dir : dir;
    const i = Math.max(
      0,
      options.findIndex((o) => o.value === value)
    );
    const next = (i + step + options.length) % options.length;
    onChange(options[next].value);
    refs.current[next]?.focus();
  };
  const hasChecked = options.some((o) => o.value === value);
  return (
    <div
      className={`sl-a1-seg ${className}`}
      role="radiogroup"
      aria-labelledby={labelId}
      aria-label={labelId ? undefined : label}
      onKeyDown={onKeyDown}
    >
      {options.map((o, i) => {
        const checked = o.value === value;
        return (
          <button
            key={o.value}
            ref={(el) => (refs.current[i] = el)}
            type="button"
            role="radio"
            aria-checked={checked}
            aria-label={o.ariaLabel}
            title={o.ariaLabel}
            lang={o.lang}
            tabIndex={checked || (!hasChecked && i === 0) ? 0 : -1}
            className={`sl-a1-segBtn ${o.icon ? 'sl-a1-segIcon' : ''} ${o.lang === 'he' ? 'sl-a1-he' : ''}`}
            onClick={() => !checked && onChange(o.value)}
          >
            {o.icon || o.label}
          </button>
        );
      })}
    </div>
  );
};
Segmented.propTypes = {
  labelId: PropTypes.string,
  label: PropTypes.string,
  options: PropTypes.arrayOf(PropTypes.object).isRequired,
  value: PropTypes.string,
  onChange: PropTypes.func.isRequired,
  className: PropTypes.string,
};

// A labelled on/off switch row.
export const SwitchRow = ({ id, label, sample, hint, checked, disabled, onChange }) => (
  <div className={`sl-a1-row ${disabled ? 'sl-a1-rowDisabled' : ''}`}>
    <span id={id} className="sl-a1-rowLabel">
      {label}
      {sample ? (
        <span lang="he" className="sl-a1-sample">
          {sample}
        </span>
      ) : null}
      {hint ? <span className="sl-a1-hint">{hint}</span> : null}
    </span>
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-labelledby={id}
      aria-disabled={disabled || undefined}
      className="sl-a1-switch"
      onClick={() => !disabled && onChange(!checked)}
    >
      <span className="sl-a1-switchKnob" />
    </button>
  </div>
);
SwitchRow.propTypes = {
  id: PropTypes.string.isRequired,
  label: PropTypes.node.isRequired,
  sample: PropTypes.string,
  hint: PropTypes.string,
  checked: PropTypes.bool,
  disabled: PropTypes.bool,
  onChange: PropTypes.func.isRequired,
};

// The Aא mark: Latin A raised, aleph lowered. It follows the page direction, so it mirrors in Hebrew.
export const Mark = ({ className = '' }) => (
  <span className={`sl-a1-glyph ${className}`} aria-hidden="true">
    <span className="sl-a1-glyphA">A</span>
    <span className="sl-a1-glyphAlef">א</span>
  </span>
);
Mark.propTypes = { className: PropTypes.string };
