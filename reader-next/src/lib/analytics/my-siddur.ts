/**
 * My Siddur's GA4 events, as sefaria.org's mySiddurAnalytics.js. The sheet and the menu note are messages and the site menu is
 * nav_clicked (messages.ts). Whether a save worked is `action_completed` with flow "my_siddur"; the reader's preferences button and
 * Change are `element_clicked` with flow "reader".
 *
 * @feature ANL-018 My Siddur analytics
 */
import { sendBeaconEvent, trackNavClick } from "./messages";

export const MY_SIDDUR = "my_siddur";

const siddurSaved = (book: string, status: "success" | "failure", error?: string) =>
  sendBeaconEvent("action_completed", {
    flow: MY_SIDDUR,
    action: "siddur_saved",
    status,
    error: status === "failure" ? error || "unknown" : undefined,
    item_type: "book",
    item_id: book,
  });

export const mySiddurAnalytics = {
  /** The preferences button above a siddur text opened its menu (closing it is not sent). */
  preferencesOpened: () =>
    sendBeaconEvent("element_clicked", { flow: "reader", element_type: "icon", element_value: "preferences", item_type: "menu", item_id: "preferences_menu" }),
  /** Change, in that menu: opens the sheet. */
  changeSiddur: () =>
    sendBeaconEvent("element_clicked", { flow: "reader", element_type: "button", element_value: "change_siddur", item_type: "setting", item_id: MY_SIDDUR }),
  /** The server's answer to "Save to my account" (logged in), or a save Django made on the way back from login. `book`: its title. */
  saved: (book: string) => siddurSaved(book, "success"),
  saveFailed: (book: string, error: string) => siddurSaved(book, "failure", error),
  /** The phone's menu was opened from the header. */
  mobileMenuOpened: () => trackNavClick("header", "menu", "mobile_menu"),
  /** "My Siddur" in the phone's menu. */
  menuLinkClicked: () => trackNavClick("mobile_menu", "page", MY_SIDDUR),
};
