// The history icon's list of the reader's last texts, loaded on each open: a dropdown from the site header on desktop,
// a drawer over the page on phones (from the site header or the reader bar).
import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from '../sefaria/sefaria';
import { InterfaceHtml, InterfaceText } from '../Misc';
import { DropdownMenu } from '../common/DropdownMenu';
import { useRecentBooks } from './books';
import { useListOpen } from './iconState';
import {
  AllHistoryLink,
  CurrentlyLearningRow,
  EmptySlot,
  HistoryIconButton,
  HistoryOffNote,
  Message,
  SampleRows,
  SignInButtons,
} from './parts';

const DROPDOWN_LIMIT = 5;

const useRowsThatFit = (listRef, enabled) => {
  // How many rows fit in `listRef` (the drawer's rows, which take the room above All history), measured again when it
  // resizes. Rows are all the same height.
  const [fit, setFit] = useState(null);
  useLayoutEffect(() => {
    const list = listRef.current;
    if (!enabled || !list) return undefined;
    const measure = () => {
      const row = list.querySelector('.clRow');
      if (row?.offsetHeight) setFit(Math.max(1, Math.floor(list.clientHeight / row.offsetHeight)));
    };
    measure();
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', measure);
      return () => window.removeEventListener('resize', measure);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(list);
    return () => observer.disconnect();
  }, [listRef, enabled]);
  return fit;
};

// The list's content in each state. `inDrawer`: the phone drawer, which shows as many rows as fit.
const ListBody = ({ inDrawer = false }) => {
  const books = useRecentBooks(inDrawer ? Sefaria.RECENT_BOOKS_MAX : DROPDOWN_LIMIT, { fresh: true });
  const listRef = useRef(null);
  const loggedIn = !!Sefaria._uid;
  const fitsMany = inDrawer && loggedIn && books?.items.length > 1;
  const fit = useRowsThatFit(listRef, fitsMany);

  if (!Sefaria.is_history_enabled) {
    return (
      <div className="clPanelBody">
        <HistoryOffNote />
      </div>
    );
  }
  if (!books) {
    return (
      <div className="clPanelBody">
        <Message id="currently_learning.loading" />
      </div>
    );
  }
  const { items, total } = books;
  if (!loggedIn) {
    return (
      <div className="clPanelBody">
        {items.length ? (
          <ul className="clList">
            <CurrentlyLearningRow item={items[0]} />
          </ul>
        ) : (
          <>
            <Message id="currently_learning.logged_out_panel.note" />
            <SampleRows count={1} />
          </>
        )}
        <p className="clSignUpPrompt">
          <InterfaceHtml id="currently_learning.logged_out_panel.signup_prompt" />
        </p>
        <SignInButtons />
      </div>
    );
  }
  if (!items.length) {
    return (
      <div className="clPanelBody">
        <Message id="currently_learning.empty_state" />
        <SampleRows />
      </div>
    );
  }
  return (
    <div className={classNames('clPanelBody', { clFitRows: fitsMany })}>
      <ul className="clList" ref={listRef}>
        {items.slice(0, fitsMany ? (fit ?? items.length) : items.length).map((item) => (
          <CurrentlyLearningRow key={item.book} item={item} />
        ))}
      </ul>
      {items.length === 1 && <EmptySlot />}
      <div className="clFooter">
        <AllHistoryLink total={total} />
      </div>
    </div>
  );
};
ListBody.propTypes = { inDrawer: PropTypes.bool };

// Desktop: the site header's history icon and its dropdown
const CurrentlyLearningHeaderDropdown = () => {
  const [open, setListOpen] = useListOpen();
  return (
    <DropdownMenu
      positioningClass="headerDropdownMenu clHeaderDropdown"
      buttonComponent={<HistoryIconButton open={open} className="icon-only" />}
      onOpen={() => setListOpen(true)}
      onClose={() => setListOpen(false)}
    >
      <div className="currentlyLearning clDropdownPanel sans-serif" role="region" aria-labelledby="clDropdownTitle">
        <h2 className="clHeading" id="clDropdownTitle">
          <InterfaceText>currently_learning.title</InterfaceText>
        </h2>
        {open && <ListBody />}
      </div>
    </DropdownMenu>
  );
};

// Phones: a drawer from the trailing edge over a dimmed page. Focus stays in it while it's open.
const HistoryDrawer = ({ onClose }) => {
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
    <div className="clDrawerBox">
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
        <ListBody inDrawer />
      </div>
    </div>,
    document.body
  );
};
HistoryDrawer.propTypes = { onClose: PropTypes.func.isRequired };

// Phones: the history icon at the end of the site header, or in the reader bar
const CurrentlyLearningMobileButton = () => {
  const [open, setListOpen] = useListOpen();
  const close = useCallback(() => setListOpen(false), [setListOpen]);
  return (
    <>
      <HistoryIconButton open={open} aria-haspopup="dialog" onClick={() => setListOpen(true)} />
      {open && <HistoryDrawer onClose={close} />}
    </>
  );
};

export { CurrentlyLearningHeaderDropdown, CurrentlyLearningMobileButton };
