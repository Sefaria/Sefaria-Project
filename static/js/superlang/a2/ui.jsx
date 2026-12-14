// Concept a2 shared parts: chips, segmented controls, popover menus, radio lists, icons, strings.
import React, { useEffect, useRef, useState } from 'react';
import Sefaria from '../../sefaria/sefaria';

export const isHe = () => Sefaria.interfaceLang === 'hebrew';
export const t = (en, he) => (isHe() ? he : en);
export const uiDir = () => (isHe() ? 'rtl' : 'ltr');
export const cx = (...names) => names.filter(Boolean).join(' ');

// ── Icons (inline SVG, aria-hidden) ──────────────────────────────────────────
const Svg = ({ size = 14, vb = '0 0 24 24', w, h, children, ...rest }) => (
  <svg
    aria-hidden="true"
    focusable="false"
    width={w || size}
    height={h || size}
    viewBox={vb}
    fill="none"
    stroke="currentColor"
    strokeLinecap="round"
    strokeLinejoin="round"
    {...rest}
  >
    {children}
  </svg>
);

export const GlobeIcon = () => (
  <Svg size={20} strokeWidth="1.6">
    <circle cx="12" cy="12" r="9" />
    <path d="M3 12h18" />
    <path d="M12 3c2.5 2.6 3.8 5.6 3.8 9s-1.3 6.4-3.8 9c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z" />
  </Svg>
);
export const Chevron = ({ up }) => (
  <Svg strokeWidth="2" className="sl-a2-chev">
    <path d={up ? 'M6 15l6-6 6 6' : 'M6 9l6 6 6-6'} />
  </Svg>
);
export const CheckIcon = () => (
  <Svg strokeWidth="2.6">
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </Svg>
);
export const CloseIcon = () => (
  <Svg size={20} strokeWidth="1.8">
    <path d="M6 6l12 12M18 6L6 18" />
  </Svg>
);

// The "A א" mark: Latin A raised, alef lowered. Always LTR so it reads the same in both interfaces.
export const AlefA = ({ size = 12 }) => (
  <span className="sl-a2-alefA" dir="ltr" aria-hidden="true" style={{ fontSize: size }}>
    <span className="sl-a2-alefA-a">A</span>
    <span className="sl-a2-alefA-he">א</span>
  </span>
);
// "Aa": text display options (layout, size).
export const AaMark = () => (
  <span className="sl-a2-aa" aria-hidden="true">
    A<span>a</span>
  </span>
);

// Layout pictograms, viewBox 24x18. Thick strokes = source, thin = translation.
const LAYOUT_PATHS = {
  continuous: [['M3 3h18M3 7h18M3 11h18M3 15h11', 1.6]],
  segmented: [
    ['M3 2.5h18M3 6h12', 1.6],
    ['M3 11.5h18M3 15h9', 1.6],
  ],
  stacked: [
    ['M3 3h18M3 7h18', 2.2],
    ['M3 11h18M8 15h13', 1.2],
  ],
  heRight: [
    ['M2 3h8M2 7h8M2 11h8M2 15h6', 1.2],
    ['M14 3h8M14 7h8M14 11h8M16 15h6', 2.2],
  ],
  heLeft: [
    ['M2 3h8M2 7h8M2 11h8M2 15h6', 2.2],
    ['M14 3h8M14 7h8M14 11h8M14 15h6', 1.2],
  ],
};
export const LayoutIcon = ({ option }) => (
  <Svg w={20} h={15} vb="0 0 24 18">
    {(LAYOUT_PATHS[option] || LAYOUT_PATHS.segmented).map(([d, sw]) => (
      <path key={d} d={d} strokeWidth={sw} />
    ))}
  </Svg>
);

// ── Popover: a button that opens a panel. Escape and outside click close it. ─
export function usePopover() {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef(null);
  const btnRef = useRef(null);
  const panelRef = useRef(null);
  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const onDown = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setOpen(false);
        btnRef.current?.focus();
      }
    };
    document.addEventListener('mousedown', onDown, true);
    document.addEventListener('touchstart', onDown, true);
    document.addEventListener('keydown', onKey);
    // Focus the checked option, else the first control, so keyboard users land inside.
    const panel = panelRef.current;
    const first =
      panel?.querySelector('[aria-checked="true"]:not([disabled])') ||
      panel?.querySelector('button:not([disabled]), a[href], input');
    first?.focus();
    return () => {
      document.removeEventListener('mousedown', onDown, true);
      document.removeEventListener('touchstart', onDown, true);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);
  // Escape inside a reader panel would otherwise reach ReaderPanel's own Escape handler (close panel).
  const onKeyDown = (e) => {
    if (e.key === 'Escape' && open) {
      e.stopPropagation();
      e.nativeEvent?.stopImmediatePropagation?.();
      setOpen(false);
      btnRef.current?.focus();
    }
  };
  return { open, setOpen, wrapRef, btnRef, panelRef, onKeyDown, toggle: () => setOpen((o) => !o) };
}

/**
 * A chip that opens a popover panel.
 * renderChip(props) renders the trigger; it must spread `props` onto a <button>.
 */
export function PopChip({ renderChip, panelLabel, align = 'start', className, panelClassName, children }) {
  const pop = usePopover();
  const id = useRef(`sl-a2-pop-${Math.random().toString(36).slice(2, 9)}`).current;
  const chipProps = {
    ref: pop.btnRef,
    'aria-haspopup': 'dialog',
    'aria-expanded': pop.open,
    'aria-controls': pop.open ? id : undefined,
    onClick: (e) => {
      e.stopPropagation();
      pop.toggle();
    },
    open: pop.open,
  };
  return (
    <div className={cx('sl-a2-popwrap', className)} ref={pop.wrapRef} onKeyDown={pop.onKeyDown}>
      {renderChip(chipProps)}
      {pop.open ? (
        <div
          id={id}
          ref={pop.panelRef}
          role="dialog"
          aria-label={panelLabel}
          className={cx('sl-a2-panel', `sl-a2-panel-${align}`, panelClassName)}
          dir={uiDir()}
          onClick={(e) => e.stopPropagation()}
        >
          {typeof children === 'function' ? children(() => pop.setOpen(false)) : children}
        </div>
      ) : null}
    </div>
  );
}

// ── Chip: a bordered button. `on` = selected/pressed look. ─────────────────
export const Chip = React.forwardRef(function Chip({ on, pill, className, children, open, ...rest }, ref) {
  return (
    <button
      type="button"
      ref={ref}
      className={cx('sl-a2-chip', (on || open) && 'sl-a2-on', pill && 'sl-a2-pill', className)}
      {...rest}
    >
      {children}
    </button>
  );
});

// Toggle chip: aria-pressed, a check mark when on.
export const ToggleChip = ({ on, label, lang, pill, onClick, className }) => (
  <Chip on={on} pill={pill} aria-pressed={!!on} onClick={onClick} className={cx('sl-a2-toggle', className)}>
    {on ? <CheckIcon /> : null}
    <span lang={lang}>{label}</span>
  </Chip>
);

// ── Segmented control: a radiogroup with roving focus and arrow keys. ──────
export function Segmented({ label, labelledBy, options, value, onChange, className, size }) {
  const refs = useRef([]);
  const idx = Math.max(
    0,
    options.findIndex((o) => o.value === value)
  );
  const onKeyDown = (e, i) => {
    const rtl = isHe();
    const keys = { ArrowRight: rtl ? -1 : 1, ArrowLeft: rtl ? 1 : -1, ArrowDown: 1, ArrowUp: -1 };
    if (!(e.key in keys)) {
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    const n = (i + keys[e.key] + options.length) % options.length;
    refs.current[n]?.focus();
    onChange(options[n].value);
  };
  return (
    <div
      role="radiogroup"
      aria-label={labelledBy ? undefined : label}
      aria-labelledby={labelledBy}
      className={cx('sl-a2-seg', size && `sl-a2-seg-${size}`, className)}
    >
      {options.map((o, i) => {
        const checked = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={checked}
            aria-label={o.ariaLabel}
            title={o.ariaLabel}
            lang={o.lang}
            tabIndex={i === idx ? 0 : -1}
            ref={(el) => (refs.current[i] = el)}
            className={cx('sl-a2-segbtn', checked && 'sl-a2-segon')}
            onClick={() => onChange(o.value)}
            onKeyDown={(e) => onKeyDown(e, i)}
          >
            {o.content}
          </button>
        );
      })}
    </div>
  );
}

// ── Radio list: a menu of choices, each with a title, a sub line and an aside. ─
export function RadioList({ labelledBy, label, options, value, onChange, className }) {
  const refs = useRef([]);
  const onKeyDown = (e, i) => {
    const step = e.key === 'ArrowDown' ? 1 : e.key === 'ArrowUp' ? -1 : 0;
    if (!step) {
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    for (let k = 1; k <= options.length; k++) {
      const n = (i + step * k + options.length) % options.length;
      if (!options[n].disabled) {
        refs.current[n]?.focus();
        break;
      }
    }
  };
  return (
    <div
      role="radiogroup"
      aria-labelledby={labelledBy}
      aria-label={labelledBy ? undefined : label}
      className={cx('sl-a2-radios', className)}
    >
      {options.map((o, i) => {
        const checked = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={checked}
            disabled={o.disabled}
            ref={(el) => (refs.current[i] = el)}
            className={cx('sl-a2-radio', checked && 'sl-a2-radioon')}
            onClick={() => onChange(o.value)}
            onKeyDown={(e) => onKeyDown(e, i)}
          >
            <span className="sl-a2-dot" aria-hidden="true" />
            <span className="sl-a2-radiotext">
              <span className="sl-a2-radiotitle" lang={o.lang}>
                {o.title}
              </span>
              {o.sub ? <span className="sl-a2-radiosub">{o.sub}</span> : null}
            </span>
            {o.aside ? <span className="sl-a2-radioaside">{o.aside}</span> : null}
          </button>
        );
      })}
    </div>
  );
}

// A native-feeling checkbox row (real <input>).
export const CheckRow = ({ checked, onChange, children, className }) => (
  <label className={cx('sl-a2-checkrow', className)}>
    <input type="checkbox" checked={!!checked} onChange={(e) => onChange(e.target.checked)} />
    <span className="sl-a2-checkbox" aria-hidden="true">
      {checked ? <CheckIcon /> : null}
    </span>
    <span>{children}</span>
  </label>
);
