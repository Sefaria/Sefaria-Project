/**
 * What a developer settings failure says. Server messages are never shown word for word: the ones a person can run into have their own
 * copy, and every other one shows the general message for the action. Matched on the server's English.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { bi, type StringKey, type StringParams } from "../strings";

/** A field's problem: one of the sign-in forms' messages, or one of the settings strings. */
export type FieldErrorKey = "auth.required_field" | "auth.invalid_email" | StringKey;
export type ProjectField = "name" | "purpose" | "description" | "websiteUrl";

/** One message for a website that isn't a real address, under every website field. */
export const SITE_INVALID: FieldErrorKey = "developer.common.invalid_website.error";

interface Copy {
  id: StringKey;
  params?: StringParams;
}

const SERVER_COPY: [RegExp, StringKey, ((m: RegExpMatchArray) => StringParams)?][] = [
  [/^Log in to use developer settings/, "developer.errors.logged_out.error"],
  [/^No such project/, "developer.errors.project_missing.error"],
  [/^No such key/, "developer.errors.key_missing.error"],
  [/^Wait a minute before asking for another email/, "developer.errors.link_rate_limited.error"],
  [/^You've asked for (\d+) links today/, "developer.errors.daily_link_limit.error", (m) => ({ count: m[1]! })],
  [/^The website is not a valid web address/, "developer.common.invalid_website.error"],
  [/^Your account has no email address/, "developer.errors.no_account_email.error"],
  [/^Confirm your email address to submit a project to Powered by/, "developer.common.confirm_email_to_publish"],
  [/^A key can't be restricted to .+ because other people's sites share it/, "developer.errors.shared_host.error"],
  [/^A key can't be restricted to .+ because it isn't a public domain/, "developer.errors.not_a_domain.error"],
];

export const serverMessage = (err: unknown): string => (err instanceof Error ? err.message : "");

function errorCopy(err: unknown, fallback: StringKey): Copy {
  const raw = serverMessage(err);
  for (const [pattern, id, params] of SERVER_COPY) {
    const m = raw.match(pattern);
    if (m) return { id, params: params?.(m) };
  }
  return { id: fallback };
}

/** The failure's message in the reader's language. */
export function errorText(err: unknown, lang: "en" | "he", fallback: StringKey = "developer.errors.save_failed.error"): string {
  const { id, params } = errorCopy(err, fallback);
  return bi(id, params)[lang];
}

/** A server refusal about one field shows on that field; null when it isn't about one. */
export function fieldErrorOf(err: unknown): { field: ProjectField | "label" | "additionalEmail"; error: FieldErrorKey } | null {
  const raw = serverMessage(err);
  if (/^The website is not a valid web address/.test(raw)) return { field: "websiteUrl", error: SITE_INVALID };
  if (/^Add the project's website to make it public/.test(raw)) return { field: "websiteUrl", error: "auth.required_field" };
  if (/^Give the project a name/.test(raw)) return { field: "name", error: "auth.required_field" };
  if (/^Give the key a name/.test(raw)) return { field: "label", error: "auth.required_field" };
  if (/^The additional email is not a valid address/.test(raw)) return { field: "additionalEmail", error: "auth.invalid_email" };
  return null;
}

/** A key that couldn't be made: what the key form says when it opens again. */
export interface KeyFailure {
  message?: string;
  labelError?: FieldErrorKey;
}
export function keyFailure(err: unknown, lang: "en" | "he"): KeyFailure {
  const onField = fieldErrorOf(err);
  if (onField?.field === "label") return { labelError: onField.error };
  return { message: errorText(err, lang, "developer.errors.key_create_failed.error") };
}

/** Was a confirmation email refused by the daily limit (and not because one went out a minute ago, whose link still works)? */
export const isDailyLimit = (err: unknown): boolean => /today/.test(serverMessage(err));
