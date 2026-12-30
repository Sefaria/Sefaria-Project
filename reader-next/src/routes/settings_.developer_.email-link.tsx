import { createFileRoute } from "@tanstack/react-router";
import { EmailLinkRoute } from "~/features/settings/developer/link-pages";

/** /settings/developer/email-link: where Django sends a browser of the new reader whose confirmation link could not confirm (powered_by/developer_views.py). Library host only, no login, never framed. */
export const Route = createFileRoute("/settings_/developer_/email-link")({
  headers: () => ({ "X-Frame-Options": "DENY" }),
  head: () => ({ meta: [{ title: "This link no longer works | Sefaria Library" }, { name: "robots", content: "noindex" }] }),
  component: EmailLinkRoute,
});
