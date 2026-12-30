import { createFileRoute } from "@tanstack/react-router";
import { openSettings } from "~/features/settings/data";
import { SettingsRoute } from "~/features/settings/SettingsRoute";
import { settingsPageOf } from "~/lib/settings/pages";

/**
 * The settings pages: /settings/account, /settings/library-assistant, /settings/developer and /settings/developer/projects/<id>. One
 * layout draws them all, so what the reader typed on one tab is still there after a look at another; the child routes only give each
 * address its title. Library host only: on the Voices host the same addresses are Django's (django-paths.ts).
 *
 * @feature ACC-003 Account settings
 */
export const Route = createFileRoute("/_settings")({
  beforeLoad: async ({ context, location, preload }) => {
    // a link the pointer passes over must not fetch the account's settings
    if (preload) return;
    const page = settingsPageOf(location.pathname);
    if (page) await openSettings(context.queryClient, page.tab, location.href);
  },
  component: SettingsRoute,
});
