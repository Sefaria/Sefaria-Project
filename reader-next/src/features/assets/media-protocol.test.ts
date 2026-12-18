import { describe, expect, it } from "vitest";
import { contentClock, mediaCommand, mediaHostAllowed, mediaRequest } from "./media-protocol";

// @feature SHL-093 Asset panel
describe("cauldron asset video capability", () => {
  it("is restricted to the reader-next cauldron and loopback", () => {
    expect(mediaHostAllowed("www.reader-next.cauldron.sefaria.org")).toBe(true);
    expect(mediaHostAllowed("localhost")).toBe(true);
    for (const host of ["www.sefaria.org", "reader-next.cauldron.sefaria.org.evil.test", "other.cauldron.sefaria.org"]) expect(mediaHostAllowed(host)).toBe(false);
  });
  it("accepts a video ID, never an arbitrary script or frame URL", () => {
    const req = { type: "sefaria:media-ready", v: 1, provider: "youtube", videoId: "_Rzp6vC-cgI", duration: 234 };
    expect(mediaRequest.safeParse(req).success).toBe(true);
    for (const videoId of ["https://example.com", "../youtube", ""]) expect(mediaRequest.safeParse({ ...req, videoId }).success).toBe(false);
    expect(mediaRequest.safeParse({ ...req, duration: Infinity }).success).toBe(false);
    expect(mediaCommand.safeParse({ type: "seek", seconds: -1 }).success).toBe(false);
  });
  it("uses the same content clock when paused and accepts backward seeks", () => {
    expect(contentClock(83, 234, 234, 1, false)).toBe(83);
    expect(contentClock(83, 234, 234, 2, false)).toBe(83);
    expect(contentClock(12, 234, 234, 2, false)).toBe(12);
  });
  it("holds buffering, ad-duration mismatches, invalid readings, and manual ad holds", () => {
    expect(contentClock(12, 30, 234, 1, false)).toBeNull();
    expect(contentClock(83, 234, 234, 3, false)).toBeNull();
    expect(contentClock(83, 234, 234, 1, true)).toBeNull();
    expect(contentClock(NaN, 234, 234, 1, false)).toBeNull();
  });
});
