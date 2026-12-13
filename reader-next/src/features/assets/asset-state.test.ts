import { describe, expect, it, vi } from "vitest";
import { createAssetStateStore, LOCAL_NOTIFY_MS } from "./asset-state";

// @feature SHL-097 Asset state in a room
describe("the sefaria.assets slice", () => {
  const setup = () => {
    vi.useFakeTimers();
    let t = 1000;
    const store = createAssetStateStore(() => t, { setTimeout, clearTimeout });
    const changes = vi.fn();
    store.slice.subscribe(changes);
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
});
