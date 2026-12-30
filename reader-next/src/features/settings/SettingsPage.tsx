import { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { flowAnalytics } from "~/lib/analytics/flow";
import { ASSISTANT_FLOW } from "~/lib/analytics/assistant-settings";
import { withNext } from "~/lib/auth/utils";
import { keepSocialCtx } from "~/lib/reader/ctx";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import type { SettingsTab } from "~/lib/settings/pages";
import { fetchSettingsState, type SettingsState } from "~/lib/settings/state";
import { useStrings } from "~/lib/settings/strings";
import { Button } from "~/ui/Button/Button";
import { LangText } from "~/ui/LangText/LangText";
import { AccountTab } from "./AccountTab";
import { AgentInstructions } from "./AgentInstructions";
import { AssistantTab } from "./assistant/AssistantTab";
import { DeveloperSettings } from "./developer/DeveloperSettings";
import { SettingsNav } from "./SettingsNav";
import styles from "./SettingsPage.module.css";

/** Which tabs hold something typed or chosen that is not saved. */
export interface Unsaved {
  account: boolean;
  assistant: boolean;
}

export interface SettingsPageProps {
  tab: SettingsTab;
  projectId: string | null;
  initial: SettingsState;
  /** The reader's id, or null while it is not known. */
  uid: number | null;
  /** The reader's profile picture, if they have one. */
  imageUrl?: string;
  /** Where the reader came from, when one of the assistant's own links brought them. */
  linkSource: string | null;
  onTab: (tab: SettingsTab) => void;
  onProject: (id: string | null) => void;
  /** Cancel on the account tab: out of the settings, to where the reader was before. */
  onCancel: () => void;
  onUnsaved: (change: Partial<Unsaved>) => void;
}

/** Not a page to show again as it was: the session is checked before anything of the account is on screen. */
type Shown = "shown" | "paused" | "unverified" | "ended";

/**
 * The settings: a menu of the tabs and the open one's panel. A tab mounts the first time it is opened and then stays, hidden, so what
 * was typed on it is there on coming back. The developer tab is the exception, as on the old page: it is there only while open, so no
 * key stays in a hidden panel, it stops asking whether the email was confirmed, and its visit ends; it keeps its own setup drafts.
 *
 * @feature ACC-003 Account settings
 */
export function SettingsPage({ tab, projectId, initial, uid, imageUrl, linkSource, onTab, onProject, onCancel, onUnsaved }: SettingsPageProps) {
  const t = useStrings();
  const lang = useInterfaceLang() === "hebrew" ? "he" : "en";
  const [state, setState] = useState(initial);
  const [visibility, setVisibility] = useState<Shown>("shown");
  const [homeSignal, setHomeSignal] = useState(0);
  const [opened, setOpened] = useState<ReadonlySet<SettingsTab>>(() => new Set([tab]));
  if (!opened.has(tab)) setOpened(new Set([...opened, tab]));
  const [firstTab] = useState(tab);
  const hasDeveloper = state.developerAvailable;

  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => void (mounted.current = false);
  }, []);
  const assistantUnsent = useRef(false);

  /** The session ended: to the login page, and back here after it. Text not yet sent to the assistant stays until the reader leaves it. */
  const endSession = useCallback(() => {
    onUnsaved({ account: false });
    if (mounted.current && !assistantUnsent.current) setVisibility("ended");
    window.location.assign(keepSocialCtx(withNext("/login", window.location.pathname + window.location.search), window.location.search));
  }, [onUnsaved]);

  const email = state.account.email;
  const read = useRef({ tab, email });
  useEffect(() => void (read.current = { tab, email }), [tab, email]);

  // The browser keeps a page it leaves as it was (the back/forward cache), account details and keys included. So leaving takes them off
  // the screen, and coming back shows them once the server has said whose session this is.
  const check = useCallback(() => {
    setVisibility("paused");
    fetchSettingsState("").then(
      (server) => {
        if (!mounted.current) return;
        if (!server) return endSession();
        if (server.account.email !== read.current.email) return window.location.reload();
        // the visit ended when the page was left (flow.ts); this is a new one, not a move between tabs
        if (read.current.tab === "library-assistant") flowAnalytics.setNextSource(ASSISTANT_FLOW, "direct");
        setVisibility("shown");
      },
      () => mounted.current && setVisibility("unverified"),
    );
  }, [endSession]);
  useEffect(() => {
    const hide = () => flushSync(() => setVisibility("paused"));
    const show = (e: PageTransitionEvent) => {
      if (e.persisted) check();
    };
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", show);
    return () => {
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", show);
    };
  }, [check]);

  const setAccount = useCallback((change: Partial<SettingsState["account"]>) => setState((s) => ({ ...s, account: { ...s.account, ...change } })), []);
  const onAccountUnsaved = useCallback((account: boolean) => onUnsaved({ account }), [onUnsaved]);
  const onAssistantUnsaved = useCallback(
    (assistant: boolean) => {
      assistantUnsent.current = assistant;
      onUnsaved({ assistant });
    },
    [onUnsaved],
  );

  const tabs: SettingsTab[] = hasDeveloper ? ["account", "library-assistant", "developer"] : ["account", "library-assistant"];
  const active = visibility === "shown";
  const panels: Record<SettingsTab, () => React.ReactNode> = {
    account: () => <AccountTab account={state.account} onSaved={setAccount} onCancel={onCancel} onSessionEnded={endSession} onUnsaved={onAccountUnsaved} />,
    "library-assistant": () => (
      <AssistantTab
        uid={uid}
        enabled={state.account.libraryAssistantEnabled}
        active={active && tab === "library-assistant"}
        firstSource={firstTab === "library-assistant" ? linkSource || "direct" : "settings_tab"}
        onChanged={(on) => setAccount({ libraryAssistantEnabled: on })}
        onUnsaved={onAssistantUnsaved}
      />
    ),
    developer: () => (
      <DeveloperSettings
        // what the page loaded with, for a visit that starts here; any later opening asks the server (the email may have changed since)
        initial={firstTab === "developer" && email === initial.account.email ? initial.developer : null}
        projectId={projectId}
        account={{ email: state.account.email, fullName: state.fullName }}
        onProjectChange={onProject}
        onSessionEnded={endSession}
        homeSignal={homeSignal}
        socialProviders={state.account.socialProviders}
        imageUrl={imageUrl}
      />
    ),
  };

  return (
    <div className={styles.page} data-settings-tab={tab}>
      {visibility === "unverified" ? (
        <div className={styles.unverified} role="alert">
          <p><LangText lang={lang}>{t("assistant_settings.errors.unreachable.error")}</LangText></p>
          <Button onClick={check}>{t("assistant_settings.errors.try_again.button")}</Button>
        </div>
      ) : null}
      <div className={styles.shell} hidden={!active}>
        <SettingsNav
          tabs={tabs}
          tab={tab}
          onSelect={(next) => {
            if (next === "developer") setHomeSignal((n) => n + 1);
            onTab(next);
          }}
        />
        <div className={styles.panels}>
          {tabs.map((id) =>
            (id === "developer" ? tab === id : opened.has(id)) && visibility !== "ended" ? (
              <div key={id} data-tab={id} hidden={tab !== id}>
                {panels[id]()}
              </div>
            ) : null,
          )}
        </div>
      </div>
      {hasDeveloper ? <AgentInstructions /> : null}
    </div>
  );
}
