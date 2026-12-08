/**
 * SurfaceHost 1.3 `reader.segments`: a surface's decoration layers beside the reader's segments (contract/surface-host.v1.ts).
 *
 * Each segment renders an empty slot (`<span data-decorations>` in src/ui/Segment/Segment.tsx) that React never fills, so what this
 * module puts in it survives the segment's re-renders and costs the text none. A layer is a set of refs and a `mount` function; for
 * every segment on the page whose ref is in a layer's set, this module appends an element for that layer to the segment's slot and
 * hands it to `mount`. It watches the document for segments coming and going (a scroll that adds a section, another panel, a new
 * address) and settles once per frame. Nothing is watched while no layer is open, so a reader without the social lab pays nothing.
 *
 * Everything a surface passes is checked: a bad layer id, options or refs are left out and reported, never thrown.
 *
 * @feature SHL-095 SurfaceHost 1.3: decoration layers beside segments (rebuild)
 */
import type { SegmentDecorations, SegmentLayer, SegmentLayerOptions, SegmentSlot, Unmount } from "../../../contract/surface-host.v1";

/** The slots each segment renders for decorations: the attribute's value names the slot ("" is `inline-end`, as in 1.3). */
export const DECORATIONS_ATTR = "data-decorations";
/** The slots this reader offers (SurfaceHost 1.4 `reader.segments.slots`), and each one's value of {@link DECORATIONS_ATTR}. */
export const SEGMENT_SLOTS: readonly SegmentSlot[] = ["inline-end", "inline-start"];
const SLOT_VALUE: Record<SegmentSlot, string> = { "inline-end": "", "inline-start": "inline-start" };
/** Set on each element a layer gets, to the layer's id. */
export const DECORATION_ATTR = "data-decoration";
export const MAX_LAYER_REFS = 500;
export const MAX_REF_LENGTH = 200;

const LAYER_ID = /^[a-z0-9_-]+\.[a-z0-9_.-]+$/;
const MAX_LAYER_ID = 64;
// eslint-disable-next-line no-control-regex -- refuses control characters on purpose
const CONTROL = /[\u0000-\u001f\u007f-\u009f]/;

export interface SegmentDecorationsDeps {
  doc: Document;
  /** The surface's id: every layer id starts with it and a dot. */
  surfaceId: string;
  /** A refused call: reported once per name. */
  report: (name: string, message: string) => void;
  /** Runs `cb` before the next paint (requestAnimationFrame; tests pass their own). */
  schedule?: (cb: () => void) => void;
}

interface Placed {
  segment: Element;
  el: HTMLElement;
  ref: string;
  unmount: Unmount | undefined;
}

interface Layer {
  id: string;
  slot: SegmentSlot;
  mount: SegmentLayerOptions["mount"];
  refs: Set<string>;
  placed: Placed[];
}

const NOOP_LAYER: SegmentLayer = { set() {}, dispose() {} };

export function createSegmentDecorations(d: SegmentDecorationsDeps): SegmentDecorations & { dispose(): void } {
  const layers = new Map<string, Layer>();
  const reported = new Set<string>();
  const schedule = d.schedule ?? ((cb: () => void) => void (d.doc.defaultView?.requestAnimationFrame ?? setTimeout)(cb));
  let observer: MutationObserver | null = null;
  let pending = false;

  const report = (name: string, message: string) => {
    if (reported.has(name)) return;
    reported.add(name);
    d.report(name, message);
  };

  function teardown(layer: Layer, p: Placed): void {
    try {
      p.unmount?.();
    } catch (e) {
      report("segment-unmount-failed", e instanceof Error ? e.message : String(e));
    }
    p.el.remove();
    layer.placed = layer.placed.filter((x) => x !== p);
  }

  /** Brings every layer's elements in line with the page: remove what is stale, add what is missing. */
  function settle(): void {
    pending = false;
    for (const layer of layers.values()) {
      for (const p of [...layer.placed]) {
        if (!p.segment.isConnected || !p.el.isConnected || !layer.refs.has(p.ref) || p.segment.getAttribute("data-ref") !== p.ref) teardown(layer, p);
      }
      for (const ref of layer.refs) {
        for (const segment of d.doc.querySelectorAll(`[role="group"][data-ref="${CSS.escape(ref)}"]`)) {
          if (layer.placed.some((p) => p.segment === segment)) continue;
          const slot = [...segment.children].find((c) => c.getAttribute(DECORATIONS_ATTR) === SLOT_VALUE[layer.slot]);
          if (!slot) continue;
          const el = d.doc.createElement("span");
          el.setAttribute(DECORATION_ATTR, layer.id);
          slot.append(el);
          const p: Placed = { segment, el, ref, unmount: undefined };
          layer.placed.push(p);
          try {
            const unmount = layer.mount(el, ref);
            p.unmount = typeof unmount === "function" ? unmount : undefined;
          } catch (e) {
            report("segment-mount-failed", e instanceof Error ? e.message : String(e));
            teardown(layer, p);
          }
        }
      }
    }
  }

  function request(): void {
    if (pending) return;
    pending = true;
    schedule(settle);
  }

  function watch(): void {
    if (layers.size > 0 && !observer) {
      const Observer = d.doc.defaultView?.MutationObserver;
      if (!Observer) return;
      observer = new Observer(() => request());
      observer.observe(d.doc.body, { childList: true, subtree: true });
    } else if (layers.size === 0 && observer) {
      observer.disconnect();
      observer = null;
    }
  }

  function close(layer: Layer): void {
    for (const p of [...layer.placed]) teardown(layer, p);
    if (layers.get(layer.id) === layer) layers.delete(layer.id);
    watch();
  }

  return {
    slots: SEGMENT_SLOTS,
    layer(id, opts) {
      if (typeof id !== "string" || id.length > MAX_LAYER_ID || !LAYER_ID.test(id) || !id.startsWith(`${d.surfaceId}.`)) {
        report("segments-layer-refused", "a layer id is the surface's id, a dot and a name");
        return NOOP_LAYER;
      }
      if (!opts || !SEGMENT_SLOTS.includes(opts.slot) || typeof opts.mount !== "function") {
        report("segments-layer-refused", "a layer needs a slot this reader offers and a mount function");
        return NOOP_LAYER;
      }
      const before = layers.get(id);
      if (before) close(before);
      const layer: Layer = { id, slot: opts.slot, mount: opts.mount, refs: new Set(), placed: [] };
      layers.set(id, layer);
      watch();
      let disposed = false;
      return {
        set(refs) {
          if (disposed) return;
          if (!Array.isArray(refs)) {
            report("segments-refs-refused", "refs is a list of segment refs");
            return;
          }
          const next = new Set<string>();
          let dropped = false;
          for (const ref of refs as unknown[]) {
            if (typeof ref !== "string" || ref.length === 0 || ref.length > MAX_REF_LENGTH || CONTROL.test(ref) || next.size >= MAX_LAYER_REFS) dropped = true;
            else next.add(ref);
          }
          if (dropped) report("segments-refs-refused", `refs are 1-${MAX_REF_LENGTH} characters, at most ${MAX_LAYER_REFS}`);
          layer.refs = next;
          request();
        },
        dispose() {
          if (disposed) return;
          disposed = true;
          close(layer);
        },
      };
    },
    dispose() {
      for (const layer of [...layers.values()]) close(layer);
    },
  };
}
