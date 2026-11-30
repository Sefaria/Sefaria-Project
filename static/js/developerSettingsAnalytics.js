/*
 * Developer Settings (API keys) analytics: the shared flow events (sefaria/flowAnalytics.js) with
 * flow = developer_settings. Spec: "API Keys Flow -- Generic Flow Events" (Nov 2026).
 *
 * Every step stays at /settings/developer, so GA4's own page_view sees one page for the whole setup;
 * step_started is what shows the funnel. Send ids and fixed values only: never a key's value, an email,
 * a project's name, description or website, or any other text a person typed.
 */
import FlowAnalytics from './sefaria/flowAnalytics';
import { initialFlowSource } from './sefaria/searchAnalytics';

export const FLOW = 'developer_settings';

/* The server sends its errors as English sentences (developerSettingsApi.js). GA4 gets a stable code instead,
   matched here until the server returns codes of its own. Anything unmatched reports its HTTP status. */
const ERROR_CODES = [
  [/^Log in to use developer settings/, 'logged_out'],
  [/^Wait a minute before asking for another email/, 'rate_limited'],
  [/^Too many requests/, 'rate_limited'],
  [/links today/, 'daily_limit'],
  [/^A project can have at most \d+ keys/, 'key_limit_reached'],
  [/^An account can have at most \d+ projects/, 'project_limit_reached'],
  [/^The website is not a valid web address/, 'invalid_website'],
  [/^The source code link is not a valid web address/, 'invalid_source_link'],
  [/^The (additional|contact) email is not a valid address/, 'invalid_email'],
  [/^Give the project a name/, 'missing_project_name'],
  [/^Give the key a name/, 'missing_key_name'],
  [/^The key name can be at most/, 'key_name_too_long'],
  [/^Add the project's website before restricting/, 'website_required'],
  [/^Confirm your email/, 'email_not_confirmed'],
  [/^Accept the API terms/, 'terms_not_accepted'],
  [/^Developer settings are not set up/, 'developer_not_enabled'],
  [/^No such project/, 'project_not_found'],
  [/^No such key/, 'key_not_found'],
  [/^This link can't be renewed/, 'link_not_renewable'],
];

/* Form field (SettingsPage.jsx) -> the name its error codes use. missing_/invalid_ + these match the server's codes
   above where both exist (missing_project_name, invalid_website, invalid_email, ...). */
const FIELD_CODES = {
  developerName: 'developer_name',
  role: 'role',
  additionalEmail: 'email',
  name: 'project_name',
  purpose: 'project_type',
  description: 'project_description',
  websiteUrl: 'website',
  site: 'website',
  label: 'key_name',
  cats: 'category',
  sourceUrl: 'source_link',
};
/* Fields whose only possible problem is being empty, though their message isn't the generic one. */
const MISSING_ONLY = new Set(['cats']);

export const errorCode = (err) => {
  const message = (err && err.message) || '';
  for (const [pattern, code] of ERROR_CODES) {
    if (pattern.test(message)) {
      return code;
    }
  }
  if (err && err.status) {
    return 'http_' + err.status;
  }
  return 'network_error'; // the request never got an answer
};

/* How a visit arrived, when nothing in the app said otherwise. Read once, for the first flow in the
   document: later flows in it are started by something in the app that sets a source first. */
let firstFlow = true;
const arrivalSource = () => {
  if (!firstFlow) {
    return 'deep_link';
  }
  firstFlow = false;
  if (initialFlowSource() === 'back_click') {
    return 'back_click';
  }
  const params = typeof window === 'undefined' ? null : new URLSearchParams(window.location.search);
  if (params && params.has('share')) {
    return 'share_link'; // the Powered by site's link
  }
  if (params && params.has('continue')) {
    return 'confirm_email_link'; // Continue on the page the confirmation email opens
  }
  return 'deep_link';
};

/* An id read from a server answer of an unexpected shape is left out, rather than failing the request it describes. */
const safely = (read) => {
  try {
    return read();
  } catch (e) {
    return undefined;
  }
};

/* The attributes this flow sends (flowAnalytics.js), as JSON on the event. Keys read on their own, as a BigQuery
   column, without knowing the flow; values use the wording the person saw, never the form's internal codes; ids end
   in _id.
     setup_status     on flow_started: how far the account had got when the visit began (setupStatus)
     sign_in_method   on flow_started: email | google | apple | google_and_apple, the logins the account has connected
     account_id       on the confirmation-link pages, which need no login: the account the link belongs to, so the
                      visit joins to that user even when the link is opened signed out (the id GA gets as user_id)
     technical_level  on About you's step_completed: the answer to "What best describes you?" (the server keeps only
                      developer or not)
     project_purpose  on a project's save: the answer to "What are you building?"
     newsletter_opt_in   on About you's and the publish form's step_completed: the developer news tick box
     limited_to_website  on key_created: whether "Limit this key to your website" was on
   The publish form's answers, split over its three events because GA4 cuts each attribute text at 100 characters:
     on project_submitted:          project_purpose, monthly_users, built_with_ai
     on the form's step_completed:  categories (several, comma-separated), newsletter_opt_in
     on publish_submitted's step_started: show_name, has_source_code, added_logo, added_donate_link
   Typed answers (website, source code link, role, other tech, inspiration, anything else, a typed user count) and the
   tools list stay in the database, under the project's id (item_id).
   technical_level and project_purpose take values SettingsPage.jsx gives from its own options (allowChoices). */
const FIXED_ATTRIBUTES = {
  setup_status: ['not_started', 'in_progress', 'complete'],
  sign_in_method: ['email', 'google', 'apple', 'google_and_apple'],
  account_id: 'id',
  newsletter_opt_in: [true, false],
  limited_to_website: [true, false],
  monthly_users: ['proof_of_concept', 'about_10', 'about_100', 'about_1000', 'other'],
  built_with_ai: [true, false],
  show_name: [true, false],
  has_source_code: [true, false],
  added_logo: [true, false],
  added_donate_link: [true, false],
};
FlowAnalytics.defineAttributes(FLOW, FIXED_ATTRIBUTES);

/* setup_status, from the developer state the page has when a visit begins: not_started (nothing done yet),
   in_progress (a confirmation email sent, developer settings on or a profile saved, but no key yet), complete (at
   least one key). */
export const setupStatus = (state) => {
  if (!state) {
    return undefined;
  }
  if ((state.projects || []).some((p) => (p.keys || []).length)) {
    return 'complete';
  }
  return state.developerEnabled || state.profile || state.confirmationSentAt ? 'in_progress' : 'not_started';
};

/* sign_in_method, from the account's connected logins (the account settings' socialProviders). */
export const signInMethod = (socialProviders = []) => {
  const google = socialProviders.includes('google');
  const apple = socialProviders.includes('apple');
  return google && apple ? 'google_and_apple' : google ? 'google' : apple ? 'apple' : 'email';
};

const DeveloperAnalytics = {
  /* The values technical_level and project_purpose may take, so only those can be sent. */
  allowChoices: ({ technicalLevel, projectPurpose, categories }) =>
    FlowAnalytics.defineAttributes(FLOW, {
      ...FIXED_ATTRIBUTES,
      technical_level: technicalLevel,
      project_purpose: projectPurpose,
      categories: { anyOf: categories },
    }),
  setNextSource: (source) => FlowAnalytics.setNextSource(FLOW, source),
  startFlow: (source, attributes) => FlowAnalytics.startFlow(FLOW, source || arrivalSource(), attributes),
  /* exit: 'account_tab' (the Account tab) | 'developer_tab' (the Developer tab again, which starts over) |
     'navigated' (a link elsewhere in the app). The page closing is sent by flowAnalytics.js itself, as 'page_closed'.
     The same tab names are flow_started's source for arriving by the tab. */
  endFlow: (exit) => FlowAnalytics.endFlow(FLOW, exit),
  flowId: () => FlowAnalytics.flowId(FLOW),
  currentStep: () => FlowAnalytics.currentStep(FLOW),

  stepStarted: (step, attributes) => FlowAnalytics.stepStarted(FLOW, step, attributes),
  stepCompleted: (result, step, attributes) => FlowAnalytics.stepCompleted(FLOW, result, step, attributes),

  /* Sends action_completed when the server answers `request`, and passes the answer (or the failure) through.
     The step is the one on screen when the request went out. itemId may be a function of the server's answer,
     for things the server creates (a new project's or key's id). */
  track(request, action, { itemType, itemId, attributes } = {}) {
    const step = FlowAnalytics.currentStep(FLOW) || undefined;
    return request.then(
      (data) => {
        FlowAnalytics.actionCompleted(FLOW, {
          action,
          status: 'success',
          step,
          itemType,
          itemId: typeof itemId === 'function' ? safely(() => itemId(data)) : itemId,
          attributes,
        });
        return data;
      },
      (err) => {
        FlowAnalytics.actionCompleted(FLOW, {
          action,
          status: 'failure',
          error: errorCode(err),
          step,
          itemType,
          itemId: typeof itemId === 'function' ? undefined : itemId,
          attributes,
        });
        throw err;
      }
    );
  },

  /* The page stopped a save before asking the server (a required field left empty, an address that isn't one).
     Reported like a server failure of the same action, so every failure of an action is in one place.
     problems: [[field, error], ...] in the order the form shows them; the first with an error names the code. */
  rejected(action, problems, { itemType, itemId } = {}) {
    const first = problems.find(([, error]) => error);
    if (!first) {
      return;
    }
    const [field, error] = first;
    const kind = error === 'auth.required_field' || MISSING_ONLY.has(field) ? 'missing' : 'invalid';
    FlowAnalytics.actionCompleted(FLOW, {
      action,
      status: 'failure',
      error: kind + '_' + (FIELD_CODES[field] || field),
      itemType,
      itemId,
    });
  },

  /* elementValue, only: get_started, back, cancel, copy_key, show_key, publish_project, api_docs, download_library,
     change_email (Confirm your email's link to the account settings, which the next flow_ended follows), and the
     clicks that open a dialog: delete_key, delete_project, add_website, limit_key (the switch, on a project with no
     website). A dialog closed without saving is cancel_ plus the dialog (cancel_delete_key, cancel_delete_project,
     cancel_add_website, cancel_limit_key), with its key or project; a step's own Cancel button is plain cancel, its
     step saying which.
     elementType: button | link | menu_item | switch. */
  clicked(elementValue, { elementType = 'button', itemType, itemId, attributes } = {}) {
    FlowAnalytics.elementClicked(FLOW, { elementType, elementValue, itemType, itemId, attributes });
  },
};

export default DeveloperAnalytics;
