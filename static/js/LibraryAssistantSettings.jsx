import React, { useCallback, useEffect, useRef, useState } from 'react';
import { chatbotApiBaseUrl, laSettings } from './chatbotApi';
import AssistantAnalytics, { errorCode, sourceFromLink } from './assistantSettingsAnalytics';
import Sefaria from './sefaria/sefaria';
import $ from './sefaria/sefariaJquery';
import { InterfaceText } from './Misc';
import Input from './common/Input.jsx';
import ToggleSwitch from './common/ToggleSwitch.jsx';
import { useDialogKeys } from './common/useDialogKeys';

// The Library Assistant tab of Settings. The assistant's on/off is a Sefaria profile setting; the Profile and the
// Instructions live in the assistant's own service and are read and written over HTTP with the same signed user
// token the widget gets (chatbotApi.laSettings). Switches save on their own, Instructions on Update or Clear; the
// page header says "Saving changes…", then "Changes saved". Strings are Weblate keys ("assistant_settings.*") in the
// interface language.
const MAX_TEXT = 300;
// A translated Help Center address is used only when it points at the Help Center.
const HELP_CENTER_PREFIX = 'https://help.sefaria.org/';
const HELP_CENTER_FALLBACK = 'https://help.sefaria.org/hc/en-us';
// The first read gives up after this long, so a server that never answers ends in an error with Try again, not an
// endless "Loading…".
export const LOAD_TIMEOUT_MS = 15000;
// Where to look for the Profile after a reply (the backend writes it about 20s later), and the least gap between
// refreshes on returning to the tab.
const PROFILE_CHECKS_MS = [5000, 15000, 30000, 60000];
const PROFILE_RETURN_THROTTLE_MS = 5000;
// A write that gets no answer in this time fails, so the header does not stay on "Saving changes…".
export const MUTATION_TIMEOUT_MS = 20000;

const L = (id, params = {}) =>
  Object.entries(params).reduce(
    (str, [name, v]) => str.split('{' + name + '}').join(v),
    Sefaria._v({ en: Sefaria._keyedString(id, 'en'), he: Sefaria._keyedString(id, 'he') })
  );
// A key Weblate has not delivered yet falls back to another, so the page never shows a raw key.

const STRINGS = {
  get title() {
    return L('assistant_settings.page.title');
  },
  get assistant() {
    return L('assistant_settings.assistant.label');
  },
  get saving() {
    return L('assistant_settings.save_status.saving');
  },
  get saved() {
    return L('assistant_settings.save_status.saved');
  },
  get notSaved() {
    return L('assistant_settings.save_status.not_saved');
  },
  get settingFailed() {
    return L('assistant_settings.assistant.save_failed.error');
  },
  get personalized() {
    return L('assistant_settings.personalized.title');
  },
  get personalizedAbout() {
    return L('assistant_settings.personalized.body');
  },
  get learnMore() {
    return L('assistant_settings.personalized.learn_more.link');
  },
  // The Help Center address lives in Weblate so Hebrew can point to the Hebrew article.
  get learnMoreUrl() {
    const url = L('assistant_settings.personalized.learn_more.url');
    return url.startsWith(HELP_CENTER_PREFIX) ? url : HELP_CENTER_FALLBACK;
  },
  get newTab() {
    return ' ' + L('developer.common.opens_in_new_tab.aria');
  },
  get turnOn() {
    return L('assistant_settings.assistant.off.hint');
  },
  get loading() {
    return L('assistant_settings.loading');
  },
  get profile() {
    return L('assistant_settings.profile.title');
  },
  get profileAbout() {
    return L('assistant_settings.profile.hint');
  },
  get profileEmpty() {
    return L('assistant_settings.profile.empty.body');
  },
  get justUpdated() {
    return L('assistant_settings.profile.just_updated.label');
  },
  get clear() {
    return L('assistant_settings.profile.clear.button');
  },
  get clearTitle() {
    return L('assistant_settings.clear_profile_dialog.title');
  },
  get clearText() {
    return L('assistant_settings.clear_profile_dialog.body');
  },
  get clearConfirm() {
    return L('assistant_settings.clear_profile_dialog.confirm.button');
  },
  get clearInstructionsTitle() {
    return L('assistant_settings.clear_instructions_dialog.title');
  },
  get clearInstructionsText() {
    return L('assistant_settings.clear_instructions_dialog.body');
  },
  get clearInstructionsConfirm() {
    return L('assistant_settings.clear_instructions_dialog.confirm.button');
  },
  get cancel() {
    return L('developer.common.cancel.button');
  },
  get editLabel() {
    return L('assistant_settings.profile.edit.label');
  },
  get update() {
    return L('assistant_settings.profile.edit.button');
  },
  get updating() {
    return L('assistant_settings.profile.edit.busy.button');
  },
  get editRefused() {
    return L('assistant_settings.profile.edit.refused.error');
  },
  get instructions() {
    return L('assistant_settings.instructions.title');
  },
  get instructionsAbout() {
    return L('assistant_settings.instructions.hint');
  },
  get instructionsPlaceholder() {
    return L('assistant_settings.instructions.placeholder');
  },
  get tooLong() {
    return L('assistant_settings.instructions.too_long.error', { max: MAX_TEXT });
  },
  get updateInstructions() {
    return L('assistant_settings.instructions.edit.button');
  },
  get clearInstructions() {
    return L('assistant_settings.instructions.clear.button');
  },
  get notAvailable() {
    return L('assistant_settings.errors.not_available.error');
  },
  get onWithoutToken() {
    return L('assistant_settings.errors.no_token.body');
  },
  get signIn() {
    return L('assistant_settings.errors.sign_in_again.error');
  },
  get quota() {
    return L('assistant_settings.errors.too_many_changes.error');
  },
  get unreachable() {
    return L('assistant_settings.errors.unreachable.error');
  },
  get tryAgain() {
    return L('assistant_settings.errors.try_again.button');
  },
};

const T = ({ children }) => <InterfaceText text={{ en: children, he: children }} />;

// The message for a failed call. A 404 here is a later call: the first read's 404 means "no personalization" and
// is handled apart.
const errorMessage = (e) => {
  if (e && e.status === 404) return STRINGS.notAvailable;
  if (e && e.status === 401) return STRINGS.signIn;
  if (e && e.status === 429) return STRINGS.quota;
  if (e && e.status === 400 && e.body && e.body.error === 'too_long')
    return L('assistant_settings.errors.too_long.error', { max: e.body.max ?? MAX_TEXT });
  return STRINGS.unreachable;
};

const formatTime = (value) => {
  const date = new Date(value);
  return isNaN(date)
    ? String(value)
    : date.toLocaleString(Sefaria.interfaceLang === 'hebrew' ? 'he-IL' : 'en-US', {
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
      });
};
// Who last changed it, as a whole sentence per author so each translates as one string.
const PROFILE_AUTHOR = { la: 'by_assistant', you_la: 'by_assistant_on_request', you: 'by_you' };
const lastUpdated = (updatedAt, by) =>
  updatedAt
    ? L(`assistant_settings.last_updated.${by || 'no_author'}`, { time: formatTime(updatedAt) })
    : L('assistant_settings.last_updated.never');

// The Profile is markdown-ish text: "# Heading" lines and paragraphs under them. Rendered as plain text
// nodes (never as HTML).
export const parseSections = (text) => {
  const sections = [];
  let current = null;
  (text || '').split('\n').forEach((line) => {
    const heading = /^\s*#{1,6}\s+(.*\S)\s*$/.exec(line);
    if (heading) {
      current = { heading: heading[1], body: [] };
      sections.push(current);
    } else if (line.trim() || current) {
      if (!current) {
        current = { heading: null, body: [] };
        sections.push(current);
      }
      current.body.push(line.trimEnd());
    }
  });
  // A section keeps its line breaks and its blank-line paragraph breaks (several blank lines count as one);
  // `body` is the whole section text, so changedSectionIndex compares whole sections.
  return sections.map((s) => ({
    ...s,
    body: s.body
      .join('\n')
      .replace(/\n{3,}/g, '\n\n')
      .trim(),
  }));
};
// A section's paragraphs: its body split on blank lines. Each renders as its own <p> (single line breaks are kept
// by CSS white-space: pre-wrap).
const paragraphsOf = (body) => (body ? body.split('\n\n') : []);
// Sections are matched by heading and by how many times it has appeared so far, so a repeated heading does not
// collide; the untitled first section (heading null) is matched like any other.
const sectionKeys = (sections) => {
  const seen = new Map();
  return sections.map((s) => {
    const n = seen.get(s.heading) || 0;
    seen.set(s.heading, n + 1);
    return `${s.heading === null ? '' : `#${s.heading}`}@${n}`;
  });
};
// The index (in the new Profile) of the first section whose text changed, or that is new (for "Just updated");
// null when nothing changed.
export const changedSectionIndex = (before, after) => {
  const prev = parseSections(before);
  const prevKeys = sectionKeys(prev);
  const old = new Map(prev.map((s, i) => [prevKeys[i], s.body]));
  const next = parseSections(after);
  const nextKeys = sectionKeys(next);
  const hit = next.findIndex((s, i) => old.get(nextKeys[i]) !== s.body);
  return hit === -1 ? null : hit;
};

// Whether a server reply is a usable State: everything the panel reads on render must be there.
const isState = (res) =>
  !!res &&
  !!res.instructions &&
  typeof res.instructions === 'object' &&
  !!res.profile &&
  typeof res.profile === 'object';

// A refused edit may come back without a State; anything else must be one.
const acceptEdit = (res) => isState(res) || (!!res && !!res.edit && res.edit.status === 'refused');

// The chat's "Configure here" links to #personalization, "Learn more" to #about-personalization.
const currentHash = () => {
  try {
    return window.location.hash;
  } catch (e) {
    return '';
  }
};
const scrollToId = (id) => {
  const el = typeof document !== 'undefined' && document.getElementById(id);
  if (el && el.scrollIntoView) el.scrollIntoView({ block: 'start' });
};

/* ---------- Pieces ---------- */

/* A label (and a helper line) with its switch at the end of the row. */
const SwitchRow = ({ name, label, hint, on, onChange }) => (
  <div className="laSwitchRow">
    <div className="laSwitchText">
      <span className="laSwitchLabel" id={`${name}-label`}>
        <T>{label}</T>
      </span>
      {hint ? (
        <p className="laHint" id={`${name}-hint`}>
          <T>{hint}</T>
        </p>
      ) : null}
    </div>
    <ToggleSwitch name={name} isChecked={!!on} onChange={(e) => onChange(e.target.checked)} />
  </div>
);

/* A card title with its switch on the same row: the title is the switch's label. Without `onChange` (the card
   is still loading) the switch's place stays empty, so the head keeps its height. */
const CardHead = ({ name, title, hint, on, disabled, onChange }) => (
  <div className="laCardHead">
    <div className="laCardHeadText">
      <h3 className="laCardTitle" id={`${name}-label`}>
        <T>{title}</T>
      </h3>
      {hint ? (
        <p className="laHint" id={`${name}-hint`}>
          <T>{hint}</T>
        </p>
      ) : null}
    </div>
    {onChange ? (
      <ToggleSwitch name={name} isChecked={!!on} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
    ) : (
      <span className="laSwitchPlaceholder" aria-hidden="true" />
    )}
  </div>
);

/* The count is read with its field (aria-describedby), not announced on every keystroke. */
const Counter = ({ id, length }) => (
  <span className={'laCount' + (length > MAX_TEXT ? ' laCountOver' : '')}>
    <span aria-hidden="true">{`${length} / ${MAX_TEXT}`}</span>
    <span className="sr-only" id={id}>
      {L('assistant_settings.character_count.aria', { count: length, max: MAX_TEXT })}
    </span>
  </span>
);

/* Top right of the page header. Nothing until the first change. `draft`: the Instructions text is 'clean',
   'dirty' (typed, Update not clicked yet) or 'over' (too long, can't be sent: "Changes not saved"). A save running
   or a failed one is said even while typing; typing only holds back "Changes saved". The element stays in the
   page, so a screen reader announces the text whenever it appears. */
const SaveStatus = ({ saving, saved, draft = 'clean' }) => (
  <p
    className={'laSaveStatus' + ((saved === 'fail' && !saving) || draft === 'over' ? ' laSaveStatusFail' : '')}
    role="status"
    aria-live="polite"
  >
    {draft === 'over' ? (
      <T>{STRINGS.notSaved}</T>
    ) : saving ? (
      <>
        <span className="laSpinner" aria-hidden="true" />
        <T>{STRINGS.saving}</T>
      </>
    ) : saved === 'fail' ? (
      <T>{STRINGS.notSaved}</T>
    ) : saved && draft !== 'dirty' ? (
      <>
        <svg className="laSavedIcon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
          <path d="M20 6 9 17l-5-5" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
        </svg>
        <T>{STRINGS.saved}</T>
      </>
    ) : null}
  </p>
);

/* Developer settings' delete dialog: the same keys and focus (Cancel first, Escape closes). Clear profile and
   Clear instructions each pass their own title, text and confirm label. */
const ClearDialog = ({ title, text, confirm, onClear, onCancel }) => {
  const cancelRef = useRef(null);
  useDialogKeys(cancelRef, onCancel);
  return (
    <div
      className="devPocModalStage laDialogStage"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="laClearTitle"
      aria-describedby="laClearText"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onCancel();
        }
      }}
    >
      <section className="laDialog">
        <h3 id="laClearTitle">
          <T>{title}</T>
        </h3>
        <p id="laClearText">
          <T>{text}</T>
        </p>
        <div className="laDialogActions">
          <button type="button" className="laButton laButtonDanger" onClick={onClear}>
            <T>{confirm}</T>
          </button>
          <button type="button" className="laButton laButtonSecondary" ref={cancelRef} onClick={onCancel}>
            <T>{STRINGS.cancel}</T>
          </button>
        </div>
      </section>
    </div>
  );
};

// The Profile card's height when it was last shown on this device, so the placeholder can be as tall. Only a number.
export const PROFILE_HEIGHT_KEY = 'laProfileCardHeight';
const readProfileHeight = () => {
  try {
    return Number(window.localStorage.getItem(PROFILE_HEIGHT_KEY)) || null;
  } catch (e) {
    return null;
  }
};
const rememberProfileHeight = (height) => {
  try {
    if (height) window.localStorage.setItem(PROFILE_HEIGHT_KEY, String(Math.round(height)));
  } catch (e) {
    // no storage: the placeholder keeps its default height
  }
};

/* The Profile and Instructions cards while the first read is out: their titles and texts are known, so they are on
   the page at once, each body a gray placeholder as tall as what replaces it, so nothing moves when the data arrives:
   the Profile's last height on this device, else the height of an empty one. One status line says it is loading. */
const SkeletonLines = ({ count }) => (
  <>
    {Array.from({ length: count }, (_, i) => (
      <span key={i} className="laSkeletonLine" />
    ))}
  </>
);
const PersonalizationSkeleton = () => {
  // Set after mount: the server render has no storage, and the first render must match it.
  const [profileHeight, setProfileHeight] = useState(null);
  useEffect(() => setProfileHeight(readProfileHeight()), []);
  return (
    <>
      <p className="sr-only" role="status">
        {STRINGS.loading}
      </p>
      <section
        className="laCard"
        id="profile"
        aria-busy="true"
        aria-labelledby="laProfile-label"
        style={profileHeight ? { minHeight: profileHeight } : undefined}
      >
        <CardHead name="laProfile" title={STRINGS.profile} hint={STRINGS.profileAbout} />
        <div className="laBody" aria-hidden="true">
          <div className="laSkeleton laSkeletonProfile">
            <SkeletonLines count={2} />
          </div>
        </div>
      </section>
      <section className="laCard" id="instructions" aria-busy="true" aria-labelledby="laInstructions-label">
        <CardHead name="laInstructions" title={STRINGS.instructions} hint={STRINGS.instructionsAbout} />
        <div className="laBody" aria-hidden="true">
          <span className="laSkeletonBlock laSkeletonText" />
          <span className="laSkeletonLine laSkeletonMeta" />
        </div>
      </section>
    </>
  );
};

/* ---------- Personalized answers: Profile and Instructions ---------- */

// The actions that write a setting or the profile.
const SAVE_ACTIONS = new Set(['toggle', 'set_instructions', 'clear_profile', 'edit_profile']);

const Personalization = ({ base, token, off, onSaving, onDirty, onUnavailable, active }) => {
  const profileCard = useRef(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [inFlight, setInFlight] = useState(0);
  const busy = inFlight > 0;
  const [draft, setDraft] = useState('');
  const savedDraft = useRef('');
  const latestDraft = useRef('');
  // The last Instructions text sent (queuedDraft), as state too, so Update and Clear know when there is nothing to do.
  const [queued, setQueued] = useState('');
  const [confirmClear, setConfirmClear] = useState(false);
  const [confirmClearInstructions, setConfirmClearInstructions] = useState(false);
  const [editRequest, setEditRequest] = useState('');
  const [editing, setEditing] = useState(false);
  // Set at once (state lags a render), so a double click or a second Enter cannot send the edit twice.
  const editSending = useRef(false);
  const [refusal, setRefusal] = useState(null);
  const [changed, setChanged] = useState(null);
  // A switch stays clickable while something saves and shows what the reader chose until its own save, queued
  // behind the others, is answered; then the server's value.
  const [wanted, setWanted] = useState({});
  const wantedSeq = useRef({});
  const flip = (key, value, action, body) => {
    const seq = (wantedSeq.current[key] || 0) + 1;
    wantedSeq.current[key] = seq;
    setWanted((w) => ({ ...w, [key]: value }));
    Promise.resolve(act(action, body)).finally(() => {
      if (!mounted.current || wantedSeq.current[key] !== seq) return;
      setWanted((w) => {
        const rest = { ...w };
        delete rest[key];
        return rest;
      });
    });
  };
  const chosen = (key, serverValue) => (key in wanted ? wanted[key] : serverValue);
  const mounted = useRef(true);
  // Every mutating action runs one after another through this chain, so replies land in the order the actions were
  // sent and an older State can never replace a newer one.
  const queue = useRef(Promise.resolve());
  // Writes still waiting in, or running through, the queue.
  const outstanding = useRef(0);
  // Goes up when a write or a quiet refresh starts. A refresh applies its answer only if nothing started after it,
  // so an older read never replaces the State a later write (or a later read) brought.
  const version = useRef(0);
  // The last instructions text put on the queue (not the last one acknowledged): Update sends the field whenever it
  // differs from it, which includes going back to the acknowledged text while a write is still out.
  const queuedDraft = useRef('');
  const setQueuedDraft = (text) => {
    queuedDraft.current = text;
    setQueued(text);
  };
  // Instructions are sent only by Update or Clear: while the field holds text not sent, leaving the page asks first.
  useEffect(() => {
    if (draft === queued) return undefined;
    const onBeforeUnload = (e) => {
      e.preventDefault();
      e.returnValue = '';
    };
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [draft, queued]);
  useEffect(() => {
    // Set here too, so a StrictMode unmount and remount does not leave it false.
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  // Runs one action. On success returns the response; `accept` says what a usable reply looks like
  // (a State by default). On failure, or a reply that is not usable, sets the message and returns null.
  // Writes count as saves for the header's status and run one after another; reads do not.
  // Analytics (assistantSettingsAnalytics.js): one action_completed per answer to a switch, Update profile or Clear
  // profile, and one per Instructions save (sent only by Update or Clear).
  const reportOutcome = useRef(() => {});
  reportOutcome.current = (action, body, res, failure) => {
    if (action === 'toggle' && body && (body.target === 'profile' || body.target === 'instructions')) {
      AssistantAnalytics.completed(`${body.target}_${body.enabled ? 'enabled' : 'disabled'}`, failure);
    } else if (action === 'clear_profile') {
      AssistantAnalytics.completed('profile_cleared', failure);
    } else if (action === 'edit_profile') {
      const refused = !!res && !!res.edit && res.edit.status === 'refused';
      AssistantAnalytics.completed('profile_updated', refused ? 'refused' : failure);
    } else if (action === 'set_instructions') {
      AssistantAnalytics.completed(body && body.text ? 'instructions_saved' : 'instructions_cleared', failure);
    }
  };
  const call = useCallback(
    async (action, body, accept = isState, sendOpts = {}) => {
      const saves = SAVE_ACTIONS.has(action);
      const saveKey = action === 'toggle' ? `toggle:${body && body.target}` : action;
      if (mounted.current) {
        setError(null);
        setInFlight((n) => n + 1);
      }
      if (saves) {
        version.current += 1;
        onSaving(1);
      }
      // 'ok', 'fail', or null when the server answered but made no change (a refused edit): neither saved nor failed.
      let result = 'fail';
      let res;
      let failure = null;
      const send = () =>
        laSettings(
          base,
          token,
          action,
          body,
          action === 'get' ? { timeoutMs: LOAD_TIMEOUT_MS } : { timeoutMs: MUTATION_TIMEOUT_MS, ...sendOpts }
        );
      try {
        if (saves) {
          // Nothing outstanding: send right now.
          const idle = outstanding.current === 0;
          outstanding.current += 1;
          const turn = idle ? Promise.resolve(send()) : queue.current.then(send);
          queue.current = turn.catch(() => {});
          res = await turn;
        } else {
          res = await send();
        }
        if (!accept(res)) throw new Error('unexpected response');
        result = res && res.edit && res.edit.status === 'refused' ? null : 'ok';
        return res;
      } catch (e) {
        failure = errorCode(e);
        if (!mounted.current) return null;
        // The server has not switched personalization on: there is nothing to show, and no error either.
        if (e && e.status === 404 && action === 'get') onUnavailable();
        else setError(errorMessage(e));
        return null;
      } finally {
        if (saves) outstanding.current -= 1;
        if (mounted.current) setInFlight((n) => Math.max(0, n - 1));
        if (saves) onSaving(-1, result, saveKey);
        reportOutcome.current(action, body, result === 'fail' ? null : res, failure);
      }
    },
    [base, token, onSaving, onUnavailable]
  );

  const [loadAttempt, setLoadAttempt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const res = await call('get');
      if (cancelled || !res) return;
      setData(res);
      setDraft(res.instructions.text || '');
      savedDraft.current = res.instructions.text || '';
      latestDraft.current = res.instructions.text || '';
      setQueuedDraft(res.instructions.text || '');
    })();
    return () => {
      cancelled = true;
    };
  }, [call, loadAttempt]);

  // The backend writes the Profile a little after a reply, so the open page asks again after a reply, on coming back
  // to the tab, and when this tab is shown. A quiet read: no busy state, no page error, and never over unsaved or
  // in-flight edits. Returns the Profile's updatedAt (undefined when nothing was applied).
  const dataRef = useRef(null);
  dataRef.current = data;
  const refresh = useCallback(async () => {
    if (outstanding.current > 0 || !mounted.current) return;
    version.current += 1;
    const mine = version.current;
    let res;
    try {
      res = await laSettings(base, token, 'get', {}, { timeoutMs: LOAD_TIMEOUT_MS });
    } catch (e) {
      return;
    }
    if (!isState(res) || !mounted.current || outstanding.current > 0 || version.current !== mine) return;
    setData(res);
    if (latestDraft.current === savedDraft.current && outstanding.current === 0) {
      const text = res.instructions.text || '';
      setDraft(text);
      savedDraft.current = text;
      latestDraft.current = text;
      setQueuedDraft(text);
    }
    return res.profile.updatedAt;
  }, [base, token]);
  const prevActive = useRef(active);
  useEffect(() => {
    const was = prevActive.current;
    prevActive.current = active;
    if (!active || off) return;
    const on = () => !!dataRef.current && dataRef.current.profile.enabled;
    if (!was && on()) refresh();
    let timers = [];
    const stop = () => {
      timers.forEach(clearTimeout);
      timers = [];
    };
    const onMessage = () => {
      if (!on()) return;
      stop();
      const before = dataRef.current.profile.updatedAt;
      let found = false;
      PROFILE_CHECKS_MS.forEach((ms) => {
        timers.push(
          setTimeout(async () => {
            if (found) return;
            const updatedAt = await refresh();
            if (updatedAt !== undefined && updatedAt !== before) {
              found = true;
              stop();
            }
          }, ms)
        );
      });
    };
    let last = 0;
    const onReturn = () => {
      if (document.hidden || !on() || Date.now() - last < PROFILE_RETURN_THROTTLE_MS) return;
      last = Date.now();
      refresh();
    };
    document.addEventListener('chatbot:message_sent', onMessage);
    document.addEventListener('visibilitychange', onReturn);
    window.addEventListener('focus', onReturn);
    return () => {
      stop();
      document.removeEventListener('chatbot:message_sent', onMessage);
      document.removeEventListener('visibilitychange', onReturn);
      window.removeEventListener('focus', onReturn);
    };
  }, [active, off, refresh]);

  // Arriving from the chat's "Configure here" (#personalization) lands on the Profile. The hash is read when the tab
  // becomes active, once per activation (the panel is mounted hidden, so nothing could scroll before that). The
  // Profile card is on the page from the start, so it can be scrolled to before its data has arrived.
  const scrolled = useRef(false);
  useEffect(() => {
    if (!active) {
      scrolled.current = false;
      return;
    }
    if (scrolled.current) return;
    scrolled.current = true;
    const hash = currentHash();
    if (hash === '#personalization' || hash === '#profile') scrollToId('profile');
    if (hash === '#about-personalization') scrollToId('about-personalization');
  }, [active]);
  // A dialog left open on a tab that was switched away from would keep taking the Tab key.
  useEffect(() => {
    if (!active) {
      setConfirmClear(false);
      setConfirmClearInstructions(false);
    }
  }, [active]);

  const act = async (action, body, accept, sendOpts) => {
    const res = await call(action, body, accept, sendOpts);
    if (mounted.current && isState(res)) setData(res);
    return res;
  };

  // Queues one write of `text`. `savedDraft` moves only when the reply is a usable State; a write that fails frees
  // its text to be sent again.
  const enqueueDraft = async (text) => {
    setQueuedDraft(text);
    // Every instructions write is keepalive (the text is at most MAX_TEXT characters), so one still running when
    // the page unloads is not cancelled.
    const res = await act('set_instructions', { text }, isState, { keepalive: true });
    if (res) savedDraft.current = text;
    else if (queuedDraft.current === text && mounted.current) {
      setQueuedDraft(savedDraft.current);
      reportDraft(latestDraft.current);
    }
  };
  // Tells the header whether the typed text is waiting for Update ('dirty'), too long to be saved ('over'), or not.
  const reportDraft = (text) => {
    if (!onDirty) return;
    onDirty(text.length > MAX_TEXT ? 'over' : text !== queuedDraft.current ? 'dirty' : 'clean');
  };
  const onDraft = (text) => {
    setDraft(text);
    latestDraft.current = text;
    reportDraft(text);
    // Back to the saved text after a failed save: that failure no longer stands.
    if (text === savedDraft.current && text === queuedDraft.current) onSaving(0, 'settled', 'set_instructions');
  };
  // Update sends the field; Clear empties it and sends ''. Nothing is sent when the server already has (or is being
  // sent) that text, so a double click sends one write.
  const saveInstructions = (text) => {
    if (text !== latestDraft.current) onDraft(text);
    if (text === queuedDraft.current || text.length > MAX_TEXT) return;
    // Reported before the write starts, so the header goes from "nothing" straight to "Saving changes…".
    if (onDirty) onDirty('clean');
    enqueueDraft(text);
  };
  const sendEdit = async () => {
    const request = editRequest.trim();
    if (!request || busy || off || !data.profile.enabled || editSending.current) return;
    const before = data.profile.text;
    editSending.current = true;
    setEditing(true);
    setRefusal(null);
    setChanged(null);
    const res = await act('edit_profile', { request }, acceptEdit);
    editSending.current = false;
    if (!mounted.current) return;
    setEditing(false);
    if (!res) return;
    if (res.edit && res.edit.status === 'refused') {
      // One fixed message, not the model's own reason, so it reads the same every time and in Hebrew .
      setRefusal(STRINGS.editRefused);
      return;
    }
    setEditRequest((current) => (current.trim() === request ? '' : current));
    setChanged(changedSectionIndex(before, res.profile.text));
  };
  // When what is in the Profile card changes: its height is what the next visit's placeholder reserves.
  useEffect(() => {
    if (data && profileCard.current) rememberProfileHeight(profileCard.current.getBoundingClientRect().height);
  }, [data, active, refusal, changed]);
  if (!data) {
    return error ? (
      <div className="laCard">
        <p className="laMessage laError" role="alert">
          <T>{error}</T>
        </p>
        <div className="laActions">
          <button
            type="button"
            className="laButton laButtonSecondary"
            disabled={busy}
            onClick={() => setLoadAttempt((n) => n + 1)}
          >
            <T>{STRINGS.tryAgain}</T>
          </button>
        </div>
      </div>
    ) : (
      <PersonalizationSkeleton />
    );
  }

  const { instructions, profile } = data;
  const sections = parseSections(profile.text);
  const over = draft.length > MAX_TEXT;
  const profileOn = !!chosen('profile', profile.enabled) && !off;
  const instructionsOn = !!chosen('instructions', instructions.enabled) && !off;
  return (
    <>
      {error ? (
        <p className="laMessage laError" role="alert">
          <T>{error}</T>
        </p>
      ) : null}

      {/* Profile first: it changes without the user doing anything, and it is what the chat's "Configure here" link
          comes to check. */}
      <section className="laCard" id="profile" ref={profileCard} aria-labelledby="laProfile-label">
        <CardHead
          name="laProfile"
          title={STRINGS.profile}
          hint={STRINGS.profileAbout}
          on={profileOn}
          disabled={off}
          onChange={(enabled) => flip('profile', enabled, 'toggle', { target: 'profile', enabled })}
        />
        {/* Off: what's under the switch is grayed, so it's clear it isn't in effect. */}
        <div className={'laBody' + (profileOn ? '' : ' laBodyOff')}>
          {sections.length ? (
            <ul className="laProfileList">
              {sections.map((s, i) => (
                <li key={i} className="laProfileItem" dir="auto">
                  {s.heading ? <h4 className="laProfileHeading">{s.heading}</h4> : null}
                  {paragraphsOf(s.body).map((para, j) => (
                    <p key={j} className="laProfileBody laProfileParagraph">
                      {para}
                    </p>
                  ))}
                  {changed !== null && i === changed ? (
                    <span className="laBadge">
                      <T>{STRINGS.justUpdated}</T>
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <div className="laEmpty">
              <p className="laProfileBody">
                <T>{STRINGS.profileEmpty}</T>
              </p>
            </div>
          )}
          {/* An empty Profile shows only its empty text: nothing to date, clear or change yet. */}
          {sections.length ? (
            <>
              {/* Clear profile sits with what it clears: under the profile, beside when it was last updated. */}
              <div className="laProfileMetaRow">
                <p className="laMeta">{lastUpdated(profile.updatedAt, PROFILE_AUTHOR[profile.updatedBy])}</p>
                <button
                  type="button"
                  className="laButton laButtonDangerSecondary"
                  disabled={off || busy}
                  onClick={() => {
                    AssistantAnalytics.clicked('clear_profile');
                    setConfirmClear(true);
                  }}
                >
                  <T>{STRINGS.clear}</T>
                </button>
              </div>
              <div className="laEdit">
                <Input
                  id="laEdit"
                  label={STRINGS.editLabel}
                  multiline
                  rows={2}
                  maxLength={MAX_TEXT}
                  value={editRequest}
                  disabled={!profileOn}
                  dir="auto"
                  aria-describedby="laEdit-count"
                  fieldAddon={<Counter id="laEdit-count" length={editRequest.length} />}
                  onChange={(e) => setEditRequest(e.target.value)}
                  onKeyDown={(e) => {
                    // Not the Enter that confirms an IME composition
                    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                      e.preventDefault();
                      sendEdit();
                    }
                  }}
                  error={refusal}
                />
                <div className="laActions">
                  <button
                    type="button"
                    className="laButton laButtonPrimary"
                    aria-disabled={busy || !profileOn || !editRequest.trim() ? 'true' : undefined}
                    onClick={sendEdit}
                  >
                    <T>{editing ? STRINGS.updating : STRINGS.update}</T>
                  </button>
                </div>
              </div>
            </>
          ) : null}
        </div>
      </section>

      <section className="laCard" id="instructions" aria-labelledby="laInstructions-label">
        <CardHead
          name="laInstructions"
          title={STRINGS.instructions}
          hint={STRINGS.instructionsAbout}
          on={instructionsOn}
          disabled={off}
          onChange={(enabled) => flip('instructions', enabled, 'toggle', { target: 'instructions', enabled })}
        />
        <div className={'laBody' + (instructionsOn ? '' : ' laBodyOff')}>
          {/* Right under the field, one line: when it was last updated at the start, the count at the end (the count
              is read with the field). Under that, Update and Clear side by side. */}
          <div className="laEdit laInstructionsEdit">
            <div className="laFieldGroup">
              <Input
                id="laInstructionsText"
                multiline
                rows={4}
                aria-labelledby="laInstructions-label"
                placeholder={STRINGS.instructionsPlaceholder}
                value={draft}
                disabled={!instructionsOn}
                dir="auto"
                onChange={(e) => onDraft(e.target.value)}
                error={over ? STRINGS.tooLong : null}
                aria-describedby="laInstructionsText-count"
              />
              <div className="laFieldMeta">
                <p className="laMeta">{lastUpdated(instructions.updatedAt, instructions.updatedAt && 'by_you')}</p>
                <Counter id="laInstructionsText-count" length={draft.length} />
              </div>
            </div>
            <div className="laActions laInstructionsActions">
              <button
                type="button"
                id="laInstructionsUpdate"
                className="laButton laButtonPrimary"
                disabled={!instructionsOn || over || draft === queued}
                onClick={() => saveInstructions(latestDraft.current)}
              >
                <T>{STRINGS.updateInstructions}</T>
              </button>
              <button
                type="button"
                id="laInstructionsClear"
                className="laButton laButtonDangerSecondary"
                disabled={!instructionsOn || (!draft && !queued)}
                // Saved instructions are asked about first; text only typed, never sent, just empties.
                onClick={() => (queued ? setConfirmClearInstructions(true) : saveInstructions(''))}
              >
                <T>{STRINGS.clearInstructions}</T>
              </button>
            </div>
          </div>
        </div>
      </section>

      {confirmClear ? (
        <ClearDialog
          title={STRINGS.clearTitle}
          text={STRINGS.clearText}
          confirm={STRINGS.clearConfirm}
          onCancel={() => {
            AssistantAnalytics.clicked('cancel_clear_profile');
            setConfirmClear(false);
          }}
          onClear={async () => {
            setConfirmClear(false);
            setChanged(null);
            await act('clear_profile');
          }}
        />
      ) : null}
      {confirmClearInstructions ? (
        <ClearDialog
          title={STRINGS.clearInstructionsTitle}
          text={STRINGS.clearInstructionsText}
          confirm={STRINGS.clearInstructionsConfirm}
          onCancel={() => setConfirmClearInstructions(false)}
          onClear={() => {
            setConfirmClearInstructions(false);
            saveInstructions('');
          }}
        />
      ) : null}
    </>
  );
};

/* ---------- The tab ---------- */

const LibraryAssistantSettings = ({ active = true, ...props }) => {
  const base = chatbotApiBaseUrl(props);
  const token = props.chatbot_user_token;
  const [assistantOn, setAssistantOn] = useState(!!props.libraryAssistantEnabled);
  const [settingError, setSettingError] = useState(null);
  const [pending, setPending] = useState(0);
  const [saved, setSaved] = useState(false);
  const [draftState, setDraftState] = useState('clean');
  // False once the server answers that it has no personalization (a 404 on the first read): the tab then shows only
  // the assistant's own switch.
  const [personalizationAvailable, setPersonalizationAvailable] = useState(true);
  const onUnavailable = useCallback(() => setPersonalizationAvailable(false), []);
  const inFlight = useRef(false);
  // The server's value as last confirmed, and a value chosen while a save was running (sent when it ends).
  const acked = useRef(!!props.libraryAssistantEnabled);
  const wantedAssistant = useRef(null);
  const tabMounted = useRef(true);
  useEffect(() => {
    // Set here too, so a StrictMode unmount and remount does not leave it false.
    tabMounted.current = true;
    return () => {
      tabMounted.current = false;
    };
  }, []);
  // Follow the acknowledged setting (a save that finished after this panel was remounted updates the page, not
  // this panel's own request), except while this panel's own optimistic change is in flight.
  useEffect(() => {
    acked.current = !!props.libraryAssistantEnabled;
    if (!inFlight.current) setAssistantOn(!!props.libraryAssistantEnabled);
  }, [props.libraryAssistantEnabled]);
  // `result`: 'ok' or 'fail' when a save of `kind` (the action) ends. The header says "Changes saved" only when no
  // kind's latest save failed: a later toggle that succeeds does not hide unsaved instructions.
  const failedKinds = useRef(new Set());
  const onDirty = useCallback((state) => {
    if (tabMounted.current) setDraftState(state);
  }, []);
  // 'settled': the reader is back at what the server holds, so an earlier failure of `kind` no longer stands (and
  // nothing new is claimed as saved).
  const onSaving = useCallback((delta, result, kind = 'other') => {
    // A write queued at unmount finishes after the tab is gone.
    if (!tabMounted.current) return;
    setPending((n) => Math.max(0, n + delta));
    if (!result) return;
    if (result === 'settled') {
      // Nothing new was saved: with no failure left the header says nothing, not "Changes saved".
      if (failedKinds.current.delete(kind)) setSaved(failedKinds.current.size ? 'fail' : false);
      return;
    }
    if (result === 'fail') failedKinds.current.add(kind);
    else failedKinds.current.delete(kind);
    setSaved(failedKinds.current.size ? 'fail' : 'ok');
  }, []);

  // Saves at once, with no page reload. Turning it off reaches ReaderApp (onAssistantChanged), which hides the widget.
  // Turning it on shows the widget again only if the page was loaded with it, and the token personalization needs
  // arrives with the next page load: turned on from off, this page has no token yet (see `onWithoutToken`).
  // The switch stays clickable while it saves: a click during a save shows at once and is sent when the running
  // save ends, unless it puts back the value the server already has.
  const setAssistant = (on) => {
    setAssistantOn(on);
    setSettingError(null);
    if (inFlight.current) {
      wantedAssistant.current = on;
      return;
    }
    sendAssistant(on);
  };
  const sendNextAssistant = () => {
    const next = wantedAssistant.current;
    wantedAssistant.current = null;
    if (next !== null && next !== acked.current) sendAssistant(next);
  };
  const sendAssistant = (on) => {
    inFlight.current = true;
    onSaving(1);
    // `error`: a jqXHR when the request failed, or a code when the answer was not usable.
    const fail = (error) => {
      AssistantAnalytics.completed(
        on ? 'assistant_enabled' : 'assistant_disabled',
        typeof error === 'string' ? error : errorCode(error)
      );
      inFlight.current = false;
      const waiting = wantedAssistant.current !== null;
      // Clicked back to the value the server has while this save ran: nothing is lost, so no failure to report.
      const backToServer = waiting && wantedAssistant.current === acked.current;
      onSaving(-1, backToServer ? 'settled' : 'fail', 'assistant');
      sendNextAssistant();
      if (!tabMounted.current || backToServer) return;
      setSettingError(STRINGS.settingFailed);
      if (!waiting) setAssistantOn(acked.current);
    };
    // Anything but a JSON object without an error (a login page handed back with status 200 when the session
    // ended, for one) is a failure.
    const isJsonAnswer = (data) => typeof data === 'object' && data !== null;
    // jQuery, so the page's CSRF setup applies; the endpoint takes a form field named "json".
    const request = $.ajax({
      url: '/api/profile',
      type: 'POST',
      data: { json: JSON.stringify({ settings: { library_assistant: on } }) },
      timeout: MUTATION_TIMEOUT_MS,
      success: (data) => {
        if (!isJsonAnswer(data) || data.error) {
          fail(isJsonAnswer(data) ? 'server_error' : 'logged_out');
          return;
        }
        AssistantAnalytics.completed(on ? 'assistant_enabled' : 'assistant_disabled');
        inFlight.current = false;
        acked.current = on;
        onSaving(-1, 'ok', 'assistant');
        // A save sent after a failed one (a click made while it ran) clears that failure's message.
        if (tabMounted.current) setSettingError(null);
        if (props.onAssistantChanged) props.onAssistantChanged(on);
        sendNextAssistant();
      },
    });
    if (request && request.fail) request.fail(fail);
  };

  // Analytics: one flow per visit to this tab. The tab stays mounted while hidden, so the flow follows `active`.
  // The first visit came from the widget's link (?source=) or anything else (direct) when the page opened on this
  // tab; every later one from a click on the tab.
  const linkSource = useRef(undefined);
  if (linkSource.current === undefined) linkSource.current = typeof window === 'undefined' ? null : sourceFromLink();
  const openedOnTab = useRef(active);
  const visits = useRef(0);
  useEffect(() => {
    if (!active) {
      AssistantAnalytics.endFlow('settings_tab');
      return;
    }
    const first = visits.current === 0 && openedOnTab.current;
    visits.current += 1;
    AssistantAnalytics.startFlow(first ? linkSource.current || 'direct' : 'settings_tab');
  }, [active]);
  useEffect(() => () => AssistantAnalytics.endFlow('navigated'), []);

  const off = !assistantOn;
  // The Personalized answers section: with no API base, or once the server said it has no personalization, there is
  // none. Without a token the page cannot ask the server: that is the assistant just turned on from off, so the
  // section says its settings come with the next page load; a page loaded with the assistant off has no section.
  const canAsk = !!(token && base);
  const hasSection = !!base && personalizationAvailable && (canAsk || assistantOn);
  return (
    <div className="devPocPage laTabPage">
      <div className="laSettings">
        <header className="laPageHeader">
          <h1>
            <T>{STRINGS.title}</T>
          </h1>
          <SaveStatus saving={pending > 0} saved={saved} draft={draftState} />
        </header>

        <section className="laCard" id="libraryAssistantSetting" aria-labelledby="laAssistant-label">
          <SwitchRow
            name="laAssistant"
            label={STRINGS.assistant}
            hint={off && !!base && personalizationAvailable ? STRINGS.turnOn : null}
            on={assistantOn}
            onChange={setAssistant}
          />
          {settingError ? (
            <p className="laMessage laError" role="alert">
              <T>{settingError}</T>
            </p>
          ) : null}
        </section>

        {hasSection ? (
          // Assistant off: everything under the card grayed and out of reach.
          <div id="personalization" className={'laGroup' + (off ? ' laGroupOff' : '')} inert={off ? 'true' : undefined}>
            <div className="laSectionHead">
              <h2 className="laH2">
                <T>{STRINGS.personalized}</T>
              </h2>
              <p className="laHint" id="about-personalization">
                <T>{STRINGS.personalizedAbout}</T>{' '}
                <a
                  className="laLink"
                  href={STRINGS.learnMoreUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  onClick={() => AssistantAnalytics.clicked('learn_more', 'link')}
                >
                  <T>{STRINGS.learnMore}</T>
                  <span className="sr-only">{STRINGS.newTab}</span>
                </a>
              </p>
            </div>
            {canAsk ? (
              <Personalization
                base={base}
                token={token}
                off={off}
                onSaving={onSaving}
                onDirty={onDirty}
                onUnavailable={onUnavailable}
                active={active}
              />
            ) : (
              <section className="laCard">
                <p className="laHint">
                  <T>{STRINGS.onWithoutToken}</T>
                </p>
              </section>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
};

export default LibraryAssistantSettings;
