import { useSyncExternalStore } from "react";
import { mySiddurAnalytics } from "~/lib/analytics";

/**
 * Whether the phone's navigation menu is open. The menu button lives in the site header on library pages and in the text
 * panel's header while reading (the site header is hidden then, as on sefaria.org); both drive this one switch. SHL-062
 */
let open = false;
const listeners = new Set<() => void>();
export function setMobileMenuOpen(next: boolean) {
  if (open === next) return;
  open = next;
  // opening the menu is a click in the site's navigation (sefaria.org's toggleMobileNavMenu); closing it is not
  if (next) mySiddurAnalytics.mobileMenuOpened();
  listeners.forEach((l) => l());
}
export const useMobileMenuOpen = () =>
  useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb); }, () => open, () => false);
