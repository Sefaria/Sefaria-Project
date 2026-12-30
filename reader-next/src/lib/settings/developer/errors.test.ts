/** A server refusal shows our own copy, never the server's words. */
// @feature ACC-003
import { describe, expect, it } from "vitest";
import { bi } from "../strings";
import { errorText, fieldErrorOf, isDailyLimit, keyFailure, SITE_INVALID } from "./errors";

describe("developer settings failures", () => {
  it("shows the copy for a known refusal, in the reader's language", () => {
    const err = new Error("You've asked for 5 links today. Try again tomorrow.");
    expect(errorText(err, "en")).toBe(bi("developer.errors.daily_link_limit.error", { count: "5" }).en);
    expect(errorText(err, "he")).toBe(bi("developer.errors.daily_link_limit.error", { count: "5" }).he);
    expect(isDailyLimit(err)).toBe(true);
  });
  it("shows the action's general message for anything else", () => {
    expect(errorText(new Error("Traceback: secret detail"), "en")).toBe(bi("developer.errors.save_failed.error").en);
    expect(errorText("not an error", "en", "developer.errors.key_create_failed.error")).toBe(bi("developer.errors.key_create_failed.error").en);
  });
  it("puts a refusal about one field on that field", () => {
    expect(fieldErrorOf(new Error("The website is not a valid web address."))).toEqual({ field: "websiteUrl", error: SITE_INVALID });
    expect(fieldErrorOf(new Error("Something else"))).toBeNull();
    expect(keyFailure(new Error("Give the key a name."), "en")).toEqual({ labelError: "auth.required_field" });
  });
});
