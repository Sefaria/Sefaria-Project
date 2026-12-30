/**
 * The shared flow events (src/lib/analytics/flow.ts) as the developer settings call them, with the items they name.
 *
 * Never send free text: key values, emails, names, descriptions or URLs. `attributes` holds only the keys and values the flow declared
 * (defineAttributes); anything else is dropped, so typed text can't slip in.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { flowAnalytics, type AttributeSpec, type FlowAttributes } from "~/lib/analytics/flow";

export type AttributeValue = FlowAttributes[string];
export type Attributes = FlowAttributes;
export type ItemType = "project" | "key" | "profile";
export interface Item {
  itemType?: ItemType;
  itemId?: string;
}

export const setUserProperties = (properties: Record<string, string>) => flowAnalytics.setUserProperties(properties);
export const defineAttributes = (flow: string, spec: AttributeSpec) => flowAnalytics.defineAttributes(flow, spec);
export const setNextSource = (flow: string, source: string) => flowAnalytics.setNextSource(flow, source);
/** `source` is how the reader arrived when nothing set one. */
export const startFlow = (flow: string, source: () => string, attributes?: Attributes): string => flowAnalytics.startFlow(flow, source(), attributes);
export const endFlow = (flow: string, exit: string) => flowAnalytics.endFlow(flow, exit);
export const currentStep = (flow: string): string | null => flowAnalytics.currentStep(flow);
export const stepStarted = (flow: string, step: string, attributes?: Attributes) => flowAnalytics.stepStarted(flow, step, attributes);
export const stepCompleted = (flow: string, result: "submitted" | "skipped", step?: string | null, attributes?: Attributes) => flowAnalytics.stepCompleted(flow, result, step, attributes);
export const actionCompleted = (flow: string, action: Item & { action: string; status: "success" | "failure"; error?: string; step?: string | null; attributes?: Attributes }) =>
  flowAnalytics.actionCompleted(flow, { ...action, step: action.step ?? undefined });
export const elementClicked = (flow: string, click: Item & { elementType: "button" | "link" | "menu_item" | "switch"; elementValue: string; attributes?: Attributes }) => flowAnalytics.elementClicked(flow, click);
