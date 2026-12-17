import React, { useCallback, useEffect, useRef, useState } from 'react';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';
import ToggleSwitch from './common/ToggleSwitch.jsx';

// The Library Assistant tab of Settings. The assistant's on/off is a Sefaria profile setting, saved at once.
// Every change saves on its own; the page header says "Saving changes…", then "Changes saved".
// Strings are Weblate keys ("assistant_settings.*") in the interface language.
// A write that gets no answer in this time fails, so the header does not stay on "Saving changes…".
export const MUTATION_TIMEOUT_MS = 20000;

const L = (id) => Sefaria._v({ en: Sefaria._keyedString(id, 'en'), he: Sefaria._keyedString(id, 'he') });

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
};

const T = ({ children }) => <InterfaceText text={{ en: children, he: children }} />;

/* A label with its switch at the end of the row. */
const SwitchRow = ({ name, label, on, onChange }) => (
  <div className="laSwitchRow">
    <div className="laSwitchText">
      <span className="laSwitchLabel" id={`${name}-label`}>
        <T>{label}</T>
      </span>
    </div>
    <ToggleSwitch name={name} isChecked={!!on} onChange={(e) => onChange(e.target.checked)} />
  </div>
);

/* Top right of the page header. Nothing until the first change. The element stays in the page, so a screen reader
   announces the text whenever it appears. */
const SaveStatus = ({ saving, saved }) => (
  <p
    className={'laSaveStatus' + (saved === 'fail' && !saving ? ' laSaveStatusFail' : '')}
    role="status"
    aria-live="polite"
  >
    {saving ? (
      <>
        <span className="laSpinner" aria-hidden="true" />
        <T>{STRINGS.saving}</T>
      </>
    ) : saved === 'fail' ? (
      <T>{STRINGS.notSaved}</T>
    ) : saved ? (
      <>
        <svg className="laSavedIcon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
          <path d="M20 6 9 17l-5-5" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
        </svg>
        <T>{STRINGS.saved}</T>
      </>
    ) : null}
  </p>
);

const LibraryAssistantSettings = (props) => {
  const [assistantOn, setAssistantOn] = useState(!!props.libraryAssistantEnabled);
  const [settingError, setSettingError] = useState(null);
  const [pending, setPending] = useState(0);
  const [saved, setSaved] = useState(false);
  const inFlight = useRef(false);
  // The server's value as last confirmed, and a value chosen while a save was running (sent when it ends).
  const acked = useRef(!!props.libraryAssistantEnabled);
  const wantedAssistant = useRef(null);
  const tabMounted = useRef(true);
  useEffect(
    () => () => {
      tabMounted.current = false;
    },
    []
  );
  // Follow the acknowledged setting (a save that finished after this panel was remounted updates the page, not
  // this panel's own request), except while this panel's own optimistic change is in flight.
  useEffect(() => {
    acked.current = !!props.libraryAssistantEnabled;
    if (!inFlight.current) setAssistantOn(!!props.libraryAssistantEnabled);
  }, [props.libraryAssistantEnabled]);
  // `result`: 'ok' or 'fail' when a save of `kind` ends. The header says "Changes saved" only when no kind's latest
  // save failed.
  const failedKinds = useRef(new Set());
  const onSaving = useCallback((delta, result, kind = 'other') => {
    // A write still running when the tab is gone finishes after it.
    if (!tabMounted.current) return;
    setPending((n) => Math.max(0, n + delta));
    if (!result) return;
    if (result === 'fail') failedKinds.current.add(kind);
    else failedKinds.current.delete(kind);
    setSaved(failedKinds.current.size ? 'fail' : 'ok');
  }, []);

  // Saves at once, with no page reload. Turning it off reaches ReaderApp (onAssistantChanged), which hides the widget.
  // Turning it on shows the widget again only if the page was loaded with it: the token it needs comes with the next
  // page load.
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
    const fail = () => {
      inFlight.current = false;
      onSaving(-1, 'fail', 'assistant');
      const waiting = wantedAssistant.current !== null;
      sendNextAssistant();
      if (!tabMounted.current) return;
      setSettingError(STRINGS.settingFailed);
      if (!waiting) setAssistantOn(acked.current);
    };
    // Anything but a JSON object without an error (a login page handed back with status 200 when the session
    // ended, for one) is a failure.
    const isJsonAnswer = (data) => typeof data === 'object' && data !== null;
    // jQuery, so the page's CSRF setup applies; the endpoint takes a form field named "json".
    const request = $.ajax({
      url: '/api/profile',
      method: 'POST',
      data: { json: JSON.stringify({ settings: { library_assistant: on } }) },
      timeout: MUTATION_TIMEOUT_MS,
      success: (data) => {
        if (!isJsonAnswer(data) || data.error) {
          fail();
          return;
        }
        inFlight.current = false;
        acked.current = on;
        onSaving(-1, 'ok', 'assistant');
        if (props.onAssistantChanged) props.onAssistantChanged(on);
        sendNextAssistant();
      },
    });
    if (request && request.fail) request.fail(fail);
  };

  return (
    <div className="devPocPage laTabPage">
      <div className="laSettings">
        <header className="laPageHeader">
          <h1>
            <T>{STRINGS.title}</T>
          </h1>
          <SaveStatus saving={pending > 0} saved={saved} />
        </header>

        <section className="laCard" id="libraryAssistantSetting" aria-labelledby="laAssistant-label">
          <SwitchRow name="laAssistant" label={STRINGS.assistant} on={assistantOn} onChange={setAssistant} />
          {settingError ? (
            <p className="laMessage laError" role="alert">
              {settingError}
            </p>
          ) : null}
        </section>
      </div>
    </div>
  );
};

export default LibraryAssistantSettings;
