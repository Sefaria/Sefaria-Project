import type { QueryClient } from "@tanstack/react-query";
import { redirect } from "@tanstack/react-router";
import { viewerQuery } from "~/features/auth/viewer";
import { withNext } from "~/lib/auth/utils";
import { keepSocialCtx } from "~/lib/reader/ctx";
import type { UserHistoryTab } from "~/lib/user/user-history-page";

// What the routes need before their page renders. Apart from the page's component, so that the route (part of every page's first load) does not bring the page with it.

/** The pages' heads (reader/views.py saved_content, user_history_content, notes: get_page_title(<title>, module=library) and desc). */
export const USER_HISTORY_HEAD: Record<UserHistoryTab, { title: string; description: string }> = {
  saved: { title: "My Saved Content | Sefaria Library", description: "See your saved content on Sefaria" },
  history: { title: "My User History | Sefaria Library", description: "See your user history on Sefaria" },
  notes: { title: "My Notes | Sefaria Library", description: "See your notes on Sefaria" },
};

export const userHistoryHead = (tab: UserHistoryTab) => ({
  meta: [{ title: USER_HISTORY_HEAD[tab].title }, { name: "description", content: USER_HISTORY_HEAD[tab].description }],
});

/**
 * The pages are `@login_required` on sefaria.org: signed out, the reader goes to sign in and comes back (`/login?next=<path>`).
 *
 * @feature RTE-031 Saved, history and notifications URLs
 * @feature RTE-015 Torah tracker and notes URLs
 */
export async function requireSignIn(queryClient: QueryClient, path: string): Promise<void> {
  const viewer = await queryClient.ensureQueryData(viewerQuery).catch(() => null);
  if (!viewer) throw redirect({ href: keepSocialCtx(withNext("/login", path), path), statusCode: 302 });
}
