/**
 * "Opened in your siddur": said once to a screen reader after a switch of siddur. It lives in the shell, not in the text panel, so a
 * switch that lands on the siddur's table of contents (where no text panel is) is still announced.
 *
 * @feature SHL-099 Saving and switching siddur
 */
import { useSyncExternalStore } from "react";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import type { SwitchHow } from "~/lib/siddur/choice";
import { VisuallyHidden } from "~/ui/VisuallyHidden/VisuallyHidden";

let last: { how: SwitchHow; n: number } | null = null;
const listeners = new Set<() => void>();

export function announceSwitch(how: SwitchHow): void {
  last = { how, n: (last?.n ?? 0) + 1 };
  listeners.forEach((l) => l());
}
/** Tests: nothing announced. */
export function resetSwitchAnnouncement(): void {
  last = null;
  listeners.forEach((l) => l());
}

export function MySiddurSwitchAnnouncer() {
  const he = useInterfaceLang() === "hebrew";
  const switched = useSyncExternalStore(
    (cb) => (listeners.add(cb), () => void listeners.delete(cb)),
    () => last,
    () => null,
  );
  if (!switched) return null;
  // a new element per switch, so the same words are announced again
  return (
    <VisuallyHidden key={switched.n} role="status" data-testid="my-siddur-switched" data-switch-how={switched.how}>
      {he ? "נפתח בסידור שלך" : "Opened in your siddur"}
    </VisuallyHidden>
  );
}
