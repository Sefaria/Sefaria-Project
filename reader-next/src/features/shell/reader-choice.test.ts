import { afterEach, describe, expect, it, vi } from "vitest";
import { applyKillSwitch, backToClassic, cookieDomains, killSwitchOn, optedIn, optInThroughSocial, READER_CHOICE_URL, reloadWithoutFollow } from "./reader-choice";

const fakeDoc = (cookie: string) => {
  const writes: string[] = [];
  return { doc: { get cookie() { return cookie; }, set cookie(v: string) { writes.push(v); } } as unknown as Document, writes };
};
const memory = () => {
  const m = new Map<string, string>();
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v) };
};

afterEach(() => vi.restoreAllMocks());

// @feature ACC-003
describe("kill switch (remote config feature.reader.next.disabled)", () => {
  it("reads the switch", () => {
    expect([killSwitchOn(undefined), killSwitchOn({}), killSwitchOn({ "feature.reader.next.disabled": false }), killSwitchOn({ "feature.reader.next.disabled": true }), killSwitchOn({ "feature.reader.next.disabled": 1 })]).toEqual([false, false, false, true, true]);
  });

  it("on, with the opt-in cookie: clears reader_version on the host and its parent domains, reloads, once per session", () => {
    const { doc, writes } = fakeDoc("a=1; reader_version=next");
    const reload = vi.fn();
    const storage = memory();
    expect(applyKillSwitch({ "feature.reader.next.disabled": true }, { doc, hostname: "www.sefaria.org", reload, storage })).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(writes).toEqual([
      "reader_version=; path=/; max-age=0; samesite=lax",
      "reader_version=; path=/; max-age=0; samesite=lax; domain=www.sefaria.org",
      "reader_version=; path=/; max-age=0; samesite=lax; domain=sefaria.org",
    ]);
    // the same session again (this client served without the cookie): no reload loop
    expect(applyKillSwitch({ "feature.reader.next.disabled": true }, { doc, hostname: "www.sefaria.org", reload, storage })).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("on, for a follow-me guest who never opted in (only reader_follow): clears that cookie and reloads", () => {
    const { doc, writes } = fakeDoc("a=1; reader_follow=1");
    const reload = vi.fn();
    expect(applyKillSwitch({ "feature.reader.next.disabled": true }, { doc, hostname: "www.sefaria.org", reload, storage: memory() })).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(writes).toContain("reader_follow=; max-age=0; path=/; samesite=lax");
  });

  it("on, for a reader who came in through Social (only reader_social): clears that cookie and reloads", () => {
    const { doc, writes } = fakeDoc("a=1; reader_social=1");
    const reload = vi.fn();
    expect(applyKillSwitch({ "feature.reader.next.disabled": true }, { doc, hostname: "www.sefaria.org", reload, storage: memory() })).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(writes).toContain("reader_social=; max-age=0; path=/; samesite=lax");
  });

  // @feature SHL-095
  it("on, for a reader in an experiment (only reader_exp): clears that cookie and reloads", () => {
    const { doc, writes } = fakeDoc("a=1; reader_exp=sample_reading_time");
    const reload = vi.fn();
    expect(applyKillSwitch({ "feature.reader.next.disabled": true }, { doc, hostname: "www.sefaria.org", reload, storage: memory() })).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);
    expect(writes).toContain("reader_exp=; max-age=0; path=/; samesite=lax");
  });

  it("off, or no cookie: nothing happens", () => {
    const reload = vi.fn();
    expect(applyKillSwitch({ "feature.reader.next.disabled": false }, { ...fakeDoc("reader_version=next"), hostname: "x.org", reload, storage: memory() })).toBe(false);
    expect(applyKillSwitch({ "feature.reader.next.disabled": true }, { ...fakeDoc("a=1"), hostname: "x.org", reload, storage: memory() })).toBe(false);
    expect(reload).not.toHaveBeenCalled();
  });

  it("cookie domains", () => {
    expect(cookieDomains("localhost")).toEqual([]);
    expect(cookieDomains("127.0.0.1")).toEqual([]);
    expect(cookieDomains("www.sefaria.org.il")).toEqual(["www.sefaria.org.il", "sefaria.org.il", "org.il"]);
  });
});

describe("reloading out of this client", () => {
  const fakeLoc = (search: string) => ({ pathname: "/Genesis.1", search, hash: "#x", reload: vi.fn(), replace: vi.fn() });

  it("reloads an address without `follow` as it is", () => {
    const loc = fakeLoc("?lang=en");
    reloadWithoutFollow(loc);
    expect(loc.reload).toHaveBeenCalledTimes(1);
    expect(loc.replace).not.toHaveBeenCalled();
  });

  it("replaces an address carrying `follow` (which nginx routes here) with the same address without it", () => {
    const loc = fakeLoc(`?lang=en&follow=${"A".repeat(43)}&with=Share`);
    reloadWithoutFollow(loc);
    expect(loc.replace).toHaveBeenCalledWith("/Genesis.1?lang=en&with=Share#x");
    expect(loc.reload).not.toHaveBeenCalled();
  });

  // @feature SHL-095
  it("drops an experiment try-link (`exp`, routed here by nginx) too", () => {
    const loc = fakeLoc("?exp=sample_reading_time&lang=en");
    reloadWithoutFollow(loc);
    expect(loc.replace).toHaveBeenCalledWith("/Genesis.1?lang=en#x");
    const only = fakeLoc("?exp=sample_reading_time");
    reloadWithoutFollow(only);
    expect(only.replace).toHaveBeenCalledWith("/Genesis.1#x");
  });
});

describe("back to the classic reader", () => {
  it("also clears follow me's routing cookie, so nginx does not send the reload straight back", async () => {
    const post = vi.fn(async () => ({ ok: true, status: 200, data: {}, networkError: false }));
    const reload = vi.fn();
    const { doc, writes } = fakeDoc("reader_version=next; reader_follow=1");
    await backToClassic({ post, reload, doc, hostname: "localhost" });
    expect(writes).toEqual(["reader_version=; path=/; max-age=0; samesite=lax", "reader_follow=; max-age=0; path=/; samesite=lax"]);
    expect(reload).toHaveBeenCalled();
  });

  it("also clears Social's routing cookie, so nginx does not send the reload straight back", async () => {
    const post = vi.fn(async () => ({ ok: true, status: 200, data: {}, networkError: false }));
    const reload = vi.fn();
    const { doc, writes } = fakeDoc("reader_version=next; reader_social=1");
    await backToClassic({ post, reload, doc, hostname: "localhost" });
    expect(writes).toContain("reader_social=; max-age=0; path=/; samesite=lax");
    expect(reload).toHaveBeenCalled();
  });

  it("posts {reader: legacy} to the reader-choice endpoint, clears the cookie and reloads (even if the endpoint fails)", async () => {
    const post = vi.fn(async () => ({ ok: false, status: 404, data: {}, networkError: false }));
    const reload = vi.fn();
    const { doc, writes } = fakeDoc("reader_version=next");
    expect(await backToClassic({ post, reload, doc, hostname: "localhost" })).toEqual({ ok: false, status: 404, timedOut: false });
    expect(post).toHaveBeenCalledWith(READER_CHOICE_URL, { reader: "legacy" });
    expect(writes).toEqual(["reader_version=; path=/; max-age=0; samesite=lax"]);
    expect(reload).toHaveBeenCalled();
  });
  it("the opt-in is the cookie", () => {
    expect([optedIn("reader_version=next"), optedIn("reader_version=classic"), optedIn("x=reader_version=next")]).toEqual([true, false, false]);
  });
});

describe("rework: interval and timeout", () => {
  it("the kill switch may reload again after ten minutes", () => {
    const reload = vi.fn();
    const storage = memory();
    let now = 1_000_000;
    const run = () => applyKillSwitch({ "feature.reader.next.disabled": true }, { ...fakeDoc("reader_version=next"), hostname: "x.org", reload, storage, now: () => now });
    expect(run()).toBe(true);
    now += 9 * 60_000;
    expect(run()).toBe(false);
    now += 2 * 60_000;
    expect(run()).toBe(true);
    expect(reload).toHaveBeenCalledTimes(2);
  });
  it("back to classic goes anyway when Django does not answer in time", async () => {
    const post = vi.fn(() => new Promise<never>(() => {}));
    const reload = vi.fn();
    const { doc, writes } = fakeDoc("reader_version=next");
    expect(await backToClassic({ post: post as never, reload, doc, hostname: "localhost", timeoutMs: 20 })).toEqual({ ok: false, status: 0, timedOut: true });
    expect(writes).toEqual(["reader_version=; path=/; max-age=0; samesite=lax"]);
    expect(reload).toHaveBeenCalled();
  });
});

// @feature ACC-003
describe("Social opts its reader in", () => {
  const ok = () => vi.fn(async () => ({ ok: true, status: 200, data: {}, networkError: false }));

  it("posts {reader: next, via: social} for a signed-in reader who is not opted in yet", async () => {
    const post = ok();
    expect(await optInThroughSocial(7, { doc: fakeDoc("a=1").doc, post, storage: memory() })).toBe(true);
    expect(post).toHaveBeenCalledWith(READER_CHOICE_URL, { reader: "next", via: "social" });
  });

  it("does nothing signed out, or when this browser is already opted in", async () => {
    const post = ok();
    expect(await optInThroughSocial(null, { doc: fakeDoc("").doc, post, storage: memory() })).toBe(false);
    expect(await optInThroughSocial(7, { doc: fakeDoc("reader_version=next").doc, post, storage: memory() })).toBe(false);
    expect(post).not.toHaveBeenCalled();
  });

  it("tries once per tab session per account (a refusal is not retried on every Social page)", async () => {
    const post = vi.fn(async () => ({ ok: false, status: 403, data: {}, networkError: false }));
    const storage = memory();
    const { doc } = fakeDoc("");
    expect(await optInThroughSocial(7, { doc, post, storage })).toBe(true);
    expect(await optInThroughSocial(7, { doc, post, storage })).toBe(false);
    expect(await optInThroughSocial(8, { doc, post, storage })).toBe(true);
    expect(post).toHaveBeenCalledTimes(2);
  });
});
