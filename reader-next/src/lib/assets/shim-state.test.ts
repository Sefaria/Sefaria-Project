import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SHIM_SOURCE } from "./shim";

/** The shim run as an asset runs it: in a frame whose parent answers its hello with a port. */
function frame() {
  const listeners: Array<(e: unknown) => void> = [];
  const parent = { postMessage: vi.fn() };
  const w: Record<string, unknown> = { parent, addEventListener: (_: string, fn: (e: unknown) => void) => listeners.push(fn) };
  new Function("window", SHIM_SOURCE)(w);
  const link = w.SefariaLink as {
    shareState(v: unknown): void;
    onState(fn: (app: unknown, cause: string) => void): void;
    syncMedia(el: unknown, key?: string, onBlocked?: () => void): void;
  };
  const port = { postMessage: vi.fn(), onmessage: null as null | ((e: { data: unknown }) => void) };
  const connect = () => listeners.forEach((l) => l({ source: parent, data: { type: "sefaria:connect", v: 1 }, ports: [port] }));
  const fromReader = (data: unknown) => port.onmessage!({ data });
  const sent = (type: string) => port.postMessage.mock.calls.map((c) => c[0] as { type: string; state?: unknown }).filter((m) => m.type === type);
  return { link, connect, fromReader, sent };
}

function media(currentTime = 0) {
  const handlers: Record<string, Array<() => void>> = {};
  const el = {
    paused: true,
    ended: false,
    currentTime,
    duration: 60,
    playbackRate: 1,
    play: vi.fn(() => ((el.paused = false), Promise.resolve())),
    pause: vi.fn(() => void (el.paused = true)),
    addEventListener: (t: string, fn: () => void) => (handlers[t] ??= []).push(fn),
    fire: (t: string) => handlers[t]?.forEach((fn) => fn()),
  };
  return el;
}

// @feature SHL-109 Asset state in a room
describe("the shim's shared state", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(100_000);
  });
  afterEach(() => vi.useRealTimers());

  it("sends nothing for a page that does not opt in", () => {
    const f = frame();
    f.connect();
    vi.advanceTimersByTime(5000);
    expect(f.sent("state")).toEqual([]);
    expect(f.sent("state-subscribe")).toEqual([]);
  });

  it("sends the page's state once connected, the latest of a burst, at most four times a second, and not the same twice", () => {
    const f = frame();
    f.link.shareState({ step: 0 });
    f.connect();
    vi.advanceTimersByTime(0);
    expect(f.sent("state").map((m) => m.state)).toEqual([{ app: { step: 0 } }]);
    for (let i = 1; i <= 5; i++) f.link.shareState({ step: i });
    vi.advanceTimersByTime(249);
    expect(f.sent("state")).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(f.sent("state").map((m) => m.state)).toEqual([{ app: { step: 0 } }, { app: { step: 5 } }]);
    f.link.shareState({ step: 5 });
    vi.advanceTimersByTime(1000);
    expect(f.sent("state")).toHaveLength(2);
  });

  it("subscribes when the page asks for others' state, hands it over with its cause, and does not echo it back", () => {
    const f = frame();
    const seen = vi.fn((app: unknown) => f.link.shareState(app)); // a page that shares whatever it shows
    f.link.onState(seen);
    f.connect();
    expect(f.sent("state-subscribe")).toHaveLength(1);
    f.fromReader({ type: "state", v: 1, state: { app: { step: 4 } }, cause: "follow" });
    expect(seen).toHaveBeenCalledWith({ step: 4 }, "follow");
    vi.advanceTimersByTime(2000);
    expect(f.sent("state")).toEqual([]);
    // a handler added later is told the latest at once
    const late = vi.fn();
    f.link.onState(late);
    expect(late).toHaveBeenCalledWith({ step: 4 }, "follow");
    // and a state of another version is not for it
    f.fromReader({ type: "state", v: 2, state: { app: { step: 9 } }, cause: "follow" });
    expect(seen).toHaveBeenCalledTimes(1);
  });

  it("shares a media element's play, pause, time and rate, and every two seconds while it plays", () => {
    const f = frame();
    const el = media(3);
    f.connect();
    f.link.syncMedia(el, "main");
    vi.advanceTimersByTime(0);
    expect(f.sent("state").at(-1)!.state).toEqual({ media: { main: { playing: false, time: 3, rate: 1, at: 100_000 } } });
    el.paused = false;
    el.fire("play");
    vi.advanceTimersByTime(250);
    expect(f.sent("state").at(-1)!.state).toMatchObject({ media: { main: { playing: true, time: 3 } } });
    const before = f.sent("state").length;
    el.currentTime = 5;
    vi.advanceTimersByTime(2000);
    expect(f.sent("state").length).toBe(before + 1);
    expect(f.sent("state").at(-1)!.state).toMatchObject({ media: { main: { playing: true, time: 5, at: 102_000 } } });
  });

  it("follows another's media: jumps when far off, runs 10% fast or slow when close, matches pause, and says when playback is refused", async () => {
    const f = frame();
    const el = media(5);
    const blocked = vi.fn();
    f.link.syncMedia(el, "main", blocked);
    f.connect();
    // the leader was at 10 s two seconds ago and is playing: expected 12 s, this one is at 5 s → jump
    f.fromReader({ type: "state", v: 1, cause: "follow", state: { media: { main: { playing: true, time: 10, rate: 1, at: 98_000 } } } });
    expect(el.currentTime).toBe(12);
    expect(el.play).toHaveBeenCalled();
    // 0.5 s ahead → 10% slower until caught up (5 s), then back to the leader's rate
    el.currentTime = 12.5;
    f.fromReader({ type: "state", v: 1, cause: "follow", state: { media: { main: { playing: true, time: 12, rate: 1, at: 100_000 } } } });
    expect(el.currentTime).toBe(12.5);
    expect(el.playbackRate).toBeCloseTo(0.9);
    vi.advanceTimersByTime(5000);
    expect(el.playbackRate).toBe(1);
    // 0.1 s off: close enough, nothing changes
    vi.setSystemTime(100_000);
    el.currentTime = 12.1;
    f.fromReader({ type: "state", v: 1, cause: "follow", state: { media: { main: { playing: true, time: 12, rate: 1, at: 100_000 } } } });
    expect(el.currentTime).toBe(12.1);
    expect(el.playbackRate).toBe(1);
    // paused at 20 s: pause and go there
    f.fromReader({ type: "state", v: 1, cause: "follow", state: { media: { main: { playing: false, time: 20, rate: 1, at: 100_000 } } } });
    expect(el.pause).toHaveBeenCalled();
    expect(el.currentTime).toBe(20);
    // the browser refuses to start playback without a gesture: the page is told
    el.play.mockImplementationOnce(() => Promise.reject(new Error("NotAllowedError")));
    f.fromReader({ type: "state", v: 1, cause: "follow", state: { media: { main: { playing: true, time: 20, rate: 1, at: 100_000 } } } });
    await Promise.resolve();
    await Promise.resolve();
    expect(blocked).toHaveBeenCalled();
  });

  it("does not call playback refused when a pause cut the start short", async () => {
    const f = frame();
    const el = media(5);
    const blocked = vi.fn();
    f.link.syncMedia(el, "main", blocked);
    f.connect();
    el.play.mockImplementationOnce(() => Promise.reject(Object.assign(new Error("interrupted by pause"), { name: "AbortError" })));
    f.fromReader({ type: "state", v: 1, cause: "follow", state: { media: { main: { playing: true, time: 5, rate: 1, at: 100_000 } } } });
    await Promise.resolve();
    await Promise.resolve();
    expect(blocked).not.toHaveBeenCalled();
  });

  it("ignores a media key the page never shared, even one every object has", () => {
    const f = frame();
    const seen = vi.fn();
    f.link.onState(seen);
    f.connect();
    f.fromReader({ type: "state", v: 1, cause: "follow", state: { app: { step: 2 }, media: { toString: { playing: false, time: 1 } } } });
    expect(seen).toHaveBeenCalledWith({ step: 2 }, "follow");
    expect("playbackRate" in Object.prototype.toString).toBe(false);
  });
});
