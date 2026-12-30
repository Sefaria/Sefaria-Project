/**
 * Back on the home after a step, focus returns to the control that opened it, else that project's menu button, else New project
 * (WCAG 2.4.3).
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useEffect, useRef, type RefObject } from "react";

/** The controls are remembered by where they are, not as elements: the home is rendered anew. */
interface Opener {
  project: string | null;
  action: string | null;
}

/** The tab's root carries `ref`; projects and new rows are marked with data attributes (home.tsx). */
export function useFocusReturn(ref: RefObject<HTMLElement | null>, atHome: boolean) {
  const opener = useRef<Opener | null>(null);
  const away = useRef(false);
  const home = useRef(atHome);
  useEffect(() => void (home.current = atHome));

  useEffect(() => {
    const remember = (e: Event) => {
      const el = home.current && e.target instanceof Element ? e.target.closest("button, a") : null;
      if (!el || !ref.current?.contains(el)) return;
      opener.current = { project: el.closest("[data-project]")?.getAttribute("data-project") ?? null, action: el.getAttribute("data-agent-action") };
    };
    document.addEventListener("focusin", remember);
    document.addEventListener("pointerdown", remember, true);
    return () => {
      document.removeEventListener("focusin", remember);
      document.removeEventListener("pointerdown", remember, true);
    };
  }, [ref]);

  useEffect(() => {
    if (!atHome) {
      away.current = true;
      return;
    }
    if (!away.current) return;
    away.current = false;
    const from = opener.current;
    const restore = () => {
      const page = ref.current;
      if (!page) return;
      // just created: focus goes to it (its own scroll into view already runs)
      const fresh = page.querySelector<HTMLElement>("[data-fresh-key] button, [data-fresh-project] [data-project-menu]");
      if (fresh) return fresh.focus({ preventScroll: true });
      const card = from?.project ? page.querySelector(`[data-project="${CSS.escape(from.project)}"]`) : null;
      const own = from?.action ? `[data-agent-action="${from.action}"]` : null;
      const target = (own && (card ?? page).querySelector<HTMLElement>(own)) || card?.querySelector<HTMLElement>("[data-project-menu], button") || page.querySelector<HTMLElement>('[data-agent-action="new-project"]');
      target?.focus();
    };
    const frame = requestAnimationFrame(restore);
    // again a moment later if focus was lost: going back in history can render the page once more
    const later = setTimeout(() => {
      if (!document.activeElement || document.activeElement === document.body) restore();
    }, 300);
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(later);
    };
  }, [atHome, ref]);
}
