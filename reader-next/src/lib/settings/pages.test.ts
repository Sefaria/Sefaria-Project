// @feature ACC-003
import { describe, expect, it } from "vitest";
import { sourceFromLink, errorCode } from "~/lib/analytics/assistant-settings";
import { projectHref, settingsPageOf } from "./pages";

describe("the settings addresses", () => {
  it("name their tab, with or without a last slash", () => {
    expect(settingsPageOf("/settings/account")).toEqual({ tab: "account", projectId: null });
    expect(settingsPageOf("/settings/library-assistant/")).toEqual({ tab: "library-assistant", projectId: null });
    expect(settingsPageOf("/settings/developer")).toEqual({ tab: "developer", projectId: null });
    expect(settingsPageOf(projectHref("a b"))).toEqual({ tab: "developer", projectId: "a b" });
  });
  it("and nothing else is one", () => {
    for (const p of ["/settings", "/settings/profile", "/settings/account/user", "/settings/developer/confirm-email/k", "/settings/developer/projects/%E0%A4%A", "/texts"]) expect(settingsPageOf(p), p).toBeNull();
  });
});
it("the assistant's own links are the only sources taken from an address", () => {
  expect(sourceFromLink("?source=personalization_toast")).toBe("personalization_toast");
  expect(sourceFromLink("?source=elsewhere")).toBeNull();
});
it("a failure is sent as a fixed code", () => {
  expect([{ status: 400, body: { error: "too_long" } }, { status: 401 }, { status: 429 }, { status: 500 }, { status: 0 }, null].map(errorCode)).toEqual(["instructions_too_long", "logged_out", "rate_limited", "http_500", "network_error", "network_error"]);
});
