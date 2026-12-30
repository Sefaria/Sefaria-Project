import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useBlocker, useLocation, useRouter } from "@tanstack/react-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { useViewer } from "~/features/auth/viewer";
import { useAppNavigate } from "~/features/shared/useAppNavigate";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { sourceFromLink } from "~/lib/analytics/assistant-settings";
import { SETTINGS_HEAD, SETTINGS_HREF, projectHref, settingsPageOf } from "~/lib/settings/pages";
import { LoadingState } from "~/ui/Feedback/Feedback";
import { settingsStateQuery } from "./data";
import { SettingsPage, type Unsaved } from "./SettingsPage";

/** How long Cancel waits for the browser to leave before it opens the library instead (there may be nothing to go back to). */
const LEAVE_MS = 1000;

const LEAVE_UNSAVED = {
  english: "You have changes that are not saved. Leave without saving them?",
  hebrew: "יש שינויים שלא נשמרו. לצאת בלי לשמור אותם?",
} as const;

/**
 * The settings pages in the router: which tab the address asks for, moving between tabs, leaving with something unsaved, and Cancel.
 *
 * @feature ACC-003 Account settings
 */
export function SettingsRoute() {
  const router = useRouter();
  const navigate = useAppNavigate();
  const queryClient = useQueryClient();
  const lang = useInterfaceLang();
  const viewer = useViewer();
  const loc = useLocation();
  // leaving, the router's location is already the next page's for a moment: the settings stay as they were until they are gone
  const page = settingsPageOf(loc.pathname);
  const [shown, setShown] = useState(page ?? { tab: "account" as const, projectId: null });
  if (page && (page.tab !== shown.tab || page.projectId !== shown.projectId)) setShown(page);

  // the answer the route waited for, as it was when the page opened: what the reader does next is the page's own state
  const [cached] = useState(() => queryClient.getQueryData(settingsStateQuery.queryKey));
  const fetched = useQuery({ ...settingsStateQuery, enabled: !cached }).data;
  const initial = cached ?? fetched;
  useEffect(() => () => queryClient.removeQueries({ queryKey: settingsStateQuery.queryKey }), [queryClient]);
  const [linkSource] = useState(() => sourceFromLink(loc.searchStr ?? ""));

  useEffect(() => {
    document.title = SETTINGS_HEAD[shown.tab][lang === "hebrew" ? "hebrew" : "english"];
  }, [shown.tab, lang]);

  // ── leaving ──
  const unsaved = useRef<Unsaved>({ account: false, assistant: false });
  const onUnsaved = useCallback((change: Partial<Unsaved>) => void Object.assign(unsaved.current, change), []);
  /** Cancel was pressed: going back until the page is no longer a settings page. */
  const cancelling = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const stopCancelling = () => {
    cancelling.current = false;
    clearTimeout(timer.current);
  };
  // Cancel gives up the account tab's changes, not what was typed on the assistant's
  const atRisk = () => (unsaved.current.account && !cancelling.current) || unsaved.current.assistant;
  useBlocker({
    shouldBlockFn: ({ next }) => {
      if (settingsPageOf(next.pathname) || !atRisk() || window.confirm(LEAVE_UNSAVED[lang === "hebrew" ? "hebrew" : "english"])) return false;
      stopCancelling();
      return true;
    },
    enableBeforeUnload: atRisk,
  });
  const stepBack = useCallback(() => {
    clearTimeout(timer.current);
    if (window.history.length <= 1) return navigate({ href: "/texts" });
    timer.current = setTimeout(() => navigate({ href: "/texts" }), LEAVE_MS);
    router.history.back();
  }, [router, navigate]);
  // tabs and projects are entries of their own: one step back may still be a settings page
  const key = loc.state.__TSR_key;
  useEffect(() => {
    if (cancelling.current && settingsPageOf(window.location.pathname)) stepBack();
  }, [key, stepBack]);
  useEffect(() => () => clearTimeout(timer.current), []);

  if (!initial) return <LoadingState />;
  return (
    <SettingsPage
      tab={shown.tab}
      projectId={shown.projectId}
      initial={initial}
      uid={viewer?.id ?? null}
      imageUrl={viewer?.imageUrl}
      linkSource={linkSource}
      onTab={(tab) => navigate({ href: SETTINGS_HREF[tab] })}
      onProject={(id) => navigate({ href: id ? projectHref(id) : SETTINGS_HREF.developer })}
      onCancel={() => {
        cancelling.current = true;
        stepBack();
      }}
      onUnsaved={onUnsaved}
    />
  );
}
