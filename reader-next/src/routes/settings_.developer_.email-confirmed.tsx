import { createFileRoute } from "@tanstack/react-router";
import { EmailConfirmedPage } from "~/features/settings/developer/link-pages";

/** /settings/developer/email-confirmed: where Django sends a browser whose emailed confirmation link worked (powered_by/developer_views.py). Library host only, no login, never framed. */
export const Route = createFileRoute("/settings_/developer_/email-confirmed")({
  headers: () => ({ "X-Frame-Options": "DENY" }),
  head: () => ({ meta: [{ title: "Email confirmed | Sefaria Library" }, { name: "robots", content: "noindex" }] }),
  component: EmailConfirmedPage,
});
