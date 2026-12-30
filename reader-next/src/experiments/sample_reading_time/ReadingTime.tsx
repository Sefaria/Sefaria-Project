import { useEffect, useState } from "react";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import type { SlotProps } from "~/lib/experiments/react-slot";
import { estimate, type Estimate } from "./reading-time";
import styles from "./ReadingTime.module.css";

type Shown = { status: "loading" } | { status: "none" } | { status: "error" } | { status: "ready"; sectionRef: string; estimate: Estimate };

/** The section the panel shows: its ref from the workspace, as the reader sees it now. */
function sectionOf(host: SlotProps["host"], panelId: string | undefined): string | null {
  const ws = host.reader.commands.current();
  const panel = (panelId ? ws.panels[panelId as keyof typeof ws.panels] : undefined) ?? Object.values(ws.panels)[0];
  return panel?.ref ?? null;
}

/** The side panel: how long the section open in this panel takes to read, in the source and in translation. */
export function ReadingTime({ host, panelId }: SlotProps) {
  const [ref, setRef] = useState(() => sectionOf(host, panelId));
  const [shown, setShown] = useState<Shown>({ status: "loading" });
  useEffect(() => host.location.subscribe(() => setRef(sectionOf(host, panelId))), [host, panelId]);
  useEffect(() => {
    if (!ref) {
      setShown({ status: "none" });
      return;
    }
    let live = true;
    setShown({ status: "loading" });
    host.library.text(ref).then(
      (t) => live && setShown({ status: "ready", sectionRef: t.sectionRef, estimate: estimate(t.segments) }),
      (e: unknown) => {
        if (!live) return;
        setShown({ status: "error" });
        host.report({ kind: "error", name: "text", data: { message: e instanceof Error ? e.message : String(e) } });
      },
    );
    return () => {
      live = false;
    };
  }, [host, ref]);

  if (shown.status === "loading") return <p className={styles.muted} aria-busy="true"><InterfaceText en="Counting…" he="סופרים…" /></p>;
  if (shown.status === "none") return <p className={styles.muted}><InterfaceText en="Open a text to see how long it takes to read." he="פתחו טקסט כדי לראות כמה זמן לוקח לקרוא אותו." /></p>;
  if (shown.status === "error") return <p className={styles.muted}><InterfaceText en="The reading time could not be worked out." he="לא ניתן היה לחשב את זמן הקריאה." /></p>;
  const { estimate: e } = shown;
  return (
    <div className={styles.panel} data-testid="reading-time">
      <dl className={styles.list}>
        {e.primaryMinutes !== null ? (
          <div className={styles.row}>
            <dt><InterfaceText en="Source text" he="טקסט המקור" /></dt>
            <dd>
              <InterfaceText en={`About ${e.primaryMinutes} min (${e.primaryWords.toLocaleString("en-US")} words)`} he={`כ־${e.primaryMinutes} דק׳ (${e.primaryWords.toLocaleString("he-IL")} מילים)`} />
            </dd>
          </div>
        ) : null}
        {e.translationMinutes !== null ? (
          <div className={styles.row}>
            <dt><InterfaceText en="Translation" he="תרגום" /></dt>
            <dd>
              <InterfaceText en={`About ${e.translationMinutes} min (${e.translationWords.toLocaleString("en-US")} words)`} he={`כ־${e.translationMinutes} דק׳ (${e.translationWords.toLocaleString("he-IL")} מילים)`} />
            </dd>
          </div>
        ) : null}
      </dl>
      <p className={styles.muted}><InterfaceText en="An estimate from the number of words in this section." he="הערכה לפי מספר המילים בפרק." /></p>
    </div>
  );
}
