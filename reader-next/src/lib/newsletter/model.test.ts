import { describe, expect, it } from "vitest";
import { EMPTY_FORM, listLabel, recheck, recheckedOnBlur, sendsConfirmation, subscriptionDiff, validate, type NewsletterFormData } from "./model";

const good: NewsletterFormData = { ...EMPTY_FORM, firstName: "Reader", lastName: "One", email: "user1@example.com", confirmEmail: "user1@example.com", selected: { news: true } };
const LISTS = [
  { key: "edu", displayName: { en: "Educators", he: null }, icon: null, primary: false },
  { key: "news", displayName: { en: "News", he: "חדשות" }, icon: null, primary: true },
];

// @feature STA-012 @feature PRM-016
describe("the newsletter form's rules", () => {
  it("an empty form: every field, in the form's order, and no complaint that two empty addresses differ", () => {
    expect(Object.entries(validate(EMPTY_FORM, false))).toEqual([
      ["firstName", "newsletter_sign_up_page.enter_first_name"],
      ["lastName", "newsletter_sign_up_page.enter_last_name"],
      ["email", "newsletter_sign_up_page.enter_email"],
      ["newsletters", "newsletter_sign_up_page.select_newsletter"],
    ]);
  });
  it("spaces are not a name, and are ignored around an address", () => {
    expect(validate({ ...good, firstName: "  " }, false)).toEqual({ firstName: "newsletter_sign_up_page.enter_first_name" });
    expect(validate({ ...good, email: " user1@example.com " }, false)).toEqual({});
  });
  it("a malformed address, and one that is not repeated", () => {
    expect(validate({ ...good, email: "user1", confirmEmail: "user1" }, false)).toEqual({ email: "newsletter_sign_up_page.valid_email" });
    expect(validate({ ...good, confirmEmail: "user2@example.com" }, false)).toEqual({ confirmEmail: "newsletter_sign_up_page.emails_mismatch" });
  });
  it("a list that was ticked and unticked is not chosen", () => {
    expect(validate({ ...good, selected: { news: false } }, false)).toHaveProperty("newsletters");
  });
  it("a signed-in reader may choose no list at all", () => {
    expect(validate(EMPTY_FORM, true)).toEqual({});
  });
  it("leaving the address checks the second one too, once there is something to compare or an error to clear", () => {
    expect(recheckedOnBlur("email", { ...good, confirmEmail: "" }, {})).toEqual(["email"]);
    expect(recheckedOnBlur("email", good, {})).toEqual(["email", "confirmEmail"]);
    expect(recheckedOnBlur("email", { ...good, confirmEmail: "" }, { confirmEmail: "newsletter_sign_up_page.emails_mismatch" })).toEqual(["email", "confirmEmail"]);
    expect(recheckedOnBlur("lastName", good, {})).toEqual(["lastName"]);
  });
  it("checking one field again leaves the others' errors alone", () => {
    const errors = validate(EMPTY_FORM, false);
    expect(Object.keys(recheck(errors, ["firstName"], { ...EMPTY_FORM, firstName: "Reader" }, false))).toEqual(["lastName", "email", "newsletters"]);
  });
  it("what was added and removed", () => {
    expect(subscriptionDiff({ a: true, b: true }, { a: true, b: false, c: true, d: false })).toEqual({ added: ["c"], removed: ["b"] });
  });
  it("a confirmation email comes only for a new subscription to the general list: the primary one, else the first", () => {
    expect(sendsConfirmation(LISTS, { news: true }, null)).toBe(true);
    expect(sendsConfirmation(LISTS, { edu: true }, null)).toBe(false);
    expect(sendsConfirmation(LISTS, { news: true }, { added: ["edu"], removed: [] })).toBe(false);
    expect(sendsConfirmation(LISTS, { news: true }, { added: ["news"], removed: [] })).toBe(true);
    expect(sendsConfirmation(LISTS.map((l) => ({ ...l, primary: false })), { edu: true }, null)).toBe(true);
    expect(sendsConfirmation([], { news: true }, null)).toBe(false);
  });
  it("a list's name falls back to the other language, then to its key", () => {
    expect(listLabel(LISTS, "news", "he")).toBe("חדשות");
    expect(listLabel(LISTS, "edu", "he")).toBe("Educators");
    expect(listLabel(LISTS, "gone", "en")).toBe("gone");
  });
});
