// The history icon's list of the reader's last texts, loaded on each open: a dropdown from the site header on desktop,
// a drawer over the page on phones (from the site header or the reader bar).
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../sefaria/sefaria';
import { InterfaceHtml, InterfaceText } from '../Misc';
import { DropdownMenu } from '../common/DropdownMenu';
import { useMenuTracking } from '../uiAnalytics';
import { getListAttributes, useRecentBooks } from './books';
import { useListOpen } from './iconState';
import {
  AllHistoryLink,
  CurrentlyLearningRow,
  EmptySlot,
  HistoryIconButton,
  HistoryOffNote,
  LoadError,
  Message,
  SampleRows,
  SignInButtons,
} from './parts';

const DROPDOWN_LIMIT = 5;
const SIGNUP_SOURCE = 'currently_learning_history_menu';

const useHistoryMenuTracking = (open) => useMenuTracking({ menuName: 'history_menu', iconValue: 'history', open });

const useRowsThatFit = (bodyRef, enabled, rowCount) => {
  // How many of the `rowCount` rows fit in `bodyRef` (the drawer's body, which takes the room under its title) above
  // the footer. Every row is rendered and measured, and again when the window resizes. Null until measured.
  const [measured, setMeasured] = useState(null);
  const fit = measured && measured.rowCount === rowCount ? measured.fit : null;
  useLayoutEffect(() => {
    const body = bodyRef.current;
    if (!enabled || fit !== null || !body) return;
    const room = body.getBoundingClientRect().bottom - (body.querySelector('.clFooter')?.offsetHeight || 0);
    const fitting = Array.from(body.querySelectorAll('.clRow')).filter(
      (row) => Math.floor(row.getBoundingClientRect().bottom) <= room
    );
    setMeasured({ rowCount, fit: Math.max(1, fitting.length) });
  });
  useEffect(() => {
    if (!enabled) return undefined;
    const measureAgain = () => setMeasured(null);
    window.addEventListener('resize', measureAgain);
    return () => window.removeEventListener('resize', measureAgain);
  }, [enabled]);
  return fit;
};

// The list's content in each state. `inDrawer`: the phone drawer, which shows as many rows as fit.
// `onContents`: told, for analytics, what the list shows once that's known.
const ListBody = ({ inDrawer = false, onContents }) => {
  const { books, failed, retry } = useRecentBooks(inDrawer ? Sefaria.RECENT_BOOKS_MAX : DROPDOWN_LIMIT, {
    fresh: true,
  });
  const bodyRef = useRef(null);
  const loggedIn = !!Sefaria._uid;
  const rowCount = books?.items.length;
  const fitsMany = inDrawer && loggedIn && rowCount > 1;
  const fit = useRowsThatFit(bodyRef, fitsMany, rowCount);

  const loadFailed = !books && failed;
  const shown = !loggedIn ? Math.min(rowCount, 1) : fitsMany ? (fit ?? rowCount) : rowCount;
  // The drawer knows how many rows it shows only once they're measured
  const known = !Sefaria.is_history_enabled || loadFailed || (!!books && (!fitsMany || fit !== null));
  useEffect(() => {
    if (!known) return;
    if (!Sefaria.is_history_enabled) onContents({ state: 'history_off' });
    else if (loadFailed) onContents({ state: 'load_failed' });
    else onContents(getListAttributes(shown, books.total));
  }, [known]);

  if (!Sefaria.is_history_enabled || loadFailed) {
    return (
      <div className="clPanelBody">
        {Sefaria.is_history_enabled ? <LoadError onRetry={retry} /> : <HistoryOffNote />}
      </div>
    );
  }
  if (!books) {
    // Nothing on hand yet: the panel keeps its size, with no "Loading…" to flash
    return (
      <div className="clPanelBody clPending" aria-busy="true">
        <SampleRows />
        {loggedIn && (
          <div className="clFooter">
            <AllHistoryLink />
          </div>
        )}
      </div>
    );
  }
  const { items, total } = books;
  if (!loggedIn) {
    return (
      <div className="clPanelBody">
        {items.length ? (
          <ul className="clList">
            <CurrentlyLearningRow item={items[0]} position={1} />
          </ul>
        ) : (
          <>
            <Message id="currently_learning.logged_out_panel.note" />
            <SampleRows count={1} />
          </>
        )}
        {/* Signing in finishes in the buttons' own code, so they stay on the page while it goes on in its popup */}
        <div className="clPitch" data-prevent-close="true">
          <p className="clSignUpPrompt">
            <InterfaceHtml id="currently_learning.logged_out_panel.signup_prompt" />
          </p>
          <SignInButtons source={SIGNUP_SOURCE} />
        </div>
      </div>
    );
  }
  if (!items.length) {
    return (
      <div className="clPanelBody clEmpty">
        <Message id="currently_learning.empty_state" />
        <SampleRows />
      </div>
    );
  }
  return (
    <div className={classNames('clPanelBody', { clFitRows: fitsMany })} ref={bodyRef}>
      <ul className={classNames('clList', { clRowsCut: shown < items.length })}>
        {items.slice(0, shown).map((item, i) => (
          <CurrentlyLearningRow key={item.book} item={item} position={i + 1} />
        ))}
      </ul>
      {items.length === 1 && <EmptySlot className="clPanelSlot" />}
      <div className="clFooter">
        <AllHistoryLink total={total} />
      </div>
    </div>
  );
};
ListBody.propTypes = { inDrawer: PropTypes.bool, onContents: PropTypes.func.isRequired };

// Desktop: the site header's history icon and its dropdown
const CurrentlyLearningHeaderDropdown = () => {
  const [open, setListOpen] = useListOpen();
  const [menuRef, reportContents] = useHistoryMenuTracking(open);
  return (
    <DropdownMenu
      positioningClass="headerDropdownMenu clHeaderDropdown"
      buttonComponent={<HistoryIconButton open={open} inSiteHeader />}
      onOpen={() => setListOpen(true)}
      onClose={() => setListOpen(false)}
    >
      <div
        className="currentlyLearning clDropdownPanel sans-serif"
        role="region"
        aria-labelledby="clDropdownTitle"
        ref={menuRef}
      >
        <h2 className="clHeading" id="clDropdownTitle">
          <InterfaceText>currently_learning.title</InterfaceText>
        </h2>
        {open && <ListBody onContents={reportContents} />}
      </div>
    </DropdownMenu>
  );
};

// Phones: a drawer from the trailing edge over a dimmed page. Focus stays in it while it's open.
const HistoryDrawer = ({ onClose, menuRef, onContents }) => {
  const drawerRef = useRef(null);

  useEffect(() => {
    const drawer = drawerRef.current;
    const previous = document.activeElement;
    Sefaria.util.focusFirstElement(drawer);
    const onKey = (e) => Sefaria.util.trapFocusWithTab(e, { container: drawer, onClose });
    document.addEventListener('keydown', onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = overflow;
      previous?.focus?.();
    };
  }, [onClose]);

  // Following a link navigates in-app, so close the drawer.
  const onClick = (e) => {
    if (e.target.closest('a[href]')) onClose();
  };

  return ReactDOM.createPortal(
    <div className="clDrawerBox" ref={menuRef}>
      <div className="clDrawerScrim" onClick={onClose} />
      <div
        className="currentlyLearning clDrawer sans-serif"
        role="dialog"
        aria-modal="true"
        aria-labelledby="clDrawerTitle"
        dir={Sefaria.interfaceLang === 'hebrew' ? 'rtl' : 'ltr'}
        ref={drawerRef}
        onClick={onClick}
      >
        <div className="clDrawerHeader">
          <h2 className="clHeading" id="clDrawerTitle">
            <InterfaceText>currently_learning.title</InterfaceText>
          </h2>
          <button type="button" className="clDrawerClose" aria-label={Sefaria._('common.close')} onClick={onClose}>
            <span aria-hidden="true">×</span>
          </button>
        </div>
        <ListBody inDrawer onContents={onContents} />
      </div>
    </div>,
    document.body
  );
};
HistoryDrawer.propTypes = {
  onClose: PropTypes.func.isRequired,
  menuRef: PropTypes.func.isRequired,
  onContents: PropTypes.func.isRequired,
};

// Phones: the history icon at the end of the site header, or in the reader bar
const CurrentlyLearningMobileButton = () => {
  const [open, setListOpen] = useListOpen();
  const close = useCallback(() => setListOpen(false), [setListOpen]);
  const [menuRef, reportContents] = useHistoryMenuTracking(open);
  return (
    <>
      <HistoryIconButton open={open} aria-haspopup="dialog" onClick={() => setListOpen(true)} />
      {open && <HistoryDrawer onClose={close} menuRef={menuRef} onContents={reportContents} />}
    </>
  );
};

export { CurrentlyLearningHeaderDropdown, CurrentlyLearningMobileButton };
