/**
 * What the emailed confirmation link opened in this browser did. Only Django opens the link (powered_by/developer_views.py
 * confirm_email): it consumes the key, keeps the outcome in the session and redirects to one of this client's pages, which asks here.
 * The key is never in this client's address, and the answer is never cached.
 *
 * @feature ACC-021 Developer settings: the emailed link's pages
 */
import { sameOrigin } from "~/lib/auth/http";
import { DEVELOPER_API_URL, DeveloperApiError } from "./api";

export type DeadLinkStatus = "already-confirmed" | "expired" | "not-account-email" | "address-in-use";
export type EmailLink = { status: "confirmed"; account: number | null } | { status: DeadLinkStatus; key: string; account: number | null };

async function fetchEmailLink(): Promise<EmailLink | null> {
  const res = await fetch(sameOrigin(`${DEVELOPER_API_URL}email-link`), { credentials: "same-origin", cache: "no-store" }).catch(() => null);
  const data = (await res?.json().catch(() => null)) as { link?: EmailLink | null } | null | undefined;
  if (!res?.ok || !data) throw new DeveloperApiError("", res?.status ?? 0, !data);
  return data.link ?? null;
}

let asked: Promise<EmailLink | null> | null = null;
/** Asked once per page load: the server tells a confirmed link's outcome only once, and opening another link loads a new page. */
export const readEmailLink = (): Promise<EmailLink | null> => (asked ??= fetchEmailLink());
export const resetEmailLinkForTests = () => void (asked = null);
