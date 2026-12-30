/**
 * Developer Settings' analytics: the shared flow events (./flow.ts) with flow = developer_settings, as static/js/developerSettingsAnalytics.js
 * sends them. Every step stays at /settings/developer, so GA4's page_view sees one page for the whole setup; step_started shows the funnel.
 * Ids and fixed values only: never a key's value, an email, a project's name, description or website, or any other typed text.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { initialFlowSource } from "~/lib/analytics/search-flow";
import { DeveloperApiError, type DeveloperState } from "./api";
import { serverMessage } from "./errors";
import * as flow from "./flow";
import type { Attributes, Item } from "./flow";

export const FLOW = "developer_settings";

/** The server's English errors as stable codes. Anything unmatched reports its HTTP status. */
const ERROR_CODES: [RegExp, string][] = [
  [/^Log in to use developer settings/, "logged_out"],
  [/^Wait a minute before asking for another email/, "rate_limited"],
  [/^Too many requests/, "rate_limited"],
  [/links today/, "daily_limit"],
  [/^A project can have at most \d+ keys/, "key_limit_reached"],
  [/^An account can have at most \d+ projects/, "project_limit_reached"],
  [/^The website is not a valid web address/, "invalid_website"],
  [/^The source code link is not a valid web address/, "invalid_source_link"],
  [/^The (additional|contact) email is not a valid address/, "invalid_email"],
  [/^Give the project a name/, "missing_project_name"],
  [/^Give the key a name/, "missing_key_name"],
  [/^The key name can be at most/, "key_name_too_long"],
  [/^Add the project's website before restricting/, "website_required"],
  [/^Confirm your email/, "email_not_confirmed"],
  [/^Accept the API terms/, "terms_not_accepted"],
  [/^Developer settings are not set up/, "developer_not_enabled"],
  [/^No such project/, "project_not_found"],
  [/^No such key/, "key_not_found"],
  [/^This link can't be renewed/, "link_not_renewable"],
];

/** A form's field -> the name its error codes use: missing_ or invalid_ + this matches the server's codes above where both exist. */
const FIELD_CODES: Record<string, string> = {
  developerName: "developer_name",
  role: "role",
  additionalEmail: "email",
  name: "project_name",
  purpose: "project_type",
  description: "project_description",
  websiteUrl: "website",
  site: "website",
  label: "key_name",
  cats: "category",
  sourceUrl: "source_link",
};

export function errorCode(err: unknown): string {
  const message = serverMessage(err);
  const known = ERROR_CODES.find(([pattern]) => pattern.test(message));
  if (known) return known[1];
  return err instanceof DeveloperApiError && err.status ? `http_${err.status}` : "network_error"; // no status: the request never got an answer
}

/** How a visit arrived, when nothing in the app said otherwise. Only the page's first flow can tell; later ones set a source first. */
let firstFlow = true;
function arrivalSource(): string {
  if (!firstFlow) return "deep_link";
  firstFlow = false;
  if (initialFlowSource() === "back_click") return "back_click";
  const params = new URLSearchParams(window.location.search);
  if (params.has("share")) return "share_link"; // the Powered by site's link
  if (params.has("continue")) return "confirm_email_link"; // Continue, on the page the confirmation email opens
  return "deep_link";
}
/** Tests only: the next flow is a page's first again. */
export const resetArrivalForTests = () => void (firstFlow = true);

flow.defineAttributes(FLOW, {
  setup_status: ["not_started", "in_progress", "complete"], // on flow_started
  account_id: "id", // on the emailed link's pages, which need no login: the account the link belongs to
  limited_to_website: [true, false], // on key_created
});

/** How far the account had got when a visit began: nothing yet, something but no key, or at least one key. */
export function setupStatus(state: DeveloperState): "not_started" | "in_progress" | "complete" {
  if ((state.projects || []).some((p) => (p.keys || []).length)) return "complete";
  return state.developerEnabled || state.profile || state.confirmationSentAt ? "in_progress" : "not_started";
}

/** The GA4 user property sign_in_method, from the account's connected logins. */
export function signInMethod(socialProviders: readonly string[] = []): "google_and_apple" | "google" | "apple" | "email" {
  const google = socialProviders.includes("google");
  const apple = socialProviders.includes("apple");
  return google && apple ? "google_and_apple" : google ? "google" : apple ? "apple" : "email";
}

interface TrackOptions<T> {
  itemType?: Item["itemType"];
  /** A function of the server's answer for things the server creates. */
  itemId?: string | ((data: T) => string | undefined);
  attributes?: Attributes;
}

/** The element_value of a tracked click. A dialog closed without saving is cancel_ plus the dialog; a step's own Cancel is plain `cancel`. */
export type ClickValue =
  | "get_started" | "back" | "cancel" | "copy_key" | "show_key" | "publish_project" | "learn_api_keys" | "api_docs" | "download_library" | "change_email"
  | "delete_key" | "delete_project" | "add_website" | "limit_key" | "cancel_delete_key" | "cancel_delete_project" | "cancel_add_website" | "cancel_limit_key";

export const developerAnalytics = {
  setSignInMethod: (method: string) => flow.setUserProperties({ sign_in_method: method }),
  setNextSource: (source: string) => flow.setNextSource(FLOW, source),
  startFlow: (source?: string, attributes?: Attributes) => flow.startFlow(FLOW, () => source ?? arrivalSource(), attributes),
  /** exit: `account_tab` (another tab), `developer_tab` (this tab again, which starts over) or `navigated`. */
  endFlow: (exit: "account_tab" | "developer_tab" | "navigated") => flow.endFlow(FLOW, exit),
  currentStep: () => flow.currentStep(FLOW),
  stepStarted: (step: string) => flow.stepStarted(FLOW, step),
  stepCompleted: (result: "submitted" | "skipped", step?: string | null) => flow.stepCompleted(FLOW, result, step),

  /** Sends action_completed when the server answers `request`, for the step on screen when it went out, and passes the answer through. */
  async track<T>(request: Promise<T>, action: string, { itemType, itemId, attributes }: TrackOptions<T> = {}): Promise<T> {
    const step = flow.currentStep(FLOW);
    const base = { action, step, itemType, attributes };
    let data: T;
    try {
      data = await request;
    } catch (err) {
      flow.actionCompleted(FLOW, { ...base, status: "failure", error: errorCode(err), itemId: typeof itemId === "function" ? undefined : itemId });
      throw err;
    }
    let id = typeof itemId === "function" ? undefined : itemId;
    try {
      if (typeof itemId === "function") id = itemId(data);
    } catch {
      /* an answer without the id analytics wanted is still the page's answer */
    }
    flow.actionCompleted(FLOW, { ...base, status: "success", itemId: id });
    return data;
  },

  /** The page stopped a save before asking the server, reported as that action's failure. The first problem, in the form's order, names it. */
  rejected(action: string, problems: [field: string, error: string | null | undefined][], item: Item = {}) {
    const first = problems.find(([, error]) => error);
    if (!first) return;
    const [field, error] = first;
    // a category's only possible problem is being empty, though its message isn't the generic one
    const kind = error === "auth.required_field" || field === "cats" ? "missing" : "invalid";
    flow.actionCompleted(FLOW, { action, status: "failure", error: `${kind}_${FIELD_CODES[field] ?? field}`, ...item });
  },

  clicked(elementValue: ClickValue, { elementType = "button", ...item }: Item & { elementType?: "button" | "link" | "menu_item" | "switch" } = {}) {
    flow.elementClicked(FLOW, { elementType, elementValue, ...item });
  },
};
