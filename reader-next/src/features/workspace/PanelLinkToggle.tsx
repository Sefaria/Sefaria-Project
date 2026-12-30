/**
 * The link symbol between two linked panels (owner decision D2): Sefaria blue while they follow each other, grey once the link is
 * paused; a click pauses it, or links them again. It sits on the line between the panels, on the side facing the panel it is linked
 * to (in a right-to-left interface the row runs right to left, so "facing" is the inline start or end, never left or right). State is
 * not told by colour alone: the icon is a joined chain or a broken one, and the button is aria-pressed.
 *
 * @feature SHL-091 Link symbol (pause and link again)
 */
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { parseHumanRef } from "~/lib/ref/url";
import { panelOrder } from "~/lib/workspace/ops";
import type { PanelId, PanelLink } from "~/lib/workspace/types";
import { usePanelLinks } from "./links";
import { useWorkspaceNav } from "./navigation";
import { Icon } from "~/ui/Icon/Icon";
import styles from "./PanelLinkToggle.module.css";

export function PanelLinkToggle({ id, link }: { id: PanelId; link: PanelLink | undefined }) {
  const links = usePanelLinks();
  const nav = useWorkspaceNav();
  const he = useInterfaceLang() === "hebrew";
  if (!links.enabled || !link) return null;
  const ws = nav.current();
  const other = ws.panels[link.to];
  if (!other) return null;
  const order = panelOrder(ws);
  const side = order.indexOf(link.to) < order.indexOf(id) ? "start" : "end";
  const adjacent = Math.abs(order.indexOf(link.to) - order.indexOf(id)) === 1;
  const title = other.kind === "text" ? parseHumanRef(other.ref).title : he ? "הדף" : "the page";
  const linked = !link.away;
  const label = he ? (linked ? `ביטול הקישור אל ${title}` : `קישור מחדש אל ${title}`) : linked ? `Unlink from ${title}` : `Link to ${title} again`;
  return (
    <button
      type="button"
      className={styles.toggle}
      data-side={side}
      data-adjacent={adjacent || undefined}
      data-linked={linked ? "true" : "false"}
      data-reader-state-ui=""
      aria-pressed={linked}
      aria-label={label}
      title={label}
      onClick={() => links.toggle(id)}
    >
      <Icon name={linked ? "link" : "link-broken"} color="inherit" />
    </button>
  );
}
