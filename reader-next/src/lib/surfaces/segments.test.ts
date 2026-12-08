/**
 * SurfaceHost 1.3 `reader.segments`: decoration layers beside segments.
 *
 * @feature SHL-095 SurfaceHost 1.3: decoration layers beside segments (rebuild)
 */
import { afterEach, describe, expect, it, vi } from "vitest";
import { createSegmentDecorations, DECORATION_ATTR, MAX_LAYER_REFS } from "./segments";

const made: Element[] = [];
afterEach(() => {
  while (made.length) made.pop()!.remove();
});

/** A segment as src/ui/Segment renders it: a group with its ref, its text, and the empty decorations slot. */
function segment(ref: string, parent: Element = document.body) {
  const el = document.createElement("div");
  el.setAttribute("role", "group");
  el.setAttribute("data-ref", ref);
  el.innerHTML = `<p>text of ${ref}</p><span data-decorations="" data-no-select="true"></span><span data-decorations="inline-start" data-no-select="true"></span>`;
  parent.append(el);
  made.push(el);
  return el;
}

/** Decorations that settle when the test says (`flush`), not on a frame. */
function setup() {
  const queue: (() => void)[] = [];
  const report = vi.fn();
  const deco = createSegmentDecorations({ doc: document, surfaceId: "social", report, schedule: (cb) => queue.push(cb) });
  const flush = async () => {
    await Promise.resolve(); // let the MutationObserver deliver
    while (queue.length) queue.shift()!();
  };
  return { deco, report, flush };
}

const decorated = (seg: Element) => [...seg.querySelectorAll(`[${DECORATION_ATTR}]`)].map((e) => e.textContent);

describe("segment decoration layers", () => {
  it("mounts an element in the slot of each segment whose ref is in the set, once per rendering", async () => {
    const { deco, flush } = setup();
    const a = segment("Genesis 12:3");
    const b = segment("Genesis 12:4");
    const twin = segment("Genesis 12:3"); // the same ref in another panel
    const mount = vi.fn((el: HTMLElement, ref: string) => {
      el.textContent = `here: ${ref}`;
      return () => {};
    });
    const layer = deco.layer("social.presence", { slot: "inline-end", mount });
    layer.set(["Genesis 12:3"]);
    await flush();
    expect(decorated(a)).toEqual(["here: Genesis 12:3"]);
    expect(decorated(twin)).toEqual(["here: Genesis 12:3"]);
    expect(decorated(b)).toEqual([]);
    expect(a.querySelector(`[${DECORATION_ATTR}]`)?.getAttribute(DECORATION_ATTR)).toBe("social.presence");
    // the element is in the slot, never in the text
    expect(a.querySelector("p")?.textContent).toBe("text of Genesis 12:3");
    // settling again changes nothing
    layer.set(["Genesis 12:3"]);
    await flush();
    expect(mount).toHaveBeenCalledTimes(2);
  });

  it("follows the set and the page: a ref leaving the set or a segment leaving the page runs the cleanup and removes the element", async () => {
    const { deco, flush } = setup();
    const a = segment("Genesis 12:3");
    const cleanups: string[] = [];
    const layer = deco.layer("social.presence", {
      slot: "inline-end",
      mount: (el, ref) => {
        el.textContent = ref;
        return () => void cleanups.push(ref);
      },
    });
    layer.set(["Genesis 12:3", "Genesis 13:1"]);
    await flush();
    expect(decorated(a)).toEqual(["Genesis 12:3"]);

    // a section that comes on the page later is decorated as it arrives
    const later = segment("Genesis 13:1");
    await flush();
    expect(decorated(later)).toEqual(["Genesis 13:1"]);

    layer.set(["Genesis 13:1"]);
    await flush();
    expect(decorated(a)).toEqual([]);
    expect(cleanups).toEqual(["Genesis 12:3"]);

    later.remove();
    await flush();
    expect(cleanups).toEqual(["Genesis 12:3", "Genesis 13:1"]);
  });

  it("dispose runs every cleanup and removes every element; the same id again replaces the layer", async () => {
    const { deco, flush } = setup();
    const a = segment("Genesis 12:3");
    const cleanups: string[] = [];
    const first = deco.layer("social.presence", { slot: "inline-end", mount: () => () => void cleanups.push("first") });
    first.set(["Genesis 12:3"]);
    await flush();
    const second = deco.layer("social.presence", {
      slot: "inline-end",
      mount: (el) => {
        el.textContent = "second";
        return () => void cleanups.push("second");
      },
    });
    expect(cleanups).toEqual(["first"]);
    first.set(["Genesis 12:3"]); // the replaced layer does nothing any more
    second.set(["Genesis 12:3"]);
    await flush();
    expect(decorated(a)).toEqual(["second"]);
    second.dispose();
    expect(decorated(a)).toEqual([]);
    expect(cleanups).toEqual(["first", "second"]);
  });

  it("refuses a bad layer id or options with a layer that does nothing, and reports", async () => {
    const { deco, report, flush } = setup();
    const a = segment("Genesis 12:3");
    const mount = vi.fn(() => () => {});
    for (const id of ["presence", "other.presence", "social.", "Social.Presence", `social.${"x".repeat(64)}`]) {
      deco.layer(id, { slot: "inline-end", mount }).set(["Genesis 12:3"]);
    }
    deco.layer("social.x", { slot: "below" as "inline-end", mount }).set(["Genesis 12:3"]);
    await flush();
    expect(mount).not.toHaveBeenCalled();
    expect(decorated(a)).toEqual([]);
    expect(report.mock.calls.map((c) => c[0])).toEqual(["segments-layer-refused"]);
  });

  it("leaves out refs that are not segment refs, caps the set, and reports", async () => {
    const { deco, report, flush } = setup();
    const a = segment("Genesis 12:3");
    const mount = vi.fn(() => () => {});
    const layer = deco.layer("social.presence", { slot: "inline-end", mount });
    layer.set(["Genesis 12:3", 7 as unknown as string, "", "x".repeat(201), "Genesis\u000012:4"]);
    await flush();
    expect(mount).toHaveBeenCalledTimes(1);
    expect(decorated(a)).toHaveLength(1);
    layer.set(Array.from({ length: MAX_LAYER_REFS + 1 }, (_, i) => `Psalms ${i}`));
    layer.set("Genesis 12:3" as unknown as string[]);
    expect(report.mock.calls.map((c) => c[0])).toEqual(["segments-refs-refused"]);
  });

  it("reports a mount that throws, removes its element, and keeps the others", async () => {
    const { deco, report, flush } = setup();
    const a = segment("Genesis 12:3");
    const b = segment("Genesis 12:4");
    const layer = deco.layer("social.presence", {
      slot: "inline-end",
      mount: (el, ref) => {
        if (ref === "Genesis 12:3") throw new Error("boom");
        el.textContent = ref;
        return () => {};
      },
    });
    layer.set(["Genesis 12:3", "Genesis 12:4"]);
    await flush();
    expect(decorated(a)).toEqual([]);
    expect(decorated(b)).toEqual(["Genesis 12:4"]);
    expect(report).toHaveBeenCalledWith("segment-mount-failed", "boom");
  });

  it("watches the page only while a layer is open", async () => {
    const observe = vi.spyOn(MutationObserver.prototype, "observe");
    const disconnect = vi.spyOn(MutationObserver.prototype, "disconnect");
    const { deco } = setup();
    expect(observe).not.toHaveBeenCalled();
    const layer = deco.layer("social.presence", { slot: "inline-end", mount: () => () => {} });
    expect(observe).toHaveBeenCalledTimes(1);
    layer.dispose();
    expect(disconnect).toHaveBeenCalledTimes(1);
    observe.mockRestore();
    disconnect.mockRestore();
  });

  // @feature SHL-096 SurfaceHost 1.4: a decoration slot where a segment's text starts (rebuild)
  it("offers inline-end and inline-start, and puts each layer's elements in the slot it asked for", async () => {
    const { deco, report, flush } = setup();
    expect(deco.slots).toEqual(["inline-end", "inline-start"]);
    const seg = segment("Genesis 12:3");
    const [end, start] = [...seg.querySelectorAll("[data-decorations]")];
    const mount = (el: HTMLElement) => {
      el.textContent = "mark";
      return () => {};
    };
    deco.layer("social.presence", { slot: "inline-start", mount }).set(["Genesis 12:3"]);
    deco.layer("social.notes", { slot: "inline-end", mount }).set(["Genesis 12:3"]);
    await flush();
    expect(start!.querySelector(`[${DECORATION_ATTR}="social.presence"]`)).not.toBeNull();
    expect(start!.querySelector(`[${DECORATION_ATTR}="social.notes"]`)).toBeNull();
    expect(end!.querySelector(`[${DECORATION_ATTR}="social.notes"]`)).not.toBeNull();
    expect(end!.querySelector(`[${DECORATION_ATTR}="social.presence"]`)).toBeNull();
    expect(report).not.toHaveBeenCalled();
  });
});
