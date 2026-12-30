// @feature ANL-016
import { beforeEach, describe, expect, it } from "vitest";
import { analyticsLog } from "./core";
import { flowAnalytics } from "./flow";

const sent = () => analyticsLog.map((e) => ({ event: e.name, ...e.params }));
beforeEach(() => {
  flowAnalytics.endFlow("f");
  analyticsLog.length = 0;
});

describe("flowAnalytics", () => {
  it("gives every event of a flow its id, and ends it once", () => {
    const id = flowAnalytics.startFlow("f", "direct");
    flowAnalytics.stepStarted("f", "one");
    flowAnalytics.stepCompleted("f", "submitted");
    flowAnalytics.endFlow("f", "navigated");
    flowAnalytics.endFlow("f", "navigated");
    expect(sent()).toEqual([
      { event: "flow_started", flow: "f", flow_id: id, source: "direct", transport_type: "beacon" },
      { event: "step_started", flow: "f", flow_id: id, step: "one", transport_type: "beacon" },
      { event: "step_completed", flow: "f", flow_id: id, step: "one", result: "submitted", transport_type: "beacon" },
      { event: "flow_ended", flow: "f", flow_id: id, exit: "navigated", last_step: "one", transport_type: "beacon" },
    ]);
  });
  it("the page going away ends a running flow; the next one uses the source it was given, once", () => {
    flowAnalytics.startFlow("f");
    window.dispatchEvent(new Event("pagehide"));
    expect(sent().at(-1)).toMatchObject({ event: "flow_ended", exit: "page_closed" });
    flowAnalytics.setNextSource("f", "email_link");
    flowAnalytics.startFlow("f", "direct");
    flowAnalytics.startFlow("f", "direct");
    expect(sent().filter((e) => e.event === "flow_started").map((e) => (e as unknown as { source: string }).source)).toEqual(["unknown", "email_link", "direct"]);
  });
  it("sends no undeclared attribute, and nothing that looks like a key", () => {
    flowAnalytics.defineAttributes("f", { kind: ["a", "b"], project: "id" });
    flowAnalytics.actionCompleted("f", { action: "x", status: "success", attributes: { kind: "a", project: 12, name: "typed" } });
    flowAnalytics.actionCompleted("f", { action: "x", status: "success", attributes: { kind: "c" } });
    flowAnalytics.elementClicked("f", { elementType: "button", elementValue: "sfr_abcdef123" });
    expect(sent()[0]).toMatchObject({ attributes: '{"kind":"a","project":12}' });
    expect(sent()[1]).not.toHaveProperty("attributes");
    expect(sent()[2]).not.toHaveProperty("element_value");
  });
});
