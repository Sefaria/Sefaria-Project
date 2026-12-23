/**
 * The shared message, section and nav events: when each is sent, and what it carries.
 */
import React, { useEffect, useRef } from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import { itemProps, trackSectionClick, useMenuTracking, useMessageTracking, useSectionTracking } from '../uiAnalytics';

let container;
let observers;
let visibility;

const events = (name) =>
  gtag.mock.calls.filter(([, n]) => !name || n === name).map(([, n, params]) => ({ n, ...params }));
const names = () => events().map(({ n }) => n);
const render = (element) => act(() => void ReactDOM.render(element, container));
const click = (selector, options = {}) =>
  act(() => {
    container.querySelector(selector).dispatchEvent(new MouseEvent('click', { bubbles: true, ...options }));
  });
const setVisibility = (value) => {
  visibility = value;
  act(() => void document.dispatchEvent(new Event('visibilitychange')));
};
const showOnScreen = (height, visibleHeight) =>
  act(() =>
    observers.forEach((o) =>
      o.callback([{ boundingClientRect: { height }, intersectionRect: { height: visibleHeight } }])
    )
  );
const wait = (ms) => act(() => void jest.advanceTimersByTime(ms));

beforeEach(() => {
  jest.useFakeTimers();
  container = document.body.appendChild(document.createElement('div'));
  observers = [];
  visibility = 'visible';
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility });
  window.innerHeight = 800;
  global.gtag = jest.fn();
  global.IntersectionObserver = class {
    constructor(callback) {
      this.callback = callback;
      observers.push(this);
    }
    observe() {}
    disconnect() {
      observers = observers.filter((o) => o !== this);
    }
  };
});
afterEach(() => {
  ReactDOM.unmountComponentAtNode(container);
  container.remove();
  jest.useRealTimers();
});

describe('messages', () => {
  const exit = { current: null };
  const Message = () => {
    const ref = useMessageTracking({
      project: 'p',
      messageName: 'welcome_back',
      messageType: 'popup',
      exitRef: exit,
    });
    return (
      <div ref={ref}>
        <button
          className="go"
          {...itemProps('book', 'Genesis', {
            elementType: 'button',
            elementValue: 'take_me_there',
            contentType: 'Tanakh',
          })}
        />
        <button className="close" />
        <button className="google" data-provider="google" />
        <button className="off" data-provider="apple" disabled />
      </div>
    );
  };

  test('are presented once, and dismissed with the same id', () => {
    render(<Message />);
    render(<Message />);
    exit.current = 'timed_out';
    render(null);
    expect(names()).toEqual(['message_presented', 'message_dismissed']);
    const [presented, dismissed] = events();
    expect(presented).toMatchObject({ project: 'p', message_name: 'welcome_back', message_type: 'popup' });
    expect(presented.message_view_id).toBeTruthy();
    expect(dismissed).toMatchObject({ message_view_id: presented.message_view_id, exit: 'timed_out' });
  });

  test('a click is reported, then the dismissal says what was clicked', () => {
    render(<Message />);
    click('.go');
    render(null);
    expect(names()).toEqual(['message_presented', 'message_clicked', 'message_dismissed']);
    expect(events()[1]).toMatchObject({
      element_type: 'button',
      element_value: 'take_me_there',
      item_type: 'book',
      item_id: 'Genesis',
      content_type: 'Tanakh',
    });
    expect(events()[2].exit).toBe('take_me_there');
  });

  test('the sign-in buttons are items; other buttons and disabled ones are not', () => {
    render(<Message />);
    click('.close');
    click('.off');
    expect(events('message_clicked')).toEqual([]);
    click('.google');
    expect(events('message_clicked')[0]).toMatchObject({
      element_type: 'button',
      element_value: 'continue_with_google',
      item_type: 'sign_in_method',
      item_id: 'google',
    });
  });

  test('going away with no reason given is navigated, and each showing has its own id', () => {
    render(<Message />);
    render(null);
    render(<Message />);
    const [first, dismissed, second] = events();
    expect(dismissed.exit).toBe('navigated');
    expect(second.message_view_id).not.toBe(first.message_view_id);
  });

  test('in a background tab, wait until the tab is looked at', () => {
    visibility = 'hidden';
    render(<Message />);
    expect(names()).toEqual([]);
    setVisibility('visible');
    setVisibility('hidden');
    setVisibility('visible');
    expect(names()).toEqual(['message_presented']);
  });

  test('never seen in a background tab, nothing is sent', () => {
    visibility = 'hidden';
    render(<Message />);
    render(null);
    expect(names()).toEqual([]);
  });

  test('closing the page dismisses it once', () => {
    render(<Message />);
    act(() => void window.dispatchEvent(new Event('pagehide')));
    render(null);
    expect(events('message_dismissed').map((e) => e.exit)).toEqual(['page_closed']);
  });
});

describe('sections', () => {
  const Section = ({ name = 'texts', ready, count = 3 }) => {
    const ref = useSectionTracking({
      pageType: 'history',
      sectionName: name,
      sectionPosition: 1,
      attributes: { state: 'has_books', count },
      ready,
    });
    return (
      <div ref={ref}>
        <a
          className="book"
          {...itemProps('book', 'Berakhot', {
            elementType: 'card',
            contentType: 'Talmud',
            position: 2,
          })}
        />
      </div>
    );
  };

  test('are viewed after a second at least half visible, once', () => {
    render(<Section />);
    showOnScreen(200, 99);
    wait(2000);
    expect(names()).toEqual([]);
    showOnScreen(200, 100);
    wait(999);
    expect(names()).toEqual([]);
    wait(1);
    showOnScreen(200, 0);
    showOnScreen(200, 200);
    wait(2000);
    expect(names()).toEqual(['section_viewed']);
    expect(events()[0]).toMatchObject({
      page_type: 'history',
      section_name: 'texts',
      section_position: 1,
      attributes: '{"state":"has_books","count":3}',
    });
  });

  test('scrolling past in under a second is not a view', () => {
    render(<Section />);
    showOnScreen(200, 200);
    wait(500);
    showOnScreen(200, 0);
    wait(2000);
    expect(names()).toEqual([]);
  });

  test('one taller than the screen has to fill half the screen', () => {
    render(<Section />);
    showOnScreen(4000, 399);
    wait(1000);
    expect(names()).toEqual([]);
    showOnScreen(4000, 400);
    wait(1000);
    expect(names()).toEqual(['section_viewed']);
  });

  test('a hidden tab does not count', () => {
    render(<Section />);
    showOnScreen(200, 200);
    setVisibility('hidden');
    wait(2000);
    expect(names()).toEqual([]);
    setVisibility('visible');
    wait(1000);
    expect(names()).toEqual(['section_viewed']);
  });

  test('nothing is viewed until the content is ready', () => {
    render(<Section ready={false} />);
    expect(observers).toHaveLength(0);
    render(<Section ready />);
    showOnScreen(200, 200);
    wait(1000);
    expect(names()).toEqual(['section_viewed']);
  });

  test('a quick click counts as a view, and carries its id', () => {
    render(<Section />);
    click('.book');
    expect(names()).toEqual(['section_viewed', 'section_clicked']);
    const [viewed, clicked] = events();
    expect(clicked).not.toHaveProperty('section_position');
    expect(clicked).not.toHaveProperty('element_value');
    expect(clicked).toMatchObject({
      section_view_id: viewed.section_view_id,
      element_type: 'card',
      item_id: 'Berakhot',
      content_type: 'Talmud',
      attributes: '{"position":2}',
    });
  });

  test('a cmd-click that the app stops at the document is still reported', () => {
    const stop = (e) => e.stopImmediatePropagation();
    document.addEventListener('click', stop, true);
    render(<Section />);
    click('.book', { metaKey: true });
    document.removeEventListener('click', stop, true);
    expect(events('section_clicked')).toHaveLength(1);
  });

  test('switching lists on a page starts a new view', () => {
    render(<Section name="texts" />);
    trackSectionClick('history', 'texts', {
      elementType: 'tab',
      elementValue: 'all_activity',
      itemType: 'control',
      itemId: 'activity_view',
    });
    render(<Section name="activity" />);
    showOnScreen(200, 200);
    wait(1000);
    const viewed = events('section_viewed');
    expect(viewed.map((e) => e.section_name)).toEqual(['texts', 'activity']);
    expect(viewed[0].section_view_id).not.toBe(viewed[1].section_view_id);
    expect(events('section_clicked')).toMatchObject([
      { element_type: 'tab', element_value: 'all_activity', item_type: 'control', item_id: 'activity_view' },
    ]);
  });

  test('attributes can be a function, called when the view is sent', () => {
    let count = 1;
    const Late = () => (
      <div ref={useSectionTracking({ pageType: 'home', sectionName: 'late', attributes: () => ({ count }) })} />
    );
    render(<Late />);
    count = 2;
    showOnScreen(200, 200);
    wait(1000);
    expect(events()[0].attributes).toBe('{"count":2}');
  });

  test('attributes over 100 characters are left out, not cut', () => {
    render(<Section count={'x'.repeat(100)} />);
    click('.book');
    expect(events('section_viewed')[0]).not.toHaveProperty('attributes');
  });
});

describe('header menus', () => {
  const Contents = ({ contents, report }) => {
    useEffect(() => {
      if (contents !== undefined) report(contents);
    }, [contents]);
    return (
      <a className="page" {...itemProps('page', 'history', { elementType: 'link', elementValue: 'all_history' })} />
    );
  };
  const Menu = ({ open, contents }) => {
    const [ref, report] = useMenuTracking({ menuName: 'history_menu', iconValue: 'history', open });
    return <div ref={ref}>{open && <Contents contents={contents} report={report} />}</div>;
  };
  const has5 = { state: 'has_books', count: 5 };

  test('the opening waits for what the menu shows', () => {
    render(<Menu open={false} />);
    render(<Menu open />);
    expect(names()).toEqual([]);
    render(<Menu open contents={has5} />);
    expect(events()).toMatchObject([
      {
        n: 'nav_clicked',
        nav_location: 'header',
        element_type: 'icon',
        element_value: 'history',
        item_type: 'menu',
        item_id: 'history_menu',
      },
    ]);
    expect(events()[0].attributes).toBe('{"state":"has_books","count":5}');
  });

  test('known at once, it is sent at once, and once per opening', () => {
    render(<Menu open contents={has5} />);
    render(<Menu open={false} />);
    render(<Menu open contents={has5} />);
    expect(names()).toEqual(['nav_clicked', 'nav_clicked']);
  });

  test('a click in the menu before that sends the opening first', () => {
    render(<Menu open />);
    click('.page');
    expect(events().map((e) => [e.nav_location, e.item_id])).toEqual([
      ['header', 'history_menu'],
      ['history_menu', 'history'],
    ]);
    expect(events()[1]).toMatchObject({ element_type: 'link', element_value: 'all_history' });
  });

  test('closed before the contents are known, the opening is still sent, with no state', () => {
    render(<Menu open />);
    render(<Menu open={false} />);
    expect(events()).toHaveLength(1);
    expect(events()[0]).not.toHaveProperty('attributes');
  });
});

test('a missing or broken gtag never breaks the page', () => {
  const Broken = () => {
    const ref = useMessageTracking({ project: 'p', messageName: 'm', messageType: 'toast', exitRef: useRef(null) });
    return <div ref={ref} />;
  };
  global.gtag = () => {
    throw new Error('blocked');
  };
  expect(() => render(<Broken />)).not.toThrow();
  delete global.gtag;
  expect(() => render(null)).not.toThrow();
});
