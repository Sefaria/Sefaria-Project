// @feature USL-016
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PROMPTS_KEY, beforeFirstSave, carryAnonPrompts, historyEnabled, isNearPlace, lastSavedPlace, mergeAnonHistory, readAnonPrompts, resetPlaceLookups, segmentIn, welcomeBackAllowed, welcomeShownChange } from "./currently-learning-prompts";
import { resetPendingHistory } from "./history-pending";

beforeEach(() => {
  localStorage.clear();
  resetPlaceLookups();
  resetPendingHistory();
  document.cookie = "user_history=; max-age=0; path=/";
  document.cookie = "csrftoken=tok; path=/";
});
afterEach(() => vi.unstubAllGlobals());

describe("which prompts may show", () => {
  it("the welcome back card never shows again once used", () => {
    expect(welcomeBackAllowed({ welcomeDone: true }, "Genesis", true)).toBe(false);
    expect(welcomeBackAllowed({ welcomeDone: true }, "Genesis", false)).toBe(false);
  });

  it("signed in: until it was left alone three times", () => {
    expect(welcomeBackAllowed({ welcomeShown: 2 }, "Genesis", true)).toBe(true);
    expect(welcomeBackAllowed({ welcomeShown: 3 }, "Genesis", true)).toBe(false);
    expect(welcomeShownChange({ welcomeShown: 2 }, "Genesis", true)).toEqual({ welcomeShown: 3 });
  });

  it("signed out: once a day for each book", () => {
    const seen = welcomeShownChange({}, "Genesis", false, "2026-12-27");
    expect(seen).toEqual({ welcomeShownOn: { Genesis: "2026-12-27" } });
    expect(welcomeBackAllowed(seen, "Genesis", false, "2026-12-27")).toBe(false);
    expect(welcomeBackAllowed(seen, "Exodus", false, "2026-12-27")).toBe(true);
    expect(welcomeBackAllowed(seen, "Genesis", false, "2026-12-28")).toBe(true);
  });

  it("reading history is on unless the reader turned it off", () => {
    expect(historyEnabled(undefined)).toBe(true);
    expect(historyEnabled({})).toBe(true);
    expect(historyEnabled({ reading_history: false })).toBe(false);
  });
});

describe("after signing in", () => {
  it("carries what was used or seen while signed out, and forgets the rest", () => {
    localStorage.setItem(PROMPTS_KEY, JSON.stringify({ welcomeDone: true, firstReadShown: true, welcomeShownOn: { Genesis: "2026-12-27" } }));
    expect(carryAnonPrompts()).toEqual({ welcomeDone: true, firstReadShown: true });
    expect(readAnonPrompts()).toEqual({});
    expect(carryAnonPrompts()).toBeNull();
  });

  it("moves the cookie's places into the account and clears the cookie", async () => {
    const posted: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
      posted.push(String(init?.body));
      return new Response(JSON.stringify({ created: [] }), { status: 200 });
    }));
    const item = { ref: "Genesis 6:3", book: "Genesis", versions: {}, time_stamp: Math.floor(Date.now() / 1000) };
    document.cookie = `user_history=${encodeURIComponent(JSON.stringify([item]))}; path=/`;
    expect(await mergeAnonHistory(true)).toBe(true);
    expect(new URLSearchParams(posted[0]).get("user_history")).toContain("Genesis 6:3");
    expect(document.cookie).not.toContain("user_history=%5B");
    expect(await mergeAnonHistory(true)).toBe(false);
  });

  it("with reading history off the cookie is only forgotten", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    document.cookie = `user_history=${encodeURIComponent(JSON.stringify([{ ref: "Genesis 1:1", book: "Genesis", versions: {}, time_stamp: Math.floor(Date.now() / 1000) }]))}; path=/`;
    expect(await mergeAnonHistory(false)).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("the place saved before this page", () => {
  it("signed out: the cookie's place in the book", async () => {
    document.cookie = `user_history=${encodeURIComponent(JSON.stringify([{ ref: "Genesis 6:3", book: "Genesis", versions: {}, time_stamp: 100 + Math.floor(Date.now() / 1000) - 100 }]))}; path=/`;
    expect((await lastSavedPlace(null, "Genesis"))?.ref).toBe("Genesis 6:3");
    expect(await lastSavedPlace(null, "Exodus")).toBeUndefined();
  });

  it("signed in: asked once a book, before this page's first save in it", async () => {
    const fetchMock = vi.fn(async (_url: string) => new Response(JSON.stringify([{ ref: "Genesis 6:3", book: "Genesis", versions: {}, time_stamp: 5 }]), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await beforeFirstSave(7, "Genesis", true);
    expect(String(fetchMock.mock.calls[0]![0])).toContain("/api/profile/user_history?book=Genesis&last_place=1&secondary=0&limit=1");
    expect(beforeFirstSave(7, "Genesis", true)).toBeNull(); // only the first save waits
    expect((await lastSavedPlace(7, "Genesis"))?.ref).toBe("Genesis 6:3");
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(beforeFirstSave(7, "Exodus", false)).toBeNull(); // the card may not show: nothing to look up
  });
});

describe("near the saved place?", () => {
  const landed = { sectionRef: "Genesis 6", next: "Genesis 7", prev: "Genesis 5", length: 22 };
  const lengthOf = async (ref: string) => (ref === "Genesis 5" ? 32 : null);

  it("reads a segment out of a ref in a section", () => {
    expect(segmentIn("Genesis 6:3", "Genesis 6")).toBe(3);
    expect(segmentIn("Genesis 6:3-5", "Genesis 6")).toBe(3);
    expect(segmentIn("Genesis 6", "Genesis 6")).toBe(1);
    expect(segmentIn("Berakhot 2a 4", "Berakhot 2a")).toBe(4);
    expect(segmentIn("Genesis 60:3", "Genesis 6")).toBeNull();
  });

  it("in the section landed in: fewer than three segments away", async () => {
    expect(await isNearPlace("Genesis 6:3", "Genesis 6", landed, 3, lengthOf)).toBe(true);
    expect(await isNearPlace("Genesis 6:4", "Genesis 6", landed, 3, lengthOf)).toBe(false);
    expect(await isNearPlace("Genesis 6:10", "Genesis 6:9", landed, 3, lengthOf)).toBe(true);
  });

  it("in the section after, or the one before (whose length is asked for)", async () => {
    expect(await isNearPlace("Genesis 7:1", "Genesis 6:21", landed, 3, lengthOf)).toBe(true);
    expect(await isNearPlace("Genesis 7:5", "Genesis 6:21", landed, 3, lengthOf)).toBe(false);
    expect(await isNearPlace("Genesis 5:32", "Genesis 6:1", landed, 3, lengthOf)).toBe(true);
    expect(await isNearPlace("Genesis 5:20", "Genesis 6:1", landed, 3, lengthOf)).toBe(false);
    expect(await isNearPlace("Exodus 1:1", "Genesis 6:1", landed, 3, lengthOf)).toBe(false);
  });
});
