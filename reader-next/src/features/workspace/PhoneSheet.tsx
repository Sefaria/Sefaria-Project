/**
 * Assets on a phone (SHL-096). Below the single-panel breakpoint the workspace shows one text, and an asset panel opened beside it takes
 * the bottom of the screen, where the connections sidebar comes up when a verse is tapped (Workspace.module.css, TextPanel.module.css).
 * When both are open, this two-tab switch sits on top of that area: "Interactive page" and "Resources". A tapped verse brings the
 * sidebar to the front (lib/workspace/commands.ts drops `sheet` on a chosen verse); a tab brings the other one. The hidden one stays
 * mounted behind (`visibility: hidden`), so the asset's frame keeps its place, its media and its state.
 *
 * The choice is in the address (`sheet=asset`, lib/workspace/url.ts), so a reload or a shared link opens on the same tab. Switching is a
 * replace, not a new history entry: Back still undoes what the reader did (a verse chosen, a panel opened), not a tab they looked at.
 *
 * Rendered whatever the screen; CSS shows it on a phone only, so the server's markup and hydration agree.
 *
 * @feature SHL-096 Assets on a phone
 */
import { useId } from "react";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import type { Workspace } from "~/lib/workspace/types";
import { useWorkspaceNav } from "./navigation";
import styles from "./PhoneSheet.module.css";

export type SheetTab = "asset" | "sidebar";

/** Which tab the phone's bottom area shows: only meaningful while both an asset and the first panel's sidebar are open. */
export const activeSheetTab = (ws: Pick<Workspace, "sheet">): SheetTab => (ws.sheet === "asset" ? "asset" : "sidebar");

export function PhoneSheetTabs({ active }: { active: SheetTab }) {
  const nav = useWorkspaceNav();
  const he = useInterfaceLang() === "hebrew";
  const base = useId();
  const choose = (tab: SheetTab) => {
    if (tab === active) return;
    const ws = nav.current();
    const { sheet: _old, ...rest } = ws;
    void nav.go(tab === "asset" ? { ...rest, sheet: "asset" } : rest, { replace: true, state: { nav: "stay" } });
  };
  const tabs: { tab: SheetTab; en: string; he: string }[] = [
    { tab: "asset", en: "Interactive page", he: "דף אינטראקטיבי" },
    { tab: "sidebar", en: "Resources", he: "משאבים" },
  ];
  return (
    <div className={styles.tabs} role="tablist" aria-label={he ? "מה מוצג בתחתית המסך" : "Bottom of the screen"} data-phone-sheet-tabs="" dir={he ? "rtl" : "ltr"}>
      {tabs.map(({ tab, en, he: heLabel }) => (
        <button
          key={tab}
          type="button"
          role="tab"
          id={`${base}-${tab}`}
          aria-selected={active === tab}
          tabIndex={active === tab ? 0 : -1}
          className={styles.tab}
          data-tab={tab}
          onClick={() => choose(tab)}
          onKeyDown={(e) => {
            // arrows move between the two tabs, as a tab list should
            if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
            e.preventDefault();
            const other = tab === "asset" ? "sidebar" : "asset";
            choose(other);
            (e.currentTarget.parentElement?.querySelector(`[data-tab="${other}"]`) as HTMLElement | null)?.focus();
          }}
        >
          {he ? heLabel : en}
        </button>
      ))}
    </div>
  );
}
