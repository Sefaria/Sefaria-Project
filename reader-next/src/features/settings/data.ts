/**
 * The settings pages' data on the way in: asked for with the reader's own cookie on the server (and dehydrated into the page), from
 * the page's own origin in the browser. One answer lasts one visit: moving between the tabs does not ask again, and leaving the
 * settings forgets it (SettingsRoute), so API keys and account details stay in memory no longer than they are shown.
 *
 * @feature ACC-003 Account settings
 */
import { queryOptions, type QueryClient } from "@tanstack/react-query";
import { notFound, redirect } from "@tanstack/react-router";
import { createServerFn } from "@tanstack/react-start";
import { getRequestHeader } from "@tanstack/react-start/server";
import { withNext } from "~/lib/auth/utils";
import { keepSocialCtx } from "~/lib/reader/ctx";
import { POLICIES } from "~/lib/cache/policies";
import { API_ORIGIN } from "~/lib/config";
import { fetchSettingsState, type SettingsState } from "~/lib/settings/state";
import type { SettingsTab } from "~/lib/settings/pages";

const getSettingsOnServer = createServerFn({ method: "GET" }).handler(async (): Promise<string> => {
  // as text: a server function's return type must be plain data, and the developer state's is its own module's
  return JSON.stringify(await fetchSettingsState(API_ORIGIN, getRequestHeader("cookie") ?? ""));
});

export const settingsStateQuery = queryOptions({
  queryKey: ["user", "settings-state"] as const,
  queryFn: async (): Promise<SettingsState | null> => (typeof window === "undefined" ? (JSON.parse(await getSettingsOnServer()) as SettingsState | null) : fetchSettingsState("")),
  staleTime: Infinity,
  gcTime: POLICIES.user.gcTime,
  retry: false,
});

/**
 * Who may open a settings page. The account and the assistant's pages are `@login_required`: signed out, the reader goes to log in and
 * comes back. The developer pages exist only for whom Django has them: for anyone else this client has no such page, and Django's
 * own answer stands (its 404, or its way to log in where developer settings are for staff only).
 */
export async function openSettings(queryClient: QueryClient, tab: SettingsTab, path: string): Promise<void> {
  const state = await queryClient.ensureQueryData(settingsStateQuery);
  if (state && (tab !== "developer" || state.developerAvailable)) return;
  queryClient.removeQueries({ queryKey: settingsStateQuery.queryKey });
  if (tab === "developer") throw notFound();
  // a full load in the browser: a page that still believes the reader is signed in would send them away from the login page
  throw redirect({ href: keepSocialCtx(withNext("/login", path), path), statusCode: 302, reloadDocument: typeof window !== "undefined" });
}
