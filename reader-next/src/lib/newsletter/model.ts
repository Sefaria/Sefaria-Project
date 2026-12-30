/**
 * The newsletter sign-up page's rules, without React: what makes the form valid, what changed, and whether a confirmation email comes
 * (static/js/NewsletterSignUpPage/NewsletterSignUpPageForm.jsx and NewsletterConfirmationView.jsx).
 *
 * @feature STA-012 Educators, Word-by-Word, newsletter and sponsorship pages
 */
import { isValidEmailAddress } from "~/lib/user/newsletter";
import type { NewsletterList } from "./api";
import type { NewsletterStringKey } from "./strings";

export interface NewsletterFormData {
  firstName: string;
  lastName: string;
  email: string;
  confirmEmail: string;
  selected: Record<string, boolean>;
  wantsMarketingEmails: boolean;
  learningLevel: number | null;
}
export type TextField = "firstName" | "lastName" | "email" | "confirmEmail";
export type Field = TextField | "newsletters";
export type FieldErrors = Partial<Record<Field, NewsletterStringKey>>;

export const EMPTY_FORM: NewsletterFormData = { firstName: "", lastName: "", email: "", confirmEmail: "", selected: {}, wantsMarketingEmails: true, learningLevel: null };

/** The order the errors are listed in: the form's own. */
const FIELDS: readonly Field[] = ["firstName", "lastName", "email", "confirmEmail", "newsletters"];

/** What is wrong with one field, or null. An address is checked (and sent) without the spaces a paste brings around it. */
export function fieldError(field: Field, data: NewsletterFormData, signedIn: boolean): NewsletterStringKey | null {
  // a signed-in reader's name and address are the account's, and they may choose no list at all
  if (signedIn) return null;
  switch (field) {
    case "firstName":
      return data.firstName.trim() ? null : "newsletter_sign_up_page.enter_first_name";
    case "lastName":
      return data.lastName.trim() ? null : "newsletter_sign_up_page.enter_last_name";
    case "email":
      if (!data.email.trim()) return "newsletter_sign_up_page.enter_email";
      return isValidEmailAddress(data.email.trim()) ? null : "newsletter_sign_up_page.valid_email";
    case "confirmEmail":
      return data.email.trim() === data.confirmEmail.trim() ? null : "newsletter_sign_up_page.emails_mismatch";
    case "newsletters":
      return Object.values(data.selected).some(Boolean) ? null : "newsletter_sign_up_page.select_newsletter";
  }
}

/** `errors` with these fields checked again, always in the form's order. */
export function recheck(errors: FieldErrors, fields: readonly Field[], data: NewsletterFormData, signedIn: boolean): FieldErrors {
  const out: FieldErrors = {};
  for (const f of FIELDS) {
    const error = fields.includes(f) ? fieldError(f, data, signedIn) : errors[f];
    if (error) out[f] = error;
  }
  return out;
}

export const validate = (data: NewsletterFormData, signedIn: boolean): FieldErrors => recheck({}, FIELDS, data, signedIn);

/** The fields to check again when the reader leaves one: leaving the address also settles whether the second one matches it. */
export const recheckedOnBlur = (field: TextField, data: NewsletterFormData, errors: FieldErrors): Field[] =>
  field === "email" && (data.confirmEmail !== "" || errors.confirmEmail) ? ["email", "confirmEmail"] : [field];

export interface SubscriptionDiff {
  added: string[];
  removed: string[];
}
export function subscriptionDiff(before: Record<string, boolean>, now: Record<string, boolean>): SubscriptionDiff {
  return { added: Object.keys(now).filter((k) => now[k] && !before[k]), removed: Object.keys(before).filter((k) => before[k] && !now[k]) };
}

/**
 * Whether a confirmation email comes: ActiveCampaign sends one for a new subscription to the general list only (the one marked primary,
 * else the first). `diff` is a signed-in reader's change; a visitor's sign-up is all new.
 */
export function sendsConfirmation(lists: readonly NewsletterList[], selected: Record<string, boolean>, diff: SubscriptionDiff | null): boolean {
  const general = lists.find((l) => l.primary) ?? lists[0];
  if (!general) return false;
  return diff ? diff.added.includes(general.key) : !!selected[general.key];
}

/** A list's name in the interface's language, else in the other one, else its key. */
export function listLabel(lists: readonly NewsletterList[], key: string, lang: "en" | "he"): string {
  const name = lists.find((l) => l.key === key)?.displayName;
  return (lang === "he" ? name?.he || name?.en : name?.en || name?.he) || key;
}

/** The survey's choices. `analyticsName` is the English label the reports use; readers see the description only. */
export const LEARNING_LEVELS = [
  { value: 1, analyticsName: "Newcomer", description: "newsletter_sign_up_page.learning_level_1.description" },
  { value: 2, analyticsName: "Beginner", description: "newsletter_sign_up_page.learning_level_2.description" },
  { value: 3, analyticsName: "Intermediate", description: "newsletter_sign_up_page.learning_level_3.description" },
  { value: 4, analyticsName: "Advanced", description: "newsletter_sign_up_page.learning_level_4.description" },
  { value: 5, analyticsName: "Expert", description: "newsletter_sign_up_page.learning_level_5.description" },
] as const satisfies readonly { value: number; analyticsName: string; description: NewsletterStringKey }[];
