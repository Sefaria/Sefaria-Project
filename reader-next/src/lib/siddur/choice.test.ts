import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { server } from "../../../test/msw/server";
import { SIDDUR_BOOKS } from "./fixture";
import {
  fetchSiddurData, findInSiddur, keepChoiceForVisit, markMenuNoteDone, markMenuNotePending, markPickerSeen, menuNoteState, pickerSeen, saveSiddurToProfile,
  siddurFlagOn, subscribeMenuNote, takeSavedAfterLogin,
} from "./choice";

const clearCookies = () => document.cookie.split(";").forEach((c) => (document.cookie = `${c.split("=")[0]!.trim()}=; path=/; max-age=0`));
beforeEach(() => {
  clearCookies();
  window.localStorage.clear();
});
afterEach(() => vi.restoreAllMocks());

// @feature SHL-099
describe("what My Siddur remembers in the browser", () => {
  it("the switch is the remote-config entry, off unless set", () => {
    expect(siddurFlagOn(undefined)).toBe(false);
    expect(siddurFlagOn({})).toBe(false);
    expect(siddurFlagOn({ siddur_personalization: true })).toBe(true);
  });
  it("a logged-out choice is a session cookie Django can read", () => {
    keepChoiceForVisit("chabad-weekday");
    expect(document.cookie).toContain("siddur_choice=chabad-weekday");
  });
  it("the sheet is marked seen for the visit", () => {
    expect(pickerSeen()).toBe(false);
    markPickerSeen();
    expect(pickerSeen()).toBe(true);
  });
  it("Django's saved signal is taken once", () => {
    expect(takeSavedAfterLogin()).toBe(false);
    document.cookie = "siddur_saved=1; path=/";
    expect(takeSavedAfterLogin()).toBe(true);
    expect(takeSavedAfterLogin()).toBe(false);
  });
});

// @feature SHL-101
describe("the menu note's state", () => {
  it("nothing armed, no note", () => {
    expect(menuNoteState()).toBeNull();
  });
  it("a save arms it, and tells whoever is listening", () => {
    const heard = vi.fn();
    const stop = subscribeMenuNote(heard);
    markMenuNotePending();
    expect(menuNoteState()).toBe("pending");
    expect(heard).toHaveBeenCalledTimes(1);
    stop();
  });
  it("once it has shown, nothing brings it back", () => {
    markMenuNotePending();
    markMenuNoteDone();
    markMenuNotePending();
    expect(menuNoteState()).toBe("done");
  });
});

// @feature SHL-099
describe("My Siddur's calls to Django", () => {
  it("reads the choice and the siddurim", async () => {
    server.use(http.get("*/api/siddur/choice", () => HttpResponse.json({ siddurId: "sefard-standard", siddurBooks: SIDDUR_BOOKS })));
    expect(await fetchSiddurData("http://localhost")).toEqual({ siddurId: "sefard-standard", siddurBooks: SIDDUR_BOOKS });
  });
  it("saves the id to the profile as the old client did: POST /api/profile, form field json", async () => {
    let body = "";
    server.use(
      http.get("*/_allauth/browser/v1/config", () => HttpResponse.json({})),
      http.post("*/api/profile", async ({ request }) => {
        body = await request.text();
        return HttpResponse.json({ slug: "reader-one" });
      }),
    );
    document.cookie = "csrftoken=t; path=/";
    expect(await saveSiddurToProfile("chabad-weekday")).toEqual({ ok: true });
    expect(JSON.parse(new URLSearchParams(body).get("json")!)).toEqual({ settings: { siddur: "chabad-weekday" } });
  });
  it.each([
    ["http_500", () => new HttpResponse(null, { status: 500 })],
    ["network_error", () => HttpResponse.error()],
    ["unknown", () => HttpResponse.json({ error: "You must be logged in to update your profile." })],
  ])("a save that failed: %s", async (error, answer) => {
    document.cookie = "csrftoken=t; path=/";
    server.use(http.post("*/api/profile", answer));
    expect(await saveSiddurToProfile("chabad-weekday")).toEqual({ ok: false, error });
  });
  it("asks where the ref being read lands in the other siddur", async () => {
    let asked: URL | undefined;
    server.use(
      http.get("*/api/siddur/switch", ({ request }) => {
        asked = new URL(request.url);
        return HttpResponse.json({ ref: "Weekday Siddur Chabad, Mincha", how: "prayer" });
      }),
    );
    expect(await findInSiddur("Siddur Sefard, Weekday Mincha, Korbanot 3", "Weekday Siddur Chabad")).toEqual({ ref: "Weekday Siddur Chabad, Mincha", how: "prayer" });
    expect(asked?.searchParams.get("ref")).toBe("Siddur Sefard, Weekday Mincha, Korbanot 3");
    expect(asked?.searchParams.get("book")).toBe("Weekday Siddur Chabad");
  });
  it.each([
    ["fails", () => HttpResponse.error()],
    ["is refused", () => HttpResponse.json({ error: "no" })],
    ["answers an error status", () => new HttpResponse(null, { status: 400 })],
  ])("no landing when the lookup %s", async (_, answer) => {
    server.use(http.get("*/api/siddur/switch", answer));
    expect(await findInSiddur("Siddur Sefard 1", "Weekday Siddur Chabad")).toBeNull();
  });
});
