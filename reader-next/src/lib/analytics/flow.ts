/**
 * The six GA4 events every multi-step flow shares, as the site's flowAnalytics.js sends them: flow_started, flow_ended,
 * step_started, step_completed, action_completed and element_clicked. The feature is named by the `flow` field, so a new feature
 * adds a flow value, not new event names. Send fixed values only: never typed text, an email, a name, an address or a key.
 *
 * `attributes` carries a few facts the shared fields cannot hold. A flow declares the keys and values it may send
 * (defineAttributes); anything else is dropped, and an object longer than GA4's 100 characters is dropped whole.
 *
 * Sent with transport beacon: some of these go out right before the page changes. The page going away ends every running flow.
 *
 * @feature ANL-016 Legacy Universal Analytics wrapper and TrackG4
 */
import { makeUuid } from "~/lib/auth/utils";
import { gtagEvent, type AnalyticsParams } from "./core";

type Value = string | number | boolean | null | undefined;
export type FlowAttributes = Record<string, Value>;
/** The values a key may take, or "id": a database id (a whole number, or a UUID's characters). */
export type AttributeSpec = Record<string, readonly Value[] | "id">;

const flows = new Map<string, { flowId: string; step: string | null }>();
const nextSources = new Map<string, string>();
const attributeSpecs = new Map<string, AttributeSpec>();

/** What an API key's value looks like. The last line of defence: no event may carry one. */
const SECRET_PATTERN = /sfr_[A-Za-z0-9]{6,}/;
const MAX_ATTRIBUTES_LENGTH = 100;

const isId = (v: Value) => (typeof v === "number" && Number.isInteger(v) && v >= 0) || (typeof v === "string" && /^[0-9a-f-]{1,36}$/i.test(v));

function encodeAttributes(flow: string, attributes?: FlowAttributes): string | undefined {
  const spec = attributeSpecs.get(flow);
  if (!attributes || !spec) return undefined;
  const kept = Object.entries(attributes).filter(([key, v]) => {
    const allowed = spec[key];
    return v !== undefined && v !== null && !!allowed && (allowed === "id" ? isId(v) : allowed.includes(v));
  });
  if (!kept.length) return undefined;
  const text = JSON.stringify(Object.fromEntries(kept));
  return text.length <= MAX_ATTRIBUTES_LENGTH ? text : undefined;
}

const safe = (fields: AnalyticsParams): AnalyticsParams =>
  Object.fromEntries(Object.entries(fields).filter(([, v]) => v !== undefined && v !== null && !(typeof v === "string" && SECRET_PATTERN.test(v))));

const send = (name: string, fields: AnalyticsParams) => gtagEvent(name, { transport_type: "beacon", ...safe(fields) });

export interface FlowAction {
  action: string;
  status: "success" | "failure";
  /** A fixed code, never the message; sent only with a failure. */
  error?: string;
  step?: string | null;
  itemType?: string;
  itemId?: string;
  attributes?: FlowAttributes;
}
export interface FlowClick {
  elementType: "button" | "link" | "menu_item" | "switch";
  elementValue: string;
  step?: string | null;
  itemType?: string;
  itemId?: string;
  attributes?: FlowAttributes;
}

const stepOf = (flow: string, step: string | null | undefined) => (step !== undefined ? step : flows.get(flow)?.step) || undefined;

export const flowAnalytics = {
  /** GA4 user properties: facts about the person, kept on their later events. */
  setUserProperties(properties: AnalyticsParams): void {
    const kept = safe(properties);
    if (!Object.keys(kept).length || typeof window === "undefined") return;
    try {
      window.gtag?.("set", "user_properties", kept);
    } catch {
      /* analytics never breaks the page */
    }
  },
  defineAttributes(flow: string, spec: AttributeSpec): void {
    attributeSpecs.set(flow, spec);
  },
  /** How the reader arrives in this feature's next flow; used once. */
  setNextSource(flow: string, source: string): void {
    nextSources.set(flow, source);
  },
  startFlow(flow: string, defaultSource?: string, attributes?: FlowAttributes): string {
    const source = nextSources.get(flow) || defaultSource || "unknown";
    nextSources.delete(flow);
    const flowId = makeUuid();
    flows.set(flow, { flowId, step: null });
    send("flow_started", { flow, flow_id: flowId, source, attributes: encodeAttributes(flow, attributes) });
    return flowId;
  },
  /** Nothing without a running flow, so a flow ends once. */
  endFlow(flow: string, exit?: string): void {
    const f = flows.get(flow);
    if (!f) return;
    flows.delete(flow);
    send("flow_ended", { flow, flow_id: f.flowId, exit: exit || "unknown", last_step: f.step || undefined });
  },
  flowId: (flow: string): string | null => flows.get(flow)?.flowId ?? null,
  currentStep: (flow: string): string | null => flows.get(flow)?.step ?? null,
  stepStarted(flow: string, step: string, attributes?: FlowAttributes): void {
    const f = flows.get(flow);
    if (!f || !step) return;
    const previous = f.step;
    f.step = step;
    send("step_started", { flow, flow_id: f.flowId, step, previous_step: previous || undefined, attributes: encodeAttributes(flow, attributes) });
  },
  /** `step`: the one on screen when the reader acted, for anything that ends after a server call. */
  stepCompleted(flow: string, result: "submitted" | "skipped", step?: string | null, attributes?: FlowAttributes): void {
    const f = flows.get(flow);
    const name = step || f?.step;
    if (!f || !name) return;
    send("step_completed", { flow, flow_id: f.flowId, step: name, result, attributes: encodeAttributes(flow, attributes) });
  },
  /** The server's answer to a save, create or delete; sent with or without a running flow. */
  actionCompleted(flow: string, { action, status, error, step, itemType, itemId, attributes }: FlowAction): void {
    send("action_completed", {
      flow,
      flow_id: flows.get(flow)?.flowId,
      action,
      status,
      error: status === "failure" ? error || "unknown" : undefined,
      step: stepOf(flow, step),
      item_type: itemType,
      item_id: itemId,
      attributes: encodeAttributes(flow, attributes),
    });
  },
  elementClicked(flow: string, { elementType, elementValue, step, itemType, itemId, attributes }: FlowClick): void {
    send("element_clicked", {
      flow,
      flow_id: flows.get(flow)?.flowId,
      element_type: elementType,
      element_value: elementValue,
      step: stepOf(flow, step),
      item_type: itemType,
      item_id: itemId,
      attributes: encodeAttributes(flow, attributes),
    });
  },
};

if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => {
    for (const flow of [...flows.keys()]) flowAnalytics.endFlow(flow, "page_closed");
  });
}
