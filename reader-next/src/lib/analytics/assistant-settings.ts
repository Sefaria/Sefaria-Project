/**
 * The Library Assistant settings' events: the shared flow events (flow.ts) with flow = assistant_settings. One flow per visit to the
 * tab, no steps. Fixed values only: never the profile, the instructions, or what was typed.
 *
 * @feature ACC-003 Account settings
 */
import { flowAnalytics } from "./flow";

export const ASSISTANT_FLOW = "assistant_settings";

/** The assistant's own links to its settings carry `?source=`. */
const SOURCES = ["personalization_toast", "personalization_menu_item", "disable_assistant_menu_item"];
export function sourceFromLink(search: string): string | null {
  const source = new URLSearchParams(search).get("source");
  return source && SOURCES.includes(source) ? source : null;
}

/** A failed request as a fixed code. */
export function errorCode(e: { status?: number; body?: { error?: unknown } | null } | null | undefined): string {
  const status = e?.status;
  if (status === 400 && e?.body?.error === "too_long") return "instructions_too_long";
  if (status === 401) return "logged_out";
  if (status === 429) return "rate_limited";
  return status ? `http_${status}` : "network_error";
}

export const assistantSettingsAnalytics = {
  startFlow: (source: string | null) => void flowAnalytics.startFlow(ASSISTANT_FLOW, source || "direct"),
  /** exit: "settings_tab" (another settings tab) or "navigated" (elsewhere in the app). */
  endFlow: (exit: "settings_tab" | "navigated") => flowAnalytics.endFlow(ASSISTANT_FLOW, exit),
  completed: (action: string, error?: string | null) =>
    flowAnalytics.actionCompleted(ASSISTANT_FLOW, { action, status: error ? "failure" : "success", error: error || undefined }),
  clicked: (elementValue: string, elementType: "button" | "link" = "button") => flowAnalytics.elementClicked(ASSISTANT_FLOW, { elementType, elementValue }),
};
