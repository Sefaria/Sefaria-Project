/**
 * FlowAnalytics -- the six generic GA4 events any feature can share.
 *
 *   flow_started     -- a multi-step flow begins; assigns a flow_id and records how the user arrived
 *   flow_ended       -- the user was seen leaving the flow; `exit` says how, `last_step` where
 *   step_started     -- a step or full screen of the flow is shown
 *   step_completed   -- the user moved forward off a step (saved it, or skipped it)
 *   action_completed -- a save, create, delete or submit finished: the server answered (success or failure), or
 *                       the page stopped it first (a failure, e.g. a required field left empty)
 *   element_clicked  -- a click with no outcome of its own (navigation, copy, show, outbound links)
 *
 * element_shown (an element came into view) shares these fields too, but is not sent from here: it comes from a
 * data-anl-event attribute, as on the reader's "Change translation" link (ReaderPanel.jsx).
 *
 * The feature is named by the `flow` field, so a new feature adds a flow value, not new event names
 * ("API Keys Flow -- Generic Flow Events", Nov 2026). Fields are shared by every flow; a flow's detail goes
 * into the values of step, action and element_value, or into item_type + item_id. Never send free text:
 * key values, emails, names, descriptions or URLs.
 *
 * Any event can also carry `attributes`: a small JSON object of facts about the visit or the thing acted on that the
 * shared fields can't hold, e.g. {"setup_status":"not_started"}. Never form answers: those stay in the database and
 * are joined by user or project id. Each flow declares the keys it may send and the values each may take
 * (defineAttributes); anything else is dropped, so typed text can't slip in. GA4 cuts text over 100 characters,
 * so an object longer than that is dropped whole rather than sent as broken JSON. GA4's reports can't look inside
 * it; BigQuery reads it with JSON_VALUE(attributes, '$.setup_status'). Facts about the person go in GA4 user
 * properties instead (setUserProperties).
 *
 * flow_ended is sent for every exit the page can see: the feature's own (another tab, a link elsewhere in the app),
 * and the page going away (closed, reloaded, a new address), sent from `pagehide` below for every running flow.
 * Browsers don't always run that last one, phones especially, so a flow with no flow_ended means "left, way
 * unknown", not "still open".
 *
 * Calls gtag() directly, like searchAnalytics.js: these fire from view changes and API callbacks, which the
 * data-anl-* attribute system in analyticsEventTracker.js can't see.
 */
import { makeUuid } from '../auth/utils';

// flow name -> { flowId, step: the step on screen (a name) | null }
const flows = {};
// flow name -> one-shot `source` for that flow's next flow_started
const nextSources = {};

/* A key's secret value looks like this (powered_by/models.py KEY_PREFIX + 32 letters and digits). No event should ever
   carry one: item_id is a key's separate UUID, never its value. This is a last line of defence against a mistake.
   6 characters, so the shown prefix (sfr_ + 6, KEY_DISPLAY_PREFIX) is dropped too. */
const SECRET_PATTERN = /sfr_[A-Za-z0-9]{6,}/;

/* GA4's limit on an event parameter's text. */
const MAX_ATTRIBUTES_LENGTH = 100;
// flow name -> { key: [allowed values] | 'id' | 'count' }
const attributeSpecs = {};
/* An 'id' attribute is a database id: a whole number, or a UUID's characters. */
const isId = (v) => isCount(v) || (typeof v === 'string' && /^[0-9a-f-]{1,36}$/i.test(v));

const isCount = (v) => Number.isInteger(v) && v >= 0;

const isAllowed = (allowed, value) => {
  if (allowed === 'id') return isId(value);
  if (allowed === 'count') return isCount(value);
  return allowed.includes(value);
};

/* The JSON text for an event's attributes, keeping only what the flow declared; undefined when nothing is left. */
export const encodeAttributes = (flow, attributes) => {
  const spec = attributeSpecs[flow];
  if (!attributes || !spec) {
    return undefined;
  }
  const kept = {};
  for (const [key, value] of Object.entries(attributes)) {
    const allowed = spec[key];
    if (value === undefined || value === null || !allowed) {
      continue;
    }
    if (isAllowed(allowed, value)) {
      kept[key] = value;
    }
  }
  if (!Object.keys(kept).length) {
    return undefined;
  }
  const text = JSON.stringify(kept);
  return text.length <= MAX_ATTRIBUTES_LENGTH ? text : undefined;
};

/* Never throws: these calls sit inside effects, click handlers and API callbacks, where an error here would break the
   page or turn a successful save into a failure. Analytics failing must only lose the event. */
export const send = (name, fields) => {
  try {
    sendUnsafe(name, fields);
  } catch (e) {
    /* dropped */
  }
};

const sendUnsafe = (name, fields) => {
  const params = {};
  for (const [key, value] of Object.entries(fields)) {
    if (value === undefined || value === null) {
      continue;
    }
    if (typeof value === 'string' && SECRET_PATTERN.test(value)) {
      continue; // dropped, never sent
    }
    params[key] = value;
  }
  if (typeof gtag !== 'function') {
    return; // ad blockers, or local dev without GOOGLE_GTAG
  }
  // Beacon: some of these fire right before the page changes, and the default transport can drop them.
  gtag('event', name, { transport_type: 'beacon', ...params });
};

/* GA4 user properties: facts about the person rather than the visit, kept on every later event of theirs. Same rules
   as events: fixed values only, nothing that looks like a key, and never throws. */
const setUserPropertiesUnsafe = (properties) => {
  const kept = {};
  for (const [key, value] of Object.entries(properties)) {
    if (value !== undefined && value !== null && !(typeof value === 'string' && SECRET_PATTERN.test(value))) {
      kept[key] = value;
    }
  }
  if (Object.keys(kept).length && typeof gtag === 'function') {
    gtag('set', 'user_properties', kept);
  }
};

const FlowAnalytics = {
  setUserProperties(properties) {
    try {
      setUserPropertiesUnsafe(properties);
    } catch (e) {
      /* dropped */
    }
  },

  /* The attributes this flow may send: { key: [allowed values] | 'id' | 'count' }. Call once, where the flow's code loads. */
  defineAttributes(flow, spec) {
    attributeSpecs[flow] = spec;
  },

  /* Labels how the user arrives in the next flow of this feature (e.g. 'back_click' from a popstate handler).
     Used once by the next startFlow, which falls back to its own default without it. */
  setNextSource(flow, source) {
    nextSources[flow] = source;
  },

  /* Begins a new flow for this feature, replacing any that was running, and sends flow_started. */
  startFlow(flow, defaultSource, attributes) {
    const source = nextSources[flow] || defaultSource || 'unknown';
    delete nextSources[flow];
    const flowId = makeUuid();
    flows[flow] = { flowId, step: null };
    send('flow_started', { flow, flow_id: flowId, source, attributes: encodeAttributes(flow, attributes) });
    return flowId;
  },

  /* Ends the running flow and sends flow_ended. exit: how the user left ('page_closed' for the page going away; a
     feature adds its own, e.g. 'account_tab', 'navigated'). No-op without a running flow, so a flow ends once. */
  endFlow(flow, exit) {
    const f = flows[flow];
    if (!f) {
      return;
    }
    delete flows[flow];
    send('flow_ended', { flow, flow_id: f.flowId, exit: exit || 'unknown', last_step: f.step || undefined });
  },

  flowId(flow) {
    return flows[flow] ? flows[flow].flowId : null;
  },

  /* The name of the step on screen, or null. Callers that finish a step after an async call snapshot this
     when the user acts, so a later screen change doesn't relabel it. */
  currentStep(flow) {
    return flows[flow] ? flows[flow].step : null;
  },

  /* A step was shown. previous_step is the step on screen just before it in this flow (none for a flow's first
     step), so going back reads as step: about_you, previous_step: project. Steps carry no number or total:
     those would break whenever a step is added or moved, and the step names plus previous_step say the same.
     No-op outside a flow. */
  stepStarted(flow, step, attributes) {
    const f = flows[flow];
    if (!f || !step) {
      return;
    }
    const previous = f.step;
    f.step = step;
    send('step_started', {
      flow,
      flow_id: f.flowId,
      step,
      previous_step: previous || undefined,
      attributes: encodeAttributes(flow, attributes),
    });
  },

  /* The user moved forward off a step. result: 'submitted' | 'skipped'. `step` defaults to the step on screen;
     pass the snapshot taken when the user acted for anything that finishes after a server call. */
  stepCompleted(flow, result, step, attributes) {
    const f = flows[flow];
    const name = step || (f && f.step);
    if (!f || !name) {
      return;
    }
    send('step_completed', {
      flow,
      flow_id: f.flowId,
      step: name,
      result,
      attributes: encodeAttributes(flow, attributes),
    });
  },

  /* A server-confirmed outcome. Sent with or without a running flow (flow_id is then left out).
     status: 'success' | 'failure'; error: a stable code, never the message text. */
  actionCompleted(flow, { action, status, error, step, itemType, itemId, attributes }) {
    const f = flows[flow];
    send('action_completed', {
      flow,
      flow_id: f ? f.flowId : undefined,
      action,
      status,
      error: status === 'failure' ? error || 'unknown' : undefined,
      step: step !== undefined ? step : f ? f.step || undefined : undefined,
      item_type: itemType,
      item_id: itemId,
      attributes: encodeAttributes(flow, attributes),
    });
  },

  /* One of a feature's short list of tracked clicks. elementType: 'button' | 'link' | 'menu_item'. */
  elementClicked(flow, { elementType, elementValue, step, itemType, itemId, attributes }) {
    const f = flows[flow];
    send('element_clicked', {
      flow,
      flow_id: f ? f.flowId : undefined,
      element_type: elementType,
      element_value: elementValue,
      step: step !== undefined ? step : f ? f.step || undefined : undefined,
      item_type: itemType,
      item_id: itemId,
      attributes: encodeAttributes(flow, attributes),
    });
  },
};

/* The page going away (closed, reloaded, a full navigation, or into the back/forward cache) ends every running flow.
   pagehide, not unload: it's the one browsers fire most reliably, and gtag sends these as beacons. A page restored
   from the cache starts new flows (the features' own pageshow handlers). */
if (typeof window !== 'undefined' && window.addEventListener) {
  window.addEventListener('pagehide', () => {
    Object.keys(flows).forEach((flow) => FlowAnalytics.endFlow(flow, 'page_closed'));
  });
}

export default FlowAnalytics;
