import { describe, expect, it, vi } from "vitest";
import { ECHO_WINDOW_MS } from "~/lib/assets/protocol";
import { createAssetStateStore, LOCAL_NOTIFY_MS } from "./asset-state";

// @feature SHL-109 Asset state in a room
describe("the sefaria.assets slice", () => {
  const setup = () => {
    vi.useFakeTimers();
    let t = 1000;
    const store = createAssetStateStore(() => t, { setTimeout, clearTimeout });
    const changes = vi.fn();
    store.slice.subscribe(changes);
    store.open("sample:steps");
    return { store, changes, advance: (ms: number) => ((t += ms), vi.advanceTimersByTime(ms)) };
  };

  it("holds each asset's own state, and tells the stream of a burst at most every 250 ms, the last one always", () => {
    const { store, changes, advance } = setup();
    store.local("sample:steps", { step: 1 });
    store.local("sample:steps", { step: 2 });
    store.local("sample:steps", { step: 3 });
    expect(changes).not.toHaveBeenCalled();
    advance(0);
    expect(changes).toHaveBeenCalledTimes(1);
    store.local("sample:steps", { step: 4 });
    advance(LOCAL_NOTIFY_MS - 10);
    expect(changes).toHaveBeenCalledTimes(1);
    advance(10);
    expect(changes).toHaveBeenCalledTimes(2);
    expect(store.slice.get()).toEqual({ "sample:steps": { state: { step: 4 } } });
    vi.useRealTimers();
  });

  it("ignores the same state again, a file opened in one tab, and anything that is not plain JSON", () => {
    const { store, changes, advance } = setup();
    store.local("sample:steps", { step: 1 });
    advance(LOCAL_NOTIFY_MS);
    store.local("sample:steps", { step: 1 });
    store.local("local:abc", { step: 1 });
    store.local("sample:steps", JSON.parse('{"__proto__": 1}'));
    advance(LOCAL_NOTIFY_MS);
    expect(changes).toHaveBeenCalledTimes(1);
    expect(Object.keys(store.slice.get())).toEqual(["sample:steps"]);
    vi.useRealTimers();
  });

  it("hands a followed person's state to the subscribed asset, and keeps it for one that subscribes later (a late joiner)", () => {
    const { store } = setup();
    const now = vi.fn();
    const detach = store.attach("sample:steps", now);
    store.slice.apply({ "sample:steps": { state: { step: 5 } } }, { origin: "follow", persist: false });
    expect(now).toHaveBeenCalledWith({ step: 5 }, "follow");
    detach();
    store.slice.apply({ "sample:steps": { state: { step: 6 } } }, { origin: "playback", persist: false });
    expect(now).toHaveBeenCalledTimes(1);
    const later = vi.fn();
    store.attach("sample:steps", later);
    expect(later).toHaveBeenCalledWith({ step: 6 }, "replay");
    // the applied state is this reader's own now: if it leads next, it shows what everyone sees
    expect(store.slice.get()).toEqual({ "sample:steps": { state: { step: 6 } } });
    vi.useRealTimers();
  });

  it("is a moment slice that refuses a value from outside it cannot share", () => {
    const { store } = setup();
    expect(store.slice.scope).toBe("moment");
    expect(store.slice.validate!({ "sample:steps": { state: { step: 1 } } })).toBe(true);
    expect(store.slice.validate!({ "local:x": { state: 1 } })).toBe(false);
    vi.useRealTimers();
  });

  it("a page's first report, sent before it saw the applied state, does not replace it: a late joiner who leads next starts there", () => {
    const { store, advance } = setup();
    store.slice.apply({ "sample:steps": { state: { step: 5 } } }, { origin: "follow", persist: false });
    // the page's opening state can cross the applied one on the way, before or after it subscribes
    store.local("sample:steps", { step: 0 });
    const deliver = vi.fn();
    store.attach("sample:steps", deliver);
    store.local("sample:steps", { step: 0 });
    expect(deliver).toHaveBeenCalledWith({ step: 5 }, "follow");
    expect(store.slice.get()).toEqual({ "sample:steps": { state: { step: 5 } } });
    advance(ECHO_WINDOW_MS + 1);
    store.local("sample:steps", { step: 6 });
    expect(store.slice.get()).toEqual({ "sample:steps": { state: { step: 6 } } });
    vi.useRealTimers();
  });

  it("an old followed state does not come back once the reader moved the asset on themself", () => {
    const { store, advance } = setup();
    const detach = store.attach("sample:steps", vi.fn());
    store.slice.apply({ "sample:steps": { state: { step: 5 } } }, { origin: "follow", persist: false });
    advance(ECHO_WINDOW_MS + 1);
    store.local("sample:steps", { step: 2 });
    detach();
    const again = vi.fn();
    store.attach("sample:steps", again);
    expect(again).not.toHaveBeenCalled();
    vi.useRealTimers();
  });

  it("shares only assets that are open: one closed before joining a room is not told to the room", () => {
    const { store, changes, advance } = setup();
    const close = store.open("11111111-aaaa");
    const alsoOpen = store.open("11111111-aaaa");
    store.local("11111111-aaaa", { step: 3 });
    close();
    expect(Object.keys(store.slice.get())).toEqual(["11111111-aaaa"]);
    advance(LOCAL_NOTIFY_MS);
    changes.mockClear();
    alsoOpen();
    advance(LOCAL_NOTIFY_MS);
    expect(changes).toHaveBeenCalledTimes(1);
    expect(store.slice.get()).toEqual({});
    vi.useRealTimers();
  });
});
