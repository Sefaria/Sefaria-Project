/*
 * Library Assistant settings analytics: the shared flow events (sefaria/flowAnalytics.js) with
 * flow = assistant_settings. Spec: "Personalized LA Responses: Analytics Events" (Dec 2026).
 *
 * One flow per visit to the Library Assistant tab: flow_started when the tab is shown, flow_ended when the user
 * leaves it. No steps. Send fixed values only: never the Profile text, the Instructions text, or what the user typed
 * in the Update profile box.
 */
import FlowAnalytics from './sefaria/flowAnalytics';

export const FLOW = 'assistant_settings';

/* How the user got here. The widget's links to this page carry ?source= (ai-chatbot settingsLink.js). */
export const SOURCES = ['personalization_toast', 'personalization_menu_item', 'disable_assistant_menu_item'];

/* The widget's ?source=, or null. Read when the tab first renders, before the app rewrites the address bar (dropping
   the query); undefined on the server. */
export const sourceFromLink = () => {
  try {
    const source = new URLSearchParams(window.location.search).get('source');
    return SOURCES.includes(source) ? source : null;
  } catch (e) {
    return null;
  }
};

/* A failed request as a fixed code (spec: refused, instructions_too_long, rate_limited, logged_out, network_error,
   http_<status>). `e` is what chatbotApi.laSettings rejects with, or a jqXHR. */
export const errorCode = (e) => {
  const status = e && e.status;
  if (status === 400 && e.body && e.body.error === 'too_long') return 'instructions_too_long';
  if (status === 401) return 'logged_out';
  if (status === 429) return 'rate_limited';
  if (status) return 'http_' + status;
  return 'network_error'; // the request never got an answer (status 0, a timeout, an unexpected reply)
};

const AssistantSettingsAnalytics = {
  /* source: one of SOURCES (the widget's links), 'settings_tab' (a click on the tab) or 'direct' (anything else:
     typed, bookmarked, another link). */
  startFlow: (source) => FlowAnalytics.startFlow(FLOW, source || 'direct'),
  /* exit: 'settings_tab' (another settings tab) | 'navigated' (a link elsewhere in the app). The page closing is sent
     by flowAnalytics.js itself, as 'page_closed'. A no-op when no flow is running, so a flow ends once. */
  endFlow: (exit) => FlowAnalytics.endFlow(FLOW, exit),

  /* action: assistant_enabled | assistant_disabled | profile_enabled | profile_disabled | profile_updated |
     profile_cleared | instructions_enabled | instructions_disabled | instructions_saved | instructions_cleared.
     error: a code from errorCode(), or 'refused'; only with status failure. */
  completed: (action, error) =>
    FlowAnalytics.actionCompleted(FLOW, { action, status: error ? 'failure' : 'success', error: error || undefined }),

  /* elementValue: learn_more (link) | clear_profile (button, opens the dialog) | cancel_clear_profile (button: the
     dialog closed without clearing, by Cancel, Escape or a click outside it). */
  clicked: (elementValue, elementType = 'button') => FlowAnalytics.elementClicked(FLOW, { elementType, elementValue }),
};

export default AssistantSettingsAnalytics;
