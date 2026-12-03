import { describe, expect, it, vi } from "vitest";
import { activeExperiment, clearExperimentCookie, EXPERIMENT_COOKIE_MAX_AGE_S, experimentCookieInvalid, hasExperimentCookie, setExperimentCookie } from "./cookie";
import { tryLinkOf, withoutTryLink } from "./param";
import { parseSlug } from "./slug";
import { adaptCatalogue, adaptExperiment, enterable, fetchCatalogue, findExperiment } from "./catalogue";
import { clearInvalidExperimentCookie, ejectExperiment, EJECT_INTERVAL_MS } from "./eject";
import { rawReservedOf, reservedOf, withoutReserved, withReserved } from "~/lib/reader/reserved-params";
import { validateReaderSearch } from "~/lib/reader/url-state";
import { decodeWorkspace, encodeWorkspace } from "~/lib/workspace/url";
import { pageUrls } from "~/lib/library/page-head";

/** A fake document whose cookie setter records what was written and keeps a simple jar. */
function fakeDoc(protocol = "https:", initial = "") {
  const jar = new Map<string, string>(initial ? initial.split("; ").map((p) => p.split("=") as [string, string]) : []);
  const writes: string[] = [];
  return {
    writes,
    location: { protocol },
    get cookie() {
      return [...jar].map(([k, v]) => `${k}=${v}`).join("; ");
    },
    set cookie(v: string) {
      writes.push(v);
      const [pair, ...attrs] = v.split("; ");
      const [k, val] = pair!.split("=") as [string, string];
      if (attrs.includes("max-age=0")) jar.delete(k);
      else jar.set(k, val);
    },
  } as unknown as Document & { writes: string[] };
}

// @feature SHL-095
describe("experiment slugs", () => {
  it("accept the catalogue's grammar and nothing else", () => {
    for (const ok of ["sample_reading_time", "ab", "a1", `a${"b".repeat(31)}`]) expect(parseSlug(ok), ok).toBe(ok);
    for (const bad of ["", "a", "1abc", "Abc", "a-b", "a.b", "a b", `a${"b".repeat(32)}`, "../x", 3, null]) expect(parseSlug(bad), String(bad)).toBeUndefined();
  });
});

// @feature SHL-095
describe("the reader_exp cookie", () => {
  it("reads one well-formed slug; a malformed value is none but still counts as present", () => {
    expect(activeExperiment("a=1; reader_exp=sample_reading_time; b=2")).toBe("sample_reading_time");
    expect(activeExperiment("reader_exp=..%2Fx")).toBeNull();
    expect(activeExperiment("reader_exp=")).toBeNull();
    expect(activeExperiment("xreader_exp=abc")).toBeNull();
    expect(hasExperimentCookie("reader_exp=BAD")).toBe(true);
    expect(hasExperimentCookie("reader_exp=")).toBe(false);
  });
  it("is set host-only for 30 days, lax, secure on https; cleared with max-age=0", () => {
    const doc = fakeDoc("https:");
    expect(setExperimentCookie("sample_reading_time", doc)).toBe(true);
    expect(doc.writes[0]).toBe(`reader_exp=sample_reading_time; max-age=${EXPERIMENT_COOKIE_MAX_AGE_S}; path=/; samesite=lax; secure`);
    expect(doc.writes[0]).not.toMatch(/domain=/);
    expect(EXPERIMENT_COOKIE_MAX_AGE_S).toBe(2_592_000);
    clearExperimentCookie(doc);
    expect(doc.writes[1]).toBe("reader_exp=; max-age=0; path=/; samesite=lax; secure");
    expect(activeExperiment(doc.cookie)).toBeNull();
  });
  it("refuses a malformed slug and leaves no secure flag on http", () => {
    const doc = fakeDoc("http:");
    expect(setExperimentCookie("Bad Slug", doc)).toBe(false);
    expect(doc.writes).toEqual([]);
    setExperimentCookie("abc", doc);
    expect(doc.writes[0]).not.toMatch(/secure/);
  });
});

// @feature SHL-095 @feature RTE-066
describe("the exp try-link, a reserved parameter", () => {
  it("is read as none, a slug, or malformed", () => {
    expect(tryLinkOf("?lang=bi")).toEqual({ kind: "none" });
    expect(tryLinkOf("?exp=")).toEqual({ kind: "none" });
    expect(tryLinkOf("?lang=bi&exp=sample_reading_time")).toEqual({ kind: "slug", slug: "sample_reading_time" });
    expect(tryLinkOf("?exp=%3Cscript%3E")).toEqual({ kind: "malformed" });
    expect(tryLinkOf("/Genesis.1?exp=Bad")).toEqual({ kind: "malformed" });
  });
  it("is removed without touching other bytes, beside ctx", () => {
    expect(withoutTryLink("/Genesis.1?ven=german|Die+f%C3%BCnf&exp=abc&lang=bi#x")).toBe("/Genesis.1?ven=german|Die+f%C3%BCnf&lang=bi#x");
    expect(withoutReserved("/Genesis.1?ctx=social.room.a1&exp=abc")).toBe("/Genesis.1");
    expect(withoutReserved("/Genesis.1?ctx=social.room.a1&exp=abc", ["exp"])).toBe("/Genesis.1?ctx=social.room.a1");
    expect(withReserved("/Genesis.1?exp=old&lang=bi", "exp", "newer")).toBe("/Genesis.1?lang=bi&exp=newer");
    expect(reservedOf("?exp=BAD", "exp")).toBeNull();
    expect(rawReservedOf("?exp=BAD", "exp")).toBe("BAD");
  });
  it("survives validateReaderSearch and the workspace codec when well formed", () => {
    expect(validateReaderSearch({ lang: "bi", exp: "sample_reading_time" })).toEqual({ lang: "bi", exp: "sample_reading_time" });
    expect(validateReaderSearch({ lang: "bi", exp: "javascript:x" })).toEqual({ lang: "bi" });
    const ws = decodeWorkspace("Genesis.1", { lang: "bi", exp: "sample_reading_time" } as never);
    expect(ws.exp).toBe("sample_reading_time");
    expect(encodeWorkspace(ws)?.search.exp).toBe("sample_reading_time");
  });
  it("is left out of rel=canonical and og:url", () => {
    const { meta, links } = pageUrls("/Genesis.1?lang=bi&exp=sample_reading_time", "https://www.sefaria.org");
    expect(JSON.stringify([meta, links])).not.toMatch(/exp=/);
  });
});

const RAW = {
  disabled: false,
  experiments: [
    {
      slug: "sample_reading_time",
      title: { en: "Reading time", he: "זמן קריאה" },
      pitch: { en: "How long", he: "" },
      description: { en: "d", he: "ד" },
      data_notice: { en: "", he: "" },
      image_url: null,
      owner: { name: "Sefaria Labs", email: "should-not-leak@example.org" },
      status: "draft",
      requires_signin: false,
      stores_data: false,
      start_path: "//evil.example/x",
      kind: "builtin",
      live_at: null,
      ends_at: "2027-01-01T00:00:00Z",
      can_enter: true,
      reason: null,
      enrolled: false,
      voted: false,
      stats: { tried: 12, votes: null, came_back: 3 },
    },
    { slug: "Bad Slug", can_enter: true },
    { slug: "paused_one", status: "paused", can_enter: false, reason: "not_live" },
    { slug: "odd_reason", can_enter: false, reason: "<b>" },
  ],
};

// @feature SHL-095
describe("the catalogue adapter", () => {
  const c = adaptCatalogue(RAW);
  it("drops rows without a valid slug and keeps the reader's fields only", () => {
    expect(c.experiments.map((e) => e.slug)).toEqual(["sample_reading_time", "paused_one", "odd_reason"]);
    const e = findExperiment(c, "sample_reading_time")!;
    expect(e.title).toEqual({ en: "Reading time", he: "זמן קריאה" });
    expect(e.pitch.he).toBe("How long"); // an empty Hebrew falls back to English
    expect(e.startPath).toBeNull(); // another origin is never a start path
    expect(e.stats).toMatchObject({ tried: 12, votes: null, cameBack: 3 });
    expect(adaptExperiment({ slug: "aaa", stats: { came_back_share: 0.25, loved_rank: 2 } })!.stats).toMatchObject({ cameBackShare: 0.25, lovedRank: 2 });
    expect(adaptExperiment({ slug: "aaa", stats: { tried: 30 } })!.stats).not.toHaveProperty("loved"); // staff only
    expect(JSON.stringify(e)).not.toMatch(/should-not-leak/);
  });
  it("says what is enterable, never more than the server said", () => {
    expect(enterable(c, "sample_reading_time")).toBe(true);
    expect(enterable(c, "paused_one")).toBe(false);
    expect(findExperiment(c, "odd_reason")!.reason).toBe("not_live");
    expect(enterable(c, "unknown")).toBe(false);
    expect(enterable({ ...c, disabled: true }, "sample_reading_time")).toBe(false);
    expect(adaptCatalogue(null)).toEqual({ experiments: [], disabled: false });
  });
  it("asks the page's own origin, with the session, for the active slug too", async () => {
    const fetchImpl = vi.fn(async () => new Response(JSON.stringify(RAW), { status: 200 }));
    await fetchCatalogue("sample_reading_time", undefined, fetchImpl as unknown as typeof fetch);
    expect(fetchImpl).toHaveBeenCalledWith(expect.stringMatching(/\/api\/experiments\?slug=sample_reading_time$/), expect.objectContaining({ credentials: "same-origin" }));
    await fetchCatalogue("../etc", undefined, fetchImpl as unknown as typeof fetch);
    expect(fetchImpl).toHaveBeenLastCalledWith(expect.stringMatching(/\/api\/experiments$/), expect.anything());
    const failing = vi.fn(async () => new Response("", { status: 500 }));
    await expect(fetchCatalogue(null, undefined, failing as unknown as typeof fetch)).rejects.toThrow(/HTTP 500/);
  });
});

// @feature SHL-095
describe("ejection's reload guard", () => {
  it("clears the cookie, reloads without exp, and reloads at most once per interval", () => {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    const reload = vi.fn();
    const doc = fakeDoc("https:", "reader_exp=sample_reading_time");
    const location = { pathname: "/Genesis.1", search: "?lang=bi&exp=sample_reading_time", hash: "#v3" };
    let now = 1_000_000;
    expect(ejectExperiment({ doc, storage, reload, location, now: () => now })).toBe(true);
    expect(reload).toHaveBeenCalledWith("/Genesis.1?lang=bi#v3");
    expect(activeExperiment(doc.cookie)).toBeNull();
    now += 1_000;
    expect(ejectExperiment({ doc, storage, reload, location, now: () => now })).toBe(false);
    now += EJECT_INTERVAL_MS;
    expect(ejectExperiment({ doc, storage, reload, location, now: () => now })).toBe(true);
    expect(reload).toHaveBeenCalledTimes(2);
  });
});

// @feature SHL-095
describe("a malformed reader_exp cookie", () => {
  it("is told apart from none and from a valid one", () => {
    expect(experimentCookieInvalid("reader_exp=Not-A-Slug")).toBe(true);
    expect(experimentCookieInvalid("a=1; reader_exp=x")).toBe(true);
    expect(experimentCookieInvalid("reader_exp=sample_reading_time")).toBe(false);
    expect(experimentCookieInvalid("a=1")).toBe(false);
    expect(experimentCookieInvalid("reader_exp=")).toBe(false);
  });
  it("is cleared with one reload under the ejection guard; nothing happens without one", () => {
    const store = new Map<string, string>();
    const storage = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    const reload = vi.fn();
    const location = { pathname: "/Genesis.1", search: "", hash: "" };
    expect(clearInvalidExperimentCookie(false, { doc: fakeDoc("https:", "a=1"), storage, reload, location })).toBe(false);
    expect(clearInvalidExperimentCookie(false, { doc: fakeDoc("https:", "reader_exp=sample_reading_time"), storage, reload, location })).toBe(false);
    const doc = fakeDoc("https:", "reader_exp=Bad!");
    expect(clearInvalidExperimentCookie(false, { doc, storage, reload, location, now: () => 1_000_000 })).toBe(true);
    expect(doc.cookie).not.toContain("reader_exp=Bad");
    expect(reload).toHaveBeenCalledWith("/Genesis.1");
    // the server already expired it: still one reload, and never a second within the interval
    expect(clearInvalidExperimentCookie(true, { doc: fakeDoc("https:", ""), storage, reload, location, now: () => 1_001_000 })).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);
  });
});
