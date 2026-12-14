// DEMO ONLY (design/currently-learning): a "Demo" button on Cauldrons and localhost that forces the Currently
// Learning states, so they can be shown without editing URLs or opening a logged-out window. Never shown on
// sefaria.org. Remove before this ships.
// Settings live in localStorage. Arming an interceptor shows it in the next text opened; the other settings reload
// the page, since the code reads them once at load.
// Nothing here calls Sefaria._() at load: the server hasn't set the interface language yet then.
import React, { useEffect, useRef, useState } from 'react';
import ReactDOM from 'react-dom';
import Sefaria from './sefaria/sefaria';

const KEY = 'clDemo';
const PAGE_LOADED_AT = Date.now();

export const isDemoHost = () => {
  if (typeof window === 'undefined') return false;
  const host = window.location.hostname;
  return host.endsWith('.cauldron.sefaria.org') || host === 'localhost' || host === '127.0.0.1';
};

export const readDemo = () => {
  if (!isDemoHost()) return {};
  try {
    return JSON.parse(window.localStorage.getItem(KEY)) || {};
  } catch (e) {
    return {};
  }
};

const writeDemo = (patch) => {
  const next = { ...readDemo(), ...patch };
  window.localStorage.setItem(KEY, JSON.stringify(next));
  return next;
};

// Whether an armed interceptor should show now. It shows in the next text: a text opened in the app (another path
// than where it was armed), or any page loaded after it was armed. Both the phone and desktop copies of an
// interceptor ask, so a fresh "yes" is repeated for a while (on a slow phone the reader's copy mounts seconds after
// the header's).
const shownAt = {};
const takeArmed = (kind) => {
  if (shownAt[kind] && Date.now() - shownAt[kind] < 10000) return true;
  const demo = readDemo();
  if (demo.arm !== kind) return false;
  if (demo.armedAt === window.location.pathname && demo.armedTime > PAGE_LOADED_AT) return false;
  writeDemo({ arm: null });
  shownAt[kind] = Date.now();
  return true;
};

// Calls onShow when the interceptor `kind` ('firstread' | 'welcome') is armed and the reader is in the next text.
// Checks on mount and then every moment, since the reader changes texts without reloading.
export const useDemoArm = (kind, onShow) => {
  const onShowRef = useRef(onShow);
  onShowRef.current = onShow;
  useEffect(() => {
    if (!isDemoHost()) return undefined;
    const check = () => takeArmed(kind) && onShowRef.current();
    check();
    const timer = setInterval(check, 700);
    return () => clearInterval(timer);
  }, [kind]);
};

const INTERCEPTORS = [
  { kind: 'firstread', label: 'First-read note' },
  { kind: 'welcome', label: 'Welcome back card' },
];

const Choice = ({ label, options, value, onPick }) => (
  <div className="clDemoRow">
    <span className="clDemoLabel">{label}</span>
    <div className="clDemoChoices" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button
          key={String(v)}
          type="button"
          className="clDemoChoice"
          aria-pressed={value === v}
          onClick={() => value !== v && onPick(v)}
        >
          {text}
        </button>
      ))}
    </div>
  </div>
);

const DemoPanel = () => {
  const [open, setOpen] = useState(false);
  const [demo, setDemo] = useState(readDemo);
  const loggedIn = !!Sefaria._uid;
  const arm = (kind) => setDemo(writeDemo({ arm: kind, armedAt: window.location.pathname, armedTime: Date.now() }));
  const setAndReload = (patch) => {
    writeDemo(patch);
    window.location.reload();
  };
  const armed = INTERCEPTORS.find((i) => i.kind === demo.arm);
  return (
    <div className="clDemo sans-serif" dir="ltr">
      {open && (
        <div className="clDemoPanel" role="dialog" aria-label="Demo controls">
          <div className="clDemoRow">
            <span className="clDemoLabel">Show in the next text you open</span>
            <div className="clDemoChoices">
              {INTERCEPTORS.map(({ kind, label }) => (
                <button
                  key={kind}
                  type="button"
                  className="clDemoChoice"
                  aria-pressed={demo.arm === kind}
                  onClick={() => arm(kind)}
                >
                  {label}
                </button>
              ))}
            </div>
            <p className="clDemoNote" role="status">
              {armed ? (
                <>
                  {armed.label} is ready: open any text.{' '}
                  <button type="button" className="clDemoLink" onClick={() => setDemo(writeDemo({ arm: null }))}>
                    Cancel
                  </button>
                </>
              ) : (
                'Click one again any time to show it again, even after closing it.'
              )}
            </p>
          </div>
          {loggedIn ? (
            <Choice
              label="Welcome back card as"
              options={[
                [false, 'Logged in'],
                [true, 'Logged out'],
              ]}
              value={!!demo.welcomeLoggedOut}
              onPick={(v) => setDemo(writeDemo({ welcomeLoggedOut: v }))}
            />
          ) : (
            <p className="clDemoNote">{"You're logged out, so the welcome back card shows the logged-out version."}</p>
          )}
          <Choice
            label="Texts in your history"
            options={[
              [0, '0'],
              [1, '1'],
              [3, '3'],
              [null, 'All'],
            ]}
            value={demo.books ?? null}
            onPick={(v) => setAndReload({ books: v })}
          />
          <Choice
            label="Reading history"
            options={[
              [false, 'On'],
              [true, 'Off'],
            ]}
            value={!!demo.historyOff}
            onPick={(v) => setAndReload({ historyOff: v })}
          />
          <button
            type="button"
            className="clDemoLink clDemoReset"
            onClick={() => {
              // Also forgets which interceptors showed and were answered (browser and account), so the real rules
              // start over
              window.localStorage.removeItem(KEY);
              window.localStorage.removeItem('currently_learning_prompts');
              const reload = () => window.location.reload();
              if (Sefaria._uid) {
                Sefaria.editProfileAPI({
                  settings: {
                    currently_learning_prompts: {
                      welcomeDone: false,
                      welcomeShown: 0,
                      firstReadShown: false,
                    },
                  },
                }).then(reload, reload);
              } else reload();
            }}
          >
            Reset everything
          </button>
        </div>
      )}
      <button type="button" className="clDemoToggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? 'Close demo' : 'Demo'}
      </button>
    </div>
  );
};

export const mountDemoPanel = () => {
  if (!isDemoHost()) return;
  const mount = () => {
    const el = document.createElement('div');
    document.body.appendChild(el);
    ReactDOM.render(<DemoPanel />, el);
  };
  // After load, so Sefaria (the logged-in user) is set up
  if (document.readyState === 'complete') mount();
  else window.addEventListener('load', mount);
};
