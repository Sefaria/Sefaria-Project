/**
 * The six generic GA4 events any multi-step feature can share (static/js/sefaria/flowAnalytics.js), with the old site's names and fields:
 *
 *   flow_started     a multi-step flow begins; assigns a flow_id and records how the reader arrived
 *   flow_ended       the reader was seen leaving; `exit` says how, `last_step` where
 *   step_started     a step or full screen of the flow is shown
 *   step_completed   the reader moved forward off a step (submitted or skipped it)
 *   action_completed a save, create or delete finished: the server answered, or the page stopped it first (a failure)
 *   element_clicked  a click with no outcome of its own (navigation, copy, show, outbound links)
 *
 * Never send free text: key values, emails, names, descriptions or URLs. `attributes` is a small JSON object of the keys and values its
 * flow declared (defineAttributes); anything else is dropped, so typed text can't slip in.
 *
 * @feature ACC-003 Account settings
 */
import { gtagEvent, type AnalyticsParams } from "~/lib/analytics/core";
import { makeUuid } from "~/lib/auth/utils";

export type AttributeValue = string | number | boolean | null | undefined;
export type Attributes = Record<string, AttributeValue>;
type AttributeSpec = Record<string, "id" | readonly (string | boolean)[]>;
export type ItemType = "project" | "key" | "profile";
export interface Item {
  itemType?: ItemType;
  itemId?: string;
}

/** The running flows: the step on screen, or null. Module state, but only ever touched in the browser. */
const flows = new Map<string, { flowId: string; step: string | null }>();
/** One-shot `source` for a flow's next flow_started. */
const nextSources = new Map<string, string>();
const attributeSpecs = new Map<string, AttributeSpec>();

/** What a key's value looks like (powered_by/models.py KEY_PREFIX), its shown prefix included. The last line of defence against sending one. */
const SECRET_PATTERN = /sfr_[A-Za-z0-9]{6,}/;
/** GA4's limit on an event parameter's text: a longer object is dropped whole rather than sent as broken JSON. */
const MAX_ATTRIBUTES_LENGTH = 100;

/** A database id: a whole number, or a UUID's characters. */
const isId = (v: AttributeValue) => (typeof v === "number" && Number.isInteger(v) && v >= 0) || (typeof v === "string" && /^[0-9a-f-]{1,36}$/i.test(v));

function encodeAttributes(flow: string, attributes?: Attributes): string | undefined {
  const spec = attributeSpecs.get(flow);
  if (!attributes || !spec) return undefined;
  const kept = Object.entries(attributes).filter(([key, value]) => {
    const allowed = spec[key];
    if (value === undefined || value === null || !allowed) return false;
    return allowed === "id" ? isId(value) : allowed.includes(value as string | boolean);
  });
  if (!kept.length) return undefined;
  const text = JSON.stringify(Object.fromEntries(kept));
  return text.length <= MAX_ATTRIBUTES_LENGTH ? text : undefined;
}

const isSecret = (value: unknown) => typeof value === "string" && SECRET_PATTERN.test(value);

/** Beacon: some of these are sent right before the page changes, and the default transport can drop them. */
function send(name: string, fields: AnalyticsParams) {
  const params = Object.fromEntries(Object.entries(fields).filter(([, v]) => v !== undefined && v !== null && !isSecret(v)));
  gtagEvent(name, { transport_type: "beacon", ...params });
}

/** GA4 user properties: facts about the person rather than the visit. Fixed values only. */
export function setUserProperties(properties: Record<string, string>) {
  const kept = Object.fromEntries(Object.entries(properties).filter(([, v]) => !isSecret(v)));
  try {
    if (Object.keys(kept).length) window.gtag?.("set", "user_properties", kept);
  } catch {
    /* analytics never breaks the page */
  }
}

/** The attributes a flow may send: the values each may take, or "id". */
export const defineAttributes = (flow: string, spec: AttributeSpec) => void attributeSpecs.set(flow, spec);

/** How the reader arrives in the next flow of this feature. Used once by the next startFlow. */
export const setNextSource = (flow: string, source: string) => void nextSources.set(flow, source);

/** Begins a flow, replacing any that was running. `source` is asked for only when nothing set one. */
export function startFlow(flow: string, source: () => string, attributes?: Attributes): string {
  const arrived = source();
  const from = nextSources.get(flow) ?? arrived;
  nextSources.delete(flow);
  const flowId = makeUuid();
  flows.set(flow, { flowId, step: null });
  send("flow_started", { flow, flow_id: flowId, source: from, attributes: encodeAttributes(flow, attributes) });
  return flowId;
}

/** Nothing happens without a running flow, so a flow ends once. */
export function endFlow(flow: string, exit: string) {
  const f = flows.get(flow);
  if (!f) return;
  flows.delete(flow);
  send("flow_ended", { flow, flow_id: f.flowId, exit, last_step: f.step });
}

/** The step on screen. A step that ends after a server call takes it when the reader acts, so a later screen doesn't relabel it. */
export const currentStep = (flow: string): string | null => flows.get(flow)?.step ?? null;

export function stepStarted(flow: string, step: string, attributes?: Attributes) {
  const f = flows.get(flow);
  if (!f) return;
  const previous = f.step;
  f.step = step;
  send("step_started", { flow, flow_id: f.flowId, step, previous_step: previous, attributes: encodeAttributes(flow, attributes) });
}

export function stepCompleted(flow: string, result: "submitted" | "skipped", step?: string | null, attributes?: Attributes) {
  const f = flows.get(flow);
  const name = step || f?.step;
  if (!f || !name) return;
  send("step_completed", { flow, flow_id: f.flowId, step: name, result, attributes: encodeAttributes(flow, attributes) });
}

/** A confirmed outcome, sent with or without a running flow. `error` is a stable code, never the message's text. */
export function actionCompleted(flow: string, a: Item & { action: string; status: "success" | "failure"; error?: string; step?: string | null; attributes?: Attributes }) {
  const f = flows.get(flow);
  send("action_completed", {
    flow,
    flow_id: f?.flowId,
    action: a.action,
    status: a.status,
    error: a.status === "failure" ? a.error || "unknown" : undefined,
    step: a.step ?? f?.step,
    item_type: a.itemType,
    item_id: a.itemId,
    attributes: encodeAttributes(flow, a.attributes),
  });
}

export function elementClicked(flow: string, c: Item & { elementType: string; elementValue: string; attributes?: Attributes }) {
  const f = flows.get(flow);
  send("element_clicked", { flow, flow_id: f?.flowId, element_type: c.elementType, element_value: c.elementValue, step: f?.step, item_type: c.itemType, item_id: c.itemId, attributes: encodeAttributes(flow, c.attributes) });
}

// The page going away (closed, reloaded, or into the back/forward cache) ends every running flow. pagehide is the event browsers run
// most reliably; a page restored from the cache starts new flows itself.
if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => {
    for (const flow of [...flows.keys()]) endFlow(flow, "page_closed");
  });
}
