import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { assistantSettingsAnalytics } from "~/lib/analytics/assistant-settings";
import { assistantAccessQuery } from "~/lib/assistant/access";
import { assistantBuild, versionFromCookie, versionFromQuery } from "~/lib/assistant/config";
import { PUBLIC_CONFIG } from "~/lib/config";
import { saveAssistantEnabled } from "~/lib/settings/account";
import { useStrings } from "~/lib/settings/strings";
import { Button } from "~/ui/Button/Button";
import { Link } from "~/ui/Link/Link";
import { Switch } from "~/ui/Switch/Switch";
import { VisuallyHidden } from "~/ui/VisuallyHidden/VisuallyHidden";
import { ErrorNote, PersonalizationSkeleton, SaveStatus, type DraftState, type Saved } from "./parts";
import { Personalization, type OnSaving, type SaveKind } from "./Personalization";
import styles from "./AssistantTab.module.css";

/** A translated Help Center address is used only when it points at the Help Center. */
const HELP_CENTER = "https://help.sefaria.org/";

/** The assistant's service for this page: the preview build this reader asked for, else the site's. Undefined until read in the browser. */
function useAssistantApi(): string | null | undefined {
  const [base, setBase] = useState<string | null>();
  useEffect(() => {
    const asked = versionFromQuery(window.location.search);
    const version = asked ? ("set" in asked ? asked.set : null) : versionFromCookie(document.cookie);
    setBase(assistantBuild(version, PUBLIC_CONFIG.assistant).apiBaseUrl || null);
  }, []);
  return base;
}

export interface AssistantTabProps {
  /** The reader's id, or null while it is not known. */
  uid: number | null;
  /** The saved setting. */
  enabled: boolean;
  /** This tab is the one on screen. */
  active: boolean;
  /** How the reader came to the tab the first time, for analytics; later visits are clicks on the tab. */
  firstSource: string;
  onChanged: (on: boolean) => void;
  onUnsaved: (unsaved: boolean) => void;
}

/**
 * The Library Assistant's settings: on or off (a profile setting, saved at once), and what it knows about the reader.
 *
 * @feature ACC-017 Library Assistant settings
 */
export function AssistantTab({ uid, enabled, active, firstSource, onChanged, onUnsaved }: AssistantTabProps) {
  const t = useStrings();
  const queryClient = useQueryClient();
  const base = useAssistantApi();
  const accessQuery = assistantAccessQuery(uid);
  const access = useQuery(accessQuery);
  // Django gives a token only while the assistant is on. Turned off here, the last one keeps the reader's settings on the page.
  const [token, setToken] = useState<string | null>(null);
  if (access.data?.userToken && access.data.userToken !== token) setToken(access.data.userToken);

  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => void (mounted.current = false);
  }, []);

  // ── the header's status: "Changes saved" only while no kind of save has its latest attempt failed ──
  const [pending, setPending] = useState(0);
  const [saved, setSaved] = useState<Saved>(false);
  const [draft, setDraft] = useState<DraftState>("clean");
  const failed = useRef(new Set<SaveKind>());
  const onSaving = useCallback<OnSaving>((running, result, kind) => {
    if (!mounted.current) return;
    setPending((n) => n + running);
    if (!result || !kind) return;
    if (result === "settled") {
      if (failed.current.delete(kind)) setSaved(failed.current.size ? "fail" : false);
      return;
    }
    if (result === "fail") failed.current.add(kind);
    else failed.current.delete(kind);
    setSaved(failed.current.size ? "fail" : "ok");
  }, []);
  const [available, setAvailable] = useState(true);
  const onUnavailable = useCallback(() => setAvailable(false), []);

  // ── the switch ──
  // It stays usable while it saves: a click during a save shows at once and is sent when that save ends, unless it puts back what
  // the server already has.
  const [on, setOn] = useState(enabled);
  const [failedSwitch, setFailedSwitch] = useState(false);
  const sw = useRef({ acked: enabled, running: false, next: null as boolean | null });
  const send = async (value: boolean): Promise<void> => {
    const s = sw.current;
    s.running = true;
    onSaving(1);
    const error = await saveAssistantEnabled(value);
    s.running = false;
    assistantSettingsAnalytics.completed(value ? "assistant_enabled" : "assistant_disabled", error);
    const next = s.next;
    s.next = null;
    if (error === null) {
      s.acked = value;
      onSaving(-1, "ok", "assistant");
      setFailedSwitch(false);
      onChanged(value);
      // the assistant on this page comes and goes with the setting; its token, when there is none yet, is asked for now
      queryClient.setQueryData(accessQuery.queryKey, (a) => (a?.userToken ? { ...a, enabled: value } : a));
      if (value && !queryClient.getQueryData(accessQuery.queryKey)?.userToken) void queryClient.invalidateQueries({ queryKey: accessQuery.queryKey });
    } else {
      // clicked back to what the server has while this save ran: nothing was lost
      const settled = next !== null && next === s.acked;
      onSaving(-1, settled ? "settled" : "fail", "assistant");
      if (!settled) setFailedSwitch(true);
      if (next === null) setOn(s.acked);
    }
    if (next !== null && next !== s.acked) await send(next);
  };
  const choose = (value: boolean) => {
    setOn(value);
    setFailedSwitch(false);
    if (sw.current.running) sw.current.next = value;
    else void send(value);
  };

  // ── analytics: one flow per visit to the tab, which stays mounted while hidden ──
  const visited = useRef(false);
  useEffect(() => {
    if (!active) return assistantSettingsAnalytics.endFlow("settings_tab");
    assistantSettingsAnalytics.startFlow(visited.current ? "settings_tab" : firstSource);
    visited.current = true;
    return undefined;
  }, [active, firstSource]);
  useEffect(() => () => assistantSettingsAnalytics.endFlow("navigated"), []);

  const off = !on;
  const personalizes = base !== null && available;
  const learnMore = t("assistant_settings.personalized.learn_more.url");
  return (
    <div className={styles.tab}>
      <header className={styles.header}>
        <h1>{t("assistant_settings.page.title")}</h1>
        <SaveStatus saving={pending > 0} saved={saved} draft={draft} />
      </header>

      <section className={styles.card} id="libraryAssistantSetting">
        <Switch
          checked={on}
          onCheckedChange={choose}
          labelledBy="laAssistant-label"
          label={<span className={styles.cardTitle} id="laAssistant-label">{t("assistant_settings.assistant.label")}</span>}
          description={off && personalizes ? t("assistant_settings.assistant.off.hint") : undefined}
        />
        {failedSwitch ? <ErrorNote>{t("assistant_settings.assistant.save_failed.error")}</ErrorNote> : null}
      </section>

      {personalizes && (token || on) ? (
        <div id="personalization" className={`${styles.group} ${off ? styles.groupOff : ""}`} inert={off}>
          <div className={styles.groupHead}>
            <h2>{t("assistant_settings.personalized.title")}</h2>
            <p className={styles.hint} id="about-personalization">
              {t("assistant_settings.personalized.body")}{" "}
              <Link href={learnMore.startsWith(HELP_CENTER) ? learnMore : `${HELP_CENTER}hc/en-us`} target="_blank" onClick={() => assistantSettingsAnalytics.clicked("learn_more", "link")}>
                {t("assistant_settings.personalized.learn_more.link")}
                <VisuallyHidden> {t("developer.common.opens_in_new_tab.aria")}</VisuallyHidden>
              </Link>
            </p>
          </div>
          {token && base ? (
            <Personalization base={base} token={token} off={off} active={active} onSaving={onSaving} onDraft={setDraft} onUnavailable={onUnavailable} onUnsaved={onUnsaved} />
          ) : base === undefined || access.isFetching ? (
            <PersonalizationSkeleton />
          ) : access.isError ? (
            <div className={styles.card}>
              <ErrorNote action={<Button onClick={() => void access.refetch()}>{t("assistant_settings.errors.try_again.button")}</Button>}>{t("assistant_settings.errors.unreachable.error")}</ErrorNote>
            </div>
          ) : (
            <div className={styles.card}><p className={styles.hint}>{t("assistant_settings.errors.no_token.body")}</p></div>
          )}
        </div>
      ) : null}
    </div>
  );
}
