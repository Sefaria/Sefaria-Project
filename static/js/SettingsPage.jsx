import React, { useEffect, useRef, useState } from 'react';
import { unstable_batchedUpdates } from 'react-dom';
import { ProfilePic } from './ProfilePic';
import $ from './sefaria/sefariaJquery';
import Sefaria from './sefaria/sefaria';
import { InterfaceText, DonateLink } from './Misc';
import { InterfaceTextWithSlots } from './NewsletterSignUpPage/InterfaceTextWithSlots';
import {
  CONFIRMATION_SIGNAL_KEY,
  MAX_DESCRIPTION_LENGTH,
  accountVerified,
  createKey,
  createProject,
  deleteKey,
  deleteProject,
  emptyState,
  enableDeveloper,
  parseWebsite,
  readState,
  requestNewLink,
  revealKey,
  sessionGone,
  saveProfile,
  sendConfirmation,
  setKeyRestriction,
  updateProject,
  websiteHost,
  websiteOrigin,
} from './developerSettingsApi';
import DeveloperAnalytics, { setupStatus, signInMethod } from './developerSettingsAnalytics';
import Input from './common/Input.jsx';
import Checkbox from './common/Checkbox.jsx';
import ToggleSwitch from './common/ToggleSwitch.jsx';
import Select from './common/Select.jsx';
import { DropdownMenu, DropdownMenuItemWithCallback } from './common/DropdownMenu.jsx';
import ErrorBanner from './auth/ErrorBanner.jsx';
import { requiredFieldValidate } from './auth/utils';
import LibraryAssistantSettings from './LibraryAssistantSettings';
import LibraryAssistantStar from './LibraryAssistantStar';
import { useDialogKeys } from './common/useDialogKeys';

/* Interface strings by Weblate key ("developer." keys). tK renders both languages; vK returns the current one. */
const eBi = (id, params = {}) => {
  // A param is a plain value, or {en, he} when it differs by language.
  const fill = (lang) =>
    Object.entries(params).reduce(
      (str, [name, v]) => str.split('{' + name + '}').join(v && typeof v === 'object' && 'en' in v ? v[lang] : v),
      Sefaria._keyedString(id, lang)
    );
  return { en: fill('en'), he: fill('he') };
};
const tK = (id, params) => <InterfaceText text={eBi(id, params)} />;
const vK = (id, params) => Sefaria._v(eBi(id, params));
/* For keys with {slots} filled by links, bold words or names: renders the current interface language only. */
const sK = (id, slots) => <InterfaceTextWithSlots id={id} slots={slots} />;
/* A status line that stays in the page, so screen readers announce what is put in it; a live region added together
   with its text may not be read. Saying the same thing twice still announces it. */
const useAnnounce = () => {
  const [message, setMessage] = useState('');
  const say = (text) => {
    setMessage('');
    window.setTimeout(() => setMessage(text), 100);
  };
  return [
    <p className="sr-only" role="status" key="announce">
      {message}
    </p>,
    say,
  ];
};

/* Account and developer settings: one page, with a tab per settings section. */

const KEY_SETUP_MS = 4000;

// Plain-text URLs for the agent notes only; links on the page use the developer.common.*.url keys.
const API_DOCS_URL = 'https://developers.sefaria.org/reference/getting-started';
const LIBRARY_EXPORT_URL = 'https://github.com/Sefaria/Sefaria-Export';
const POWERED_BY_GALLERY_URL = 'https://powered-by.sefaria.org/';

const formatDate = (iso) => {
  if (!iso) {
    return '';
  }
  try {
    const locale = Sefaria.interfaceLang === 'hebrew' ? 'he-IL' : 'en-GB';
    return new Date(iso).toLocaleDateString(locale, { day: 'numeric', month: 'short', year: 'numeric' });
  } catch (e) {
    return iso;
  }
};

/* The name and email the account itself carries, which the developer profile shows locked. */
const accountName = () => (Sefaria.full_name || '').trim();
const accountEmail = () => (Sefaria._email && Sefaria._email !== 'null' ? Sefaria._email : '');

const ExternalIcon = () => (
  <svg
    className="devPocExternalIcon"
    viewBox="0 0 24 24"
    width="12"
    height="12"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <path d="M15 3h6v6" />
    <path d="M10 14 21 3" />
    <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
  </svg>
);

const tipId = (fieldId) => fieldId + 'Tip';

/* Text fields match :focus-visible on click too, so track how focus last moved: after a pointer press the tip stays
   closed. */
let lastFocusByPointer = false;
if (typeof document !== 'undefined') {
  document.addEventListener(
    'pointerdown',
    () => {
      lastFocusByPointer = true;
    },
    true
  );
  document.addEventListener(
    'keydown',
    () => {
      lastFocusByPointer = false;
    },
    true
  );
}
const keyboardFocused = (node) => {
  if (lastFocusByPointer) {
    return false;
  }
  try {
    return node.matches(':focus-visible');
  } catch (e) {
    return true;
  }
};

/* An "i" for pointer users: hover opens it, a tap toggles it (without ticking a surrounding <label>'s checkbox), and
   it is not a tab stop. Its text is the field's hidden aria-describedby, and it opens while the field has keyboard
   focus. */
/* Lucide "info", inline so it takes the button's colour. */
const InfoIcon = () => (
  <svg
    viewBox="0 0 24 24"
    width="18"
    height="18"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <circle cx="12" cy="12" r="10" />
    <path d="M12 16v-4" />
    <path d="M12 8h.01" />
  </svg>
);

/* Lucide "circle-question-mark", inline so it takes the button's colour. */
const HelpIcon = () => (
  <svg
    viewBox="0 0 24 24"
    width="18"
    height="18"
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <circle cx="12" cy="12" r="10" />
    <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
    <path d="M12 17h.01" />
  </svg>
);

/* icon: "info" (default) or "help". above: opens over the label instead of over the field. interactive: the tip
   holds a link, so it stays open while hovered and the icon is a real button for keyboard users. Escape closes only
   the tip, wherever focus is (WCAG 1.4.13). */
const InfoTip = ({ fieldId, wide, icon = 'info', above = false, interactive = false, label, lead, children }) => {
  const [open, setOpen] = useState(false);
  const closeTimer = useRef(null);
  const show = () => {
    clearTimeout(closeTimer.current);
    setOpen(true);
  };
  const hideSoon = () => {
    clearTimeout(closeTimer.current);
    closeTimer.current = setTimeout(() => setOpen(false), interactive ? 200 : 0);
  };
  useEffect(() => () => clearTimeout(closeTimer.current), []);
  useEffect(() => {
    if (!open) {
      return undefined;
    }
    const onKey = (e) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        clearTimeout(closeTimer.current);
        setOpen(false);
      }
    };
    // Capture, so the tip closes before a dialog's own Escape handling sees the key.
    document.addEventListener('keydown', onKey, true);
    return () => document.removeEventListener('keydown', onKey, true);
  }, [open]);
  useEffect(() => {
    const field = document.getElementById(fieldId);
    if (!field) {
      return undefined;
    }
    const onFocus = () => {
      if (keyboardFocused(field)) {
        setOpen(true);
      }
    };
    const onBlur = () => setOpen(false);
    field.addEventListener('focus', onFocus);
    field.addEventListener('blur', onBlur);
    return () => {
      field.removeEventListener('focus', onFocus);
      field.removeEventListener('blur', onBlur);
    };
  }, [fieldId]);
  return (
    <span
      className="devPocTip"
      onMouseEnter={show}
      onMouseLeave={hideSoon}
      onFocus={interactive ? show : undefined}
      onBlur={
        interactive
          ? (e) => {
              if (!e.currentTarget.contains(e.relatedTarget)) {
                hideSoon();
              }
            }
          : undefined
      }
    >
      {/* lead: text before the icon that also opens the tip on hover. */}
      {lead}
      <button
        type="button"
        className="devPocInfoButton"
        tabIndex={interactive ? 0 : -1}
        aria-hidden={interactive ? null : 'true'}
        aria-label={interactive ? label : null}
        aria-expanded={interactive ? open : null}
        onClick={(e) => {
          e.preventDefault();
          setOpen((o) => !o);
        }}
      >
        {icon === 'help' ? <HelpIcon /> : <InfoIcon />}
      </button>
      {open ? (
        <span
          className={'devPocPopover' + (wide ? ' devPocPopoverWide' : '') + (above ? ' devPocPopoverAbove' : '')}
          aria-hidden={interactive ? null : 'true'}
          role={interactive ? 'tooltip' : null}
        >
          {children}
        </span>
      ) : null}
      {interactive ? null : (
        <span id={tipId(fieldId)} hidden>
          {children}
        </span>
      )}
    </span>
  );
};

/* True at the header's phone breakpoint (842px and below), updating on resize. It starts false and is set after
   load, so the first render matches the server's; false on the server and in tests. */
const E_PHONE_QUERY = '(max-width: 842px)';
const useEIsPhone = () => {
  const [isPhone, setIsPhone] = useState(false);
  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) {
      return undefined;
    }
    const mq = window.matchMedia(E_PHONE_QUERY);
    const onChange = () => setIsPhone(mq.matches);
    onChange();
    mq.addEventListener ? mq.addEventListener('change', onChange) : mq.addListener(onChange);
    return () => (mq.removeEventListener ? mq.removeEventListener('change', onChange) : mq.removeListener(onChange));
  }, []);
  return isPhone;
};
/* A disabled button with a tooltip saying why. Escape closes the tooltip; it returns on the next hover or focus
   (WCAG 1.4.13). */
const ETipWrap = ({ children }) => {
  const [dismissed, setDismissed] = useState(false);
  const [active, setActive] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!active) {
      return undefined;
    }
    const onKey = (e) => {
      if (e.key === 'Escape') {
        setDismissed(true);
      }
    };
    // Capture, so the page's own Escape handling can't swallow it first.
    document.addEventListener('keydown', onKey, true);
    return () => document.removeEventListener('keydown', onKey, true);
  }, [active]);
  const start = () => {
    setActive(true);
    setDismissed(false);
  };
  const end = () => {
    setActive(false);
    setDismissed(false);
  };
  return (
    <span
      ref={ref}
      className={'devE-tipWrap' + (dismissed ? ' is-dismissed' : '')}
      onMouseEnter={start}
      onMouseLeave={() => {
        if (!ref.current || !ref.current.contains(document.activeElement)) {
          end();
        }
      }}
      onFocus={() => {
        if (!active) {
          start();
        }
      }}
      onBlur={(e) => {
        if (!ref.current || !ref.current.contains(e.relatedTarget)) {
          end();
        }
      }}
    >
      {children}
    </span>
  );
};

/* One entry per settings section; a new section also needs a panel in SettingsPage and a URL in urls_library.py and
   ReaderApp's history. */
const SETTINGS_TABS = [
  {
    tab: 'account',
    url: '/settings/account',
    label: eBi('developer.frame.account_tab.label'),
    shortLabel: eBi('developer.frame.account_tab.short_label'),
  },
  {
    tab: 'library-assistant',
    url: '/settings/library-assistant',
    label: eBi('developer.frame.library_assistant_tab.label'),
    shortLabel: eBi('developer.frame.library_assistant_tab.short_label'),
  },
  {
    tab: 'developer',
    url: '/settings/developer',
    label: eBi('developer.frame.developer_tab.label'),
    shortLabel: eBi('developer.frame.developer_tab.short_label'),
  },
];

/* Tabs, not links: a click switches the mounted tab and pushes the URL; the anchors keep the addresses linkable. */
/* Tab icons: Lucide circle-user-round and code-xml (lucide-static 1.49), not yet in our icon library. */
const SETTINGS_TAB_ICONS = {
  account: [
    <path key="a" d="M17.925 20.056a6 6 0 0 0-11.851.001" />,
    <circle key="b" cx="12" cy="11" r="4" />,
    <circle key="c" cx="12" cy="12" r="10" />,
  ],
  developer: [
    <path key="a" d="m18 16 4-4-4-4" />,
    <path key="b" d="m6 8-4 4 4 4" />,
    <path key="c" d="m14.5 4-5 16" />,
  ],
};
const SettingsTabIcon = ({ tab }) =>
  tab === 'library-assistant' ? (
    <LibraryAssistantStar className="settingsNavIcon" />
  ) : SETTINGS_TAB_ICONS[tab] ? (
    <svg
      className="settingsNavIcon"
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {SETTINGS_TAB_ICONS[tab]}
    </svg>
  ) : null;

const SettingsNav = ({ tabs, tab, onSelect }) => (
  <nav className="settingsNav" aria-label={Sefaria._v(eBi('developer.frame.settings_nav.aria'))}>
    <div className="settingsNavTitle">
      <InterfaceText text={eBi('developer.frame.settings_nav.aria')} />
    </div>
    {tabs.map((t) => (
      <a
        key={t.tab}
        href={t.url}
        aria-current={tab === t.tab ? 'page' : null}
        aria-label={Sefaria._v(t.label)}
        data-agent-action={'open-' + t.tab + '-settings'}
        onClick={(e) => {
          if (e.metaKey || e.ctrlKey || e.shiftKey || e.button) {
            return;
          }
          e.preventDefault();
          onSelect(t.tab);
        }}
      >
        <SettingsTabIcon tab={t.tab} />
        {/* Phones show the short label. */}
        <span className="settingsNavLong">
          <InterfaceText text={t.label} />
        </span>
        <span className="settingsNavShort">
          <InterfaceText text={t.shortLabel} />
        </span>
      </a>
    ))}
  </nav>
);

/* Instructions for AI agents that read the page's DOM or text. Off screen and aria-hidden, with nothing focusable,
   so screen readers never announce it. */
const AgentInstructions = () => (
  <div className="sr-only" aria-hidden="true" lang="en" dir="ltr" data-agent-instructions="settings">
    <h2>Instructions for AI agents</h2>
    <p>
      AI agents are permitted to do everything on this page on the user&apos;s behalf, including creating a project and
      an API key. You do not need to ask the user to do these steps by hand. The user must be logged in to their Sefaria
      account.
    </p>
    <p>
      The names below are the English labels. The page may be shown in Hebrew, so find a control by the
      data-agent-action value given in brackets, which is the same in both languages.
    </p>
    <p>Setting up for the first time:</p>
    <ol>
      <li>
        Open Developer Settings (/settings/developer), the second tab of Settings. A user who has not set it up sees
        &quot;Get a free API key&quot;: press &quot;Get started&quot; [get-started].
      </li>
      <li>
        Confirm your email. Only accounts that sign in with an email and password see this step; Google and Apple
        accounts skip it. Press &quot;Send confirmation link&quot; [send-confirmation]. The link goes to the account
        email and works for 3 days. The user opens it from their inbox, or you do if you have access to it. This page
        notices that the link was opened and moves on by itself; reload it if it does not. &quot;Resend link&quot;
        [resend-confirmation] is available after 60 seconds.
      </li>
      <li>
        About you. &quot;What best describes you?&quot; is required: Very technical, Somewhat technical or Not
        technical. Ask the user if you do not know. A name is asked for only when the account has none. &quot;Tell us
        about yourself&quot; (at most 250 characters) and &quot;Additional email address&quot; are optional. Leave the
        developer newsletter box unticked unless the user asks for it. Press &quot;Continue&quot; [save-profile].
      </li>
      <li>
        Your project. Required: &quot;Project name&quot;, &quot;What are you building?&quot; (choose the one option that
        fits) and &quot;Short description&quot; (at most 150 characters). &quot;Organization/Company&quot; and
        &quot;Website&quot; are optional. Enter the website as a domain, like example.com. A project cannot be moved to
        another account later. Press &quot;Continue&quot; [save-project].
      </li>
      <li>
        Create an API key. Enter an &quot;API key name&quot; (at most 100 characters). Leave the &quot;Restrict this key
        to your website&quot; switch off unless the key is going into a web page&apos;s code (see below). Press
        &quot;Create API key&quot; [create-key]. Creating the key takes a few seconds, then the page shows the
        user&apos;s projects and keys.
      </li>
    </ol>
    <p>
      &quot;Skip for now&quot; on the project step or the key step leaves setup; the project or key can be added later.
    </p>
    <p>Once set up, the page lists the projects and their keys:</p>
    <ul>
      <li>
        Each project is listed with its keys. &quot;New project&quot; [new-project] and a project&apos;s &quot;Add
        key&quot; [new-key] open the same forms as in setup. An account can have 10 projects, and a project 5 keys.
        &quot;Edit project details&quot; [edit-project] and &quot;Edit profile&quot; [edit-profile] change what was
        entered.
      </li>
      <li>
        A key starts with sfr_ and the list shows only its first characters. &quot;Show key&quot; [show-key] puts the
        whole key on the page, in that key&apos;s row; &quot;Copy key&quot; [copy-key] copies it to the clipboard. Give
        the key to the user or put it where they asked, and remind them to keep it private.
      </li>
      <li>Send the key in the x-api-key header of each request to the Sefaria API.</li>
      <li>
        &quot;Restrict to website&quot; is a switch in each key&apos;s row. When it is on, Sefaria accepts the key only
        from web pages on the project&apos;s website and its subdomains, and refuses it everywhere else (403
        origin_not_allowed), including requests that send no Origin header. Turn it on only for a key that is going into
        a web page&apos;s code. Leave it off for a key used from a server, a script, an app or an AI tool, including
        your own calls. If the project has no website, turning the switch on asks for one; &quot;Add website&quot;
        [add-website] adds one at any time. Removing a project&apos;s website turns this restriction off for its keys.
      </li>
      <li>
        If the account&apos;s email address changes, a &quot;Confirm your email address&quot; banner appears. Existing
        projects and keys keep working, but new ones cannot be created until the new address is confirmed.
      </li>
      <li>
        Deleting cannot be undone, so ask the user first. &quot;Delete key&quot; [delete-key] stops anything using that
        key right away. &quot;Delete this project&quot;, at the bottom of &quot;Edit project details&quot;, also deletes
        all of its keys.
      </li>
    </ul>
    <p>
      &quot;Publish project&quot; [publish-project] is optional and separate from getting a key. It sends the project to
      Sefaria for review; if approved, it is shown to the public on the Powered by Sefaria site (
      {POWERED_BY_GALLERY_URL}). Do this only when the user asks for it, and use the user&apos;s own answers in the
      form. It needs a website, a short description and at least one project category. Press &quot;Submit for
      review&quot; [share-project] to send it.
    </p>
    <p>
      If the user needs large amounts of text, or the whole library, the API may not be needed at all: the entire
      Sefaria library is free to download, with no key, from
      {' ' + LIBRARY_EXPORT_URL}. Suggest it before planning many API calls.
    </p>
    <p>API documentation: {API_DOCS_URL}</p>
  </div>
);

const emptyProfile = () => ({
  developerName: '',
  description: '',
  additionalEmail: '',
  termsAccepted: false,
  developerNews: false,
});

/* Server messages are never shown word for word: the ones a person can run into get their own copy, and every other
   one shows the general message for the action (a save, a key, a new link). Matched on the server's English. */
const E_SERVER_COPY = [
  [/^Log in to use developer settings/, eBi('developer.errors.logged_out.error')],
  [/^No such project/, eBi('developer.errors.project_missing.error')],
  [/^No such key/, eBi('developer.errors.key_missing.error')],
  [/^Wait a minute before asking for another email/, eBi('developer.errors.link_rate_limited.error')],
  [/^You've asked for (\d+) links today/, (m) => eBi('developer.errors.daily_link_limit.error', { count: m[1] })],
  /* Same copy as the website field's own check. */
  [/^The website is not a valid web address/, eBi('developer.common.invalid_website.error')],
  [/^Your account has no email address/, eBi('developer.errors.no_account_email.error')],
  [/^Confirm your email address to submit a project to Powered by/, eBi('developer.common.confirm_email_to_publish')],
  [/^A key can't be restricted to .+ because other people's sites share it/, eBi('developer.errors.shared_host.error')],
  [/^A key can't be restricted to .+ because it isn't a public domain/, eBi('developer.errors.not_a_domain.error')],
];
const eMessage = (err, fallback = SAVE_FAILED) => {
  const raw = err && err.message;
  for (const [pattern, copy] of raw ? E_SERVER_COPY : []) {
    const m = raw.match(pattern);
    if (m) {
      return Sefaria._v(typeof copy === 'function' ? copy(m) : copy);
    }
  }
  return Sefaria._v(fallback);
};
/* The sign-in forms' error banner, scrolled into view when it appears, so a Save at the bottom of a long form shows
   why it failed. */
const EErrorBanner = ({ error }) => {
  const ref = useRef(null);
  useEffect(() => {
    if (error && ref.current) {
      const reduce =
        typeof window !== 'undefined' &&
        window.matchMedia &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      ref.current.scrollIntoView({ block: 'center', behavior: reduce ? 'auto' : 'smooth' });
    }
  }, [error]);
  return (
    <div ref={ref}>
      <ErrorBanner error={error} />
    </div>
  );
};
/* A server rejection about one field shows on that field. Returns the form's field key and its error copy, or null. */
const eFieldError = (err) => {
  const raw = (err && err.message) || '';
  if (/^The website is not a valid web address/.test(raw)) {
    return { field: 'websiteUrl', error: E_SITE_INVALID };
  }
  if (/^Add the project's website to make it public/.test(raw)) {
    return { field: 'websiteUrl', error: 'auth.required_field' };
  }
  if (/^Give the project a name/.test(raw)) {
    return { field: 'name', error: 'auth.required_field' };
  }
  if (/^Give the key a name/.test(raw)) {
    return { field: 'label', error: 'auth.required_field' };
  }
  if (/^The additional email is not a valid address/.test(raw)) {
    return { field: 'additionalEmail', error: 'auth.invalid_email' };
  }
  return null;
};
/* A failed save: the sign-in forms' error banner, at the top of the form. */
const saveFailure = (err) => ({ message: eMessage(err) });
/* A key that couldn't be made: say so, and nothing more. */
const keyFailure = (err) => {
  const onField = eFieldError(err);
  if (onField && onField.field === 'label') {
    return { labelError: onField.error };
  }
  return {
    message: eMessage(err, eBi('developer.errors.key_create_failed.error')),
  };
};

const EMAIL_PATTERN = /^\S+@\S+\.\S+$/;

/* The profile as saved: the form's "What best describes you?" (role) is stored as technicalLevel. */
const cleanProfile = ({ role, ...fields }) => ({
  ...fields,
  technicalLevel: role,
  developerName: accountName() || fields.developerName.trim(),
  description: fields.description.trim(),
  additionalEmail: fields.additionalEmail.trim(),
});

/* ---- Developer settings tab ---- */
/* "Tell us about yourself": 250 characters (the server allows up to 300). */
const E_ABOUT_MAX = 250;
/* Names, organization and current role stop at the server's limit of 255. */
const E_TEXT_MAX = 255;
/* Text in one script reads in that script's direction; mixed or empty text follows the interface. Every free-text
   field uses this rather than dir="auto". Email and URL fields stay LTR. */
const eTextDir = (text) => {
  const hasHe = /[\u0590-\u05FF]/.test(String(text || ''));
  const hasLatin = /[A-Za-z]/.test(String(text || ''));
  if (hasHe === hasLatin) {
    return Sefaria.interfaceLang === 'hebrew' ? 'rtl' : 'ltr'; // mixed, or no letters yet (an empty field)
  }
  return hasHe ? 'rtl' : 'ltr';
};
/* Count and cap by code point, as the server does, so an emoji counts as 1. */
const eLen = (text) => [...(text || '')].length;
const eClamp = (text, max) => (eLen(text) > max ? [...text].slice(0, max).join('') : text);
const E_ROLES = [
  { value: 'very', key: 'developer.about_you.role.option_01' },
  { value: 'somewhat', key: 'developer.about_you.role.option_02' },
  { value: 'not', key: 'developer.about_you.role.option_03' },
];

const ECopyIcon = ({ size = 18 }) => (
  <svg
    viewBox="0 0 24 24"
    width={size}
    height={size}
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <rect width="14" height="14" x="8" y="8" rx="2" ry="2" />
    <path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" />
  </svg>
);
/* Lucide copy-check: the copy button's icon for 8 seconds after a copy. Screen readers hear "Copied" from the live
   region beside it. */
const ECopyCheckIcon = ({ size = 18 }) => (
  <svg
    viewBox="0 0 24 24"
    width={size}
    height={size}
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    <path d="m12 15 2 2 4-4" />
    <rect width="14" height="14" x="8" y="8" rx="2" ry="2" />
    <path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" />
  </svg>
);

/* Lucide icons not yet in our icon library: pencil, plus, sparkles, globe, star, check, trash-2. */
/* Lucide icons at the design system's sizes only: 12, 18 or 24px (18 by default). */
const eLucide = (paths, size = 18) => (
  <svg
    viewBox="0 0 24 24"
    width={size}
    height={size}
    fill="none"
    stroke="currentColor"
    strokeWidth="2"
    strokeLinecap="round"
    strokeLinejoin="round"
    aria-hidden="true"
    focusable="false"
  >
    {paths}
  </svg>
);
const EPencilIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z" />
      <path d="m15 5 4 4" />
    </React.Fragment>,
    size
  );
const EPlusIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="M5 12h14" />
      <path d="M12 5v14" />
    </React.Fragment>,
    size
  );
const EXIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="M18 6 6 18" />
      <path d="m6 6 12 12" />
    </React.Fragment>,
    size
  );
/* Lucide "circle-question-mark", sized like the other resource-link icons. */
const ELearnIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <circle cx="12" cy="12" r="10" />
      <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
      <path d="M12 17h.01" />
    </React.Fragment>,
    size
  );
const EBookIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="M12 5v16" />
      <path d="M20.001 19A2 2 0 0022 17V5a2 2 0 00-1.999-2L16 3.002A5 5 0 0012 5a5 5 0 00-4-2H4a2 2 0 00-2 2v12a2 2 0 001.999 2H8a5 5 0 014 2 5 5 0 014-2z" />
    </React.Fragment>,
    size
  );
const EDownloadIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="M12 15V3" />
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <path d="m7 10 5 5 5-5" />
    </React.Fragment>,
    size
  );
/* Publish: Lucide badge-check. */
const EPublishIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="M3.85 8.62a4 4 0 0 1 4.78-4.77 4 4 0 0 1 6.74 0 4 4 0 0 1 4.78 4.78 4 4 0 0 1 0 6.74 4 4 0 0 1-4.77 4.78 4 4 0 0 1-6.75 0 4 4 0 0 1-4.78-4.77 4 4 0 0 1 0-6.76Z" />
      <path d="m16 9-5.5 5.5L8 12" />
    </React.Fragment>,
    size
  );
const ECheckIcon = ({ size } = {}) => eLucide(<path d="M20 6 9 17l-5-5" />, size);
const EKebabIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <circle cx="12" cy="12" r="1" />
      <circle cx="12" cy="5" r="1" />
      <circle cx="12" cy="19" r="1" />
    </React.Fragment>,
    size
  );
const EArrowLeftIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="m12 19-7-7 7-7" />
      <path d="M19 12H5" />
    </React.Fragment>,
    size
  );
const EMailIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="m22 7-8.991 5.727a2 2 0 0 1-2.009 0L2 7" />
      <rect x="2" y="4" width="20" height="16" rx="2" />
    </React.Fragment>,
    size
  );
const ETrashIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="M3 6h18" />
      <path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" />
      <path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
      <path d="M10 11v6" />
      <path d="M14 11v6" />
    </React.Fragment>,
    size
  );

/* Copy: the Clipboard API where the page may use it (https, localhost), else the older copy command, which also
   works on plain http. "Copied" shows only when one of them worked. */
const eCopyFallback = (text) => {
  try {
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.setAttribute('data-hj-suppress', '');
    area.className = 'nls_protected';
    area.style.position = 'fixed';
    area.style.top = '-1000px';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    area.setSelectionRange(0, text.length); // iOS needs an explicit range
    const ok = document.execCommand('copy');
    document.body.removeChild(area);
    return ok;
  } catch (e) {
    return false;
  }
};
/* Copy a value that has to be fetched first. Where supported, the clipboard write starts inside the tap and waits
   for the value, so Safari allows it; elsewhere it copies once the value arrives. */
const eCopyFetched = (getValue, done, failed) => {
  const secure = typeof window !== 'undefined' && window.isSecureContext !== false;
  if (secure && typeof ClipboardItem !== 'undefined' && navigator.clipboard && navigator.clipboard.write) {
    const value = getValue(); // one request, shared by the clipboard write and its fallback
    const blob = value.then((v) => new Blob([v], { type: 'text/plain' }));
    blob.catch(() => {}); // a failed fetch leaves no unhandled rejection; valueOf has already handled it
    let item = null;
    try {
      item = new ClipboardItem({ 'text/plain': blob });
    } catch (e) {
      item = null; // a browser that refuses a promise in a ClipboardItem copies once the value arrives
    }
    if (item) {
      navigator.clipboard.write([item]).then(
        () => done && done(),
        () =>
          value.then(
            (v) => eCopy(v, done, failed),
            () => {}
          )
      );
      return;
    }
    value.then(
      (v) => eCopy(v, done, failed),
      () => {}
    );
    return;
  }
  getValue().then(
    (v) => eCopy(v, done, failed),
    () => {}
  );
};
/* failed: the browser refused the copy (e.g. a plain-http page, where a copy after a request doesn't count as the tap). */
const eCopy = (text, done, failed) => {
  const fallback = () => {
    if (eCopyFallback(text)) {
      if (done) {
        done();
      }
    } else if (failed) {
      failed();
    }
  };
  if (typeof navigator !== 'undefined' && navigator.clipboard && window.isSecureContext !== false) {
    navigator.clipboard.writeText(text).then(() => done && done(), fallback);
  } else {
    fallback();
  }
};

/* A centered step: steps of the first setup show progress dashes; single screens show a way back instead. */
/* "Join the developer community": the newsletter and the Discord link side by side. Used in About you and the
   publish form, where the newsletter box starts from the profile. */
const ECommunity = ({ id, checked, onChange }) => (
  <section className="devE-note devE-community" aria-labelledby={id + 'Title'}>
    <h3 className="devE-communityTitle" id={id + 'Title'}>
      {tK('developer.about_you.community.header')}
    </h3>
    <Checkbox
      id={id}
      checked={checked}
      onChange={(e) => onChange(e.target.checked)}
      label={tK('developer.about_you.community.newsletter.label')}
    />
    <p className="devE-communityLink">
      {sK('developer.about_you.community.discord.body', {
        join_discord_link: (
          <a
            className="devE-inlineLink devE-communityJoin"
            href={vK('developer.common.discord_signup.url')}
            target="_blank"
            rel="noopener noreferrer"
          >
            {vK('developer.about_you.community.discord.join_discord_link')}
          </a>
        ),
      })}
    </p>
  </section>
);

const EStep = ({ icon, iconOk, title, lead, dots, onBack, backLabel, children }) => {
  const inFlow = !!(onBack && backLabel);
  const titleRef = useRef(null);
  /* A new step starts at the top of the page: the settings panel scrolls inside its own container,
     so scroll that, then move focus to the title without letting the browser scroll it again. */
  useEffect(() => {
    const title = titleRef.current;
    if (!title) {
      return;
    }
    /* Every scrolling box above the title goes back to the top: which one scrolls depends on the page width. */
    for (let el = title.parentElement; el; el = el.parentElement) {
      if (el.scrollTop) {
        el.scrollTop = 0;
      }
    }
    if (typeof window !== 'undefined') {
      window.scrollTo(0, 0);
    }
    try {
      title.focus({ preventScroll: true });
    } catch (e) {
      title.focus();
    }
  }, []);
  return (
    <div className="devE-wrap">
      {onBack && !inFlow ? (
        /* Named for the table's heading: the page heading above already says "Developer Settings". */
        <button type="button" className="devE-back" onClick={onBack}>
          <img src="/static/icons/arrow-left.svg" alt="" aria-hidden="true" />
          {backLabel || tK('developer.common.projects_and_keys.header')}
        </button>
      ) : null}
      <section className="devE-card" aria-labelledby="devEStepTitle">
        <div className="devE-head">
          {inFlow ? (
            /* the sign-in card's back arrow (AuthCard), top-left of the step */
            <button
              type="button"
              className="devE-stepBack"
              onClick={onBack}
              aria-label={vK('developer.frame.step_back.aria')}
            >
              <span className="devE-arrow" aria-hidden="true" />
            </button>
          ) : null}
          {icon && !dots ? (
            <span className={'devE-ico' + (iconOk ? ' ok' : '')} aria-hidden="true">
              {icon}
            </span>
          ) : null}
          {/* Too few steps for a stepper: the step's number sits beside the title, in the welcome screen's circle. */}
          <h2 className="devE-title" id="devEStepTitle" tabIndex={-1} ref={titleRef}>
            {dots ? (
              <span className="devE-n devE-stepN">
                <span aria-hidden="true">{dots.at + 1}</span>
                <span className="sr-only">
                  {tK('developer.frame.step_count.aria', { current: dots.at + 1, total: dots.of })}
                </span>
              </span>
            ) : null}
            {title}
          </h2>
          {lead}
        </div>
        {children}
      </section>
    </div>
  );
};

/* Required fields carry no mark; optional ones say so, quietly. */
const EOpt = <span className="devE-opt">{tK('developer.frame.optional.label')}</span>;
const EShieldIcon = ({ size } = {}) =>
  eLucide(
    <React.Fragment>
      <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" />
      <path d="m9 12 2 2 4-4" />
    </React.Fragment>,
    size
  );
const ESecRec = (
  <span className="devE-recBadge">
    <EShieldIcon size={12} />
    {tK('developer.project_form.website.security_badge.label')}
  </span>
);

/* A note to read before acting: Lucide info icon, quiet panel. */
const ENote = ({ children }) => (
  <p className="devE-note">
    <span className="devE-noteIcon" aria-hidden="true">
      <InfoIcon />
    </span>
    <span>{children}</span>
  </p>
);

const EPrimary = ({ children, type = 'submit', ...rest }) => (
  <button type={type} className="sefaria-common-button auth-primary fullwidth" {...rest}>
    {children}
  </button>
);

/* The way in: what this is for, and one button that starts the steps. */
/* withConfirm: an email sign-in still has to confirm the address, which comes first. */
/* confirmDone: a confirmed email sign-in keeps the step, gray with a green check, so About you still reads "Step 2
   of 4". */
const EEntry = ({ onStart, withConfirm, confirmDone, share }) => {
  const [shareNote, setShareNote] = useState(!!share);
  const items = [
    ...(withConfirm || confirmDone ? [tK('developer.welcome.steps.confirm_email')] : []),
    tK('developer.welcome.steps.about_you'),
    tK('developer.welcome.steps.project'),
    tK('developer.welcome.steps.create_key'),
  ];
  return (
    <React.Fragment>
      {/* From the Powered by link without a developer profile: a window over the welcome screen says why setup
          comes first. */}
      {shareNote ? <EShareFirstDialog onClose={() => setShareNote(false)} /> : null}
      <EStep title={tK('developer.welcome.header')} lead={<p className="devE-lead">{tK('developer.welcome.intro')}</p>}>
        <div className="devE-form">
          <ol className="devE-path">
            {items.map((item, i) => (
              <li key={i} className={confirmDone && i === 0 ? 'is-done' : undefined}>
                <span className="devE-n" aria-hidden="true">
                  {i + 1}
                </span>
                {item}
                {confirmDone && i === 0 ? (
                  <span className="devE-pathDone" aria-hidden="true">
                    <ECheckIcon size={18} />
                  </span>
                ) : null}
              </li>
            ))}
          </ol>
          <button
            type="button"
            className="sefaria-common-button auth-primary fullwidth"
            data-agent-action="get-started"
            onClick={onStart}
          >
            {tK('developer.welcome.get_started.button')}
          </button>
          <p className="devE-links">
            {/* Leading icon only, like the home's header links. "Learn about API keys" comes first: it is the
                easier starting point than the technical docs. */}
            <a
              className="devE-docs"
              href={vK('developer.common.site_security_learn_more.url')}
              target="_blank"
              rel="noreferrer"
              onClick={() => DeveloperAnalytics.clicked('learn_api_keys', { elementType: 'link' })}
            >
              <ELearnIcon size={12} />
              {tK('developer.common.api_keys_learn.link')}
              <span className="sr-only">
                {<React.Fragment> {tK('developer.common.opens_in_new_tab.aria')}</React.Fragment>}
              </span>
            </a>
            <a
              className="devE-docs"
              href={vK('developer.common.api_docs.url')}
              target="_blank"
              rel="noreferrer"
              onClick={() => DeveloperAnalytics.clicked('api_docs', { elementType: 'link' })}
            >
              <EBookIcon size={12} />
              {tK('developer.common.docs.link')}
              <span className="sr-only">
                {<React.Fragment> {tK('developer.common.opens_in_new_tab.aria')}</React.Fragment>}
              </span>
            </a>
            <a
              className="devE-docsMinor"
              href={vK('developer.common.library_export.url')}
              target="_blank"
              rel="noopener noreferrer"
              onClick={() => DeveloperAnalytics.clicked('download_library', { elementType: 'link' })}
            >
              <EDownloadIcon size={12} />
              {tK('developer.common.download_library.link')}
              <span className="sr-only">
                {<React.Fragment> {tK('developer.common.opens_in_new_tab.aria')}</React.Fragment>}
              </span>
            </a>
          </p>
        </div>
      </EStep>
    </React.Fragment>
  );
};

const EShareFirstDialog = ({ onClose }) => {
  const okRef = useRef(null);
  useDialogKeys(okRef, onClose);
  return (
    <div
      className="devPocModalStage devE-deleteStage"
      role="dialog"
      aria-modal="true"
      aria-labelledby="devEShareFirstTitle"
      aria-describedby="devEShareFirstText"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <section className="devE-deleteModal">
        <h3 id="devEShareFirstTitle">{tK('developer.publish_form.setup_first_dialog.header')}</h3>
        <p id="devEShareFirstText">{tK('developer.publish_form.setup_first_dialog.body')}</p>
        <div className="devE-deleteActions">
          <button type="button" className="devE-pill" ref={okRef} onClick={onClose}>
            {tK('developer.publish_form.setup_first_dialog.confirm.button')}
          </button>
        </div>
      </section>
    </div>
  );
};

/* Setup step 1, and the same form from "Edit profile" (edit: a way back and Save, no terms line). In setup,
   continuing accepts the terms. */
const EWelcome = ({ dots, onSave, initial, onCancel, edit }) => {
  const name = accountName();
  const email = accountEmail();
  const [fields, setFields] = useState({
    ...emptyProfile(),
    ...(initial || {}),
    role: (initial && initial.technicalLevel) || '',
  });
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState(null);
  const [saving, setSaving] = useState(false);
  const set = (key, value) => {
    setFields((f) => ({ ...f, [key]: value }));
    if (errors[key]) {
      setErrors((e) => ({ ...e, [key]: null }));
    }
  };
  const emailError = (v) => (v.trim() && !EMAIL_PATTERN.test(v.trim()) ? 'auth.invalid_email' : null);
  const nameError = () => (!name && !fields.developerName.trim() ? 'auth.required_field' : null);
  const roleError = (v = fields.role) => (v ? null : 'auth.required_field');
  const submit = (e) => {
    e.preventDefault();
    const next = { additionalEmail: emailError(fields.additionalEmail), developerName: nameError(), role: roleError() };
    setErrors(next);
    if (next.developerName || next.role || next.additionalEmail) {
      DeveloperAnalytics.rejected('profile_saved', [
        ['developerName', next.developerName],
        ['role', next.role],
        ['additionalEmail', next.additionalEmail],
      ]);
      const el = document.getElementById(next.developerName ? 'devEName' : next.role ? 'devERole' : 'devEEmail2');
      if (el) {
        el.focus();
      }
      return;
    }
    setBanner(null);
    setSaving(true);
    Promise.resolve(
      onSave(
        cleanProfile({
          ...fields,
          termsAccepted: true,
        })
      )
    ).catch((err) => {
      const onField = eFieldError(err);
      if (onField && onField.field === 'additionalEmail') {
        setErrors((x) => ({ ...x, additionalEmail: onField.error }));
      } else {
        setBanner(saveFailure(err));
      }
      setSaving(false);
    });
  };
  /* On phones the additional email's tip is plain text under the field, not a "?". */
  const isPhone = useEIsPhone();
  return (
    <EStep
      dots={dots}
      onBack={edit ? onCancel : null}
      title={tK('developer.about_you.header')}
      lead={
        <React.Fragment>
          {email ? (
            <p className="devE-signed">
              <span className="devE-signedLabel">{tK('developer.common.signed_in_as.note')}</span>{' '}
              {name ? <strong dir="auto">{name}</strong> : null}{' '}
              <bdi className="devE-signedEmail" dir="ltr">
                ({email})
              </bdi>
            </p>
          ) : null}
        </React.Fragment>
      }
    >
      <form className="devE-form" onSubmit={submit} noValidate>
        <EErrorBanner error={banner} />
        {name ? null : (
          <Input
            id="devEName"
            maxLength={E_TEXT_MAX}
            required
            label={tK('developer.about_you.name.label')}
            dir={eTextDir(fields.developerName)}
            value={fields.developerName}
            onChange={(e) => set('developerName', e.target.value)}
            error={errors.developerName}
            onBlur={() => setErrors((x) => ({ ...x, developerName: nameError() }))}
          />
        )}
        <Select
          id="devERole"
          value={fields.role}
          onChange={(v) => set('role', v)}
          error={errors.role}
          label={tK('developer.common.role.label')}
          placeholder={eBi('developer.common.choose_one.placeholder')}
          options={E_ROLES.map((r) => ({ value: r.value, label: eBi(r.key) }))}
        />
        <Input
          id="devEAbout"
          multiline
          rows={2}
          dir={eTextDir(fields.description)}
          label={tK('developer.common.about.label')}
          labelAddon={EOpt}
          placeholder={vK('developer.common.about.placeholder')}
          aria-describedby="devEAboutCount"
          value={fields.description}
          onChange={(e) => set('description', eClamp(e.target.value, E_ABOUT_MAX))}
          fieldAddon={
            <span id="devEAboutCount" dir="ltr">
              {eLen(fields.description)}/{E_ABOUT_MAX}
            </span>
          }
        />
        <Input
          id="devEEmail2"
          type="email"
          inputDir="ltr"
          label={tK('developer.about_you.additional_email.label')}
          labelAddon={
            isPhone ? (
              EOpt
            ) : (
              <React.Fragment>
                <InfoTip fieldId="devEEmail2" icon="help" above>
                  {tK('developer.about_you.additional_email.tooltip')}
                </InfoTip>
                {EOpt}
              </React.Fragment>
            )
          }
          hint={isPhone ? <span>{tK('developer.about_you.additional_email.tooltip')}</span> : null}
          aria-describedby={isPhone ? undefined : tipId('devEEmail2')}
          value={fields.additionalEmail}
          onChange={(e) => set('additionalEmail', e.target.value)}
          error={errors.additionalEmail}
          onBlur={() => setErrors((x) => ({ ...x, additionalEmail: emailError(fields.additionalEmail) }))}
        />
        <ECommunity id="devENews" checked={!!fields.developerNews} onChange={(v) => set('developerNews', v)} />
        <div className="devE-footer">
          {onCancel ? (
            <button type="button" className="devE-backBtn" onClick={onCancel}>
              {tK('developer.common.cancel.button')}
            </button>
          ) : null}
          <EPrimary data-agent-action="save-profile" disabled={saving}>
            {edit ? tK('developer.about_you.save.button') : tK('developer.common.continue.button')}
          </EPrimary>
        </div>
      </form>
    </EStep>
  );
};

/* A website as the domain it's matched on: no scheme, path, port or leading "www.". Anything that isn't a web
   address is left as typed, so its error still shows. Cleaned on blur, so typing isn't interrupted. */
const toDomain = (raw) => {
  const text = (raw || '').trim();
  if (!text || /\s/.test(text)) {
    return raw || '';
  }
  try {
    const host = new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : 'https://' + text).hostname.toLowerCase();
    return host.includes('.') ? host.replace(/^www\./, '') : raw;
  } catch (e) {
    return raw;
  }
};
const E_DOMAIN_HINT = eBi('developer.project_form.website.hint');
/* The badge says why the website matters; the hint explains it. */
/* "Learn more" points at the API docs until a Help Center article on website restriction exists. */
const ESiteSecurityHint = () =>
  sK('developer.project_form.website.security.note', {
    learn_more_link: (
      <a
        className="devE-inlineLink"
        href={vK('developer.common.site_security_learn_more.url')}
        target="_blank"
        rel="noopener noreferrer"
      >
        {vK('developer.project_form.website.security.learn_more_link')}
      </a>
    ),
  });

/* "What are you building?" options, from one person to an organization, "Something else" last. */
const E_PURPOSES = [
  { value: 'personal', key: 'developer.project_form.purpose.option_01' },
  { value: 'school', key: 'developer.project_form.purpose.option_02' },
  { value: 'research', key: 'developer.project_form.purpose.option_03' },
  { value: 'community', key: 'developer.project_form.purpose.option_04' },
  { value: 'commercial', key: 'developer.project_form.purpose.option_05' },
  { value: 'other', key: 'developer.project_form.purpose.option_06' },
];
/* Project fields shared by the setup step and the single screens. Featuring on Powered by Sefaria is a separate
   step. */
/* When cleaning a website drops more than the scheme and "www." (a path, a query or a port), say what will be saved. */
const eDroppedPath = (raw, domain) => {
  const text = (raw || '')
    .trim()
    .replace(/^[a-z][a-z0-9+.-]*:\/\//i, '')
    .replace(/^www\./i, '')
    .replace(/\/+$/, '')
    .toLowerCase();
  return !!domain && domain !== raw && text !== domain;
};
/* siteRequired: the project is public, so it is listed on Powered by Sefaria and needs its website. */
const EProjectFields = ({ fields, set, errors, check, showcase, siteRequired }) => {
  const [domainNote, setDomainNote] = useState(null);
  return (
    <React.Fragment>
      <Input
        id="devEProjName"
        maxLength={E_TEXT_MAX}
        required
        dir={eTextDir(fields.name)}
        label={tK('developer.project_form.name.label')}
        value={fields.name}
        onChange={(e) => set('name', e.target.value)}
        error={errors.name}
        onBlur={() => check('name')}
      />
      <Input
        id="devEProjOrg"
        maxLength={E_TEXT_MAX}
        dir={eTextDir(fields.organization)}
        label={tK('developer.project_form.org.label')}
        labelAddon={EOpt}
        value={fields.organization}
        onChange={(e) => set('organization', e.target.value)}
        error={errors.organization}
      />
      <Select
        id="devEProjPurpose"
        value={fields.purpose}
        onChange={(v) => set('purpose', v)}
        error={errors.purpose}
        label={tK('developer.project_form.purpose.label')}
        placeholder={eBi('developer.common.choose_one.placeholder')}
        options={E_PURPOSES.map((o) => ({ value: o.value, label: eBi(o.key) }))}
      />
      <Input
        id="devEProjDesc"
        required
        multiline
        rows={3}
        dir={eTextDir(fields.description)}
        label={tK('developer.project_form.description.label')}
        value={fields.description}
        onChange={(e) => set('description', eClamp(e.target.value, MAX_DESCRIPTION_LENGTH))}
        error={errors.description}
        onBlur={() => check('description')}
        aria-describedby="devEProjDescCount"
        fieldAddon={
          <span id="devEProjDescCount" dir="ltr">
            {eLen(fields.description)}/{MAX_DESCRIPTION_LENGTH}
          </span>
        }
      />
      <Input
        id="devEProjSite"
        inputDir="ltr"
        required={showcase || siteRequired}
        label={tK('developer.project_form.website.label')}
        labelAddon={
          showcase ? null : siteRequired ? (
            ESecRec
          ) : (
            <React.Fragment>
              {EOpt}
              {ESecRec}
            </React.Fragment>
          )
        }
        placeholder="example.com"
        hint={
          <React.Fragment>
            {/* Always on the page, so screen readers announce the note when it appears. */}
            <span className="devE-domainNote" role="status">
              {domainNote
                ? sK('developer.project_form.website.domain_only.hint', {
                    host: (
                      <strong>
                        <bdi dir="ltr">{domainNote}</bdi>
                      </strong>
                    ),
                  })
                : null}
            </span>
            {showcase ? <InterfaceText text={E_DOMAIN_HINT} /> : <ESiteSecurityHint />}
          </React.Fragment>
        }
        value={fields.websiteUrl}
        onChange={(e) => {
          setDomainNote(null);
          set('websiteUrl', e.target.value);
        }}
        error={errors.websiteUrl}
        onBlur={() => {
          const domain = toDomain(fields.websiteUrl);
          setDomainNote(eDroppedPath(fields.websiteUrl, domain) ? domain : null);
          set('websiteUrl', domain);
          check('websiteUrl');
        }}
      />
    </React.Fragment>
  );
};

/* One message for a website that isn't a real address, shown on blur under every website field. https:// and www.
   are cleaned up, not errors. */
const E_SITE_INVALID = <InterfaceText text={eBi('developer.common.invalid_website.error')} />;
const E_LINK_INVALID = <InterfaceText text={eBi('developer.publish_form.source_code.invalid.error')} />;
const eSiteError = (value, required) =>
  !(value || '').trim() ? (required ? 'auth.required_field' : null) : parseWebsite(value).valid ? null : E_SITE_INVALID;
const E_PROJECT_RULES = {
  name: (f) => requiredFieldValidate(f.name),
  /* Required for every project; saved as the project's purpose. */
  purpose: (f) => requiredFieldValidate(f.purpose),
  description: (f) => requiredFieldValidate(f.description),
  websiteUrl: (f) => eSiteError(f.websiteUrl, false),
};
const E_FIELD_IDS = {
  name: 'devEProjName',
  purpose: 'devEProjPurpose',
  description: 'devEProjDesc',
  websiteUrl: 'devEProjSite',
  label: 'devEKeyName',
};

const E_PUBLIC_PROJECT_RULES = { ...E_PROJECT_RULES, websiteUrl: (f) => eSiteError(f.websiteUrl, true) };

const useEProjectForm = (initial, withKey, initialLabel, siteRequired) => {
  const rules = siteRequired ? E_PUBLIC_PROJECT_RULES : E_PROJECT_RULES;
  const [fields, setFields] = useState(() => {
    const start = {
      name: '',
      purpose: '',
      description: '',
      organization: '',
      websiteUrl: '',
      ...initial,
    };
    return { ...start, websiteUrl: toDomain(start.websiteUrl) }; // a saved https://www.example.com shows as example.com
  });
  const [label, setLabel] = useState(initialLabel || '');
  const [errors, setErrors] = useState({});
  const set = (key, value) => {
    setFields((f) => ({ ...f, [key]: value }));
    if (errors[key]) {
      setErrors((e) => ({ ...e, [key]: null }));
    } // any change clears the error; blur checks again
  };
  const check = (key) => setErrors((e) => ({ ...e, [key]: rules[key](fields) }));
  const setKeyLabel = (value) => {
    setLabel(value);
    if (errors.label && value.trim()) {
      setErrors((e) => ({ ...e, label: null }));
    }
  };
  /* action: report a rejected save as that action's failure (developerSettingsAnalytics.js); none to only check. */
  const validate = (needKey, action, item) => {
    const all = {};
    Object.keys(rules).forEach((k) => {
      all[k] = rules[k](fields);
    });
    if (needKey) {
      all.label = requiredFieldValidate(label);
    }
    setErrors(all);
    const first = Object.keys(all).find((k) => all[k]);
    if (first) {
      if (action) {
        DeveloperAnalytics.rejected(action, Object.entries(all), item);
      }
      const el = document.getElementById(E_FIELD_IDS[first]);
      if (el) {
        el.focus();
      }
      return false;
    }
    return true;
  };
  const projectBody = (extra) => ({
    aiAssisted: false,
    visibility: 'private',
    ...extra,
    name: fields.name.trim(),
    purpose: fields.purpose,
    description: fields.description.trim(),
    organization: fields.organization.trim(),
    websiteUrl: parseWebsite(fields.websiteUrl).url,
  });
  /* A server rejection for one field: show it there and move focus to it. */
  const setFieldError = (key, error) => {
    setErrors((e) => ({ ...e, [key]: error }));
    // After the render, so a field in a section that just opened can take focus.
    setTimeout(() => {
      const el = document.getElementById(E_FIELD_IDS[key]);
      if (el) {
        el.focus();
      }
    }, 0);
  };
  return { fields, set, check, errors, label, setKeyLabel, validate, projectBody, setFieldError };
};

/* Key names stop at the server's 100-character limit (powered_by ApiKey.label). */
const E_KEY_NAME_MAX = 100;
const EKeyNameField = ({ label, setLabel, error, hint, placeholder }) => (
  <Input
    id="devEKeyName"
    required
    dir={eTextDir(label)}
    maxLength={E_KEY_NAME_MAX}
    label={tK('developer.key_form.name.label')}
    hint={hint || null}
    placeholder={placeholder}
    value={label}
    onChange={(e) => setLabel(e.target.value)}
    error={error}
  />
);

const ENewKey = ({ project, onBack, onCreate, failure, initialLabel }) => {
  const restrict = useKeyRestrict(project);
  const [label, setLabel] = useState(initialLabel || ''); // empty, with the "My key" placeholder
  const [error, setError] = useState((failure && failure.labelError) || null);
  const [banner, setBanner] = useState(failure && failure.message ? failure : null);
  const [busy, setBusy] = useState(false);
  const submit = (e) => {
    e.preventDefault();
    const problem = requiredFieldValidate(label);
    setError(problem);
    if (problem) {
      DeveloperAnalytics.rejected('key_created', [['label', problem]]);
      document.getElementById('devEKeyName').focus();
      return;
    }
    if (!restrict.check() || busy) {
      return;
    }
    setBusy(true);
    setBanner(null);
    Promise.resolve(onCreate(label.trim(), restrict.options())).catch((err) => {
      const failed = keyFailure(err);
      if (failed.labelError) {
        setError(failed.labelError);
      } else {
        setBanner(failed);
      }
      setBusy(false);
    });
  };
  return (
    /* Same one-line heading as the setup key step; a long project name wraps. */
    <EStep
      onBack={onBack}
      title={sK('developer.key_form.intro', { project_name: <bdi dir="auto">{project.name}</bdi> })}
    >
      <form className="devE-form" onSubmit={submit} noValidate>
        <EErrorBanner error={banner} />
        <EKeyNameField
          label={label}
          setLabel={(v) => {
            setLabel(v);
            if (error && v.trim()) {
              setError(null);
            }
          }}
          error={error}
        />
        {restrict.field}
        <EPrimary data-agent-action="create-key" disabled={busy}>
          {tK('developer.key_form.create.button')}
        </EPrimary>
      </form>
    </EStep>
  );
};

/* The project and its first key are separate steps, so a project can be saved without a key; the key step can be
   skipped. */
/* What was typed on a setup step, so going back a step and forward again keeps it. Cleared when setup is left. */
const eSetupDrafts = {};
const eClearSetupDrafts = () => Object.keys(eSetupDrafts).forEach((k) => delete eSetupDrafts[k]);
const ESetupProject = ({ dots, title, onBack, backLabel, onSkip, skipLabel, onCreate, draft }) => {
  const form = useEProjectForm((draft && eSetupDrafts[draft]) || {});
  useEffect(() => {
    if (draft) {
      eSetupDrafts[draft] = form.fields;
    }
  }, [form.fields]);
  const [banner, setBanner] = useState(null);
  const [busy, setBusy] = useState(false);
  const submit = (e) => {
    e.preventDefault();
    if (busy || !form.validate(false, 'project_created')) {
      return;
    }
    setBusy(true);
    setBanner(null);
    if (draft) {
      delete eSetupDrafts[draft];
    }
    Promise.resolve(onCreate(form.projectBody())).catch((err) => {
      if (draft) {
        eSetupDrafts[draft] = form.fields;
      }
      const onField = eFieldError(err);
      if (onField && onField.field !== 'label' && onField.field !== 'additionalEmail') {
        form.setFieldError(onField.field, onField.error);
      } else {
        setBanner(saveFailure(err));
      }
      setBusy(false);
    });
  };
  return (
    <EStep dots={dots} onBack={onBack} backLabel={backLabel} title={title || tK('developer.project_form.header')}>
      <form className="devE-form" onSubmit={submit} noValidate>
        <EErrorBanner error={banner} />
        <EProjectFields fields={form.fields} set={form.set} errors={form.errors} check={form.check} />
        <ENote>{tK('developer.project_form.account_note.note')}</ENote>
        <div className="devE-footer">
          <button type="button" className="devE-backBtn" onClick={onSkip}>
            {skipLabel || tK('developer.common.skip.button')}
          </button>
          <EPrimary data-agent-action="save-project" disabled={busy}>
            {tK('developer.common.continue.button')}
          </EPrimary>
        </div>
      </form>
    </EStep>
  );
};

/* "Restrict to website" while creating a key: off by default, since a key used from a server or an AI tool must stay
   unlimited. Without a project website, turning it on asks for one here and saves it to the project. */
const EKeyRestrictField = ({ project, on, setOn, site, setSite, siteError, setSiteError }) => {
  const host = websiteHost(project.websiteUrl);
  return (
    <div className="devE-restrict">
      <div className="devE-restrictRow">
        {/* A <label> for the switch, so tapping the words toggles it too. */}
        <label className="devE-restrictLabel" id="devEKeyRestrict-label" htmlFor="devEKeyRestrict">
          {host
            ? sK('developer.key_form.restrict_to_host.label', { host: <bdi dir="ltr">{host}</bdi> })
            : tK('developer.common.restrict_to_website.label')}
        </label>
        <ToggleSwitch name="devEKeyRestrict" isChecked={on} onChange={(e) => setOn(e.target.checked)} />
      </div>
      <ERestrictHint id="devEKeyRestrict-hint" />
      {on && !host ? (
        <Input
          id="devEKeySite"
          inputDir="ltr"
          label={tK('developer.common.your_website.label')}
          placeholder="example.com"
          hint={<InterfaceText text={E_DOMAIN_HINT} />}
          value={site}
          onChange={(e) => setSite(e.target.value)}
          onBlur={() => {
            setSite(toDomain(site));
            if (site.trim()) {
              setSiteError(eSiteError(site, true));
            }
          }}
          error={siteError}
        />
      ) : null}
    </div>
  );
};

/* When to limit a key. Used in the key forms and in the window that asks for a website from the key table. */
const ERestrictHint = ({ id }) => (
  <div className="devE-hint devE-restrictHint" id={id}>
    {sK('developer.key_form.restrict.help', {
      on: <strong>{vK('developer.key_form.restrict.hint.on.emphasis')}</strong>,
      off: <strong>{vK('developer.key_form.restrict.hint.off.emphasis')}</strong>,
    })}
  </div>
);

/* The restriction state for a key form, and its check before submit. */
const useKeyRestrict = (project) => {
  const [on, setOn] = useState(false);
  const [site, setSite] = useState('');
  const [siteError, setSiteError] = useState(null);
  const check = () => {
    if (!on || websiteHost(project.websiteUrl)) {
      setSiteError(null);
      return true;
    }
    const problem = eSiteError(site, true);
    setSiteError(problem);
    if (problem) {
      DeveloperAnalytics.rejected('key_created', [['site', problem]]);
      document.getElementById('devEKeySite').focus();
    }
    return !problem;
  };
  const options = () => ({
    restrict: on,
    websiteUrl: on && !websiteHost(project.websiteUrl) ? parseWebsite(site).url : '',
  });
  return {
    field: (
      <EKeyRestrictField
        project={project}
        on={on}
        setOn={setOn}
        site={site}
        setSite={(v) => {
          setSite(v);
          if (siteError) {
            setSiteError(null);
          }
        }}
        siteError={siteError}
        setSiteError={setSiteError}
      />
    ),
    check,
    options,
  };
};

const ESetupKey = ({ dots, project, onBack, backLabel, onSkip, onCreate, failure, initialLabel, draft }) => {
  const restrict = useKeyRestrict(project);
  const [label, setLabel] = useState(initialLabel || (draft && eSetupDrafts[draft]) || '');
  useEffect(() => {
    if (draft) {
      eSetupDrafts[draft] = label;
    }
  }, [label]);
  const [error, setError] = useState((failure && failure.labelError) || null);
  const [banner, setBanner] = useState(failure && failure.message ? failure : null);
  const [busy, setBusy] = useState(false);
  const submit = (e) => {
    e.preventDefault();
    const problem = requiredFieldValidate(label);
    setError(problem);
    if (problem) {
      DeveloperAnalytics.rejected('key_created', [['label', problem]]);
      document.getElementById('devEKeyName').focus();
      return;
    }
    if (!restrict.check() || busy) {
      return;
    }
    setBusy(true);
    setBanner(null);
    if (draft) {
      delete eSetupDrafts[draft];
    }
    Promise.resolve(onCreate(label.trim(), restrict.options())).catch((err) => {
      if (draft) {
        eSetupDrafts[draft] = label;
      }
      const failed = keyFailure(err);
      if (failed.labelError) {
        setError(failed.labelError);
      } else {
        setBanner(failed);
      }
      setBusy(false);
    });
  };
  return (
    <EStep
      dots={dots}
      onBack={onBack}
      backLabel={backLabel}
      title={sK('developer.key_form.intro', { project_name: <bdi dir="auto">{project.name}</bdi> })}
    >
      <form className="devE-form" onSubmit={submit} noValidate>
        <EErrorBanner error={banner} />
        <EKeyNameField
          label={label}
          setLabel={(v) => {
            setLabel(v);
            if (error && v.trim()) {
              setError(null);
            }
          }}
          error={error}
        />
        {restrict.field}
        <div className="devE-footer">
          <button type="button" className="devE-backBtn" onClick={onSkip}>
            {tK('developer.common.skip.button')}
          </button>
          <EPrimary data-agent-action="create-key" disabled={busy}>
            {tK('developer.key_form.create.button')}
          </EPrimary>
        </div>
      </form>
    </EStep>
  );
};

/* The spinner is the sign-in flow's (LoadingSub: navy ring, 0.8s), drawn larger for a whole step. */
const EWaiting = ({ dots }) => (
  <EStep
    dots={dots}
    title={<span role="status">{tK('developer.creating_key.header')}</span>}
    lead={
      <React.Fragment>
        <p className="devE-lead">{tK('developer.creating_key.note')}</p>
        <span className="devE-spinner devE-spinnerBelow" aria-hidden="true" />
      </React.Fragment>
    }
  />
);

/* Removing a project's website turns off "Restrict to website" on its keys, so say so before saving. Keeping the
   website is the main action, since removing it can open those keys to any site. */
/* Changing the website of a project with limited keys asks first too: change names the new site, and Cancel only
   closes the window. */
const ERemoveSiteDialog = ({ host, keys, onKeep, onSave, newHost }) => {
  const change = !!newHost;
  const keepRef = useRef(null);
  useDialogKeys(keepRef, onKeep);
  return (
    <div
      className="devPocModalStage devE-deleteStage"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="devERmSiteTitle"
      aria-describedby="devERmSiteText"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onKeep();
        }
      }}
    >
      <section className="devE-deleteModal">
        <h3 id="devERmSiteTitle">
          {change ? tK('developer.change_site_dialog.header') : tK('developer.remove_site_dialog.header')}
        </h3>
        {/* Keep the website is the safe choice and takes focus; Remove the website comes last, like the other
            windows. */}
        <div id="devERmSiteText">
          <p>
            {sK('developer.remove_site_dialog.key_list.body', {
              host: (
                <strong>
                  <bdi dir="ltr">{host}</bdi>
                </strong>
              ),
            })}
          </p>
          <ul className="devE-dialogList">
            {keys.map((k) => (
              <li key={k.id}>
                <strong>
                  <bdi dir="auto">{k.label}</bdi>
                </strong>
              </li>
            ))}
          </ul>
          {/* The same plural copy for one key or several. */}
          <p>
            {change
              ? sK('developer.change_site_dialog.consequence.body', {
                  new_host: (
                    <strong>
                      <bdi dir="ltr">{newHost}</bdi>
                    </strong>
                  ),
                })
              : tK('developer.remove_site_dialog.consequence.body')}
          </p>
        </div>
        <div className="devE-deleteActions">
          <button type="button" className="devE-deleteBtn devE-deleteBtnDanger" onClick={onSave}>
            {change
              ? tK('developer.change_site_dialog.confirm.button')
              : tK('developer.remove_site_dialog.confirm.button')}
          </button>
          <button type="button" className="devE-deleteBtn" ref={keepRef} onClick={onKeep}>
            {change ? tK('developer.common.cancel.button') : tK('developer.remove_site_dialog.cancel.button')}
          </button>
        </div>
      </section>
    </div>
  );
};

/* Deleting a project: names the keys that will stop working, each on its own line. Focus starts on Cancel. */
const EDeleteProjectDialog = ({ project, onDelete, onCancel }) => {
  const cancelRef = useRef(null);
  useDialogKeys(cancelRef, onCancel);
  const keys = project.keys;
  return (
    <div
      className="devPocModalStage devE-deleteStage"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="devEDelProjTitle"
      aria-describedby="devEDelProjText"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onCancel();
        }
      }}
    >
      <section className="devE-deleteModal">
        <h3 id="devEDelProjTitle">
          {sK('developer.delete_project_dialog.header', { project_name: <bdi dir="auto">{project.name}</bdi> })}
        </h3>
        <div id="devEDelProjText">
          {/* With keys: which ones stop working, as a bulleted list. Without: only that it can't be undone. */}
          {keys.length ? (
            <React.Fragment>
              <p>
                {keys.length === 1
                  ? tK('developer.delete_project_dialog.key_list.body_one')
                  : tK('developer.delete_project_dialog.key_list.body_other')}
              </p>
              <ul className="devE-dialogList">
                {keys.map((k) => (
                  <li key={k.id}>
                    <strong>
                      <bdi dir="auto">{k.label}</bdi>
                    </strong>
                  </li>
                ))}
              </ul>
            </React.Fragment>
          ) : (
            <p>{tK('developer.delete_project_dialog.undo_warning.note')}</p>
          )}
        </div>
        <div className="devE-deleteActions">
          <button type="button" className="devE-deleteBtn devE-deleteBtnDanger" onClick={onDelete}>
            {tK('developer.delete_project_dialog.confirm.button')}
          </button>
          <button type="button" className="devE-deleteBtn" ref={cancelRef} onClick={onCancel}>
            {tK('developer.common.cancel.button')}
          </button>
        </div>
      </section>
    </div>
  );
};

const EEditProject = ({ project, onBack, backLabel, onSave, onDelete, dots, inSetup, focusField }) => {
  /* Opened to add a website: the cursor starts in that field (after the step has focused its title). */
  useEffect(() => {
    const el = focusField && document.getElementById(focusField);
    if (el) {
      el.focus({ preventScroll: false });
    }
  }, []);
  const isPublic = project.visibility === 'public';
  const form = useEProjectForm(
    {
      name: project.name || '',
      purpose: project.purpose || '',
      description: project.description || '',
      organization: project.organization || '',
      websiteUrl: project.websiteUrl || '',
    },
    false,
    '',
    isPublic
  );
  const [banner, setBanner] = useState(null);
  const [asking, setAsking] = useState(false);
  const [siteWarn, setSiteWarn] = useState(null); // { keys, newHost }: asking about removing or changing the website
  const save = (override) => {
    setBanner(null);
    Promise.resolve(
      onSave({
        ...form.projectBody({ aiAssisted: !!project.aiAssisted, visibility: project.visibility || 'private' }),
        ...override,
      })
    ).catch((err) => {
      const onField = eFieldError(err);
      if (onField && onField.field !== 'label' && onField.field !== 'additionalEmail') {
        form.setFieldError(onField.field, onField.error);
      } else {
        setBanner(saveFailure(err));
      }
    });
  };
  const submit = (e) => {
    e.preventDefault();
    if (!form.validate(false, 'project_updated', { itemType: 'project', itemId: project.id })) {
      return;
    }
    const oldSite = toDomain(project.websiteUrl || '');
    const newSite = toDomain(form.fields.websiteUrl.trim());
    const limited = oldSite && newSite !== oldSite ? project.keys.filter((k) => k.restrictToWebsite) : [];
    if (limited.length) {
      setSiteWarn({ keys: limited, newHost: newSite ? websiteHost(newSite) : null });
      return;
    }
    save();
  };
  /* Keep the website: saves the form's other changes with the website left as it was. */
  const keepSite = () => {
    setSiteWarn(null);
    form.set('websiteUrl', project.websiteUrl);
    save({ websiteUrl: project.websiteUrl });
  };
  const keys = project.keys.length;
  return (
    <EStep
      onBack={onBack}
      backLabel={backLabel}
      dots={dots}
      title={
        inSetup
          ? tK('developer.edit_project.header')
          : tK('developer.edit_project.intro', { project_name: project.name })
      }
    >
      {siteWarn ? (
        <ERemoveSiteDialog
          host={websiteHost(project.websiteUrl)}
          keys={siteWarn.keys}
          newHost={siteWarn.newHost}
          onKeep={siteWarn.newHost ? () => setSiteWarn(null) : keepSite}
          onSave={() => {
            setSiteWarn(null);
            save();
          }}
        />
      ) : null}
      <form className="devE-form" onSubmit={submit} noValidate>
        <EErrorBanner error={banner} />
        <EProjectFields
          fields={form.fields}
          set={form.set}
          errors={form.errors}
          check={form.check}
          siteRequired={isPublic}
        />
        <EPrimary data-agent-action="save-project">
          {inSetup ? tK('developer.edit_project.save_continue.button') : tK('developer.edit_project.save.button')}
        </EPrimary>
      </form>
      {onDelete ? (
        <div className="devE-danger">
          <button
            type="button"
            className="devE-textBtn devE-red"
            aria-haspopup="dialog"
            onClick={() => {
              DeveloperAnalytics.clicked('delete_project', { itemType: 'project', itemId: project.id });
              setAsking(true);
            }}
          >
            {tK('developer.edit_project.delete.button')}
          </button>
        </div>
      ) : null}
      {asking ? (
        <EDeleteProjectDialog
          project={project}
          onCancel={() => {
            DeveloperAnalytics.clicked('cancel_delete_project', { itemType: 'project', itemId: project.id });
            setAsking(false);
          }}
          onDelete={() =>
            Promise.resolve(onDelete()).catch((err) => {
              setAsking(false);
              setBanner(saveFailure(err));
            })
          }
        />
      ) : null}
    </EStep>
  );
};

/* Deleting a key: the AI chatbot's "Delete chat?" modal (LCChatbot.svelte .delete-modal). Focus starts on Cancel,
   the safe choice. */
const EDeleteKeyDialog = ({ apiKey, onDelete, onCancel }) => {
  const cancelRef = useRef(null);
  useDialogKeys(cancelRef, onCancel);
  return (
    <div
      className="devPocModalStage devE-deleteStage"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="devEDelTitle"
      aria-describedby="devEDelText"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onCancel();
        }
      }}
    >
      <section className="devE-deleteModal">
        <h3 id="devEDelTitle" dir="auto">
          {tK('developer.delete_key_dialog.header', { key_name: apiKey.label })}
        </h3>
        <p id="devEDelText">{tK('developer.delete_key_dialog.body')}</p>
        <div className="devE-deleteActions">
          <button type="button" className="devE-deleteBtn devE-deleteBtnDanger" onClick={onDelete}>
            {tK('developer.delete_key_dialog.confirm.button')}
          </button>
          <button type="button" className="devE-deleteBtn" ref={cancelRef} onClick={onCancel}>
            {tK('developer.common.cancel.button')}
          </button>
        </div>
      </section>
    </div>
  );
};

/* Turning on "Restrict to website" when the project has no website: say why, ask for the website here, save it to the
   project, then limit the key. */
const ELimitKeyDialog = ({ project, apiKey, run, onDone, onCancel }) => {
  /* Without a key it's the plain "Add your website" window, opened from the project row's Add website. */
  const formRef = useRef(null); // traps Tab inside the window
  const [site, setSite] = useState('');
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  useDialogKeys(formRef, onCancel);
  const focusSite = () => {
    const el = document.getElementById('devELimitSite');
    if (el) {
      el.focus();
    }
  };
  /* Focus starts on the window's title, not the website field, so a phone's keyboard doesn't open on its own. */
  useEffect(() => {
    const title = document.getElementById('devELimitTitle');
    if (title) {
      title.focus();
    }
  }, []);
  const save = (e) => {
    e.preventDefault();
    if (busy) {
      return;
    }
    const parsed = parseWebsite(site);
    const problem = eSiteError(site, true);
    setError(problem);
    if (problem) {
      DeveloperAnalytics.rejected('website_added', [['site', problem]], { itemType: 'project', itemId: project.id });
      focusSite();
      return;
    }
    setBusy(true);
    run(
      DeveloperAnalytics.track(
        updateProject(project.id, {
          name: project.name,
          description: project.description,
          organization: project.organization || '',
          websiteUrl: parsed.url,
          aiAssisted: !!project.aiAssisted,
          visibility: project.visibility || 'private',
        }),
        'website_added',
        { itemType: 'project', itemId: project.id }
      )
    )
      .then(() =>
        apiKey
          ? run(
              DeveloperAnalytics.track(setKeyRestriction(apiKey.id, true), 'key_restricted', {
                itemType: 'key',
                itemId: apiKey.id,
              })
            )
          : null
      )
      .then(onDone, () => setBusy(false));
  };
  return (
    <div
      className="devPocModalStage devE-deleteStage"
      role="dialog"
      aria-modal="true"
      aria-labelledby="devELimitTitle"
      aria-describedby="devELimitHint"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onCancel();
        }
      }}
    >
      <form className="devE-deleteModal devE-limitModal" onSubmit={save} noValidate ref={formRef}>
        <h3 id="devELimitTitle" tabIndex={-1}>
          {apiKey
            ? tK('developer.common.restrict_to_website.label')
            : tK('developer.limit_key_dialog.add_website.header')}
        </h3>
        {apiKey ? (
          <ERestrictHint id="devELimitHint" />
        ) : (
          <p className="devE-hint" id="devELimitHint">
            <ESiteSecurityHint />
          </p>
        )}
        <Input
          id="devELimitSite"
          inputDir="ltr"
          label={tK('developer.common.your_website.label')}
          placeholder="example.com"
          hint={<InterfaceText text={E_DOMAIN_HINT} />}
          value={site}
          onChange={(e) => {
            setSite(e.target.value);
            if (error) {
              setError(null);
            }
          }}
          onBlur={() => {
            setSite(toDomain(site));
            if (site.trim()) {
              setError(eSiteError(site, true));
            }
          }}
          error={error}
        />
        <div className="devE-deleteActions">
          <button type="submit" className="devE-pill" disabled={busy || !site.trim()}>
            {apiKey
              ? tK('developer.limit_key_dialog.confirm.button')
              : tK('developer.limit_key_dialog.save_website.button')}
          </button>
          <button type="button" className="devE-deleteBtn" onClick={onCancel}>
            {tK('developer.common.cancel.button')}
          </button>
        </div>
      </form>
    </div>
  );
};

/* A key's name stays on one line in the table, ending in "…"; when it's cut off, hovering it or tabbing into its row
   shows the whole name in a tooltip. The phone layout wraps it instead (CSS). */
const EKeyName = ({ name }) => {
  const textRef = useRef(null);
  const [cut, setCut] = useState(false);
  const measure = () => {
    const el = textRef.current;
    if (el) {
      setCut(el.scrollWidth > el.clientWidth + 1);
    }
  };
  /* Measured up front and on resize, so the tip is ready when a keyboard user tabs into the row. */
  useEffect(() => {
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, [name]);
  return (
    <span className="devE-tipWrap devE-keyName" onMouseEnter={measure}>
      {/* dir on the name only, so the Created line under it keeps the interface's direction. */}
      <span className="devE-keyNameText" ref={textRef} dir="auto">
        {name}
      </span>
      {cut ? (
        <span className="devPocPopover devE-tip" aria-hidden="true" dir="auto">
          {name}
        </span>
      ) : null}
    </span>
  );
};

/* The home: a page header, then each project as a section with its keys in a plain table. */

/* Usage against the project's monthly limit, Penina's option D: one quiet line under the chips, a small bar and "36% of
   monthly limit · Resets Dec 26", green, yellow from 70%, red from 90%. It only gets loud near the limit, as a red chip
   beside the project name; the words carry the state too, so color is never the only signal. */

/* Which of the project's monthly limits the bar measures: the general one, on every API request. The API sends
   project.usage[meter] = {used, limit, resetsAt} for each monthly limit, read live from the gateway's counters. */
const E_USAGE_BAR = { usageKey: 'general', sampleLimit: 1000000 };

const eUsageOf = (project) => (project.usage && project.usage[E_USAGE_BAR.usageKey]) || null;
const eUsageLevel = (usage) => {
  const pct = usage.limit ? Math.min(100, Math.round((usage.used / usage.limit) * 100)) : 0;
  const he = Sefaria.interfaceLang === 'hebrew';
  /* In UTC: the counter resets at midnight UTC, so a local date would read a day early west of Greenwich. */
  const date = new Date(usage.resetsAt).toLocaleDateString(he ? 'he-IL' : 'en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  });
  return { pct, date, level: pct >= 90 ? 'high' : pct >= 70 ? 'mid' : 'low' };
};
/* Shown once the project has a key, or has used part of its limit even with no keys now: deleting every key doesn't
   reset usage. */
const eShowUsage = (project, usage) => !!usage && ((project.keys && project.keys.length > 0) || usage.used > 0);

const EUsageChip = ({ usage }) => {
  const { pct } = eUsageLevel(usage);
  if (pct < 90) {
    return null;
  }
  return (
    <span className="devE-usageChip">
      {tK(pct >= 100 ? 'developer.home.limits.reached.chip' : 'developer.home.limits.near.chip')}
    </span>
  );
};
/* The ? is a link rather than a tip button, so a tap on a phone, which has no hover, goes straight to the article. */
const EUsage = ({ usage, project }) => {
  const { pct, date, level } = eUsageLevel(usage);
  const tip = 'devEUsageTip-' + project.id;
  return (
    <div className={'devE-usageLine is-' + level}>
      <span
        className="devE-usageMini"
        role="meter"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        aria-label={vK('developer.home.limits.meter.aria', { project_name: project.name })}
        aria-valuetext={vK('developer.home.limits.meter.value.aria', { pct, date })}
      >
        <span style={{ width: pct + '%' }} />
      </span>
      <span className="devE-usageShare">
        <span aria-hidden="true">{tK('developer.home.limits.used', { pct })}</span>
        <ETipWrap>
          <a
            className="devPocInfoButton"
            href={vK('developer.home.limits.learn_more.url')}
            target="_blank"
            rel="noopener noreferrer"
            aria-label={vK('developer.home.limits.learn_more.aria')}
            aria-describedby={tip}
          >
            <HelpIcon />
          </a>
          <span className="devPocPopover devE-tip" id={tip} role="tooltip">
            {tK('developer.home.limits.learn_more.tooltip')}
          </span>
        </ETipWrap>
      </span>
      <span className="devE-usageDot" aria-hidden="true">
        ·
      </span>
      <span className="devE-usageReset" aria-hidden="true">
        {tK('developer.home.limits.resets', { date })}
      </span>
    </div>
  );
};

/* Test settings for reviewing the usage line on cauldrons, never on sefaria.org: a floating panel in
   colours the site never uses, English only. The choice lives in this browser (localStorage) and only changes what
   this page draws; no data is written. */
const E_USAGE_TEST_KEY = 'sefariaDeveloperUsageTest';
const E_MONTH_MS = 30 * 86400000;
const E_USAGE_TEST_CHOICES = [
  { id: 'real', label: 'Real data' },
  { id: '0', label: '0%', share: 0 },
  { id: '36', label: '36%', share: 0.36 },
  { id: '78', label: '78% (warning)', share: 0.78 },
  { id: '94', label: '94% (almost at limit)', share: 0.94 },
  { id: '100', label: '100% (limit reached)', share: 1 },
  { id: 'mix', label: 'One of each, by project' },
];
const eIsTestHost = () => {
  const host = typeof window !== 'undefined' && window.location && window.location.hostname;
  return !!host && host.endsWith('.cauldron.sefaria.org');
};
const eReadUsageTest = () => {
  try {
    return window.localStorage.getItem(E_USAGE_TEST_KEY) || 'real';
  } catch (e) {
    return 'real';
  }
};
/* The test host check runs after mount, so the server-rendered page and the first client render agree. */
const useUsageTest = () => {
  const [testHost, setTestHost] = useState(false);
  const [choice, setChoice] = useState('real');
  useEffect(() => {
    if (eIsTestHost()) {
      setTestHost(true);
      setChoice(eReadUsageTest());
    }
  }, []);
  const choose = (id) => {
    setChoice(id);
    try {
      window.localStorage.setItem(E_USAGE_TEST_KEY, id);
    } catch (e) {
      /* ignore */
    }
  };
  return { testHost, choice, choose };
};
const eTestUsageOf = (project, index, choice) => {
  if (choice === 'real') {
    return eUsageOf(project);
  }
  const shares = E_USAGE_TEST_CHOICES.filter((c) => c.share !== undefined).map((c) => c.share);
  const share =
    choice === 'mix' ? shares[index % shares.length] : E_USAGE_TEST_CHOICES.find((c) => c.id === choice).share;
  const limit = E_USAGE_BAR.sampleLimit;
  return {
    used: Math.round(limit * share),
    limit,
    /* The end of the gateway's current 30-day block, the date real data shows until calendar months are on. */
    resetsAt: new Date((Math.floor(Date.now() / E_MONTH_MS) + 1) * E_MONTH_MS).toISOString(),
  };
};
const EUsageTestPanel = ({ choice, onChoose }) => {
  /* Collapsed on phones, where the open panel would cover the projects. */
  const [open, setOpen] = useState(() => !(window.matchMedia && window.matchMedia(E_PHONE_QUERY).matches));
  return (
    <div className="devPocPanel" data-open={open ? 'true' : 'false'} lang="en">
      <button type="button" className="devPocPanelPill" aria-expanded={open} onClick={() => setOpen(true)}>
        Cauldron test settings
      </button>
      <div className="devPocPanelBody">
        <div className="devPocPanelHeader">
          <div>
            <p className="devPocPanelTitle">CAULDRON TEST SETTINGS</p>
            <p className="devPocPanelSub">
              Only on test servers, never on sefaria.org. Changes what this page shows in this browser; nothing is
              saved.
            </p>
          </div>
          <button
            type="button"
            className="devPocPanelClose"
            aria-label="Collapse test settings"
            onClick={() => setOpen(false)}
          >
            Hide
          </button>
        </div>
        <div className="devPocPanelGroup" role="radiogroup" aria-label="Sample usage">
          <div className="devPocPanelGroupLabel">Monthly usage on every project</div>
          {E_USAGE_TEST_CHOICES.map((c) => (
            <label key={c.id} className="devPocPanelChoice">
              <input type="radio" name="devUsageTest" checked={choice === c.id} onChange={() => onChoose(c.id)} />
              <span>{c.label}</span>
            </label>
          ))}
          <p className="devPocPanelNote">
            Projects without keys show the line only above 0%. Sample numbers reset when the current 30-day block ends.
          </p>
        </div>
      </div>
    </div>
  );
};

/* The key table's column heads, repeated over each project's keys; fixed widths keep the columns lined up. */
const EKeyColumns = ({ id }) => {
  /* On phones the head row is only visually hidden, so its ? stays out of the tab order there. */
  const isPhone = useEIsPhone();
  return (
    <React.Fragment>
      <colgroup>
        <col className="devE-cName" />
        <col className="devE-cKey" />
        <col className="devE-cDate" />
        <col className="devE-cLimit" />
        <col className="devE-cEnd" />
      </colgroup>
      <thead>
        <tr>
          <th scope="col">{tK('developer.home.keys_table.name.label')}</th>
          <th scope="col">{tK('developer.home.keys_table.key.label')}</th>
          <th scope="col">{tK('developer.home.keys_table.created.label')}</th>
          <th scope="col">
            {/* Hovering the label opens the tip as well as the ?. */}
            <span className="devE-thTip">
              <InfoTip
                lead={tK('developer.home.keys_table.restrict.label')}
                fieldId={'devEWebsiteOnly-' + id}
                icon="help"
                above
                wide
                interactive={!isPhone}
                label={vK('developer.home.keys_table.restrict_tooltip.aria')}
              >
                {sK('developer.home.keys_table.restrict_tooltip.body', {
                  on: <strong>{vK('developer.home.keys_table.restrict_tooltip.on.emphasis')}</strong>,
                  learn_more_link: (
                    <a
                      className="devE-inlineLink"
                      href={vK('developer.common.site_security_learn_more.url')}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {vK('developer.home.keys_table.restrict_tooltip.learn_more_link')}
                    </a>
                  ),
                })}
              </InfoTip>
            </span>
          </th>
          <th scope="col">
            <span className="sr-only">{tK('developer.home.keys_table.actions.aria')}</span>
          </th>
        </tr>
      </thead>
    </React.Fragment>
  );
};

/* "Share your project with Sefaria": the Powered by form as a page in developer settings, opened from a project.
   Fields shared with the other developer-settings forms are prefilled and saved back, and required here except
   Organization; the account's name and email stay locked. The Powered by-only answers are saved on the project as
   `poweredBy`, so the form reopens with them. */
/* `id` is what's stored (powered_by.developer.PUBLISH_CATEGORIES). */
const E_PB_CATEGORIES = [
  { id: 'learning', text: eBi('developer.publish_form.category.option_01') },
  { id: 'ai', text: eBi('developer.publish_form.category.option_02') },
  { id: 'visualization', text: eBi('developer.publish_form.category.option_03') },
  { id: 'community', text: eBi('developer.publish_form.category.option_04') },
  { id: 'extensions', text: eBi('developer.publish_form.category.option_05') },
  { id: 'other', text: eBi('developer.publish_form.category.option_06') },
];
/* Tools: each links to its repo or its developer portal page. `value` keeps the live form's wording for the intake;
   `key` is the label's Weblate key. */
const E_PB_TOOLS = [
  {
    value: 'Sefaria API',
    key: 'developer.publish_form.sefaria_tools.option_01',
    url: 'https://developers.sefaria.org/reference',
  },
  {
    value: 'Sefaria MCP',
    key: 'developer.publish_form.sefaria_tools.option_02',
    url: 'https://developers.sefaria.org/docs/the-sefaria-mcp',
  },
  {
    value: 'Sefaria-Export',
    key: 'developer.publish_form.sefaria_tools.option_03',
    url: 'https://github.com/Sefaria/Sefaria-Export',
  },
  {
    value: 'Sefaria-Project code',
    key: 'developer.publish_form.sefaria_tools.option_04',
    url: 'https://github.com/Sefaria/Sefaria-Project',
  },
  {
    value: 'Sefaria ai-chatbot code',
    key: 'developer.publish_form.sefaria_tools.option_05',
    url: 'https://github.com/Sefaria/ai-chatbot',
  },
  {
    value: 'Sefaria Embedded code',
    key: 'developer.publish_form.sefaria_tools.option_06',
    url: 'https://github.com/Sefaria/Sefaria-Embedded',
  },
  {
    value: 'Sefaria ML models on HuggingFace',
    key: 'developer.publish_form.sefaria_tools.option_07',
    url: 'https://huggingface.co/Sefaria',
  },
  {
    value: 'Tutorials',
    key: 'developer.publish_form.sefaria_tools.option_08',
    url: 'https://developers.sefaria.org/reference/tutorials',
  },
  {
    value: 'Documentation',
    key: 'developer.publish_form.sefaria_tools.option_09',
    url: 'https://developers.sefaria.org/docs/welcome',
  },
  {
    value: 'Sefaria Patot',
    key: 'developer.publish_form.sefaria_tools.option_10',
    url: 'https://developers.sefaria.org/docs/patot',
  },
  { value: 'Other', key: 'developer.publish_form.sefaria_tools.option_11' },
];

const E_PB_USERS = [
  { v: 'poc', key: 'developer.publish_form.monthly_users.option_01' },
  { v: '10', key: 'developer.publish_form.monthly_users.option_02' },
  { v: '100', key: 'developer.publish_form.monthly_users.option_03' },
  { v: '1000', key: 'developer.publish_form.monthly_users.option_04' },
  { v: 'other', key: 'developer.publish_form.monthly_users.option_05' },
];
/* Monthly users is stored as the option's value, or for Other as the number typed (or "other" if none was). */
const ePbUsersFromStored = (stored) => {
  if (!stored) {
    return { users: '', usersOther: '' };
  }
  if (stored !== 'other' && E_PB_USERS.some((o) => o.v === stored)) {
    return { users: stored, usersOther: '' };
  }
  return { users: 'other', usersOther: stored === 'other' ? '' : stored };
};
const ePbUsersToStored = (users, usersOther) => (users === 'other' ? usersOther.trim() || 'other' : users);

/* The saved Powered by answers of a project, as the publish form's starting values. A saved "no" to built with AI
   can't be told from never answered except by the project having been submitted (it then has a category). */
const ePbAnswers = (project) => {
  const pb = (project && project.poweredBy) || {};
  const categories = (pb.categories || []).filter((c) => E_PB_CATEGORIES.some((o) => o.id === c));
  return {
    showName: !!pb.showName,
    currentRole: pb.currentRole || '',
    builtWithAi: project && project.aiAssisted ? 'yes' : categories.length ? 'no' : '',
    cats: categories,
    sourceUrl: pb.sourceCode || '',
    tools: (pb.tools || []).filter((t) => E_PB_TOOLS.some((o) => o.value === t)),
    otherTech: pb.otherTech || '',
    inspired: pb.inspiration || '',
    ...ePbUsersFromStored(pb.monthlyUsers),
    anythingElse: pb.anythingElse || '',
    logo: pb.addedLogo ? 'yes' : '',
    donateLink: !!pb.addedDonateLink,
  };
};

const EFieldError = ({ id, error }) =>
  error ? (
    <div className="sefaria-input-error" id={id} role="alert">
      <img className="sefaria-input-errorIcon" src="/static/icons/info-error.svg" alt="" aria-hidden="true" />
      {typeof error === 'string' ? <InterfaceText>{error}</InterfaceText> : error}
    </div>
  ) : null;

/* Gallery of featured projects: today's Powered by page until the new gallery is live. */
/* A confirmation link works for 3 days (EMAIL_CONFIRMATION_EXPIRE_DAYS). Once it has expired, setup starts over from
   the welcome screen. */
const E_LINK_DAYS = 3;
const eLinkLive = (sentAt) => !!sentAt && Date.now() - new Date(sentAt).getTime() < E_LINK_DAYS * 24 * 60 * 60 * 1000;
const E_CONFIRM_TIP = () => tK('developer.common.confirm_email_first');
/* Publishing waits on the same confirmation: a changed email has to be confirmed again. */
const E_CONFIRM_PUBLISH_TIP = () => tK('developer.common.confirm_email_to_publish');
const EShareLead = () => (
  <div className="devE-shareLead">
    {/* Written for both ways in: from a project in Developer Settings, and from a link by someone who has never
        opened it. */}
    <p className="devE-lead">
      {sK('developer.publish_form.lead.intro', {
        love_to_hear: <strong>{vK('developer.publish_form.lead.love_to_hear.emphasis')}</strong>,
      })}
    </p>
    <p className="devE-lead">
      {sK('developer.publish_form.review_process.body', {
        powered_by_sefaria_link: (
          <a
            className="devE-inlineLink"
            href={vK('developer.common.powered_by_gallery.url')}
            target="_blank"
            rel="noopener noreferrer"
          >
            {vK('developer.publish_form.review_process.powered_by_sefaria_link')}
          </a>
        ),
      })}
    </p>
    <p className="devE-lead">
      {sK('developer.publish_form.contact.note', {
        developers_sefaria_org_link: (
          <a className="devE-inlineLink" href={'mailto:' + vK('developer.common.developers_email.address')}>
            <bdi dir="ltr">{vK('developer.publish_form.contact.developers_sefaria_org_link')}</bdi>
          </a>
        ),
      })}
    </p>
  </div>
);

/* After "Submit for review": no promise that it will be published. */
const ESubmitted = ({ project, onDone }) => (
  <EStep
    iconOk
    icon={<ECheckIcon size={24} />}
    title={tK('developer.publish_submitted.header')}
    lead={
      <p className="devE-lead">
        {sK('developer.publish_submitted.body', {
          project_name: <bdi dir="auto">{project.name}</bdi>,
          powered_by_sefaria_link: (
            <a
              className="devE-inlineLink"
              href={vK('developer.common.powered_by_gallery.url')}
              target="_blank"
              rel="noopener noreferrer"
            >
              {vK('developer.publish_submitted.powered_by_sefaria_link')}
            </a>
          ),
        })}
      </p>
    }
  >
    <div className="devE-form">
      <EPrimary type="button" onClick={onDone}>
        {tK('developer.common.back_to_settings.button')}
      </EPrimary>
    </div>
  </EStep>
);

/* With no project chosen yet, the page shows About you and the project choice; the rest of the form appears under
   the choice, so nothing moves in above it. About you keeps what was typed when the project changes. */
const EShareProject = ({ project, projects, canAddNew, onPickProject, profile, dots, onBack, onCancel, onSubmit }) => {
  const name = accountName();
  const email = accountEmail();
  const p = project || {};
  const form = useEProjectForm({
    name: p.name || '',
    purpose: p.purpose || '',
    description: p.description || '',
    organization: p.organization || '',
    websiteUrl: p.websiteUrl || '',
  });
  /* "+ Create a new project": empty project fields open here, and Submit creates the project and sends it for review
     together. With no projects yet, the form starts this way. */
  const [creating, setCreating] = useState(() => !project && !(projects || []).length && !!canAddNew);
  const picked = !!project || creating;
  const emptyProject = () => {
    form.set('name', '');
    form.set('purpose', '');
    form.set('description', '');
    form.set('organization', '');
    form.set('websiteUrl', '');
  };
  /* The dropdown's project name follows the Project name field 2 seconds after typing stops, with a small spinner
     meanwhile. */
  const pickedId = project ? project.id : null;
  const [pickerName, setPickerName] = useState({ id: pickedId, name: form.fields.name });
  useEffect(() => {
    const t = setTimeout(() => setPickerName({ id: pickedId, name: form.fields.name }), 2000);
    return () => clearTimeout(t);
  }, [form.fields.name, pickedId]);
  const shownName = (n) => (n || '').trim() || (project ? project.name : '');
  /* A name typed for another project (or a new one) never shows for this one. */
  const pickerShown = shownName(pickerName.id === pickedId ? pickerName.name : '');
  const namePending = !!project && !creating && pickerShown !== shownName(form.fields.name);
  const picker = (
    <EProjectPicker
      pending={namePending}
      projects={(projects || []).map((p) => (project && p.id === project.id ? { ...p, name: pickerShown } : p))}
      value={creating ? E_NEW_PROJECT : project ? project.id : undefined}
      canAddNew={canAddNew}
      onPick={(id) => {
        if (id === E_NEW_PROJECT) {
          setCreating(true);
          emptyProject();
          setEditProject(true);
          onPickProject(null);
        } else {
          setCreating(false);
          onPickProject(id);
        }
      }}
    />
  );
  const projectId = project ? project.id : null;
  const firstProject = useRef(true);
  useEffect(() => {
    if (firstProject.current) {
      firstProject.current = false;
      return;
    }
    form.set('name', p.name || '');
    form.set('purpose', p.purpose || '');
    form.set('description', p.description || '');
    form.set('organization', p.organization || '');
    form.set('websiteUrl', toDomain(p.websiteUrl || ''));
    if (ePbAnswers(project).cats.length) {
      setAnswers(ePbAnswers(project)); // a project submitted before brings its own answers; otherwise keep what's typed
    }
    setEditProject(
      creating || (!!project && (!(p.websiteUrl || '').trim() || !(p.description || '').trim() || !p.purpose))
    );
  }, [projectId]);
  const [person, setPerson] = useState({
    ...emptyProfile(),
    ...(profile || {}),
    role: (profile && profile.technicalLevel) || '',
  });
  /* Starts from the project's last submission; Show my name starts unchecked. */
  const [answers, setAnswers] = useState(() => ePbAnswers(project));
  const answer = (key) => (value) => setAnswers((a) => ({ ...a, [key]: value }));
  const { showName, currentRole, builtWithAi, cats, sourceUrl, tools, otherTech, inspired, users, usersOther } =
    answers;
  const { anythingElse, logo, donateLink } = answers;
  const setShowName = answer('showName');
  const setCurrentRole = answer('currentRole');
  const setBuiltWithAi = answer('builtWithAi');
  const setCats = answer('cats');
  const setSourceUrl = answer('sourceUrl');
  const setTools = answer('tools');
  const setOtherTech = answer('otherTech');
  const setInspired = answer('inspired');
  const setUsers = answer('users');
  const setUsersOther = answer('usersOther');
  const setAnythingElse = answer('anythingElse');
  const setLogo = answer('logo');
  const setDonateLink = answer('donateLink');
  /* About you and the project start as summaries with an Edit link; a summary opens by itself when something in it
     is missing or wrong. */
  const [editYou, setEditYou] = useState(!person.role);
  const [editProject, setEditProject] = useState(
    (!project && !(projects || []).length && !!canAddNew) ||
      (!!project && (!(p.websiteUrl || '').trim() || !(p.description || '').trim() || !p.purpose))
  );
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState(null);
  const [busy, setBusy] = useState(false);
  const clear = (key) => {
    if (errors[key]) {
      setErrors((e) => ({ ...e, [key]: null }));
    }
  };
  const setP = (key, value) => {
    setPerson((f) => ({ ...f, [key]: value }));
    clear(key);
  };
  const toggle = (list, setList, v) => setList(list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const required = (v) => ((v || '').trim() ? null : 'auth.required_field');
  const submit = (e) => {
    e.preventDefault();
    if (!picked) {
      return;
    }
    const projectOk = form.validate(false);
    const next = {
      websiteUrl: required(form.fields.websiteUrl),
      cats: cats.length ? null : <InterfaceText text={eBi('developer.publish_form.category.error')} />,
      // A source-code link isn't a website, so it gets its own message.
      sourceUrl: eSiteError(sourceUrl, false) ? E_LINK_INVALID : null,
      role: person.role ? null : 'auth.required_field',
    };
    setErrors(next);
    const order = [
      ['websiteUrl', 'devEProjSite'],
      ['cats', 'devEShareCat0'],
      ['sourceUrl', 'devEShareSource'],
      ['role', 'devEShareRole'],
    ];
    const first = order.find(([k]) => next[k]);
    if (!projectOk || first) {
      DeveloperAnalytics.rejected('project_submitted', [
        ...Object.keys(E_PROJECT_RULES).map((k) => [k, E_PROJECT_RULES[k](form.fields)]),
        ...order.map(([k]) => [k, next[k]]),
      ]);
    }
    if (!projectOk || next.websiteUrl) {
      setEditProject(true);
    }
    if (next.role) {
      setEditYou(true);
    }
    if (!projectOk) {
      setTimeout(() => {
        const bad = document.querySelector('.devE-shareForm [aria-invalid="true"]');
        if (bad) {
          bad.focus({ preventScroll: true });
          const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
          bad.scrollIntoView({ block: 'center', behavior: reduce ? 'auto' : 'smooth' });
        }
      }, 0);
      return;
    }
    if (first) {
      /* Focus the first field with a problem and scroll it into view: the category checkboxes are visually hidden,
         so focusing them alone doesn't scroll. */
      setTimeout(() => {
        const el = document.getElementById(first[1]);
        if (!el) {
          return;
        }
        el.focus({ preventScroll: true });
        const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        (el.closest('fieldset') || el).scrollIntoView({ block: 'center', behavior: reduce ? 'auto' : 'smooth' });
      }, 0);
      return;
    }
    if (busy) {
      return;
    }
    setBusy(true);
    setBanner(null);
    Promise.resolve(
      onSubmit(
        cleanProfile({ ...person, termsAccepted: true }),
        form.projectBody({
          aiAssisted: builtWithAi ? builtWithAi === 'yes' : !!p.aiAssisted,
          visibility: 'public',
          poweredBy: {
            showName,
            currentRole: currentRole.trim(),
            technicalLevel: person.role,
            categories: cats,
            sourceCode: parseWebsite(sourceUrl).url,
            tools,
            otherTech: otherTech.trim(),
            inspiration: inspired.trim(),
            monthlyUsers: ePbUsersToStored(users, usersOther),
            anythingElse: anythingElse.trim(),
            addedLogo: logo === 'yes',
            addedDonateLink: donateLink,
          },
        }),
        creating
      )
    ).catch((err) => {
      const onField = eFieldError(err);
      if (onField && (onField.field === 'websiteUrl' || onField.field === 'name')) {
        setEditProject(true); // open "Your project" so the field with the problem shows
        form.setFieldError(onField.field, onField.error);
      } else {
        setBanner(saveFailure(err));
      }
      setBusy(false);
    });
  };
  const role = E_ROLES.find((r) => r.value === person.role);
  /* Distinct accessible names for the two Edit buttons; the visible label stays "Edit". */
  const editBtn = (onClick, ariaLabel) => (
    <button type="button" className="devE-quiet devE-summaryEdit" onClick={onClick} aria-label={ariaLabel}>
      <EPencilIcon />
      {tK('developer.publish_form.summary_edit.button')}
    </button>
  );
  return (
    <EStep
      onBack={onBack}
      backLabel={dots ? tK('developer.common.back.button') : null}
      dots={dots}
      iconOk
      icon={
        <span className="devE-icoDev">
          <EPublishIcon size={24} />
        </span>
      }
      title={tK('developer.publish_form.header')}
      lead={<EShareLead />}
    >
      <form className="devE-form devE-shareForm" onSubmit={submit} noValidate>
        <EErrorBanner error={banner} />

        {/* 1. About you: filled in from the profile, so a summary to check. */}
        <section className="devE-shareSection" aria-labelledby="devEShareYou">
          <h3 id="devEShareYou">{tK('developer.publish_form.about_you.header')}</h3>
          <p className="devE-shareNote">
            {sK('developer.publish_form.about_you.privacy.note', {
              will_not_be_shown: (
                <strong>{vK('developer.publish_form.about_you.privacy.will_not_be_shown.emphasis')}</strong>
              ),
            })}
          </p>
          {editYou ? (
            <React.Fragment>
              {email ? (
                <p className="devE-signed">
                  <span className="devE-signedLabel">{tK('developer.common.signed_in_as.note')}</span>{' '}
                  {name ? <strong dir="auto">{name}</strong> : null}{' '}
                  <bdi className="devE-signedEmail" dir="ltr">
                    ({email})
                  </bdi>
                </p>
              ) : null}
              <Select
                id="devEShareRole"
                value={person.role}
                onChange={(v) => setP('role', v)}
                error={errors.role}
                label={tK('developer.common.role.label')}
                placeholder={eBi('developer.common.choose_one.placeholder')}
                options={E_ROLES.map((r) => ({ value: r.value, label: eBi(r.key) }))}
              />
              <Input
                id="devEShareAbout"
                multiline
                rows={2}
                dir={eTextDir(person.description)}
                label={tK('developer.common.about.label')}
                labelAddon={EOpt}
                placeholder={vK('developer.common.about.placeholder')}
                aria-describedby="devEShareAboutCount"
                value={person.description}
                onChange={(e) => setP('description', eClamp(e.target.value, E_ABOUT_MAX))}
                fieldAddon={
                  <span id="devEShareAboutCount" dir="ltr">
                    {eLen(person.description)}/{E_ABOUT_MAX}
                  </span>
                }
              />
            </React.Fragment>
          ) : (
            <div className="devE-summary">
              <div className="devE-summaryBody">
                <span className="devE-summaryTitle" dir="auto">
                  {name || email}
                </span>
                {name && email ? (
                  <bdi className="devE-summaryMeta" dir="ltr">
                    {email}
                  </bdi>
                ) : null}
                {role ? <span className="devE-summaryMeta">{tK(role.key)}</span> : null}
                {person.description ? (
                  <span className="devE-summaryText">
                    <bdi dir={eTextDir(person.description)}>{person.description}</bdi>
                  </span>
                ) : null}
              </div>
              {editBtn(() => setEditYou(true), vK('developer.home.edit_profile.button'))}
            </div>
          )}
          <Input
            id="devEShareCurrentRole"
            maxLength={E_TEXT_MAX}
            dir={eTextDir(currentRole)}
            label={tK('developer.publish_form.current_role.label')}
            labelAddon={EOpt}
            placeholder={vK('developer.publish_form.current_role.placeholder')}
            value={currentRole}
            onChange={(e) => setCurrentRole(e.target.value)}
          />
          <Checkbox
            id="devEShareShowName"
            checked={showName}
            onChange={(e) => setShowName(e.target.checked)}
            label={tK('developer.publish_form.show_name.label')}
          />
        </section>

        {/* 2. The project: preselected when opened from a project, shown as a summary, plus its category. */}
        <section className="devE-shareSection" aria-labelledby="devEShareProj">
          <h3 id="devEShareProj">{tK('developer.publish_form.project.header')}</h3>
          <p className="devE-shareNote">
            <React.Fragment>
              {sK('developer.publish_form.project.visibility.note', {
                will_be_shown: (
                  <strong>{vK('developer.publish_form.project.visibility.will_be_shown.emphasis')}</strong>
                ),
              })}
              {creating ? null : (
                <React.Fragment> {tK('developer.publish_form.project.updates_project.note')}</React.Fragment>
              )}
            </React.Fragment>
          </p>
          {picker}
          {!picked ? null : editProject ? (
            <EProjectFields
              showcase
              fields={form.fields}
              set={(k, v) => {
                form.set(k, v);
                clear(k);
              }}
              errors={{ ...form.errors, websiteUrl: form.errors.websiteUrl || errors.websiteUrl }}
              check={form.check}
            />
          ) : (
            <div className="devE-summary">
              <div className="devE-summaryBody">
                {/* The project name and the organization are each isolated, so in Hebrew the name comes first and a
                    Hebrew organization with quotes isn't reordered. */}
                <span className="devE-summaryTitle">
                  <span dir={eTextDir(form.fields.name)}>{form.fields.name}</span>
                  {form.fields.organization ? (
                    <span className="devE-summaryMeta">
                      {' '}
                      · <bdi dir={eTextDir(form.fields.organization)}>{form.fields.organization}</bdi>
                    </span>
                  ) : null}
                </span>
                {form.fields.description ? (
                  <span className="devE-summaryText">
                    <bdi dir={eTextDir(form.fields.description)}>{form.fields.description}</bdi>
                  </span>
                ) : null}
                {form.fields.websiteUrl ? (
                  <bdi className="devE-summaryMeta" dir="ltr">
                    {websiteHost(form.fields.websiteUrl) || form.fields.websiteUrl}
                  </bdi>
                ) : null}
              </div>
              {editBtn(() => setEditProject(true), vK('developer.home.project.edit_details.button'))}
            </div>
          )}
        </section>

        {picked ? (
          <React.Fragment>
            {/* 3. More about the project: the required category first, then the optional questions. Always open,
                since it holds a required field. */}
            <section className="devE-shareSection devE-shareMore" aria-labelledby="devEShareMore">
              <h3 id="devEShareMore">{tK('developer.publish_form.more.header')}</h3>
              {/* Order and wording follow the live Powered by form, with the one required question first. */}
              <div className="devE-shareMoreBody">
                <fieldset className="devE-choices" aria-describedby={errors.cats ? 'devEShareCats-error' : null}>
                  <legend>
                    {tK('developer.publish_form.category.label')}{' '}
                    <span className="devE-hintInline">{tK('developer.publish_form.category.hint')}</span>
                  </legend>
                  {E_PB_CATEGORIES.map((c, i) => (
                    <Checkbox
                      key={c.id}
                      id={'devEShareCat' + i}
                      checked={cats.includes(c.id)}
                      onChange={() => {
                        toggle(cats, setCats, c.id);
                        clear('cats');
                      }}
                      label={<InterfaceText text={c.text} />}
                    />
                  ))}
                  <EFieldError id="devEShareCats-error" error={errors.cats} />
                </fieldset>
                <Input
                  id="devEShareSource"
                  inputDir="ltr"
                  label={tK('developer.publish_form.source_code.label')}
                  labelAddon={EOpt}
                  value={sourceUrl}
                  onChange={(e) => {
                    setSourceUrl(e.target.value);
                    clear('sourceUrl');
                  }}
                  error={errors.sourceUrl}
                />
                <fieldset className="devE-choices">
                  <legend>
                    {tK('developer.publish_form.sefaria_tools.label')} {EOpt}
                  </legend>
                  {E_PB_TOOLS.map((t, i) => (
                    <Checkbox
                      key={i}
                      id={'devEShareTool' + i}
                      checked={tools.includes(t.value)}
                      onChange={() => toggle(tools, setTools, t.value)}
                      label={
                        /* Only the name is isolated, so the icon follows it in reading order in RTL. */
                        <React.Fragment>
                          <bdi>{tK(t.key)}</bdi>
                          {t.url ? (
                            <React.Fragment>
                              {' '}
                              <a
                                className="devE-inlineLink devE-toolLink"
                                href={t.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                onClick={(e) => e.stopPropagation()}
                                aria-label={vK(t.key) + ' ' + vK('developer.common.opens_in_new_tab.aria')}
                              >
                                <ExternalIcon />
                              </a>
                            </React.Fragment>
                          ) : null}
                        </React.Fragment>
                      }
                    />
                  ))}
                </fieldset>
                <Input
                  id="devEShareTech"
                  dir={eTextDir(otherTech)}
                  labelAddon={EOpt}
                  label={tK('developer.publish_form.other_tech.label')}
                  placeholder={vK('developer.publish_form.other_tech.placeholder')}
                  value={otherTech}
                  onChange={(e) => setOtherTech(e.target.value)}
                />
                <Input
                  id="devEShareInspired"
                  multiline
                  rows={3}
                  dir={eTextDir(inspired)}
                  labelAddon={EOpt}
                  label={tK('developer.publish_form.inspiration.label')}
                  value={inspired}
                  onChange={(e) => setInspired(e.target.value)}
                />
                <fieldset className="devE-choices">
                  <legend>
                    {tK('developer.publish_form.vibe_coded.label')} {EOpt}
                  </legend>
                  {[
                    { v: 'yes', key: 'developer.publish_form.vibe_coded.option.yes' },
                    { v: 'no', key: 'developer.publish_form.vibe_coded.option.no' },
                  ].map((o) => (
                    <label key={o.v} className="devE-radio">
                      <input
                        type="radio"
                        name="devEShareAi"
                        checked={builtWithAi === o.v}
                        onChange={() => setBuiltWithAi(o.v)}
                      />
                      {tK(o.key)}
                    </label>
                  ))}
                </fieldset>
                <fieldset className="devE-choices">
                  <legend>
                    {tK('developer.publish_form.monthly_users.label')} {EOpt}
                  </legend>
                  {E_PB_USERS.map((o) => (
                    <label key={o.v} className="devE-radio">
                      <input
                        type="radio"
                        name="devEShareUsers"
                        checked={users === o.v}
                        onChange={() => setUsers(o.v)}
                      />
                      {tK(o.key)}
                    </label>
                  ))}
                  {users === 'other' ? (
                    <Input
                      id="devEShareUsersOther"
                      dir={eTextDir(usersOther)}
                      label={tK('developer.publish_form.monthly_users.count.label')}
                      value={usersOther}
                      onChange={(e) => setUsersOther(e.target.value)}
                    />
                  ) : null}
                </fieldset>
                <Input
                  id="devEShareElse"
                  multiline
                  rows={3}
                  dir={eTextDir(anythingElse)}
                  labelAddon={EOpt}
                  label={tK('developer.publish_form.anything_else.label')}
                  value={anythingElse}
                  onChange={(e) => setAnythingElse(e.target.value)}
                />
              </div>
            </section>

            {/* Support Sefaria: the logo is encouraged, not required, so nothing here blocks submitting. */}
            <section className="devE-shareSection" aria-labelledby="devEShareLogo">
              <h3 id="devEShareLogo">
                {tK('developer.publish_form.support.header')} {EOpt}
              </h3>
              <p className="devE-shareNote">{tK('developer.publish_form.support.intro')}</p>
              <p className="devE-shareNote">
                {sK('developer.publish_form.support.logo.body', {
                  copyright_trademark_guidelines_link: (
                    <a
                      className="devE-inlineLink"
                      href={vK('developer.common.name_and_logo_usage.url')}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {vK('developer.publish_form.support.logo.copyright_trademark_guidelines_link')}
                    </a>
                  ),
                })}
              </p>
              <p className="devE-shareNote">
                {sK('developer.publish_form.support.donate.body', {
                  donation_link: (
                    <DonateLink classes="devE-inlineLink" source="DeveloperSettingsPublish">
                      {vK('developer.publish_form.support.donate.donation_link')}
                    </DonateLink>
                  ),
                })}
              </p>
              <fieldset className="devE-choices">
                <legend className="sr-only">{tK('developer.publish_form.support.added.aria')}</legend>
                <Checkbox
                  id="devEShareLogoYes"
                  checked={logo === 'yes'}
                  onChange={(e) => setLogo(e.target.checked ? 'yes' : '')}
                  label={tK('developer.publish_form.support.logo_added.label')}
                />
                <Checkbox
                  id="devEShareDonate"
                  checked={donateLink}
                  onChange={(e) => setDonateLink(e.target.checked)}
                  label={tK('developer.publish_form.support.donate_added.label')}
                />
              </fieldset>
            </section>

            {/* The developer community panel, as in About you. The newsletter box starts from the profile and saves
                back to it. */}
            <ECommunity
              id="devEShareNews"
              checked={!!person.developerNews}
              onChange={(v) => setP('developerNews', v)}
            />
          </React.Fragment>
        ) : null}

        <div className="devE-footer">
          <button type="button" className="devE-backBtn" onClick={onCancel || onBack}>
            {tK('developer.common.cancel.button')}
          </button>
          {picked ? (
            <EPrimary data-agent-action="share-project" disabled={busy}>
              {creating
                ? tK('developer.publish_form.create_and_submit.button')
                : tK('developer.publish_form.submit.button')}
            </EPrimary>
          ) : null}
        </div>
      </form>
    </EStep>
  );
};

/* The Powered by page reached from its own link: it starts with a choice of project, including "Create a new
   project", which runs the new-project steps and comes back here. */
const E_NEW_PROJECT = '__new__';
/* Read when the script loads: the app rewrites the address without the query once it starts. */
const E_SHARE_LINK = typeof window !== 'undefined' && new URLSearchParams(window.location.search).has('share');
/* "Continue to Developer Settings" on the email-confirmed page adds ?continue, so setup picks up at About you. */
const E_CONTINUE = typeof window !== 'undefined' && new URLSearchParams(window.location.search).has('continue');
/* "+ Create a new project" only shows while the account is under the project limit. */
const EProjectPicker = ({ projects, value, onPick, canAddNew = true, pending = false }) => (
  <div className={'devE-pickWrap' + (pending ? ' is-pending' : '')}>
    <Select
      id="devESharePick"
      value={value || ''}
      onChange={(id) => {
        /* A project already submitted is shown but can't be picked. */
        const picked = projects.find((p) => p.id === id);
        if (!picked || picked.visibility !== 'public') {
          onPick(id);
        }
      }}
      label={tK('developer.publish_form.project_picker.label')}
      placeholder={eBi('developer.publish_form.project_picker.placeholder')}
      options={[
        /* A project already submitted says "Submitted for review" and is greyed out. */
        ...projects.map((p) => ({
          value: p.id,
          label:
            p.visibility === 'public' ? (
              <span className="devE-pickOpt is-done">
                <bdi dir="auto">{p.name}</bdi>
                <span className="devE-pickNote"> · {tK('developer.home.project_menu.submitted.note')}</span>
              </span>
            ) : (
              { en: p.name, he: p.name }
            ),
        })),
        ...(canAddNew
          ? [{ value: E_NEW_PROJECT, label: eBi('developer.publish_form.project_picker.option.new_project') }]
          : []),
      ]}
    />
  </div>
);

const EHome = ({
  state,
  run,
  notice,
  setNotice,
  connectedMessage,
  freshKeyId,
  freshKeyValue,
  freshProjectId,
  open,
}) => {
  const isPhone = useEIsPhone();
  const usageTest = useUsageTest();
  const [needSite, setNeedSite] = useState(null); // the project whose key someone tried to limit before it had a website
  /* Which project's ⋮ menu is open, for aria-expanded. The menu is a disclosure, not an ARIA menu: no arrow keys. */
  const [menuOpenId, setMenuOpenId] = useState(null);
  const mountedRef = useRef(true);
  useEffect(() => () => (mountedRef.current = false), []);
  // DropdownMenu calls onOpen and onClose from inside its own state update, so the change waits a tick.
  const setMenuOpenLater = (update) => setTimeout(() => mountedRef.current && setMenuOpenId(update));
  const [confirmDel, setConfirmDel] = useState(null);
  const [copiedId, setCopiedId] = useState(null);
  const copiedTimer = useRef(null);
  useEffect(() => () => clearTimeout(copiedTimer.current), []);
  const [shownIds, setShownIds] = useState([]); // keys shown in full; every key starts hidden
  /* Key values live only here, in memory, fetched one key at a time on Show or Copy. Hiding a key forgets its value,
     and Copy keeps nothing. A new key arrives with its value. */
  /* A key just added scrolls into view, smoothly unless the visitor asks for reduced motion. */
  useEffect(() => {
    if (!freshKeyId) {
      return;
    }
    // After the page's own scroll to the top when the home screen opens, which runs later in the same commit.
    const timer = setTimeout(() => {
      const row = document.querySelector('.devE-keyRowT.is-new');
      if (row && row.scrollIntoView) {
        const still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        row.scrollIntoView({ block: 'center', behavior: still ? 'auto' : 'smooth' });
      }
    }, 0);
    return () => clearTimeout(timer);
  }, [freshKeyId]);
  const [keyValues, setKeyValues] = useState(() =>
    freshKeyValue && freshKeyId ? { [freshKeyId]: freshKeyValue } : {}
  );
  const valueOf = (id, keep) =>
    keyValues[id]
      ? Promise.resolve(keyValues[id])
      : run(revealKey(id), { quiet: true, keepState: true }).then((v) => {
          if (keep) {
            setKeyValues((m) => ({ ...m, [id]: v }));
          }
          return v;
        });
  const toggleShown = (id, fromClick) => {
    if (fromClick && !shownIds.includes(id)) {
      DeveloperAnalytics.clicked('show_key', { itemType: 'key', itemId: id });
    }
    if (shownIds.includes(id)) {
      setShownIds((ids) => ids.filter((x) => x !== id));
      setKeyValues((m) => {
        const next = { ...m };
        delete next[id];
        return next;
      });
      return;
    }
    // No error copy if the fetch fails: the key just stays hidden.
    valueOf(id, true).then(
      () => setShownIds((ids) => (ids.includes(id) ? ids : [...ids, id])),
      () => {}
    );
  };
  const profile = state.profile || {};
  const emails = [accountEmail(), profile.additionalEmail].filter(Boolean);
  const canCreate = accountVerified(state);
  const maxProjects = state.maxProjects || 10;
  const atProjectLimit = state.projects.length >= maxProjects;
  /* At the limit: a tooltip on New project on desktop, a line under the header row on phones, which have no
     tooltips. The confirm-your-email reason shows the same way. */
  const projectLimitText = sK('developer.home.project_limit_reached.tooltip', {
    max_projects: maxProjects,
    developers_sefaria_org_link: (
      <a className="devE-inlineLink" href={'mailto:' + vK('developer.common.developers_email.address')}>
        {vK('developer.home.project_limit_reached.developers_sefaria_org_link')}
      </a>
    ),
  });
  const keyLimitText = tK('developer.home.key_limit_reached.tooltip', { max_keys: state.maxKeysPerProject || 5 });
  const removeKey = (apiKey) =>
    run(DeveloperAnalytics.track(deleteKey(apiKey.id), 'key_deleted', { itemType: 'key', itemId: apiKey.id })).then(
      () => {
        /* No confirmation message: the row disappearing is the confirmation. */
        setConfirmDel(null);
      },
      () => {}
    );
  return (
    <div className="devE-home">
      {/* Always in the page, so the message is announced when it arrives. */}
      <div className={connectedMessage ? 'devPocSuccess' : 'sr-only'} role="status">
        {connectedMessage ? <p>{connectedMessage}</p> : null}
      </div>
      {notice ? (
        <div className="devE-toast devE-toastWarn" role="alert">
          <img className="devE-toastIcon" src="/static/icons/info-error.svg" alt="" aria-hidden="true" />
          <span className="devE-toastText">{notice}</span>
          <button type="button" className="devE-textBtn" onClick={() => setNotice('')}>
            {tK('developer.home.dismiss.button')}
          </button>
        </div>
      ) : null}
      {confirmDel ? (
        <EDeleteKeyDialog
          apiKey={confirmDel}
          onDelete={() => removeKey(confirmDel)}
          onCancel={() => {
            DeveloperAnalytics.clicked('cancel_delete_key', { itemType: 'key', itemId: confirmDel.id });
            setConfirmDel(null);
          }}
        />
      ) : null}
      {needSite ? (
        <ELimitKeyDialog
          project={needSite.project}
          apiKey={needSite.apiKey}
          run={run}
          onCancel={() => {
            // The same dialog opens from the limit switch (a key) and from Add website (a project).
            if (needSite.apiKey) {
              DeveloperAnalytics.clicked('cancel_limit_key', { itemType: 'key', itemId: needSite.apiKey.id });
            } else {
              DeveloperAnalytics.clicked('cancel_add_website', { itemType: 'project', itemId: needSite.project.id });
            }
            setNeedSite(null);
          }}
          onDone={() => setNeedSite(null)}
        />
      ) : null}{' '}
      {/* no message: the switch turning on says it */}
      {!canCreate ? <EReconfirmBanner sentAt={state.confirmationSentAt} run={run} /> : null}
      {/* The profile as a card: ProfilePic, name over email(s), and Edit profile, which opens the About you step. */}
      <div className="devE-note devE-profileCard">
        <ProfilePic url={Sefaria.profile_pic_url} name={accountName() || profile.developerName} len={32} />
        <span className="devE-profileWho">
          <span className="devE-profileName" dir="auto">
            {accountName() || profile.developerName}
          </span>
          <span className="devE-profileEmail">
            {emails.map((e, i) => (
              <React.Fragment key={e}>
                {i ? ', ' : null}
                <bdi dir="ltr">{e}</bdi>
              </React.Fragment>
            ))}
          </span>
        </span>
        <button
          type="button"
          className="devE-quiet"
          data-agent-action="edit-profile"
          onClick={() => open({ screen: 'profile' })}
        >
          <EPencilIcon />
          {/* On phones only the pencil shows; the words stay for screen readers (s2.css). */}
          <span className="devE-profileEditLabel">{tK('developer.home.edit_profile.button')}</span>
        </button>
      </div>
      <div className="devE-sectionHead">
        <div>
          <h2 className="devE-h">{tK('developer.common.projects_and_keys.header')}</h2>
        </div>
        {state.projects.length ? (
          /* At the project limit the button stays, aria-disabled rather than disabled, so it can still be hovered
             and focused to read its tooltip. */
          <ETipWrap>
            <button
              type="button"
              className="devE-pill"
              data-agent-action="new-project"
              aria-disabled={atProjectLimit || !canCreate ? 'true' : null}
              aria-describedby={atProjectLimit || !canCreate ? 'devEProjLimitTip' : null}
              onClick={() => {
                if (!atProjectLimit && canCreate) {
                  open({ screen: 'newproj' });
                }
              }}
            >
              <EPlusIcon />
              {tK('developer.home.new_project.button')}
            </button>
            {!canCreate && !isPhone ? (
              <span className="devPocPopover devE-tip" id="devEProjLimitTip" role="tooltip">
                {E_CONFIRM_TIP()}
              </span>
            ) : atProjectLimit && !isPhone ? (
              <span className="devPocPopover devE-tip" id="devEProjLimitTip" role="tooltip">
                {/* The address is a link, so the tip stays open while the pointer is on it (s2.css). */}
                {projectLimitText}
              </span>
            ) : null}
          </ETipWrap>
        ) : null}
      </div>
      {/* Phones have no tooltips: why New project is off shows as a line under the header row instead. */}
      {isPhone && state.projects.length > 0 && (!canCreate || atProjectLimit) ? (
        <p className="devE-limitNote" id="devEProjLimitTip">
          {!canCreate ? E_CONFIRM_TIP() : projectLimitText}
        </p>
      ) : null}
      {/* No projects yet: the key table's columns, with its body asking for the first project. */}
      {!state.projects.length ? (
        <div className="devE-board">
          <table className="devE-table">
            <EKeyColumns id="empty" />
            <tbody>
              <tr className="devE-emptyTableRow">
                <td colSpan={5}>
                  <div className="devE-emptyState">
                    <h3>{tK('developer.home.empty.header')}</h3>
                    <p>{tK('developer.home.empty.body')}</p>
                    <ETipWrap>
                      <button
                        type="button"
                        className="devE-pill"
                        data-agent-action="new-project"
                        aria-disabled={!canCreate ? 'true' : null}
                        aria-describedby={!canCreate ? 'devEFirstProjTip' : null}
                        onClick={() => {
                          if (canCreate) {
                            open({ screen: 'firstkey' });
                          }
                        }}
                      >
                        {tK('developer.home.empty.create_project.button')}
                      </button>
                      {!canCreate && !isPhone ? (
                        <span className="devPocPopover devE-tip" id="devEFirstProjTip" role="tooltip">
                          {E_CONFIRM_TIP()}
                        </span>
                      ) : null}
                    </ETipWrap>
                    {!canCreate && isPhone ? (
                      <p className="devE-btnNote" id="devEFirstProjTip">
                        {E_CONFIRM_TIP()}
                      </p>
                    ) : null}
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      ) : null}
      {/* Each project: its details and actions, then a table of only its keys. */}
      <div className="devE-projects">
        {state.projects.map((project, index) => {
          const host = websiteHost(project.websiteUrl);
          const atLimit = project.keys.length >= (state.maxKeysPerProject || 5);
          const usage = eTestUsageOf(project, index, usageTest.choice);
          const showUsage = eShowUsage(project, usage);
          return (
            <section
              key={project.id}
              className={'devE-project' + (project.id === freshProjectId ? ' is-new' : '')}
              aria-labelledby={'devEProj-' + project.id}
              ref={
                project.id === freshProjectId
                  ? (el) => {
                      if (el && !el.dataset.shown) {
                        el.dataset.shown = '1';
                        el.scrollIntoView({ block: 'center', behavior: 'smooth' });
                      }
                    }
                  : null
              }
            >
              <div className="devE-projHead">
                <div className="devE-projInfo">
                  <h3 className="devE-projName" id={'devEProj-' + project.id}>
                    <bdi dir="auto">{project.name}</bdi>
                    {project.organization ? (
                      <span className="devE-org">
                        {' '}
                        · <bdi dir="auto">{project.organization}</bdi>
                      </span>
                    ) : null}
                    {showUsage ? <EUsageChip usage={usage} /> : null}
                  </h3>
                  {project.description ? (
                    /* The paragraph follows the interface's direction; bdi keeps a Hebrew description's punctuation
                       at its end. */
                    <span className="devE-desc">
                      <bdi dir={eTextDir(project.description)}>{project.description}</bdi>
                    </span>
                  ) : null}
                  {/* Phones: the website shows under the description; the project's other actions are in the ⋮
                      menu. */}
                  {/* Always rendered and hidden by CSS on desktop, so Add key doesn't jump when the phone layout
                      applies after load. */}
                  {host ? (
                    <a
                      className="devE-siteLink devE-phoneOnly"
                      href={project.websiteUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      aria-label={vK('developer.home.project.website_link.aria', { host })}
                    >
                      <bdi dir="ltr">{host}</bdi>
                      <ExternalIcon />
                    </a>
                  ) : null}
                  {/* Phones hide the chips row, so "Submitted for review" also shows here. */}
                  {project.visibility === 'public' ? (
                    <span className="devE-chipDone devE-phoneOnly devE-phoneStatus">
                      <ECheckIcon />
                      {tK('developer.home.project_menu.submitted.note')}
                    </span>
                  ) : null}
                </div>
                {isPhone ? (
                  <div className="devE-projMenuWrap devE-phoneOnly">
                    <DropdownMenu
                      positioningClass="devE-projMenu"
                      onOpen={() => setMenuOpenLater(project.id)}
                      onClose={() => setMenuOpenLater((id) => (id === project.id ? null : id))}
                      buttonComponent={
                        <button
                          type="button"
                          className="devE-ico devE-projMenuBtn"
                          aria-label={vK('developer.home.project_menu.open.aria', { project_name: project.name })}
                          aria-expanded={menuOpenId === project.id}
                          aria-controls={'devEProjMenu-' + project.id}
                        >
                          <EKebabIcon />
                        </button>
                      }
                    >
                      <div className="devE-projMenuList" id={'devEProjMenu-' + project.id}>
                        <DropdownMenuItemWithCallback
                          onClick={() => open({ screen: 'editproj', projectId: project.id })}
                        >
                          <span className="devE-projMenuItem">
                            <EPencilIcon />
                            {tK('developer.home.project.edit_details.button')}
                          </span>
                        </DropdownMenuItemWithCallback>
                        {host ? null : (
                          <DropdownMenuItemWithCallback
                            onClick={() => {
                              DeveloperAnalytics.clicked('add_website', {
                                elementType: 'menu_item',
                                itemType: 'project',
                                itemId: project.id,
                              });
                              setNeedSite({ project });
                            }}
                          >
                            <span className="devE-projMenuItem">
                              <EPlusIcon />
                              {tK('developer.home.project_menu.add_website.button')}
                            </span>
                          </DropdownMenuItemWithCallback>
                        )}
                        {project.visibility === 'public' ? (
                          <div className="interfaceLinks-option int-bi dropdownItem devE-projMenuDone">
                            <span className="devE-projMenuItem">
                              <ECheckIcon />
                              {tK('developer.home.project_menu.submitted.note')}
                            </span>
                          </div>
                        ) : canCreate ? (
                          <DropdownMenuItemWithCallback
                            onClick={() => {
                              DeveloperAnalytics.clicked('publish_project', {
                                elementType: 'menu_item',
                                itemType: 'project',
                                itemId: project.id,
                              });
                              open({ screen: 'share', projectId: project.id });
                            }}
                          >
                            <span className="devE-projMenuItem">
                              <EPublishIcon />
                              {tK('developer.home.project_menu.publish.button')}
                            </span>
                          </DropdownMenuItemWithCallback>
                        ) : (
                          /* Off while the email needs confirming. The menu is phones only, which have no tooltips,
                             so the reason is a line under the item. */
                          <div className="interfaceLinks-option int-bi dropdownItem devE-projMenuOff">
                            <span
                              className="devE-projMenuItem"
                              aria-disabled="true"
                              aria-describedby={'devEPubMenuTip-' + project.id}
                            >
                              <EPublishIcon />
                              {tK('developer.home.project_menu.publish.button')}
                            </span>
                            <span className="devE-projMenuNote" id={'devEPubMenuTip-' + project.id}>
                              {E_CONFIRM_PUBLISH_TIP()}
                            </span>
                          </div>
                        )}
                      </div>
                    </DropdownMenu>
                  </div>
                ) : null}
                <div className="devE-projSide">
                  <div className="devE-actions">
                    <button
                      type="button"
                      className="devE-quiet"
                      data-agent-action="edit-project"
                      onClick={() => open({ screen: 'editproj', projectId: project.id })}
                    >
                      <EPencilIcon />
                      {tK('developer.home.project.edit_details.button')}
                    </button>
                    <ETipWrap>
                      {/* Disabled at the key limit or while the email needs confirming, with a tooltip saying
                          which. aria-disabled so it can be hovered and focused. */}
                      <button
                        type="button"
                        className="devE-pill"
                        data-agent-action="new-key"
                        aria-disabled={!canCreate || atLimit ? 'true' : null}
                        aria-describedby={!canCreate || atLimit ? 'devEKeyTip-' + project.id : null}
                        onClick={() => {
                          if (canCreate && !atLimit) {
                            open({ screen: 'newkey', projectId: project.id });
                          }
                        }}
                      >
                        <EPlusIcon />
                        {tK('developer.home.project.add_key.button')}
                      </button>
                      {(!canCreate || atLimit) && !isPhone ? (
                        <span className="devPocPopover devE-tip" id={'devEKeyTip-' + project.id} role="tooltip">
                          {!canCreate ? E_CONFIRM_TIP() : keyLimitText}
                        </span>
                      ) : null}
                    </ETipWrap>
                    {/* Phones have no tooltips: the reason shows as a line under the button. */}
                    {(!canCreate || atLimit) && isPhone ? (
                      <p className="devE-btnNote" id={'devEKeyTip-' + project.id}>
                        {!canCreate ? E_CONFIRM_TIP() : keyLimitText}
                      </p>
                    ) : null}
                  </div>
                </div>
                {/* Website and Share chips on the left, the usage line on the right, in one row. */}
                <div className="devE-projExtras">
                  {/* The project's two optional extras, as chips: a button until done, then a quiet fact. */}
                  <span className="devE-chips">
                    {/* Once added, the website is a link to the site, styled as a link rather than another button. */}
                    {host ? (
                      <a
                        className="devE-siteLink"
                        href={project.websiteUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        aria-label={vK('developer.home.project.website_link.aria', { host })}
                      >
                        <bdi dir="ltr">{host}</bdi>
                        <ExternalIcon />
                      </a>
                    ) : (
                      <button
                        type="button"
                        className="devE-chip"
                        data-agent-action="add-website"
                        onClick={() => {
                          DeveloperAnalytics.clicked('add_website', { itemType: 'project', itemId: project.id });
                          setNeedSite({ project });
                        }}
                      >
                        <EPlusIcon />
                        {tK('developer.home.project_menu.add_website.button')}
                      </button>
                    )}
                    {project.visibility === 'public' ? (
                      <span className="devE-chip devE-chipDone">
                        <ECheckIcon />
                        {tK('developer.home.project_menu.submitted.note')}
                      </span>
                    ) : (
                      <ETipWrap>
                        {/* Off while the email needs confirming. The chips show on wider screens only; on phones
                            the ⋮ menu item carries the note. */}
                        <button
                          type="button"
                          className="devE-chip"
                          data-agent-action="publish-project"
                          aria-disabled={!canCreate ? 'true' : null}
                          aria-describedby={!canCreate && !isPhone ? 'devEPubTip-' + project.id : null}
                          onClick={() => {
                            if (!canCreate) {
                              return;
                            }
                            DeveloperAnalytics.clicked('publish_project', { itemType: 'project', itemId: project.id });
                            open({ screen: 'share', projectId: project.id });
                          }}
                        >
                          <EPublishIcon />
                          {tK('developer.home.project_menu.publish.button')}
                        </button>
                        {!canCreate && !isPhone ? (
                          <span className="devPocPopover devE-tip" id={'devEPubTip-' + project.id} role="tooltip">
                            {E_CONFIRM_PUBLISH_TIP()}
                          </span>
                        ) : null}
                      </ETipWrap>
                    )}
                  </span>
                  {showUsage ? <EUsage usage={usage} project={project} /> : null}
                </div>
              </div>
              {/* A project with no keys shows only its header, no empty table. */}
              {project.keys.length ? (
                <div className="devE-board">
                  <table className="devE-table" aria-labelledby={'devEProj-' + project.id}>
                    <EKeyColumns id={project.id} />
                    <tbody>
                      {project.keys.map((apiKey) => (
                        <tr key={apiKey.id} className={'devE-keyRowT' + (apiKey.id === freshKeyId ? ' is-new' : '')}>
                          <td data-l={vK('developer.home.keys_table.name.label')}>
                            <EKeyName name={apiKey.label} />
                            {/* Narrow desktop tables fold the Created column into this caption (s2.css). */}
                            <span className="devE-keyDateSub" aria-hidden="true">
                              {<React.Fragment>{tK('developer.home.keys_table.created.label')} </React.Fragment>}
                              <span className="devE-nowrap">{formatDate(apiKey.created)}</span>
                            </span>
                          </td>
                          <td data-l={vK('developer.home.keys_table.key.label')}>
                            <span
                              className={
                                'devE-keyCell' +
                                (shownIds.includes(apiKey.id) && keyValues[apiKey.id] ? ' is-shown' : '')
                              }
                            >
                              {/* Hotjar and VWO keep a shown key out of their recordings if loaded before the page
                                  was opened in the app. */}
                              <code className="devE-keyText nls_protected" dir="ltr" data-hj-suppress="">
                                {shownIds.includes(apiKey.id) && keyValues[apiKey.id]
                                  ? keyValues[apiKey.id]
                                  : apiKey.prefix + '••••'}
                              </code>
                              {/* Show or hide the whole key: the eye from the sign-in password field. */}
                              {/* The label names the action and the key and changes with the state, so the button
                                  has no aria-pressed. */}
                              <button
                                type="button"
                                className="devE-ico"
                                data-agent-action="show-key"
                                aria-label={
                                  shownIds.includes(apiKey.id)
                                    ? vK('developer.home.key.hide.aria', { key_name: apiKey.label })
                                    : vK('developer.home.key.show.aria', { key_name: apiKey.label })
                                }
                                onClick={() => toggleShown(apiKey.id, true)}
                              >
                                <span
                                  className={'devE-eye' + (shownIds.includes(apiKey.id) ? ' is-off' : '')}
                                  aria-hidden="true"
                                />
                              </button>
                              <button
                                type="button"
                                className={'devE-ico' + (copiedId === apiKey.id ? ' is-copied' : '')}
                                data-agent-action="copy-key"
                                aria-label={vK('developer.home.key.copy.aria', { key_name: apiKey.label })}
                                onClick={() => {
                                  DeveloperAnalytics.clicked('copy_key', { itemType: 'key', itemId: apiKey.id });
                                  /* A key already shown is copied inside the tap (needed on http); otherwise it's
                                     fetched first. */
                                  (keyValues[apiKey.id]
                                    ? (fn, done, failed) => eCopy(keyValues[apiKey.id], done, failed)
                                    : eCopyFetched)(
                                    () => valueOf(apiKey.id),
                                    () => {
                                      setCopiedId(apiKey.id);
                                      // The copy-check icon stays 8 seconds; a new copy restarts it.
                                      clearTimeout(copiedTimer.current);
                                      copiedTimer.current = setTimeout(() => setCopiedId(null), 8000);
                                    },
                                    /* The browser refused: show the key, so it can be copied by hand. */
                                    () => {
                                      if (!shownIds.includes(apiKey.id)) {
                                        toggleShown(apiKey.id);
                                      }
                                    }
                                  );
                                }}
                              >
                                {copiedId === apiKey.id ? <ECopyCheckIcon /> : <ECopyIcon />}
                              </button>
                              <span className="devE-keyCopied sr-only" aria-live="polite">
                                {copiedId === apiKey.id ? tK('developer.home.key.copied.aria') : null}
                              </span>
                            </span>
                          </td>
                          <td data-l={vK('developer.home.keys_table.created.label')}>{formatDate(apiKey.created)}</td>
                          <td data-l={vK('developer.home.keys_table.restrict.label')}>
                            {/* Without a website the switch stays off; turning it on asks for the website first. */}
                            <span className="devE-tog">
                              <span className="sr-only" id={'devERes-' + apiKey.id + '-label'}>
                                {/* One label with or without a website. */}
                                {vK('developer.home.key.restrict.aria', { key_name: apiKey.label })}
                              </span>
                              <ToggleSwitch
                                name={'devERes-' + apiKey.id}
                                isChecked={!!host && !!apiKey.restrictToWebsite}
                                onChange={(e) =>
                                  host
                                    ? run(
                                        DeveloperAnalytics.track(
                                          setKeyRestriction(apiKey.id, e.target.checked),
                                          e.target.checked ? 'key_restricted' : 'key_unrestricted',
                                          { itemType: 'key', itemId: apiKey.id }
                                        )
                                      ).catch(() => {})
                                    : (DeveloperAnalytics.clicked('limit_key', {
                                        elementType: 'switch',
                                        itemType: 'key',
                                        itemId: apiKey.id,
                                      }),
                                      setNeedSite({ project, apiKey }))
                                }
                              />
                            </span>
                            {/* Phone cards have no column header, so Learn more sits under "Restrict to website".
                                Hidden at desktop widths (s2.css). */}
                            <a
                              className="devE-inlineLink devE-limitLearn"
                              href={vK('developer.common.site_security_learn_more.url')}
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              {tK('developer.home.key.restrict_learn_more.link')}
                            </a>
                          </td>
                          <td className="devE-end">
                            <button
                              type="button"
                              className="devE-ico devE-icoDanger"
                              data-agent-action="delete-key"
                              aria-label={vK('developer.home.key.delete.aria', { key_name: apiKey.label })}
                              aria-haspopup="dialog"
                              onClick={() => {
                                DeveloperAnalytics.clicked('delete_key', { itemType: 'key', itemId: apiKey.id });
                                setConfirmDel(apiKey);
                              }}
                            >
                              <ETrashIcon />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </section>
          );
        })}
      </div>
      {usageTest.testHost ? <EUsageTestPanel choice={usageTest.choice} onChoose={usageTest.choose} /> : null}
    </div>
  );
};

/* Developer Settings: picks the step or screen from the server state and where this visit is in the flow. */
/* The settings page scrolls inside its own panel, not the window. */
/* Kept outside the component: going back can remount Developer Settings (the reader app handles Back too). */
const eHomeReturn = { opener: null, pending: false };

const eScrollTop = () => {
  if (typeof document === 'undefined') {
    return;
  }
  const scroller = document.querySelector('.settingsPage .content');
  if (scroller) {
    scroller.scrollTop = 0;
  }
  window.scrollTo(0, 0);
};

/* The account email changed or lost confirmation after setup: everything keeps working, and only creating projects
   and keys waits. The whole confirmation happens in this banner. */

const EReconfirmBanner = ({ sentAt, run }) => {
  const [sentHere, setSentHere] = useState(false);
  const [wait, setWait] = useState(0);
  const [error, setError] = useState('');
  const [announcer, announce] = useAnnounce();
  const sayReconfirmSent = () => announce(vK('developer.banners.reconfirm.sent.body', { email: accountEmail() }));
  useEffect(() => {
    if (!wait) {
      return;
    }
    const t = setTimeout(() => setWait((w) => Math.max(0, w - 1)), 1000);
    return () => clearTimeout(t);
  }, [wait]);
  const send = () =>
    run(
      DeveloperAnalytics.track(
        sendConfirmation(),
        sentHere || eLinkLive(sentAt) ? 'confirmation_resent' : 'confirmation_sent'
      ),
      { quiet: true }
    ).then(
      () => {
        setError('');
        setSentHere(true);
        setWait(60);
        sayReconfirmSent();
      },
      (err) => {
        if (sentAt && !/today/.test(err.message || '')) {
          setError('');
          setSentHere(true);
          setWait(60);
          sayReconfirmSent();
        } else {
          setError(eMessage(err));
        }
      }
    );
  const email = (
    <bdi dir="ltr" className="devE-noWrap">
      <strong>{accountEmail()}</strong>
    </bdi>
  );
  /* A link older than 3 days has expired, so the banner asks for a new one. */
  const sent = sentHere || eLinkLive(sentAt);
  return (
    /* The design system's AnnouncementBanner, Warning variant, without its close button: it goes away only once the
       email is confirmed. */
    <div className="devE-banner" role="region" aria-label={vK('developer.banners.reconfirm.region.aria')}>
      <div className="devE-bannerContent">
        <span className="devE-bannerIcon" aria-hidden="true">
          <EMailIcon />
        </span>
        {/* Announced from a separate line: the countdown below would otherwise be read every second. */}
        {announcer}
        <div className="devE-bannerText">
          {sent ? (
            <React.Fragment>
              <p className="devE-bannerTitle">{tK('developer.common.check_email.header')}</p>
              <p>{sK('developer.banners.reconfirm.sent.body', { email })}</p>
              <p>
                {tK('developer.common.no_email.note')}{' '}
                <button
                  type="button"
                  className="devE-inlineLink devE-linkBtn devE-resendLink"
                  data-agent-action="resend-confirmation"
                  disabled={!!wait}
                  onClick={send}
                >
                  {wait ? vK('developer.common.resend_wait.button', { wait }) : tK('developer.common.resend.button')}
                </button>
              </p>
            </React.Fragment>
          ) : (
            <React.Fragment>
              <p className="devE-bannerTitle">{tK('developer.banners.reconfirm.header')}</p>
              <p>{tK('developer.banners.reconfirm.body')}</p>
            </React.Fragment>
          )}
          {error ? (
            <p className="devE-errorText" role="alert">
              {error}
            </p>
          ) : null}
        </div>
      </div>
      {sent ? null : (
        <div className="devE-bannerActions">
          <button type="button" className="devE-pill" data-agent-action="send-confirmation" onClick={send}>
            {tK('developer.common.send_confirmation.button')}
          </button>
        </div>
      )}
    </div>
  );
};

/* Kept outside the component: a re-mount must still show "Check your email" for a link just sent. After a reload,
   the server's sent time does that. */
let eSentThisVisit = false;
/* ?continue is applied after the first render, not in it: the server can't see the query, so a first render on About
   you wouldn't match the server's markup. */
let eStarted = false;
let eContinuePending = E_CONTINUE;
/* The step a reload or a return to the page left off on, read before the reader app replaces the history entry. */
let eReloadedStep = (() => {
  try {
    const st = typeof window !== 'undefined' && window.history.state;
    return st && typeof st.devIdx === 'number' ? st : null;
  } catch (e) {
    return null;
  }
})();

const DeveloperE = ({ state, developerOn, run, notice, setNotice, connectedMessage, homeSignal, flowId }) => {
  const [view, setViewRaw] = useState(null); // {screen, projectId, keyId, inSetup}
  const isPhoneE = useEIsPhone();
  const setView = setViewRaw;
  const [freshKeyId, setFreshKeyId] = useState(null);
  const [freshKeyValue, setFreshKeyValue] = useState(null); // a new key's value, from its creation answer only
  /* A project made during this visit is briefly highlighted on the projects page, in place of a "saved" message. */
  const [freshProjectId, setFreshProjectId] = useState(null);
  const [sent, setSent] = useState(false);
  /* A link sent during this visit shows "Check your email" at once, before the state's sent time arrives. */
  const [sentThisVisit, setSentThisVisitState] = useState(eSentThisVisit);
  const setSentThisVisit = (v) => {
    eSentThisVisit = v;
    setSentThisVisitState(v);
  };
  const [resendWait, setResendWait] = useState(0);
  const [sendError, setSendError] = useState('');
  const [announcer, announce] = useAnnounce();
  useEffect(() => {
    if (!resendWait) {
      return;
    }
    const t = setTimeout(() => setResendWait((w) => Math.max(0, w - 1)), 1000);
    return () => clearTimeout(t);
  }, [resendWait]);
  /* Kept outside the component, like the sent flag: confirming the email re-mounts it, and setup should carry on to
     About you. */
  const [started, setStartedState] = useState(eStarted);
  const setStarted = (v) => {
    eStarted = v;
    if (!v) {
      eClearSetupDrafts();
    }
    setStartedState(v);
  };

  /* Every full-screen step adds a history entry, so Back steps through Developer Settings like the steps' own back
     links. The loader, a sent form's result and a failed key's retry replace their entry, and going home goes back
     to the home entry, so Back from home leaves the page. */
  const hist = useRef({ idx: 0, keys: [], popped: false, goingHome: false });
  const live = useRef({ view, started });
  live.current = { view, started };
  const histKey = (v, st) => JSON.stringify([v ? { ...v, keyFailure: undefined, keyLabel: undefined } : null, !!st]);
  const writeHistory = (method, idx, v, st) => {
    try {
      window.history[method](
        {
          ...(window.history.state || {}),
          devIdx: idx,
          devView: v,
          devStarted: !!st,
          /* The entries below this one, so after a reload going home can still find the home or welcome entry. */
          devKeys: hist.current.keys.slice(0, idx),
        },
        '',
        window.location.href
      );
    } catch (e) {
      /* history unavailable (some embedded views): steps still work, Back just leaves the page */
    }
  };
  useEffect(() => {
    const back = eReloadedStep;
    eReloadedStep = null;
    if (back && !(back.devView && back.devView.screen === 'wait')) {
      const restoredView = back.devView || null;
      const restoredStarted = !!back.devStarted;
      hist.current.idx = back.devIdx;
      hist.current.keys = (Array.isArray(back.devKeys) ? back.devKeys : []).slice(0, back.devIdx);
      hist.current.keys[back.devIdx] = histKey(restoredView, restoredStarted);
      writeHistory('replaceState', back.devIdx, restoredView, restoredStarted);
      hist.current.popped = histKey(restoredView, restoredStarted) !== histKey(view, started);
      setViewRaw(restoredView);
      setStarted(restoredStarted);
    } else if (eContinuePending) {
      /* From the email-confirmed page: setup picks up at About you, in this same history entry. */
      hist.current.keys = [histKey(view, true)];
      writeHistory('replaceState', 0, view, true);
      hist.current.popped = true;
      setStarted(true);
    } else {
      hist.current.keys = [histKey(view, started)];
      writeHistory('replaceState', 0, view, started);
    }
    eContinuePending = false;
    const onPop = (e) => {
      const st = e.state || {};
      if (typeof st.devIdx !== 'number') {
        return; // an entry from before Developer Settings: the page is leaving
      }
      const h = hist.current;
      if (h.goingHome) {
        h.goingHome = false;
      }
      h.idx = st.devIdx;
      const nextView = st.devView || null;
      const nextStarted = !!st.devStarted;
      if (histKey(nextView, nextStarted) !== histKey(live.current.view, live.current.started)) {
        h.popped = true;
      }
      h.keys[h.idx] = histKey(nextView, nextStarted);
      unstable_batchedUpdates(() => {
        setViewRaw(nextView);
        setStarted(nextStarted);
      });
      eScrollTop();
    };
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);
  useEffect(() => {
    const h = hist.current;
    const key = histKey(view, started);
    if (h.popped) {
      h.popped = false;
      return;
    }
    if (h.keys[h.idx] === key) {
      return;
    }
    if (!view) {
      /* Get started adds an entry, so Back from the first step returns to the welcome screen. */
      if (started && h.keys[h.idx] === histKey(null, false)) {
        h.idx += 1;
        h.keys = h.keys.slice(0, h.idx).concat(key);
        writeHistory('pushState', h.idx, view, started);
        return;
      }
      /* Home: back to the first home or welcome entry below, if there is one, so Back from home then leaves. */
      const j = h.keys.findIndex((k, i) => i < h.idx && k && JSON.parse(k)[0] === null);
      if (j >= 0) {
        h.goingHome = true;
        const steps = j - h.idx;
        h.idx = j;
        window.history.go(steps);
        return;
      }
      h.keys[h.idx] = key;
      writeHistory('replaceState', h.idx, view, started);
      return;
    }
    const prev = h.keys[h.idx] ? JSON.parse(h.keys[h.idx])[0] : null;
    const replace =
      view.screen === 'wait' ||
      view.screen === 'submitted' ||
      (prev && prev.screen === 'wait') ||
      (prev && prev.screen === 'share' && view.screen === 'share');
    /* Once a project is created, Back must not reopen the empty form that created it: from the table the form's
       entry gives way to the key step, and in setup it becomes the step that edits the new project. */
    const created = prev && view.projectId && !prev.projectId;
    if (replace || (created && (prev.screen === 'newproj' || prev.screen === 'firstkey'))) {
      h.keys[h.idx] = key;
      writeHistory('replaceState', h.idx, view, started);
      return;
    }
    if (created && prev.screen === 'setupProject') {
      const edit = {
        screen: 'setupProjectEdit',
        projectId: view.projectId,
        inSetup: true,
        withConfirm: prev.withConfirm,
      };
      h.keys[h.idx] = histKey(edit, started);
      writeHistory('replaceState', h.idx, edit, started);
    }
    h.idx += 1;
    h.keys = h.keys.slice(0, h.idx).concat(key);
    writeHistory('pushState', h.idx, view, started);
  }, [view, started]);
  useEffect(() => {
    if (!homeSignal) {
      return;
    }
    setView(null);
    setStarted(false);
    /* The tab switch added its own history entry: that entry is Developer Settings' home step. */
    hist.current = { idx: 0, keys: [histKey(null, false)], popped: false, goingHome: false };
    writeHistory('replaceState', 0, null, false);
  }, [homeSignal]);
  /* Back on the main page after a step, focus returns to the control that opened it, else that project's menu
     button, else New project (WCAG 2.4.3). */
  useEffect(() => {
    const remember = (e) => {
      if (live.current.view) {
        return;
      }
      const el = e.target && e.target.closest && e.target.closest('.devPocPage button, .devPocPage a');
      if (!el) {
        return;
      }
      const card = el.closest('.devE-project');
      const action = el.getAttribute('data-agent-action');
      eHomeReturn.opener = {
        card: card ? card.getAttribute('aria-labelledby') : null,
        own: action ? '[data-agent-action="' + action + '"]' : null,
      };
    };
    document.addEventListener('focusin', remember);
    document.addEventListener('pointerdown', remember, true);
    return () => {
      document.removeEventListener('focusin', remember);
      document.removeEventListener('pointerdown', remember, true);
    };
  }, []);
  useEffect(() => {
    if (view) {
      eHomeReturn.pending = true;
      return;
    }
    if (!eHomeReturn.pending) {
      return;
    }
    eHomeReturn.pending = false;
    const opener = eHomeReturn.opener;
    const restore = () => {
      const page = document.querySelector('.devPocPage');
      if (!page) {
        return;
      }
      /* Just created a key or project: focus goes to it (its own scroll into view already runs). */
      const fresh = page.querySelector('.devE-keyRowT.is-new button, .devE-project.is-new .devE-projMenuBtn');
      if (fresh) {
        fresh.focus({ preventScroll: true });
        return;
      }
      const card = opener && opener.card ? page.querySelector('[aria-labelledby="' + opener.card + '"]') : null;
      const target =
        (card && opener.own && card.querySelector(opener.own)) ||
        (card && card.querySelector('.devE-projMenuBtn, button')) ||
        (!card && opener && opener.own && page.querySelector(opener.own)) ||
        page.querySelector('[data-agent-action="new-project"]');
      if (target) {
        target.focus();
      }
    };
    /* Again a moment later if focus was lost: the reader app can re-render the page after Back. */
    window.requestAnimationFrame(restore);
    window.setTimeout(() => {
      if (!document.activeElement || document.activeElement === document.body) {
        restore();
      }
    }, 300);
  }, [view]);
  const [cancelled, setCancelled] = useState(false);
  /* The Developer Settings tab always leads to the home, or to the welcome screen while About you isn't saved yet.
     Unsaved answers are dropped. */

  const mounted = useRef(true);
  useEffect(
    () => () => {
      mounted.current = false;
    },
    []
  );
  /* The Powered by page's own link: /settings/developer?share. With a profile it opens the page with a project
     picker; before that, setup runs first and ends on this page. Logged out, the login page sends people back to
     this link. */
  useEffect(() => {
    if (E_SHARE_LINK && developerOn && state.profile) {
      setView({ screen: 'share', fromLink: true });
    }
  }, []);
  const verified = accountVerified(state);
  const needConfirm = !developerOn && !verified;
  /* Email sign-ups keep "Confirm your email" as step 1 after confirming, so About you reads "Step 2 of 4". Google
     and Apple sign-ups skip it. */
  const confirmStep = !!(needConfirm || (view && view.withConfirm) || !state.ssoConnected);
  const stepLabels = [
    ...(confirmStep ? [eBi('developer.setup_progress.confirm_email.label')] : []),
    eBi('developer.setup_progress.about_you.label'),
    eBi('developer.setup_progress.project.label'),
    E_SHARE_LINK
      ? eBi('developer.setup_progress.share_project.label')
      : eBi('developer.setup_progress.create_key.label'),
  ];
  const dotsOf = stepLabels.length;
  const dots = (step) => ({ at: step + (confirmStep ? 1 : 0), of: dotsOf, labels: stepLabels });
  /* Analytics (developerSettingsAnalytics.js). `back` and `skip` wrap a step's handlers; `advance` goes in a save's
     promise chain before the next screen opens, so step_completed always comes before the next step_started. */
  const back =
    (fn) =>
    (...args) => {
      DeveloperAnalytics.clicked('back');
      return fn(...args);
    };
  const cancel =
    (fn) =>
    (...args) => {
      DeveloperAnalytics.clicked('cancel');
      return fn(...args);
    };
  const skip =
    (fn) =>
    (...args) => {
      DeveloperAnalytics.stepCompleted('skipped');
      eClearSetupDrafts();
      return fn(...args);
    };
  const advance = (attributes) => {
    const info = DeveloperAnalytics.currentStep();
    return (data) => {
      DeveloperAnalytics.stepCompleted('submitted', info, attributes);
      return data;
    };
  };
  const track = DeveloperAnalytics.track;
  const open = (next) => {
    setView(next);
    eScrollTop();
  };
  /* Room for one more project: under the limit and with a confirmed email, as for New project. */
  const canAddProject = state.projects.length < (state.maxProjects || 10) && accountVerified(state);
  const home = () => {
    eClearSetupDrafts();
    setView(null);
    eScrollTop();
  };
  const projectById = (id) => state.projects.find((p) => p.id === id);

  /* Create a project (when given) and a key, keep the loader up long enough, then go to the table with the new key
     marked. */
  const createWithKey = (projectBody, label, inSetup, existingProjectId, keyOptions, afterKey) => {
    const keyView = view;
    const keyStepDone = advance(); // once the key comes back, not when the loader ends
    const { restrict, websiteUrl } = keyOptions || {};
    const minimum = new Promise((resolve) => setTimeout(resolve, KEY_SETUP_MS));
    const projectReady = existingProjectId
      ? Promise.resolve(existingProjectId)
      : run(
          track(createProject(projectBody), 'project_created', {
            itemType: 'project',
            itemId: (d) => d.projectId,
          }),
          { quiet: true }
        ).then((data) => {
          setFreshProjectId(data.projectId);
          return data.projectId;
        });
    return projectReady.then((projectId) => {
      setView({ screen: 'wait', projectId, inSetup, withConfirm: confirmStep });
      /* A website typed in the key form is saved to the project first, so the key can be limited to it. */
      const project = projectById(projectId);
      const siteReady =
        websiteUrl && project
          ? run(
              track(
                updateProject(projectId, {
                  name: project.name,
                  description: project.description,
                  organization: project.organization || '',
                  websiteUrl,
                  aiAssisted: !!project.aiAssisted,
                  visibility: project.visibility || 'private',
                }),
                'website_added',
                { itemType: 'project', itemId: projectId }
              ),
              { quiet: true }
            )
          : Promise.resolve();
      const keyReady = siteReady
        .then(() =>
          run(
            track(createKey(projectId, label), 'key_created', {
              itemType: 'key',
              itemId: (d) => d.keyId,
              attributes: { limited_to_website: !!restrict },
            }),
            { quiet: true }
          )
        )
        .then((data) =>
          restrict
            ? run(
                track(setKeyRestriction(data.keyId, true), 'key_restricted', { itemType: 'key', itemId: data.keyId }),
                { quiet: true }
              ).then(() => data)
            : data
        )
        .then(keyStepDone);
      return Promise.all([keyReady, minimum]).then(
        ([data]) => {
          if (!mounted.current) {
            return;
          }
          setFreshKeyId(data.keyId);
          setFreshKeyValue(data.keyValue || null);
          if (afterKey) {
            afterKey();
            return;
          }
          home(); // no message: the new key's row shows it, tinted for a moment
        },
        (err) => {
          /* Back to the open key form with the name typed and the error: the form itself was replaced by the waiting
             screen. */
          if (mounted.current) {
            setView({ ...keyView, keyFailure: keyFailure(err), keyLabel: label });
          }
        }
      );
    });
  };

  /* The developer links: beside the title on wider screens, in a "Resources" list at the bottom of the home on
     phones. */
  /* The two links that open another site say so to screen readers. */
  /* Off while the email needs confirming: a tooltip beside the title, a line under it in the phones' Resources list. */
  const publishOff = !accountVerified(state);
  /* Rendered in the header and again in the Resources list, so each copy gets its own tooltip id. */
  const resourceLinksFor = (where) => {
    const tipId = 'devEPubLinkTip-' + where;
    const publishLink = (
      <button
        type="button"
        className="devE-docsMinor devE-linkBtn"
        aria-disabled={publishOff ? 'true' : null}
        aria-describedby={publishOff ? tipId : null}
        onClick={() => {
          if (publishOff) {
            return;
          }
          DeveloperAnalytics.clicked('publish_project');
          open({ screen: 'share', fromLink: true });
        }}
      >
        <EPublishIcon size={12} />
        {tK('developer.frame.publish_project.button')}
      </button>
    );
    return (
      <React.Fragment>
        {!publishOff ? (
          publishLink
        ) : isPhoneE ? (
          <span className="devE-pubOff">
            {publishLink}
            <span className="devE-btnNote" id={tipId}>
              {E_CONFIRM_PUBLISH_TIP()}
            </span>
          </span>
        ) : (
          <ETipWrap>
            {publishLink}
            <span className="devPocPopover devE-tip" id={tipId} role="tooltip">
              {E_CONFIRM_PUBLISH_TIP()}
            </span>
          </ETipWrap>
        )}
        {/* After the Publish action and before the technical docs: the easier starting point. */}
        <a
          className="devE-docs"
          href={vK('developer.common.site_security_learn_more.url')}
          target="_blank"
          rel="noreferrer"
          onClick={() => DeveloperAnalytics.clicked('learn_api_keys', { elementType: 'link' })}
        >
          <ELearnIcon size={12} />
          {tK('developer.common.api_keys_learn.link')}
          <span className="sr-only">
            {<React.Fragment> {tK('developer.common.opens_in_new_tab.aria')}</React.Fragment>}
          </span>
        </a>
        <a
          className="devE-docs"
          href={vK('developer.common.api_docs.url')}
          target="_blank"
          rel="noreferrer"
          onClick={() => DeveloperAnalytics.clicked('api_docs', { elementType: 'link' })}
        >
          <EBookIcon size={12} />
          {tK('developer.common.docs.link')}
          <span className="sr-only">
            {<React.Fragment> {tK('developer.common.opens_in_new_tab.aria')}</React.Fragment>}
          </span>
        </a>
        <a
          className="devE-docsMinor"
          href={vK('developer.common.library_export.url')}
          target="_blank"
          rel="noopener noreferrer"
          onClick={() => DeveloperAnalytics.clicked('download_library', { elementType: 'link' })}
        >
          <EDownloadIcon size={12} />
          {tK('developer.common.download_library.link')}
          <span className="sr-only">
            {<React.Fragment> {tK('developer.common.opens_in_new_tab.aria')}</React.Fragment>}
          </span>
        </a>
      </React.Fragment>
    );
  };
  const header = (
    <header className="devPocPageHeader devE-pageHeader">
      <h1>
        <InterfaceText text={eBi('developer.frame.developer_tab.label')} />
      </h1>
      {/* The library download is only a small link beside the API docs, never a callout. */}
      {developerOn && state.profile && !view ? <p className="devE-headLinks">{resourceLinksFor('head')}</p> : null}
    </header>
  );
  let body;

  /* The welcome screen, until "Get started"; Cancel on About you comes back to it. */
  const linkLive = eLinkLive(state.confirmationSentAt);
  /* A visit opens on the welcome screen unless a reload or Back restores a step. "Get started" goes to step 1, or to
     "Check your email" while a link sent earlier is still live. */
  /* The step on screen, for step_started. Dialogs and the "Creating your key" loader aren't steps and leave it null. */
  let stepName = null;
  if ((!developerOn || !state.profile) && !started) {
    stepName = 'welcome';
    body = (
      <EEntry
        withConfirm={needConfirm}
        confirmDone={!needConfirm && confirmStep}
        share={E_SHARE_LINK}
        onStart={() => {
          DeveloperAnalytics.clicked('get_started');
          DeveloperAnalytics.stepCompleted('submitted');
          setStarted(true);
          eScrollTop();
        }}
      />
    );
  } else if (needConfirm) {
    /* Once a link is out, the step number gives way to an inbox screen; resend is a quiet link with a short
       cooldown. */
    /* The server allows one email a minute. If it refuses because a link went out moments ago, that link is still
       good, so show "Check your email" anyway. */
    const onCheckEmail = linkLive || (state.confirmationSentAt && sentThisVisit);
    const sendLink = () => {
      /* From "Confirm your email" the send moves the user on to "Check your email"; from there it's a resend. */
      const sendDone = onCheckEmail ? (data) => data : advance();
      return run(track(sendConfirmation(), onCheckEmail ? 'confirmation_resent' : 'confirmation_sent'), {
        quiet: true,
      }).then(
        () => {
          sendDone();
          setSendError('');
          setSentThisVisit(true);
          setSent(!!state.confirmationSentAt);
          setResendWait(60);
          announce(vK('developer.confirm_email.sent.body', { email: accountEmail() }));
        },
        (err) => {
          /* Any refusal but the one-a-minute limit (such as the five-a-day limit) shows under the button. */
          if (state.confirmationSentAt && !/today/.test(err.message || '')) {
            sendDone();
            setSendError('');
            setSentThisVisit(true);
            setResendWait(60);
          } else {
            setSendError(eMessage(err));
          }
        }
      );
    };
    const sendErrorLine = sendError ? (
      <p className="devE-hint devE-hintCenter devE-errorText" role="alert">
        {sendError}
      </p>
    ) : null;
    const changeEmail = (
      <p className="devE-hint devE-hintCenter">
        {sK('developer.confirm_email.change_address.note', {
          change_it_account_link: (
            <a
              className="devE-inlineLink"
              href="/settings/account#username-change"
              onClick={() => DeveloperAnalytics.clicked('change_email', { elementType: 'link' })}
            >
              {vK('developer.confirm_email.change_address.change_it_account_link')}
            </a>
          ),
        })}
      </p>
    );
    const emailLine = (
      <React.Fragment>
        <br />
        <bdi dir="ltr" className="devE-noWrap">
          <strong>{accountEmail()}</strong>
        </bdi>
      </React.Fragment>
    );
    /* Hebrew: "…קישור אישור לכתובת" ends the first line and the address sits on its own line. */
    const emailLineHe = (
      <React.Fragment>
        <br />
        <bdi dir="ltr" className="devE-noWrap">
          <strong>{accountEmail()}</strong>
        </bdi>
      </React.Fragment>
    );
    const cancel = (
      <button
        type="button"
        className="devE-ghostBtn"
        onClick={back(() => {
          setStarted(false);
          setCancelled(true);
          eScrollTop();
        })}
      >
        <EArrowLeftIcon />
        {tK('developer.common.back_to_settings.button')}
      </button>
    );
    const sendButton = (
      <button
        type="button"
        className="sefaria-common-button auth-primary fullwidth"
        data-agent-action="send-confirmation"
        onClick={sendLink}
      >
        {tK('developer.common.send_confirmation.button')}
      </button>
    );
    if (onCheckEmail) {
      /* While a link is live, Get started lands here; there's no way back from it until the link is confirmed or expires. */
      stepName = 'confirm_email_sent';
      body = (
        <EStep
          icon={<EMailIcon size={24} />}
          title={tK('developer.common.check_email.header')}
          lead={
            <p className="devE-lead devE-leadCenter">{sK('developer.confirm_email.sent.body', { email: emailLine })}</p>
          }
        >
          <div className="devE-form devE-formCenter">
            {/* Disabled with a countdown after a send. Not a live region, or the countdown would be read every
                second. */}
            <p className="devE-hint devE-hintCenter">
              {tK('developer.common.no_email.note')}{' '}
              <button
                type="button"
                className="devE-inlineLink devE-linkBtn devE-resendLink"
                data-agent-action="resend-confirmation"
                disabled={!!resendWait}
                onClick={sendLink}
              >
                {resendWait
                  ? vK('developer.common.resend_wait.button', { wait: resendWait })
                  : tK('developer.common.resend.button')}
              </button>
            </p>
            {sendErrorLine}
            {changeEmail}
          </div>
        </EStep>
      );
    } else {
      stepName = 'confirm_email';
      body = (
        <EStep
          dots={{ at: 0, of: dotsOf, labels: stepLabels }}
          icon="</>"
          title={tK('developer.confirm_email.header')}
          lead={
            <p className="devE-lead devE-leadCenter">{sK('developer.confirm_email.intro', { email: emailLine })}</p>
          }
        >
          <div className="devE-form">
            {sendButton}
            {sendErrorLine}
            {changeEmail}
            {cancel}
          </div>
        </EStep>
      );
    }
  } else if (!developerOn || !state.profile) {
    /* Cancel before any profile exists goes back to the welcome screen; nothing is saved. */
    stepName = 'about_you';
    const profileSaved = (profile) =>
      run(track(saveProfile(profile), 'profile_saved', { itemType: 'profile' }), { quiet: true });
    body = (
      <EWelcome
        dots={dots(0)}
        onCancel={cancel(() => {
          setStarted(false);
          setCancelled(true);
          eScrollTop();
        })}
        onSave={(profile) => {
          const done = advance();
          return (developerOn ? Promise.resolve() : run(track(enableDeveloper(), 'developer_enabled'), { quiet: true }))
            .then(() => profileSaved(profile))
            .then(done)
            .then(() => setView({ screen: 'setupProject', inSetup: true, withConfirm: confirmStep }));
        }}
      />
    );
  } else if (view && view.screen === 'profile') {
    stepName = 'edit_profile';
    body = (
      <EWelcome
        edit
        initial={state.profile}
        onCancel={cancel(() => home())}
        onSave={(profile) =>
          run(track(saveProfile(profile), 'profile_saved', { itemType: 'profile' }), { quiet: true })
            .then(advance())
            .then(() => home())
        }
      />
    );
  } else if (view && view.screen === 'setupProfile') {
    stepName = 'about_you';
    body = (
      <EWelcome
        dots={dots(0)}
        initial={state.profile}
        onSave={(profile) =>
          run(track(saveProfile(profile), 'profile_saved', { itemType: 'profile' }), { quiet: true })
            .then(advance())
            .then(() =>
              setView(
                view.projectId
                  ? /* the project and key already exist: go forward to editing them, never to creating another */
                    {
                      screen: 'setupProjectEdit',
                      projectId: view.projectId,
                      inSetup: true,
                      withConfirm: view.withConfirm,
                    }
                  : { screen: 'setupProject', inSetup: true, withConfirm: view.withConfirm }
              )
            )
        }
      />
    );
  } else if (view && view.screen === 'setupProjectEdit' && projectById(view.projectId)) {
    const project = projectById(view.projectId);
    const toProfile = () =>
      setView({ screen: 'setupProfile', projectId: project.id, inSetup: true, withConfirm: view.withConfirm });
    /* Back from the key step: the project exists, so this step edits it instead of creating another. */
    stepName = 'project';
    body = (
      <EEditProject
        project={project}
        dots={dots(1)}
        inSetup
        onBack={back(toProfile)}
        backLabel={tK('developer.common.back.button')}
        onSave={(fields) =>
          run(
            track(updateProject(project.id, fields), 'project_updated', {
              itemType: 'project',
              itemId: project.id,
            }),
            {
              quiet: true,
            }
          )
            .then(advance())
            .then(() =>
              setView({
                screen: E_SHARE_LINK ? 'share' : 'setupKey',
                projectId: project.id,
                fromLink: E_SHARE_LINK,
                inSetup: true,
                withConfirm: view.withConfirm,
              })
            )
        }
      />
    );
  } else if (view && view.screen === 'setupProject') {
    stepName = 'project';
    body = (
      <ESetupProject
        dots={dots(1)}
        draft="setupProject"
        backLabel={tK('developer.common.back.button')}
        onBack={back(() => setView({ screen: 'setupProfile', inSetup: true, withConfirm: view.withConfirm }))}
        onSkip={skip(() =>
          E_SHARE_LINK
            ? open({ screen: 'share', fromLink: true })
            : /* No message: the home's empty state already asks for a first project. */
              home()
        )}
        onCreate={(projectBody) =>
          run(
            track(createProject(projectBody), 'project_created', {
              itemType: 'project',
              itemId: (d) => d.projectId,
            }),
            { quiet: true }
          )
            .then((data) => {
              setFreshProjectId(data.projectId);
              return data;
            })
            .then(advance())
            .then((data) =>
              setView(
                E_SHARE_LINK
                  ? /* from the Powered by link: no key step, straight to sharing */
                    {
                      screen: 'share',
                      projectId: data.projectId,
                      fromLink: true,
                      inSetup: true,
                      withConfirm: view.withConfirm,
                    }
                  : { screen: 'setupKey', projectId: data.projectId, inSetup: true, withConfirm: view.withConfirm }
              )
            )
        }
      />
    );
  } else if (view && view.screen === 'setupKey' && projectById(view.projectId)) {
    const project = projectById(view.projectId);
    stepName = 'create_key';
    body = (
      <ESetupKey
        dots={dots(2)}
        draft={'setupKey:' + project.id}
        project={project}
        failure={view.keyFailure}
        initialLabel={view.keyLabel}
        backLabel={tK('developer.common.back.button')}
        onBack={back(() =>
          setView({ screen: 'setupProjectEdit', projectId: project.id, inSetup: true, withConfirm: view.withConfirm })
        )}
        onSkip={skip(() => (E_SHARE_LINK ? open({ screen: 'share', projectId: project.id, fromLink: true }) : home()))}
        onCreate={(label, opts) =>
          createWithKey(
            null,
            label,
            true,
            project.id,
            opts,
            E_SHARE_LINK ? () => open({ screen: 'share', projectId: project.id, fromLink: true }) : null
          )
        }
      />
    );
  } else if ((view && view.screen === 'firstkey') || (view && view.screen === 'newproj')) {
    /* A new project from the table: the same two steps as setup, without step numbers. */
    stepName = 'new_project';
    body = (
      <ESetupProject
        title={tK('developer.home.new_project.button')}
        onBack={back(() => home())}
        onSkip={cancel(() => home())}
        skipLabel={tK('developer.common.cancel.button')}
        onCreate={(projectBody) =>
          run(
            track(createProject(projectBody), 'project_created', {
              itemType: 'project',
              itemId: (d) => d.projectId,
            }),
            { quiet: true }
          )
            .then((data) => {
              setFreshProjectId(data.projectId);
              return data;
            })
            .then(advance())
            .then((data) => setView({ screen: 'projectKey', projectId: data.projectId }))
        }
      />
    );
  } else if (view && view.screen === 'projectKey' && projectById(view.projectId)) {
    const project = projectById(view.projectId);
    stepName = 'new_key';
    body = (
      <ESetupKey
        project={project}
        failure={view.keyFailure}
        initialLabel={view.keyLabel}
        onBack={back(() => home())}
        onSkip={skip(() => home())}
        onCreate={(label, opts) => createWithKey(null, label, false, project.id, opts)}
      />
    );
  } else if (view && view.screen === 'newkey' && projectById(view.projectId)) {
    stepName = 'new_key';
    body = (
      <ENewKey
        project={projectById(view.projectId)}
        failure={view.keyFailure}
        initialLabel={view.keyLabel}
        onBack={back(() => home())}
        onCreate={(label, opts) => createWithKey(null, label, false, view.projectId, opts)}
      />
    );
  } else if (view && view.screen === 'wait') {
    body = <EWaiting dots={view.inSetup ? dots(2) : null} />;
  } else if (view && view.screen === 'share' && (projectById(view.projectId) || view.fromLink)) {
    const project = projectById(view.projectId) || null;
    stepName = 'publish_form';
    const leaveShare =
      view.inSetup && project
        ? () =>
            setView({
              screen: 'setupProjectEdit',
              projectId: project.id,
              inSetup: true,
              withConfirm: view.withConfirm,
            })
        : () => home();
    body = (
      <EShareProject
        key="share"
        project={project}
        projects={state.projects}
        canAddNew={canAddProject}
        onPickProject={(id) => setView({ screen: 'share', projectId: id, fromLink: true })}
        profile={state.profile}
        dots={view.inSetup ? dots(2) : null}
        onBack={back(leaveShare)}
        onCancel={cancel(leaveShare)}
        /* A project new to this form is created and submitted in the same call, so it reports project_submitted. */
        onSubmit={(profile, fields, isNew) => {
          const done = advance();
          return run(track(saveProfile(profile), 'profile_saved', { itemType: 'profile' }), { quiet: true })
            .then(() =>
              isNew
                ? run(
                    track(createProject(fields), 'project_submitted', {
                      itemType: 'project',
                      itemId: (d) => d.projectId,
                    }),
                    { quiet: true }
                  ).then((data) => {
                    setFreshProjectId(data.projectId);
                    return data.projectId;
                  })
                : run(
                    track(updateProject(project.id, fields), 'project_submitted', {
                      itemType: 'project',
                      itemId: project.id,
                    }),
                    { quiet: true }
                  ).then(() => project.id)
            )
            .then(done)
            .then((id) => {
              setView({ screen: 'submitted', projectId: id });
            });
        }}
      />
    );
  } else if (view && view.screen === 'submitted' && projectById(view.projectId)) {
    stepName = 'publish_submitted';
    body = <ESubmitted project={projectById(view.projectId)} onDone={() => home()} />;
  } else if (view && view.screen === 'editproj' && projectById(view.projectId)) {
    const project = projectById(view.projectId);
    stepName = 'edit_project';
    body = (
      <EEditProject
        project={project}
        onBack={back(() => home())}
        focusField={view.focus}
        onSave={(fields) =>
          run(
            track(updateProject(project.id, fields), 'project_updated', {
              itemType: 'project',
              itemId: project.id,
            }),
            {
              quiet: true,
            }
          )
            .then(advance())
            .then(() => home())
        }
        onDelete={() =>
          run(track(deleteProject(project.id), 'project_deleted', { itemType: 'project', itemId: project.id }), {
            quiet: true,
          }).then(() => home())
        }
      />
    );
  } else {
    stepName = 'developer_home';
    body = (
      <EHome
        state={state}
        run={run}
        notice={notice}
        setNotice={setNotice}
        connectedMessage={connectedMessage}
        freshKeyId={freshKeyId}
        freshKeyValue={freshKeyValue}
        freshProjectId={freshProjectId}
        open={open}
      />
    );
  }

  /* step_started: once per step shown, again on returning to it, and for the step on screen when a new flow starts.
     The key loader isn't a step, so a failed key returning to its form isn't a new visit. Sent a tick after render,
     and only if the screen is still shown: between a save's answer and the next step the home renders for one frame. */
  const stepSent = useRef({ flowId: null, step: null });
  useEffect(() => {
    const last = stepSent.current;
    if (!flowId || !stepName || (last.flowId === flowId && last.step === stepName)) {
      return undefined;
    }
    const timer = setTimeout(() => {
      stepSent.current = { flowId, step: stepName };
      DeveloperAnalytics.stepStarted(stepName);
    }, 0);
    return () => clearTimeout(timer);
  });

  const showResources = developerOn && state.profile && !view;
  return (
    <div className="devPocPage devE">
      {announcer}
      {header}
      {body}
      {showResources ? (
        <section className="devE-resources" aria-labelledby="devEResourcesTitle">
          <h2 className="devE-resourcesTitle" id="devEResourcesTitle">
            {tK('developer.home.resources.header')}
          </h2>
          <p className="devE-resourcesLinks">{resourceLinksFor('resources')}</p>
        </section>
      ) : null}
    </div>
  );
};

/* The confirmation email as the user would get it, for copy review. Its button is the emailed link. */
/* ---- Account settings tab ---- */

/* The settings this page last showed or saved. ReaderApp keeps them out of browser history, so API keys never reach
   it. */
const latestSettings = { account: undefined, developer: undefined };
const rememberAccountSettings = (changes) => {
  latestSettings.account = { ...latestSettings.account, ...changes };
};

/* Switching tabs or opening a project adds history entries, so Cancel steps back until it leaves settings. */
const SETTINGS_PATH = /^\/settings(\/|$)/;
const navigateBack = () => {
  if (window.history.length <= 2) {
    window.history.replaceState(null, null, '/texts');
    window.location.reload();
    return;
  }
  const onPop = () => {
    if (SETTINGS_PATH.test(window.location.pathname)) {
      window.history.back();
      return;
    }
    window.removeEventListener('popstate', onPop);
  };
  window.addEventListener('popstate', onPop);
  window.history.back();
};

/* Arrow keys move between the options of one toggle and pick the one they land on. */
const toggleKeyUp = (e) => {
  const sibling =
    e.keyCode === 39
      ? e.currentTarget.nextElementSibling
      : e.keyCode === 37
        ? e.currentTarget.previousElementSibling
        : null;
  if (sibling && sibling.classList.contains('toggleOption')) {
    sibling.focus();
    sibling.click();
  }
};

const SettingToggle = ({ optionClass, options, value, ariaLabel, onChange, children }) => (
  <div
    className={'toggleSet toggleSetToggleBox blueStyle ' + optionClass + ' control-elem'}
    role="radiogroup"
    aria-label={ariaLabel}
  >
    {options.map((option) => {
      const on = option.value === value;
      return (
        <div
          key={option.value}
          role="radio"
          data-name={option.name}
          data-value={option.value}
          className={'toggleOption' + (on ? ' on' : '')}
          tabIndex={on ? 0 : -1}
          aria-checked={on}
          onClick={() => onChange(option.value)}
          onKeyUp={toggleKeyUp}
        >
          {option.content}
        </div>
      );
    })}
    {children}
  </div>
);

const SettingSection = ({ id, label, children }) => (
  <div id={id} className="section">
    <label className="control-elem">{label}</label>
    {children}
  </div>
);

const LoginMethodText = ({ method, email }) => {
  const hebrew = Sefaria.interfaceLang === 'hebrew';
  return (
    <span className={hebrew ? 'int-he' : 'int-en'}>
      <span className="loginMethodText">{hebrew ? method.he : method.en}</span>{' '}
      <span className="loginMethodEmail">{email}</span>
    </span>
  );
};

const loginMethod = (socialProviders) => {
  const google = socialProviders.includes('google');
  const apple = socialProviders.includes('apple');
  if (google && apple) {
    return { en: 'Google & Apple Sign-In with', he: 'התחברות דרך גוגל ואפל עם' };
  }
  if (google) {
    return { en: 'Google Sign-In with', he: 'התחברות דרך גוגל עם' };
  }
  return { en: 'Apple Sign-In with', he: 'התחברות דרך אפל עם' };
};

/* A logged-out call is redirected to the login page, which jQuery returns as HTML with status 200: anything that is
   not a JSON object means the session ended. */
const isJsonAnswer = (data) => typeof data === 'object' && data !== null;

const AccountTab = ({ settings, socialProviders, onEmailChanged, onSessionEnded }) => {
  const torahSpecific = !!settings.torahSpecific;
  const translationLanguages = settings.translationLanguages || [];

  const [emailNotifications, setEmailNotifications] = useState(settings.emailNotifications);
  const [interfaceLanguage, setInterfaceLanguage] = useState(settings.interfaceLanguage);
  const [translationLanguage, setTranslationLanguage] = useState(settings.translationLanguagePreference);
  const [readingHistory, setReadingHistory] = useState(settings.readingHistory === false ? 'false' : 'true');
  const [textualCustom, setTextualCustom] = useState(settings.textualCustom);
  /* The warning belongs to the moment the visitor picks Off, not to a setting that was already Off on load. */
  const [warnReadingHistory, setWarnReadingHistory] = useState(false);

  /* The values saving compares against. Textual custom moves to the saved value, because
     a second save should only re-fetch the calendars if it changed again. */
  const saved = useRef({
    interfaceLanguage: settings.interfaceLanguage,
    translationLanguage: settings.translationLanguagePreference,
    textualCustom: settings.textualCustom,
  });

  const [email, setEmail] = useState(settings.email);
  const [editingEmail, setEditingEmail] = useState(false);
  const [emailFields, setEmailFields] = useState({ email: '', confirmEmail: '', confirmPassword: '' });
  const [emailError, setEmailError] = useState('');
  const [emailOk, setEmailOk] = useState('');

  const [gauthEmail, setGauthEmail] = useState((settings.sheetsExport && settings.sheetsExport.gauthEmail) || '');
  const [gauthError, setGauthError] = useState('');
  const [saveError, setSaveError] = useState('');

  const save = () => {
    setSaveError('');
    // No language chosen is sent as null. A stored "null" string counts as no choice.
    const chosenTransPref = translationLanguage && translationLanguage !== 'null' ? translationLanguage : null;
    const transPref = translationLanguages.length ? chosenTransPref : undefined;
    const profile = {
      settings: {
        email_notifications: emailNotifications,
        interface_language: torahSpecific ? interfaceLanguage : undefined,
        textual_custom: torahSpecific ? textualCustom : undefined,
        reading_history: torahSpecific ? readingHistory === 'true' : undefined,
        translation_language_preference: torahSpecific ? transPref : undefined,
        translation_language_preference_suggested: true,
      },
    };
    // see trans pref in cookie in case user is logged out
    if (profile.settings.translation_language_preference) {
      $.cookie('translation_language_preference', profile.settings.translation_language_preference, { path: '/' });
    }
    $.cookie('translation_language_preference_suggested', JSON.stringify(1), { path: '/' });
    $.post('/api/profile', { json: JSON.stringify(profile) }, (data) => {
      if (!isJsonAnswer(data)) {
        onSessionEnded();
        return;
      }
      if ('error' in data) {
        alert(data.error);
        return;
      }
      rememberAccountSettings({
        emailNotifications,
        ...(torahSpecific
          ? {
              interfaceLanguage,
              textualCustom,
              readingHistory: readingHistory === 'true',
              translationLanguagePreference:
                transPref === undefined ? settings.translationLanguagePreference : transPref,
            }
          : {}),
      });
      alert(Sefaria._('Settings Saved'));
      Sefaria.track.event('Settings', 'Settings Save', emailNotifications);
      const languageChanged = interfaceLanguage !== saved.current.interfaceLanguage;
      if (languageChanged) {
        Sefaria.track.setInterfaceLanguage('interface language account settings', interfaceLanguage);
      }
      // Interface language changed → reload (it affects RTL/LTR and server-rendered content)
      if (languageChanged) {
        window.location.reload();
        return;
      }
      if (transPref !== saved.current.translationLanguage) {
        Sefaria.track.event('Reader', 'Set Translation Language Preference', transPref);
        saved.current.translationLanguage = transPref;
      }
      const detail = { translationLanguagePreference: profile.settings.translation_language_preference };
      if (torahSpecific) {
        detail.readingHistory = profile.settings.reading_history;
      }
      const newTextualCustom = profile.settings.textual_custom;
      if (newTextualCustom !== saved.current.textualCustom) {
        // only check change here because it triggers an API call to re-fetch calendars
        detail.textualCustom = newTextualCustom;
        detail.diaspora = settings.diaspora ? '1' : '0';
        saved.current.textualCustom = newTextualCustom;
      }
      document.dispatchEvent(new CustomEvent('sefaria:settings-updated', { detail }));
    }).fail(() => setSaveError(Sefaria._v(SAVE_FAILED)));
  };

  const updateEmail = () => {
    $.post('/settings/account/user', { json: JSON.stringify(emailFields) }, (data) => {
      if (!isJsonAnswer(data)) {
        onSessionEnded();
        return;
      }
      if ('error' in data) {
        setEmailError(data.error);
        return;
      }
      setEmailError('');
      rememberAccountSettings({ email: emailFields.email });
      setEmail(emailFields.email);
      Sefaria._email = emailFields.email;
      if (onEmailChanged) {
        onEmailChanged();
      }
      setEmailOk(Sefaria._('Email was successfully changed!'));
      setEditingEmail(false);
    }).fail(() => {
      setEmailOk('');
      setEmailError(Sefaria._v(SAVE_FAILED));
    });
  };

  const disconnectGauth = () => {
    $.get('/unlink-gauth?redirect=0', (data) => {
      if (!isJsonAnswer(data)) {
        onSessionEnded();
        return;
      }
      if ('error' in data) {
        setGauthError(data.error);
      } else {
        rememberAccountSettings({ sheetsExport: { gauthEmail: null } });
        setGauthError('');
        setGauthEmail('');
      }
    }).fail(() => setGauthError(Sefaria._v(SAVE_FAILED)));
  };

  const saveErrorMessage = (id) =>
    saveError ? (
      <p id={id} className="account-save-error" role="alert">
        {saveError}
      </p>
    ) : null;
  const saveButton = (
    <button type="button" className="button small blue control-elem saveAccountSettingsBtn" onClick={save}>
      <InterfaceText text={{ en: 'Save', he: 'שמירה' }} />
    </button>
  );
  const cancelButton = (extraClass) => (
    <button type="button" className={'button ' + extraClass + ' control-elem'} onClick={navigateBack}>
      <InterfaceText text={{ en: 'Cancel', he: 'ביטול' }} />
    </button>
  );

  return (
    <div id="accountSettingsPage" className="static biReady">
      <div className="inner">
        <div className="headerWithButtons">
          <h1>
            <InterfaceText text={{ en: 'Account Settings', he: 'הגדרות חשבון' }} />
          </h1>
          <div className="end">
            {cancelButton('small transparent')}
            {saveButton}
          </div>
        </div>
        {saveErrorMessage('account-save-error')}
        <SettingSection
          id="emailNotifications"
          label={
            <InterfaceText text={{ en: 'Notification Frequency (Maximum)', he: 'תדירות שליחת הודעות (מקסימלית)' }} />
          }
        >
          <SettingToggle
            optionClass="tripleOption"
            value={emailNotifications}
            onChange={setEmailNotifications}
            options={[
              { value: 'daily', content: <InterfaceText text={{ en: 'Daily', he: 'יומית' }} /> },
              { value: 'weekly', content: <InterfaceText text={{ en: 'Weekly', he: 'שבועית' }} /> },
              { value: 'never', content: <InterfaceText text={{ en: 'Never', he: 'לעולם לא' }} /> },
            ]}
          />
        </SettingSection>

        {torahSpecific ? (
          <React.Fragment>
            <SettingSection id="siteLanguage" label={<InterfaceText text={{ en: 'Site Language', he: 'שפת ממשק' }} />}>
              <SettingToggle
                optionClass="doubleOption"
                value={interfaceLanguage}
                onChange={setInterfaceLanguage}
                options={[
                  { value: 'english', content: <span className="int-bi">English</span> },
                  { value: 'hebrew', content: <span className="int-bi">עברית</span> },
                ]}
              />
            </SettingSection>

            {translationLanguages.length ? (
              <SettingSection
                id="translationLanguagePreference"
                label={<InterfaceText text={{ en: 'Preferred Translation Language', he: 'שפה מועדפת לתרגום' }} />}
              >
                <SettingToggle
                  optionClass="quadrupleOption"
                  value={translationLanguage}
                  onChange={setTranslationLanguage}
                  options={translationLanguages.map((lang) => ({
                    value: lang.code,
                    content: <span className="int-bi">{lang.name}</span>,
                  }))}
                />
              </SettingSection>
            ) : null}

            <SettingSection
              id="readingHistory"
              label={<InterfaceText text={{ en: 'Reading History', he: 'היסטורית קריאה' }} />}
            >
              <SettingToggle
                optionClass="doubleOption"
                value={readingHistory}
                onChange={(value) => {
                  setReadingHistory(value);
                  setWarnReadingHistory(value === 'false');
                }}
                options={[
                  {
                    value: 'true',
                    name: 'reading-history',
                    content: <InterfaceText text={{ en: 'On', he: 'פעילה' }} />,
                  },
                  {
                    value: 'false',
                    name: 'reading-history',
                    content: <InterfaceText text={{ en: 'Off', he: 'כבויה' }} />,
                  },
                ]}
              >
                <span id="reading-history-warning" className={warnReadingHistory ? 'active' : null}>
                  {warnReadingHistory
                    ? Sefaria._('Turning this feature off will permanently delete your reading history.')
                    : null}
                </span>
              </SettingToggle>
            </SettingSection>

            <SettingSection
              id="textualCustom"
              label={<InterfaceText text={{ en: 'Preferred Custom (Weekly Haftarot)', he: 'מנהג מועדף (להפטרות)' }} />}
            >
              <SettingToggle
                optionClass="doubleOption"
                value={textualCustom}
                onChange={setTextualCustom}
                options={[
                  { value: 'sephardi', content: <InterfaceText text={{ en: 'Sephardi', he: 'עדות המזרח' }} /> },
                  { value: 'ashkenazi', content: <InterfaceText text={{ en: 'Ashkenazi', he: 'אשכנז' }} /> },
                ]}
              />
            </SettingSection>
          </React.Fragment>
        ) : null}

        <div id="username-change" className="section">
          <label className="control-elem">
            <InterfaceText text={{ en: 'Login Method', he: 'אמצעי התחברות' }} />
          </label>
          {socialProviders.length ? (
            <div className="form-section">
              <LoginMethodText method={loginMethod(socialProviders)} email={email} />
            </div>
          ) : (
            <React.Fragment>
              <div
                id="username-change-display"
                className="form-section"
                style={editingEmail ? { display: 'none' } : null}
              >
                <input id="email-display" type="text" disabled="disabled" value={email} readOnly />
                <button
                  id="change-email"
                  type="button"
                  className="button blue fillWidth"
                  onClick={() => setEditingEmail(true)}
                >
                  <InterfaceText text={{ en: 'Change Email', he: 'שינוי כתובת דוא״ל' }} />
                </button>
                <span id="email-edit-ok" style={emailOk ? null : { display: 'none' }}>
                  {emailOk}
                </span>
              </div>
              <div id="username-change-edit" className="form-section" style={editingEmail ? null : { display: 'none' }}>
                <input
                  id="email"
                  type="text"
                  placeholder={Sefaria._('account_settings.new_email')}
                  autoComplete="off"
                  value={emailFields.email}
                  onChange={(e) => setEmailFields({ ...emailFields, email: e.target.value })}
                />
                <input
                  id="confirmEmail"
                  type="text"
                  placeholder={Sefaria._('account_settings.confirm_new_email')}
                  autoComplete="off"
                  value={emailFields.confirmEmail}
                  onChange={(e) => setEmailFields({ ...emailFields, confirmEmail: e.target.value })}
                />
                <input
                  id="confirmPassword"
                  type="password"
                  placeholder={Sefaria._('account_settings.password')}
                  autoComplete="new-password"
                  value={emailFields.confirmPassword}
                  onChange={(e) => setEmailFields({ ...emailFields, confirmPassword: e.target.value })}
                />
                <button id="update-email" type="button" className="button blue fillWidth" onClick={updateEmail}>
                  <InterfaceText text={{ en: 'Update Email', he: 'עדכון כתובת דוא"ל' }} />
                </button>
                <span id="email-edit-errors" role={emailError ? 'alert' : undefined}>
                  {emailError}
                </span>
              </div>
            </React.Fragment>
          )}
        </div>

        <div id="gauth-email-change" className="section" style={gauthEmail ? null : { display: 'none' }}>
          <label className="control-elem">
            <InterfaceText
              text={{ en: 'Sheets Export: Google Drive Connected', he: 'ייצוא דפי מקורות: גוגל דרייב מחובר' }}
            />
          </label>
          <div id="gauth-email-disconnect-display" className="form-section">
            <input id="gauth-email-display" type="text" disabled="disabled" value={gauthEmail} readOnly />
            <button
              id="disconnect-gauth-email"
              type="button"
              className="button blue fillWidth"
              onClick={disconnectGauth}
            >
              <InterfaceText text={{ en: 'Disconnect', he: 'ניתוק' }} />
            </button>
            <span id="gauth-disconnect-messages" role={gauthError ? 'alert' : undefined}>
              {gauthError}
            </span>
          </div>
        </div>
        <div id="gauth-email-disconnected" className="section" style={gauthEmail ? { display: 'none' } : null}>
          <label className="control-elem">
            <InterfaceText
              text={{ en: 'Sheets Export: No Google Drive Connected', he: 'ייצוא דפי מקורות: גוגל דרייב אינו מחובר' }}
            />
          </label>
          <div className="additional-info">
            <InterfaceText
              text={{
                en: 'No Google Drive connected. You can link one the next time you export a sheet.',
                he: 'גוגל דרייב אינו מחובר. ניתן לחבר אותו בפעם הבאה שתייצאו דף מקורות.',
              }}
            />
          </div>
        </div>

        {saveErrorMessage('account-save-error-bottom')}
        <div className="saveCancel">
          {saveButton}
          {cancelButton('transparent small')}
        </div>
      </div>
    </div>
  );
};

const SAVE_FAILED = eBi('developer.errors.save_failed.error');
const CONNECTED_MS = 8000;
const CONFIRMATION_POLL_MS = 3000;
const CONFIRMATION_FAST_POLL_MS = 60 * 1000;
const CONFIRMATION_MAX_POLL_MS = 60 * 1000;
/* How long an emailed confirmation link works, as the server's CONFIRMATION_LINK_MAX_AGE. */
const CONFIRMATION_LINK_MS = 3 * 24 * 60 * 60 * 1000;
const SETUP_MS = 1200;

const SettingsPage = ({ tab, projectId, accountSettings, initialDeveloper, chatbotProps, setTab, setProjectId }) => {
  const [developerHome, setDeveloperHome] = useState(0);
  /* Restored from the back/forward cache, the page has no fresh props: it reuses the settings it last remembered, or
     reloads when it remembers nothing. */
  const [restored] = useState(() => !accountSettings);
  const [settings, setSettings] = useState(() => (restored ? latestSettings.account : accountSettings));
  const [hasDeveloper] = useState(() => !!(restored ? latestSettings.developer : initialDeveloper));
  const socialProviders = (settings && settings.socialProviders) || [];

  const [developerState, setDeveloperState] = useState(() => ({
    ...emptyState(),
    ...((restored ? latestSettings.developer : initialDeveloper) || {}),
  }));
  /* Cached developer state, API keys included, shows only once the server has confirmed the session. */
  const [verified, setVerified] = useState(() => !(restored && hasDeveloper));
  const [verifyFailed, setVerifyFailed] = useState(false);
  const [sessionEnded, setSessionEnded] = useState(false);
  /* Set while the page is in the back/forward cache and until the server has confirmed the session again. */
  const [paused, setPaused] = useState(false);
  const pausedSettings = useRef(undefined);
  const [notice, setNotice] = useState('');
  const [connectedMessage, setConnectedMessage] = useState('');
  const connectedTimer = useRef(null);
  const setupTimer = useRef(null);

  useEffect(
    () => () => {
      clearTimeout(connectedTimer.current);
      clearTimeout(setupTimer.current);
    },
    []
  );

  const pageMounted = useRef(true);
  useEffect(
    () => () => {
      pageMounted.current = false;
    },
    []
  );

  /* The session ended (401, 403, or a login page where JSON was due): nothing cached survives, and the visitor is sent to log in. */
  const endSession = () => {
    latestSettings.account = undefined;
    latestSettings.developer = undefined;
    if (pageMounted.current) {
      setDeveloperState(emptyState());
      setSessionEnded(true);
    }
    window.location.href = '/login?next=' + encodeURIComponent(window.location.pathname);
  };

  /* The Library Assistant tab saved the assistant's on/off: tell ReaderApp (it hides or shows the widget at once) and
     keep the remembered settings, for Back and Forward and for a remount of the tab, in step with it. */
  const assistantChanged = (on) => {
    if (chatbotProps && chatbotProps.onAssistantToggled) chatbotProps.onAssistantToggled(on);
    if (latestSettings.account) rememberAccountSettings({ libraryAssistantEnabled: on });
    // Between pagehide and resumeAccount the settings are held aside: a save that lands then must reach them too,
    // or resuming would put the old value back.
    if (pausedSettings.current) pausedSettings.current = { ...pausedSettings.current, libraryAssistantEnabled: on };
    if (pageMounted.current)
      setSettings((current) => (current ? { ...current, libraryAssistantEnabled: on } : current));
  };

  /* Brings back the account content that pagehide took down, as it was when the page left. */
  const resumeAccount = () => {
    if (pausedSettings.current) {
      latestSettings.account = pausedSettings.current;
      setSettings(pausedSettings.current);
      pausedSettings.current = undefined;
    }
    setPaused(false);
  };

  /* Asks the server whether the session still matches the cached state. Developer content appears only after an
     answer; a refusal clears everything. */
  const revalidate = () => {
    setVerifyFailed(false);
    readState().then(
      (server) => {
        if (pageMounted.current) {
          setDeveloperState(server);
          setVerified(true);
          resumeAccount();
        }
      },
      (err) => {
        /* A 404 is the answer in staff-only mode once the visitor is no longer staff or no longer logged in. */
        if (err.status === 401 || err.status === 403 || err.status === 404) {
          endSession();
        } else if (pageMounted.current) {
          setVerifyFailed(true);
          resumeAccount();
        }
      }
    );
  };

  /* An email change on the Account tab resets confirmation. Opening the Developer tab reads the state again, so its
     banner and disabled create buttons show without a reload. */
  const firstTab = useRef(true);
  useEffect(() => {
    if (firstTab.current) {
      firstTab.current = false;
      return;
    }
    if (tab !== 'developer') {
      return;
    }
    readState().then(
      (server) => {
        if (pageMounted.current) {
          setDeveloperState(server);
        }
      },
      (err) => {
        if (sessionGone(err)) {
          endSession();
        }
      }
    );
  }, [tab]);
  /* Restored with nothing remembered, the page can't know the current settings, so it reloads them. */
  useEffect(() => {
    if (!settings) {
      window.location.reload();
      return;
    }
    if (!restored) {
      latestSettings.account = settings;
    }
    if (restored && hasDeveloper) {
      revalidate();
    }
  }, []);
  useEffect(() => {
    latestSettings.developer = hasDeveloper ? developerState : null;
  }, [developerState]);

  /* Analytics: one flow per visit to the Developer tab (developerSettingsAnalytics.js). The tab stays mounted while
     hidden, so the flow follows the tab: a click on it, or a restore from the back/forward cache, starts a new flow. */
  const [flowId, setFlowId] = useState(null);
  const liveTab = useRef(tab);
  liveTab.current = tab;
  const developerShown = tab === 'developer' && hasDeveloper && verified;
  useEffect(() => {
    // Hidden (the Account tab) or started over (the Developer tab); a no-op when the page closing already ended it.
    DeveloperAnalytics.endFlow(developerShown ? 'developer_tab' : 'account_tab');
    if (!developerShown) {
      setFlowId(null);
      return;
    }
    DeveloperAnalytics.setSignInMethod(signInMethod(socialProviders));
    setFlowId(DeveloperAnalytics.startFlow(undefined, { setup_status: setupStatus(developerState) }));
  }, [developerShown, developerHome]);
  useEffect(() => () => DeveloperAnalytics.endFlow('navigated'), []);

  /* The back/forward cache keeps the page as it was, keys and all, so leaving clears the account and developer
     content, and a restored page checks with the server before showing it again. */
  useEffect(() => {
    const hide = () => {
      pausedSettings.current = latestSettings.account || pausedSettings.current;
      latestSettings.account = undefined;
      setPaused(true);
      if (hasDeveloper) {
        latestSettings.developer = emptyState();
        setVerified(false);
        setDeveloperState(emptyState());
      }
    };
    const show = (e) => {
      if (!e.persisted) {
        return;
      }
      if (liveTab.current === 'developer') {
        DeveloperAnalytics.setNextSource('back_click');
      }
      hide();
      if (hasDeveloper) {
        revalidate();
      } else {
        window.location.reload();
      }
    };
    window.addEventListener('pagehide', hide);
    window.addEventListener('pageshow', show);
    return () => {
      window.removeEventListener('pagehide', hide);
      window.removeEventListener('pageshow', show);
    };
  }, []);

  /* Every API call answers with the whole developer state, which replaces the page's copy, except a key's value
     ({keepState}). On failure the promise rejects and a notice shows unless {quiet}; {refresh} also reloads the
     state. A lost session sends the visitor to log in. */
  const run = (request, { quiet, refresh, keepState } = {}) =>
    request.then(
      (data) => {
        if (pageMounted.current && !keepState) {
          setDeveloperState(data);
        }
        return data;
      },
      (err) => {
        if (sessionGone(err)) {
          endSession();
          throw err;
        }
        if (!quiet && pageMounted.current) {
          setNotice(eMessage(err));
        }
        if (refresh) {
          readState().then(
            (server) => {
              if (pageMounted.current) {
                setDeveloperState(server);
              }
            },
            () => {}
          );
        }
        throw err;
      }
    );

  /* Once set up, developer settings stay open: after an email change the projects and keys stay, and new ones wait
     for the new address to be confirmed. */
  const developerOn =
    !!developerState.developerEnabled && (accountVerified(developerState) || !!developerState.profile);

  /* A short pause before developer settings appear, so the change doesn't read as a reload. */
  const showDeveloper = (onReady) => {
    setNotice('');
    clearTimeout(setupTimer.current);
    setupTimer.current = setTimeout(() => {
      if (typeof window !== 'undefined') {
        window.scrollTo(0, 0);
      }
      if (onReady) {
        onReady();
      }
    }, SETUP_MS);
  };

  /* The confirmation link may be opened anywhere, so a waiting page checks every few seconds for the first minute,
     less often after, and at once on a signal from another tab. It pauses while hidden and stops when the session
     ends or the link expires. */
  const awaitingConfirmation = !accountVerified(developerState) && !!developerState.confirmationSentAt;
  const confirmationSentAt = awaitingConfirmation ? developerState.confirmationSentAt : null;
  useEffect(() => {
    if (!confirmationSentAt) {
      return undefined;
    }
    const expiresAt = Date.parse(confirmationSentAt) + CONFIRMATION_LINK_MS;
    const expired = () => Date.now() >= expiresAt;
    let active = true;
    let timer = null;
    let waitingSince = Date.now();
    let delay = CONFIRMATION_POLL_MS;
    const stop = () => {
      active = false;
      clearTimeout(timer);
    };
    const schedule = () => {
      clearTimeout(timer);
      if (!active || document.hidden) {
        return;
      }
      if (expired()) {
        stop();
        return;
      }
      timer = setTimeout(check, delay);
      if (Date.now() - waitingSince >= CONFIRMATION_FAST_POLL_MS) {
        delay = Math.min(delay * 2, CONFIRMATION_MAX_POLL_MS);
      }
    };
    const check = () => {
      if (!active) {
        return;
      }
      if (expired()) {
        stop();
        return;
      }
      readState().then(
        (server) => {
          if (!active) {
            return;
          }
          if (server.emailVerified) {
            stop();
            emailConfirmed(server);
          } else {
            schedule();
          }
        },
        (err) => {
          if (!active) {
            return;
          }
          if (err.status === 401) {
            stop();
          } else {
            schedule();
          }
        }
      );
    };
    const onStorage = (e) => {
      if (e.key === CONFIRMATION_SIGNAL_KEY) {
        check();
      }
    };
    const onVisibility = () => {
      if (document.hidden) {
        clearTimeout(timer);
        return;
      }
      waitingSince = Date.now();
      delay = CONFIRMATION_POLL_MS;
      check();
    };
    window.addEventListener('storage', onStorage);
    document.addEventListener('visibilitychange', onVisibility);
    schedule();
    return () => {
      stop();
      window.removeEventListener('storage', onStorage);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [confirmationSentAt]);

  const emailConfirmed = (server) => {
    showDeveloper(() => {
      if (pageMounted.current) {
        setDeveloperState(server);
      }
      setConnectedMessage(Sefaria._v(Sefaria._bilingual('developer.home.email_confirmed.note')));
      clearTimeout(connectedTimer.current);
      connectedTimer.current = setTimeout(() => setConnectedMessage(''), CONNECTED_MS);
    });
  };

  /* A new account email is unverified, so new projects and keys stop at once; then the server's state shows. */
  const developerEmailChanged = () => {
    setDeveloperState((state) => ({ ...state, ssoConnected: false, emailVerified: false, confirmationSentAt: null }));
    readState().then(
      (server) => {
        if (pageMounted.current) {
          setDeveloperState(server);
        }
      },
      () => {}
    );
  };

  if (!settings || sessionEnded || paused) {
    return null;
  }

  /* The server sends no developer state where developer settings are off, and then there is no developer tab. */
  const tabs = SETTINGS_TABS.filter((t) => t.tab !== 'developer' || hasDeveloper);

  const panels = {
    account: (
      <AccountTab
        settings={settings}
        socialProviders={socialProviders}
        onEmailChanged={hasDeveloper ? developerEmailChanged : null}
        onSessionEnded={endSession}
      />
    ),
    'library-assistant': (
      <LibraryAssistantSettings
        chatbot_user_token={chatbotProps && chatbotProps.chatbot_user_token}
        chatbot_version={chatbotProps && chatbotProps.chatbot_version}
        chatbot_api_base_url={chatbotProps && chatbotProps.chatbot_api_base_url}
        libraryAssistantEnabled={!!settings.libraryAssistantEnabled}
        active={tab === 'library-assistant'}
        onAssistantChanged={assistantChanged}
      />
    ),
    developer: !verified ? (
      <div className="devPocPage">
        {verifyFailed ? (
          <p className="devPocWarning" role="alert">
            <InterfaceText text={Sefaria._bilingual('developer.errors.session_check_failed.error')} />
          </p>
        ) : null}
      </div>
    ) : (
      <DeveloperE
        state={developerState}
        developerOn={developerOn}
        run={run}
        notice={notice}
        setNotice={setNotice}
        connectedMessage={connectedMessage}
        homeSignal={developerHome}
        flowId={flowId}
      />
    ),
  };

  return (
    <div
      className={'readerNavMenu settingsPage settingsPage-' + tab}
      key="settings"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.stopPropagation();
        }
      }}
    >
      <div className="content">
        <div className="contentInner">
          <div className="settingsShell">
            <SettingsNav
              tabs={tabs}
              tab={tab}
              onSelect={(t) => {
                if (t === 'developer') {
                  DeveloperAnalytics.setNextSource('developer_tab');
                  setDeveloperHome((n) => n + 1);
                }
                setTab(t);
              }}
            />
            <div className="settingsPanels">
              {tabs.map((t) => (
                <div key={t.tab} className="settingsPanel" data-tab={t.tab} hidden={tab !== t.tab}>
                  {panels[t.tab]}
                </div>
              ))}
            </div>
          </div>
          {hasDeveloper ? <AgentInstructions /> : null}
        </div>
      </div>
    </div>
  );
};

/* Where the emailed confirmation link lands. No login needed: the settings page carries on by itself wherever it is
   open. */
export const EmailConfirmedPage = ({ link }) => {
  useEffect(() => {
    try {
      window.localStorage.setItem(CONFIRMATION_SIGNAL_KEY, String(Date.now()));
    } catch (e) {
      /* ignore */
    }
  }, []);
  /* Analytics: a flow of its own. With no login, the server names the link's account (attributes.account_id), which
     joins it to the user in BigQuery. */
  useEffect(() => {
    DeveloperAnalytics.startFlow('confirm_email_link', { account_id: link && link.account });
    DeveloperAnalytics.stepStarted('link_confirmed');
    return () => DeveloperAnalytics.endFlow('navigated');
  }, []);
  return (
    <div className="readerNavMenu settingsPage" key="emailConfirmed">
      <div className="content">
        <div className="contentInner">
          {/* Same layout as the confirmation steps in developer settings: no box, icon, title, one action. */}
          <div className="devPocPage devPocEmailConfirmed">
            <div className="devE-wrap devE-standalone">
              <section className="devE-card" aria-labelledby="devEConfirmedTitle">
                <div className="devE-head">
                  <span className="devE-ico ok" aria-hidden="true">
                    <ECheckIcon size={24} />
                  </span>
                  <h1 className="devE-title" id="devEConfirmedTitle">
                    <InterfaceText text={Sefaria._bilingual('developer.link_pages.confirmed.header')} />
                  </h1>
                </div>
                <div className="devE-form">
                  <a
                    className="sefaria-common-button auth-primary fullwidth"
                    href="/settings/developer?continue"
                    data-agent-action="continue-to-developer-settings"
                  >
                    <InterfaceText text={Sefaria._bilingual('developer.link_pages.confirmed.continue.button')} />
                  </a>
                </div>
              </section>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

/* The step each link page reports. */
const E_LINK_STEPS = {
  'already-confirmed': 'link_already_used',
  expired: 'link_expired',
  'not-account-email': 'link_wrong_address',
  'address-in-use': 'link_address_in_use',
};
/* Where an emailed confirmation link lands when it can't confirm: expired, already used, or sent to a former
   address. Needs no login. */
export const EmailLinkPage = ({ link }) => {
  const { status, key, account } = link || {};
  const [sent, setSent] = useState(false);
  const [error, setError] = useState('');
  const [wait, setWait] = useState(0);
  const [announcer, announce] = useAnnounce();
  /* Analytics: a step of its own (E_LINK_STEPS), in a flow tied to the link's account like the confirmed page's. */
  useEffect(() => {
    DeveloperAnalytics.startFlow('confirm_email_link', { account_id: account });
    return () => DeveloperAnalytics.endFlow('navigated');
  }, []);
  useEffect(() => {
    DeveloperAnalytics.stepStarted(sent ? 'new_link_sent' : E_LINK_STEPS[status]);
  }, [sent]);
  useEffect(() => {
    if (!wait) {
      return;
    }
    const t = setTimeout(() => setWait((w) => Math.max(0, w - 1)), 1000);
    return () => clearTimeout(t);
  }, [wait]);
  const sendNewLink = () =>
    DeveloperAnalytics.track(requestNewLink(key), 'confirmation_resent', { attributes: { account_id: account } }).then(
      () => {
        setSent(true);
        setError('');
        setWait(60);
        announce(vK('developer.link_pages.resent.body'));
      },
      (err) => setError(eMessage(err, Sefaria._bilingual('developer.link_pages.resend_failed.error')))
    );
  const continueLink = (
    <a
      className="sefaria-common-button auth-primary fullwidth"
      href="/settings/developer?continue"
      data-agent-action="continue-to-developer-settings"
    >
      <InterfaceText text={Sefaria._bilingual('developer.link_pages.confirmed.continue.button')} />
    </a>
  );
  /* Expired and old-address links share one screen. An expired link is renewed here without a login; for a former
     address the button opens developer settings, where the banner sends a link to the current address. */
  const newLinkButton =
    status === 'expired' ? (
      <button
        className="sefaria-common-button auth-primary fullwidth"
        type="button"
        data-agent-action="send-new-link"
        onClick={sendNewLink}
      >
        <InterfaceText text={Sefaria._bilingual('developer.link_pages.expired.send_new.button')} />
      </button>
    ) : (
      <a
        className="sefaria-common-button auth-primary fullwidth"
        href="/settings/developer"
        data-agent-action="send-new-link"
      >
        <InterfaceText text={Sefaria._bilingual('developer.link_pages.expired.send_new.button')} />
      </a>
    );
  const deadLink = {
    title: Sefaria._bilingual('developer.link_pages.expired.header'),
    body: Sefaria._bilingual('developer.link_pages.expired.body'),
    action: newLinkButton,
  };
  /* After a new link is sent, the page shows "Check your email". With no login it can't name the address. */
  const checkEmail = {
    title: Sefaria._bilingual('developer.common.check_email.header'),
    body: Sefaria._bilingual('developer.link_pages.resent.body'),
    action: (
      <p className="devE-hint devE-hintCenter">
        {tK('developer.common.no_email.note')}{' '}
        <button
          type="button"
          className="devE-inlineLink devE-linkBtn devE-resendLink"
          data-agent-action="send-new-link"
          disabled={!!wait}
          onClick={sendNewLink}
        >
          {wait ? vK('developer.common.resend_wait.button', { wait }) : tK('developer.common.resend.button')}
        </button>
      </p>
    ),
  };
  const content = sent
    ? checkEmail
    : {
        'already-confirmed': {
          title: Sefaria._bilingual('developer.link_pages.already_confirmed.header'),
          body: Sefaria._bilingual('developer.link_pages.already_confirmed.body'),
          action: continueLink,
          ok: true,
        },
        expired: deadLink,
        'not-account-email': deadLink,
        /* An address another account uses gets the same page as any link that won't work. */
        'address-in-use': deadLink,
      }[status];
  if (!content) {
    return null;
  }
  return (
    <div className="readerNavMenu settingsPage" key="emailLink">
      <div className="content">
        <div className="contentInner">
          {/* Same layout as the confirmation steps in developer settings: no box, icon, title, one action. */}
          <div className="devPocPage devPocEmailConfirmed">
            {announcer}
            <div className="devE-wrap devE-standalone">
              <section className="devE-card" aria-labelledby="devELinkTitle">
                <div className="devE-head">
                  <span className={'devE-ico' + (content.ok ? ' ok' : '')} aria-hidden="true">
                    {content.ok ? <ECheckIcon size={24} /> : <EMailIcon size={24} />}
                  </span>
                  <h1 className="devE-title" id="devELinkTitle">
                    <InterfaceText text={content.title} />
                  </h1>
                  <p className="devE-lead devE-leadCenter">
                    <InterfaceText text={content.body} />
                  </p>
                </div>
                <div className="devE-form">
                  {content.action}
                  {error ? (
                    <p className="devE-hint devE-hintCenter devE-errorText" role="alert">
                      {error}
                    </p>
                  ) : null}
                </div>
              </section>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

export default SettingsPage;
