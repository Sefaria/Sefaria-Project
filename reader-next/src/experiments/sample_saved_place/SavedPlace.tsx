import { useEffect, useState } from "react";
import { Button } from "~/ui/Button/Button";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import type { SlotProps } from "~/lib/experiments/react-slot";
import { parsePlace, placePath, PLACE_KEY, type Place } from "./place";
import styles from "./SavedPlace.module.css";

type State = { status: "loading" } | { status: "error"; code: string } | { status: "ready"; place: Place | null };

function sectionOf(host: SlotProps["host"], panelId: string | undefined): string | null {
  const ws = host.reader.commands.current();
  const panel = (panelId ? ws.panels[panelId as keyof typeof ws.panels] : undefined) ?? Object.values(ws.panels)[0];
  return panel?.ref ?? null;
}

const codeOf = (e: unknown) => (e && typeof e === "object" && "code" in e && typeof e.code === "string" ? e.code : "error");

/**
 * The side panel of the sample experiment that saves: Mark my place keeps the section open in this panel (one value, `place`, in the
 * experiment's data store); Go there brings the reader back to it, on this browser or another one; Clear forgets it.
 *
 * @feature SHL-100 Reader experiments: saving (the data store)
 */
export function SavedPlace({ host, panelId }: SlotProps) {
  const [ref, setRef] = useState(() => sectionOf(host, panelId));
  const [state, setState] = useState<State>({ status: "loading" });
  const [busy, setBusy] = useState(false);
  useEffect(() => host.location.subscribe(() => setRef(sectionOf(host, panelId))), [host, panelId]);
  useEffect(() => {
    let live = true;
    host.data.get(PLACE_KEY).then(
      (v) => live && setState({ status: "ready", place: parsePlace(v) }),
      (e: unknown) => live && setState({ status: "error", code: codeOf(e) }),
    );
    return () => {
      live = false;
    };
  }, [host]);

  const mark = async () => {
    if (!ref) return;
    const place: Place = { ref, path: placePath(host.location.get()), at: new Date().toISOString() };
    setBusy(true);
    try {
      await host.data.set(PLACE_KEY, place);
      setState({ status: "ready", place });
      host.report({ kind: "event", name: "place_marked" });
    } catch (e) {
      setState({ status: "error", code: codeOf(e) });
    } finally {
      setBusy(false);
    }
  };
  const clear = async () => {
    setBusy(true);
    try {
      await host.data.delete(PLACE_KEY);
      setState({ status: "ready", place: null });
    } catch (e) {
      setState({ status: "error", code: codeOf(e) });
    } finally {
      setBusy(false);
    }
  };

  if (state.status === "loading")
    return (
      <p className={styles.muted} aria-busy="true">
        <InterfaceText en="Loading…" he="טוען…" />
      </p>
    );
  if (state.status === "error")
    return (
      <div className={styles.panel} role="alert">
        {state.code === "signin_required" ? (
          <>
            <p className={styles.muted}>
              <InterfaceText en="Sign in to keep your place." he="התחברו כדי לשמור את המקום שלכם." />
            </p>
            <Button variant="secondary" size="sm" onClick={() => host.viewer.requestSignIn()}>
              <InterfaceText en="Sign in" he="התחברות" />
            </Button>
          </>
        ) : (
          <p className={styles.muted}>
            <InterfaceText en="Your place could not be saved or read." he="לא ניתן היה לשמור או לקרוא את המקום שלכם." />
          </p>
        )}
      </div>
    );
  const { place } = state;
  return (
    <div className={styles.panel} data-testid="saved-place">
      {place ? (
        <p className={styles.place}>
          <InterfaceText en="Your place: " he="המקום שלכם: " />
          <bdi data-testid="saved-place-ref">{place.ref}</bdi>
        </p>
      ) : (
        <p className={styles.muted}>
          <InterfaceText en="No place marked yet." he="עוד לא סימנתם מקום." />
        </p>
      )}
      <div className={styles.actions}>
        <Button variant="primary" size="sm" disabled={!ref || busy || place?.ref === ref} onClick={() => void mark()}>
          <InterfaceText en="Mark my place here" he="סמנו את המקום שלי כאן" />
        </Button>
        {place ? (
          <>
            <Button variant="secondary" size="sm" disabled={busy || place.ref === ref} onClick={() => host.navigate(place.path)}>
              <InterfaceText en="Go there" he="מעבר למקום" />
            </Button>
            <Button variant="secondary" size="sm" disabled={busy} onClick={() => void clear()}>
              <InterfaceText en="Clear" he="ניקוי" />
            </Button>
          </>
        ) : null}
      </div>
    </div>
  );
}
