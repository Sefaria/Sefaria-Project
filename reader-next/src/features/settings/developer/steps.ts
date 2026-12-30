/**
 * The screens of the Developer tab, and the step each one reports to analytics.
 *
 * @feature ACC-018 Developer settings: setting up
 */
import type { KeyFailure } from "~/lib/settings/developer/errors";

/** `newproj` starts from the home's button, `firstkey` from its empty table: the same form. */
export type Screen =
  | "profile" | "setupProfile" | "setupProject" | "setupProjectEdit" | "setupKey" | "newproj" | "firstkey" | "projectKey" | "newkey" | "wait" | "share" | "submitted" | "editproj";

/**
 * The screen open over the home; null is the home, or before About you is saved the welcome screen and the first setup steps. Kept in
 * browser history: it must never carry a key's value.
 */
export interface View {
  screen: Screen;
  projectId?: string;
  /** Part of the first setup: steps are numbered, and back goes to the step before. */
  inSetup?: boolean;
  /** That setup began with confirming the email, so its steps count from two. */
  withConfirm?: boolean;
  /** The publish form with no project fixed: opened by its link, or from the header. */
  fromLink?: boolean;
  /** The key form open again after a key couldn't be made, with the name typed. */
  keyFailure?: KeyFailure;
  keyLabel?: string;
}

/** Where a visit is: the view, and whether "Get started" was pressed. */
export interface Place {
  view: View | null;
  started: boolean;
}
