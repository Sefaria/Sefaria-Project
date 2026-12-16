import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import { isHebrewInterface, L, onRadioKeyDown } from './common';

let seq = 0;
const FOCUSABLE = 'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), [tabindex="0"]';

/**
 * A tile button that opens a dialog: a popover under the button, or (sheet) a bottom sheet over the page.
 * Escape, outside click and the close button close it; Escape returns focus to the button.
 * children({close, titleId}) renders the dialog body; give its heading id={titleId}.
 */
const Popover = ({
  buttonLabel,
  buttonTitle,
  buttonClassName,
  buttonContent,
  panelClassName,
  sheet,
  fixed,
  children,
}) => {
  const [open, setOpen] = useState(false);
  const [place, setPlace] = useState(null);
  const idRef = useRef(null);
  if (!idRef.current) {
    idRef.current = `sl-b1-dialog-${++seq}`;
  }
  const id = idRef.current;
  const wrapRef = useRef(null);
  const btnRef = useRef(null);
  const panelRef = useRef(null);

  const close = useCallback((refocus = true) => {
    setOpen(false);
    if (refocus && btnRef.current) {
      btnRef.current.focus();
    }
  }, []);

  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (wrapRef.current?.contains(e.target) || panelRef.current?.contains(e.target)) return;
      setOpen(false);
    };
    const onResize = () => setOpen(false);
    document.addEventListener('mousedown', onDown);
    document.addEventListener('touchstart', onDown);
    window.addEventListener('resize', onResize);
    const panel = panelRef.current;
    const first =
      panel && (panel.querySelector('[aria-checked="true"], [aria-current="true"]') || panel.querySelector(FOCUSABLE));
    if (first) first.focus();
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('touchstart', onDown);
      window.removeEventListener('resize', onResize);
    };
  }, [open]);

  // Open toward the side with room: end-aligned by default, start-aligned near the far edge.
  const measure = () => {
    const r = btnRef.current.getBoundingClientRect();
    const width = 370;
    let side = isHebrewInterface() ? 'left' : 'right';
    if (side === 'right' && r.right - width < 8) side = 'left';
    else if (side === 'left' && r.left + width > window.innerWidth - 8) side = 'right';
    // fixed: out of the header's flow (its CSS lays out every descendant as flex), pinned under the button.
    const pin =
      side === 'right'
        ? { top: r.bottom + 10, right: Math.max(8, window.innerWidth - r.right - 6) }
        : { top: r.bottom + 10, left: Math.max(8, r.left - 6) };
    return { side, style: fixed ? pin : undefined };
  };

  const toggle = () => {
    if (!open && !sheet && btnRef.current) setPlace(measure());
    setOpen(!open);
  };

  // A choice can move the button (the book page flips direction with its language): re-place while open.
  useLayoutEffect(() => {
    if (!open || sheet || !btnRef.current) return;
    const next = measure();
    if (JSON.stringify(next) !== JSON.stringify(place)) setPlace(next);
  });

  const onKeyDown = (e) => {
    if (!open) return;
    if (e.key === 'Escape') {
      // Stop here: the reader panel closes itself on Escape.
      e.stopPropagation();
      e.preventDefault();
      close(true);
    } else if (e.key === 'Tab' && sheet && panelRef.current) {
      const items = Array.from(panelRef.current.querySelectorAll(FOCUSABLE));
      if (!items.length) return;
      const [first, last] = [items[0], items[items.length - 1]];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  };

  const dir = isHebrewInterface() ? 'rtl' : 'ltr';
  const titleId = `${id}-title`;
  const dialog = open ? (
    <div
      ref={panelRef}
      id={id}
      role="dialog"
      aria-modal={sheet ? 'true' : undefined}
      aria-labelledby={titleId}
      dir={dir}
      style={sheet ? undefined : place?.style}
      className={classNames(
        sheet ? 'sl-b1-sheet' : ['sl-b1-popover', `sl-b1-popover--${place?.side || 'right'}`],
        { 'sl-b1-popover--fixed': fixed && !sheet },
        panelClassName
      )}
    >
      {sheet ? <div className="sl-b1-sheetGrip" aria-hidden="true" /> : null}
      {children({ close, titleId })}
    </div>
  ) : null;

  return (
    <span ref={wrapRef} className="sl-b1-pop" onKeyDown={onKeyDown}>
      <button
        ref={btnRef}
        type="button"
        className={classNames('sl-b1-tileBtn', buttonClassName, { 'is-open': open })}
        aria-label={buttonLabel}
        title={buttonTitle || buttonLabel}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-controls={open ? id : undefined}
        onClick={toggle}
      >
        {buttonContent}
      </button>
      {sheet
        ? open &&
          ReactDOM.createPortal(
            <div className="sl-b1-sheetLayer" dir={dir}>
              <div className="sl-b1-sheetBackdrop" aria-hidden="true" />
              {dialog}
            </div>,
            document.body
          )
        : fixed
          ? open && ReactDOM.createPortal(dialog, document.body)
          : dialog}
    </span>
  );
};
Popover.propTypes = {
  buttonLabel: PropTypes.string.isRequired,
  buttonTitle: PropTypes.string,
  buttonClassName: PropTypes.string,
  buttonContent: PropTypes.node.isRequired,
  panelClassName: PropTypes.string,
  sheet: PropTypes.bool,
  fixed: PropTypes.bool,
  children: PropTypes.func.isRequired,
};

// Dialog heading row with an optional close button (sheets) and back button.
export const DialogHead = ({ titleId, title, subtitle, glyph, close, onBack }) => (
  <div className="sl-b1-dialogHead">
    {onBack ? (
      <button type="button" className="sl-b1-iconBtn sl-b1-back" aria-label={L('Back', 'חזרה')} onClick={onBack}>
        <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24">
          <path d="M15 6l-6 6 6 6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
      </button>
    ) : null}
    {glyph}
    <div className="sl-b1-dialogTitles">
      <h2 id={titleId} className="sl-b1-dialogTitle">
        {title}
      </h2>
      {subtitle ? <p className="sl-b1-dialogSub">{subtitle}</p> : null}
    </div>
    {close ? (
      <button type="button" className="sl-b1-iconBtn sl-b1-close" aria-label={L('Close', 'סגירה')} onClick={close}>
        <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24">
          <path d="M6 6l12 12M18 6L6 18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
        </svg>
      </button>
    ) : null}
  </div>
);
DialogHead.propTypes = {
  titleId: PropTypes.string.isRequired,
  title: PropTypes.node.isRequired,
  subtitle: PropTypes.node,
  glyph: PropTypes.node,
  close: PropTypes.func,
  onBack: PropTypes.func,
};

// A radiogroup of cards; each option is {value, label, art, lang}.
export const CardChoice = ({ labelId, label, options, value, onChange, className }) => (
  <div className={classNames('sl-b1-choice', className)}>
    {label ? (
      <div id={labelId} className="sl-b1-groupLabel">
        {label}
      </div>
    ) : null}
    <div
      role="radiogroup"
      aria-labelledby={label ? labelId : undefined}
      className="sl-b1-cards"
      style={{ '--sl-b1-cols': options.length }}
    >
      {options.map((o) => {
        const checked = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={checked}
            aria-label={o.ariaLabel}
            tabIndex={checked || (!options.some((x) => x.value === value) && o === options[0]) ? 0 : -1}
            data-value={o.value}
            className={classNames('sl-b1-card', { 'is-checked': checked })}
            onClick={() => onChange(o.value)}
            onKeyDown={(e) => onRadioKeyDown(e, onChange)}
          >
            {checked ? <Check className="sl-b1-cardCheck" /> : null}
            <span className="sl-b1-cardArt">{o.art}</span>
            <span className="sl-b1-cardLabel" lang={o.lang}>
              {o.label}
            </span>
          </button>
        );
      })}
    </div>
  </div>
);
CardChoice.propTypes = {
  labelId: PropTypes.string,
  label: PropTypes.node,
  options: PropTypes.array.isRequired,
  value: PropTypes.string,
  onChange: PropTypes.func.isRequired,
  className: PropTypes.string,
};

export const Check = ({ className }) => (
  <svg aria-hidden="true" className={className} width="16" height="16" viewBox="0 0 24 24">
    <path
      d="M5 12.5l4.2 4L19 7"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
);
Check.propTypes = { className: PropTypes.string };

export const Chevron = () => (
  <svg aria-hidden="true" className="sl-b1-chevron" width="16" height="16" viewBox="0 0 24 24">
    <path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
  </svg>
);

export default Popover;
