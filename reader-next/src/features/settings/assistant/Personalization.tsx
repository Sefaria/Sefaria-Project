import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { assistantSettingsAnalytics, errorCode } from "~/lib/analytics/assistant-settings";
import {
  callPersonalization,
  changedSectionIndex,
  isRefusedEdit,
  isState,
  parseSections,
  PersonalizationError,
  type PersonalizationAction,
  type PersonalizationState,
  type ProfileAuthor,
} from "~/lib/assistant/personalization";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { useStrings, type StringKey } from "~/lib/settings/strings";
import { Button } from "~/ui/Button/Button";
import { CardHead, ClearDialog, Counter, ErrorNote, MAX_TEXT, PersonalizationSkeleton, rememberProfileHeight, TextArea, type DraftState } from "./parts";
import styles from "./AssistantTab.module.css";

/** The first read gives up after this long, so a service that never answers ends in an error with Try again. */
export const LOAD_TIMEOUT_MS = 15_000;
/** A write without an answer fails after this long, so the page does not stay on "Saving changes…". */
export const MUTATION_TIMEOUT_MS = 20_000;
/** When to look for a new profile after the assistant replied (it is written about 20 seconds later)... */
const PROFILE_CHECKS_MS = [5_000, 15_000, 30_000, 60_000];
/** ...and the least time between looks when the reader comes back to the page. */
const PROFILE_RETURN_THROTTLE_MS = 5_000;

/** The actions that change something; the others only read. */
type Write = Exclude<PersonalizationAction, "get">;
export type SaveKind = "assistant" | "set_instructions" | "clear_profile" | "edit_profile" | "toggle:profile" | "toggle:instructions";
/** "settled": the reader is back at what the service holds, so an earlier failure no longer stands (and nothing new was saved). */
export type SaveResult = "ok" | "fail" | "settled";
export type OnSaving = (running: 1 | 0 | -1, result?: SaveResult | null, kind?: SaveKind) => void;

const AUTHOR: Record<ProfileAuthor, StringKey> = {
  la: "assistant_settings.last_updated.by_assistant",
  you_la: "assistant_settings.last_updated.by_assistant_on_request",
  you: "assistant_settings.last_updated.by_you",
};

export interface PersonalizationProps {
  base: string;
  token: string;
  /** The assistant itself is off: shown, but not in effect. */
  off: boolean;
  active: boolean;
  onSaving: OnSaving;
  onDraft: (state: DraftState) => void;
  /** The service has no personalization at all. */
  onUnavailable: () => void;
  onUnsaved: (unsaved: boolean) => void;
}

/**
 * What the assistant knows about the reader: the profile it keeps, and the instructions the reader writes. Both live in the
 * assistant's own service. Switches save on their own; instructions on Update or Clear.
 *
 * @feature AI-003 Chatbot user token and props
 */
export function Personalization({ base, token, off, active, onSaving, onDraft, onUnavailable, onUnsaved }: PersonalizationProps) {
  const t = useStrings();
  const hebrew = useInterfaceLang() === "hebrew";
  const [data, setData] = useState<PersonalizationState | null>(null);
  const [error, setError] = useState<PersonalizationError | null>(null);
  const [running, setRunning] = useState(0);
  const busy = running > 0;
  const [asking, setAsking] = useState<"profile" | "instructions" | null>(null); // which "Clear…?" dialog is open

  // ── the instructions' text: as typed, as last sent, as last acknowledged ──
  const [draft, setDraft] = useState("");
  const [queued, setQueued] = useState("");
  const text = useRef({ draft: "", queued: "", saved: "" });
  const setTexts = useCallback((change: Partial<typeof text.current>) => {
    Object.assign(text.current, change);
    setDraft(text.current.draft);
    setQueued(text.current.queued);
  }, []);

  const [request, setRequest] = useState("");
  const [editing, setEditing] = useState(false);
  const [refused, setRefused] = useState(false);
  const [changed, setChanged] = useState<number | null>(null);
  const editSending = useRef(false);

  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => void (mounted.current = false);
  }, []);
  // The token is renewed while the page is open (the assistant turned off and on): the next call takes the new one, nothing reloads.
  const latest = useRef({ token, data });
  useLayoutEffect(() => {
    latest.current = { token, data };
  });

  // Writes run one after another, so an older answer never replaces a newer one.
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const outstanding = useRef(0);
  // Goes up when a write or a quiet read starts: a quiet read's answer counts only if nothing started after it.
  const version = useRef(0);

  const fail = useCallback((e: unknown) => {
    const err = e instanceof PersonalizationError ? e : new PersonalizationError(0);
    if (mounted.current) setError(err);
    return err;
  }, []);

  /** One write, in its turn. Resolves to the answer, or null when it failed (its message is then on the page). */
  const write = async (action: Write, body: Record<string, unknown> = {}, opts: { kind: SaveKind; event: string; keepalive?: boolean }): Promise<unknown> => {
    setError(null);
    setRunning((n) => n + 1);
    version.current += 1;
    onSaving(1);
    const send = () => callPersonalization(base, latest.current.token, action, body, { timeoutMs: MUTATION_TIMEOUT_MS, keepalive: opts.keepalive });
    // with nothing before it, sent at once: a page that is closing right now runs nothing later
    const turn = outstanding.current === 0 ? send() : queue.current.then(send);
    outstanding.current += 1;
    queue.current = turn.catch(() => undefined);
    let res: unknown = null;
    let result: SaveResult | null = "ok";
    let code: string | null = null;
    try {
      res = await turn;
      if (action === "edit_profile" && isRefusedEdit(res)) {
        // answered, with nothing changed: neither saved nor failed
        result = null;
        code = "refused";
      } else if (!isState(res)) throw new PersonalizationError(0);
      if (isState(res) && mounted.current) setData(res);
    } catch (e) {
      res = null;
      result = "fail";
      code = errorCode(fail(e));
    }
    outstanding.current -= 1;
    if (mounted.current) setRunning((n) => n - 1);
    onSaving(-1, result, opts.kind);
    assistantSettingsAnalytics.completed(opts.event, code);
    return res;
  };

  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    callPersonalization(base, latest.current.token, "get", {}, { timeoutMs: LOAD_TIMEOUT_MS })
      .then((res) => {
        if (cancelled) return;
        if (!isState(res)) throw new PersonalizationError(0);
        setData(res);
        const saved = res.instructions.text ?? "";
        setTexts({ draft: saved, queued: saved, saved });
      })
      .catch((e: unknown) => {
        if (cancelled) return;
        // not switched on in this service: there is nothing to show, and nothing went wrong
        if (e instanceof PersonalizationError && e.status === 404) onUnavailable();
        else fail(e);
      });
    return () => {
      cancelled = true;
    };
  }, [base, attempt, fail, onUnavailable, setTexts]);

  /** Reads again without a sign of it, never over unsent text or a running write. Resolves to the profile's time when it was applied. */
  const refresh = useCallback(async (): Promise<string | null | undefined> => {
    if (outstanding.current > 0 || !mounted.current) return undefined;
    version.current += 1;
    const mine = version.current;
    const res = await callPersonalization(base, latest.current.token, "get", {}, { timeoutMs: LOAD_TIMEOUT_MS }).catch(() => null);
    if (!isState(res) || !mounted.current || outstanding.current > 0 || version.current !== mine) return undefined;
    setData(res);
    if (text.current.draft === text.current.saved) {
      const saved = res.instructions.text ?? "";
      setTexts({ draft: saved, queued: saved, saved });
    }
    return res.profile.updatedAt ?? null;
  }, [base, setTexts]);

  // The assistant rewrites the profile a little after a reply, so an open page looks again: after a reply, on coming back to the
  // browser tab, and on coming back to this settings tab.
  const wasActive = useRef(active);
  useEffect(() => {
    const cameBack = active && !wasActive.current;
    wasActive.current = active;
    if (!active || off) return undefined;
    const on = () => !!latest.current.data?.profile.enabled;
    if (cameBack && on()) void refresh();
    let timers: ReturnType<typeof setTimeout>[] = [];
    const stop = () => {
      timers.forEach(clearTimeout);
      timers = [];
    };
    const onMessage = () => {
      if (!on()) return;
      stop();
      const before = latest.current.data?.profile.updatedAt ?? null;
      timers = PROFILE_CHECKS_MS.map((ms) =>
        setTimeout(() => {
          void refresh().then((updatedAt) => {
            if (updatedAt !== undefined && updatedAt !== before) stop();
          });
        }, ms),
      );
    };
    let last = 0;
    const onReturn = () => {
      if (document.hidden || !on() || Date.now() - last < PROFILE_RETURN_THROTTLE_MS) return;
      last = Date.now();
      void refresh();
    };
    document.addEventListener("chatbot:message_sent", onMessage);
    document.addEventListener("visibilitychange", onReturn);
    window.addEventListener("focus", onReturn);
    return () => {
      stop();
      document.removeEventListener("chatbot:message_sent", onMessage);
      document.removeEventListener("visibilitychange", onReturn);
      window.removeEventListener("focus", onReturn);
    };
  }, [active, off, refresh]);

  const unsent = draft !== queued || request.trim() !== "";
  useEffect(() => onUnsaved(unsent), [unsent, onUnsaved]);
  useEffect(() => () => onUnsaved(false), [onUnsaved]);

  // ── switches: each shows what the reader chose until its own save is answered, then what the service holds ──
  const [wanted, setWanted] = useState<{ profile?: boolean; instructions?: boolean }>({});
  const flips = useRef({ profile: 0, instructions: 0 });
  const flip = async (target: "profile" | "instructions", enabled: boolean) => {
    const mine = ++flips.current[target];
    setWanted((w) => ({ ...w, [target]: enabled }));
    await write("toggle", { target, enabled }, { kind: `toggle:${target}`, event: `${target}_${enabled ? "enabled" : "disabled"}` });
    if (mounted.current && flips.current[target] === mine) setWanted((w) => ({ ...w, [target]: undefined }));
  };

  // ── instructions ──
  const reportDraft = () => {
    const { draft: typed, queued: sent } = text.current;
    onDraft(typed.length > MAX_TEXT ? "over" : typed !== sent ? "dirty" : "clean");
  };
  const onType = (typed: string) => {
    setTexts({ draft: typed });
    reportDraft();
    // back at the saved text after a failed save: that failure no longer stands
    if (typed === text.current.saved && typed === text.current.queued) onSaving(0, "settled", "set_instructions");
  };
  const saveInstructions = async (typed: string) => {
    if (typed !== text.current.draft) onType(typed);
    // nothing to do when the service has, or is being sent, this text: a double click sends one write
    if (typed === text.current.queued || typed.length > MAX_TEXT) return;
    setTexts({ queued: typed });
    onDraft("clean");
    // keepalive: a write still running when the page goes away is not cancelled
    const res = await write("set_instructions", { text: typed }, { kind: "set_instructions", event: typed ? "instructions_saved" : "instructions_cleared", keepalive: true });
    if (res) text.current.saved = typed;
    else if (text.current.queued === typed && mounted.current) {
      // free to be sent again
      setTexts({ queued: text.current.saved });
      reportDraft();
    }
  };

  // ── a request to change the profile, in the reader's words ──
  const sendEdit = async () => {
    const asked = request.trim();
    if (!asked || busy || !profileOn || editSending.current) return;
    const before = data?.profile.text;
    editSending.current = true;
    setEditing(true);
    setRefused(false);
    setChanged(null);
    const res = await write("edit_profile", { request: asked }, { kind: "edit_profile", event: "profile_updated" });
    editSending.current = false;
    if (!mounted.current) return;
    setEditing(false);
    if (!res) return;
    // one fixed message, not the model's own reason: the same every time, and in the reader's language
    if (isRefusedEdit(res)) return setRefused(true);
    setRequest((now) => (now.trim() === asked ? "" : now));
    if (isState(res)) setChanged(changedSectionIndex(before, res.profile.text));
  };

  // The assistant's "Configure here" opens this tab at #personalization, "Learn more" at #about-personalization.
  const profileCard = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!active) return setAsking(null); // a dialog must not stay open on a hidden tab
    const { hash } = window.location;
    const target = hash === "#personalization" || hash === "#profile" ? "profile" : hash === "#about-personalization" ? "about-personalization" : null;
    if (target) document.getElementById(target)?.scrollIntoView?.({ block: "start" });
    return undefined;
  }, [active]);
  useEffect(() => {
    if (data && active && profileCard.current) rememberProfileHeight(profileCard.current.getBoundingClientRect().height);
  }, [data, active, refused, changed]);

  const message = (e: PersonalizationError): string => {
    if (e.status === 404) return t("assistant_settings.errors.not_available.error");
    if (e.status === 401) return t("assistant_settings.errors.sign_in_again.error");
    if (e.status === 429) return t("assistant_settings.errors.too_many_changes.error");
    if (e.status === 400 && e.body?.error === "too_long") return t("assistant_settings.errors.too_long.error", { max: typeof e.body.max === "number" ? e.body.max : MAX_TEXT });
    return t("assistant_settings.errors.unreachable.error");
  };

  const profileOn = !off && (wanted.profile ?? !!data?.profile.enabled);
  if (!data) {
    if (!error) return <PersonalizationSkeleton />;
    return (
      <div className={styles.card}>
        <ErrorNote
          action={
            <Button
              onClick={() => {
                setError(null);
                setAttempt((n) => n + 1);
              }}
            >
              {t("assistant_settings.errors.try_again.button")}
            </Button>
          }
        >
          {message(error)}
        </ErrorNote>
      </div>
    );
  }

  /** "Last updated…", one whole sentence per author, so that each translates as one. */
  const lastUpdated = (at: string | null | undefined, by: StringKey | undefined) => {
    if (!at) return t("assistant_settings.last_updated.never");
    const date = new Date(at);
    const time = Number.isNaN(date.getTime()) ? at : date.toLocaleString(hebrew ? "he-IL" : "en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    return t(by ?? "assistant_settings.last_updated.no_author", { time });
  };
  const { profile, instructions } = data;
  const sections = parseSections(profile.text);
  const over = draft.length > MAX_TEXT;
  const instructionsOn = !off && (wanted.instructions ?? instructions.enabled);
  return (
    <>
      {error ? <ErrorNote>{message(error)}</ErrorNote> : null}

      {/* The profile first: it changes without the reader doing anything, and it is what the assistant's own link comes to show. */}
      <section className={styles.card} id="profile" ref={profileCard} aria-labelledby="laProfile-label">
        <CardHead id="laProfile" title={t("assistant_settings.profile.title")} hint={t("assistant_settings.profile.hint")} on={profileOn} disabled={off} onChange={(on) => void flip("profile", on)} />
        <div className={`${styles.body} ${profileOn ? "" : styles.bodyOff}`}>
          {sections.length ? (
            <>
              <ul className={styles.profileList}>
                {sections.map((s, i) => (
                  <li key={i} dir="auto">
                    {s.heading ? <h4>{s.heading}</h4> : null}
                    {s.body ? s.body.split("\n\n").map((para, j) => <p key={j}>{para}</p>) : null}
                    {i === changed ? <span className={styles.meta}>{t("assistant_settings.profile.just_updated.label")}</span> : null}
                  </li>
                ))}
              </ul>
              <div className={styles.metaRow}>
                <p className={styles.meta}>{lastUpdated(profile.updatedAt, profile.updatedBy ? AUTHOR[profile.updatedBy] : undefined)}</p>
                <Button
                  className={styles.clear}
                  disabled={off || busy}
                  onClick={() => {
                    assistantSettingsAnalytics.clicked("clear_profile");
                    setAsking("profile");
                  }}
                >
                  {t("assistant_settings.profile.clear.button")}
                </Button>
              </div>
              <div className={styles.edit}>
                <TextArea
                  id="laEdit"
                  label={t("assistant_settings.profile.edit.label")}
                  rows={2}
                  maxLength={MAX_TEXT}
                  value={request}
                  disabled={!profileOn}
                  describedBy="laEdit-count"
                  error={refused ? t("assistant_settings.profile.edit.refused.error") : null}
                  onChange={(e) => setRequest(e.target.value)}
                  onKeyDown={(e) => {
                    // not the Enter that ends an input method's composition
                    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing || e.keyCode === 229) return;
                    e.preventDefault();
                    void sendEdit();
                  }}
                />
                <div className={styles.fieldMeta}><Counter id="laEdit-count" length={request.length} /></div>
                <div className={styles.actions}>
                  <Button variant="primary" disabled={busy || !profileOn || !request.trim()} onClick={() => void sendEdit()}>
                    {t(editing ? "assistant_settings.profile.edit.busy.button" : "assistant_settings.profile.edit.button")}
                  </Button>
                </div>
              </div>
            </>
          ) : (
            // nothing to date, clear or change yet
            <p className={styles.empty}>{t("assistant_settings.profile.empty.body")}</p>
          )}
        </div>
      </section>

      <section className={styles.card} id="instructions" aria-labelledby="laInstructions-label">
        <CardHead id="laInstructions" title={t("assistant_settings.instructions.title")} hint={t("assistant_settings.instructions.hint")} on={instructionsOn} disabled={off} onChange={(on) => void flip("instructions", on)} />
        <div className={`${styles.body} ${instructionsOn ? "" : styles.bodyOff}`}>
          <div className={styles.edit}>
            <TextArea
              id="laInstructionsText"
              aria-labelledby="laInstructions-label"
              rows={4}
              placeholder={t("assistant_settings.instructions.placeholder")}
              value={draft}
              disabled={!instructionsOn}
              describedBy="laInstructionsText-count"
              error={over ? t("assistant_settings.instructions.too_long.error", { max: MAX_TEXT }) : null}
              onChange={(e) => onType(e.target.value)}
            />
            <div className={styles.fieldMeta}>
              <p className={styles.meta}>{lastUpdated(instructions.updatedAt, "assistant_settings.last_updated.by_you")}</p>
              <Counter id="laInstructionsText-count" length={draft.length} />
            </div>
          </div>
          <div className={styles.instructionsActions}>
            <Button variant="primary" disabled={!instructionsOn || over || draft === queued} onClick={() => void saveInstructions(text.current.draft)}>
              {t("assistant_settings.instructions.edit.button")}
            </Button>
            {/* saved instructions are asked about first; text only typed, never sent, just empties */}
            <Button className={styles.clear} disabled={!instructionsOn || (!draft && !queued)} onClick={() => (queued ? setAsking("instructions") : void saveInstructions(""))}>
              {t("assistant_settings.instructions.clear.button")}
            </Button>
          </div>
        </div>
      </section>

      {asking === "profile" ? (
        <ClearDialog
          title={t("assistant_settings.clear_profile_dialog.title")}
          text={t("assistant_settings.clear_profile_dialog.body")}
          confirm={t("assistant_settings.clear_profile_dialog.confirm.button")}
          onCancel={() => {
            assistantSettingsAnalytics.clicked("cancel_clear_profile");
            setAsking(null);
          }}
          onClear={() => {
            setAsking(null);
            setChanged(null);
            void write("clear_profile", {}, { kind: "clear_profile", event: "profile_cleared" });
          }}
        />
      ) : null}
      {asking === "instructions" ? (
        <ClearDialog
          title={t("assistant_settings.clear_instructions_dialog.title")}
          text={t("assistant_settings.clear_instructions_dialog.body")}
          confirm={t("assistant_settings.clear_instructions_dialog.confirm.button")}
          onCancel={() => setAsking(null)}
          onClear={() => {
            setAsking(null);
            void saveInstructions("");
          }}
        />
      ) : null}
    </>
  );
}
