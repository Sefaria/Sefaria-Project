import { describe, expect, it } from "vitest";
import { contentClock, mediaCommand, mediaRequest, videoErrorKind, videoOnByDefault, watchUrl } from "./media-protocol";

// @feature SHL-093 Asset panel
describe("asset video capability", () => {
  it("is on by default on the reader-next cauldron and loopback only", () => {
    expect(videoOnByDefault("www.reader-next.cauldron.sefaria.org")).toBe(true);
    expect(videoOnByDefault("localhost")).toBe(true);
    for (const host of ["www.sefaria.org", "reader-next.cauldron.sefaria.org.evil.test", "other.cauldron.sefaria.org"]) expect(videoOnByDefault(host)).toBe(false);
  });
  it("accepts a video ID, never an arbitrary script or frame URL", () => {
    const req = { type: "sefaria:media-ready", v: 1, provider: "youtube", videoId: "_Rzp6vC-cgI", duration: 234 };
    expect(mediaRequest.safeParse(req).success).toBe(true);
    for (const videoId of ["https://example.com", "../youtube", ""]) expect(mediaRequest.safeParse({ ...req, videoId }).success).toBe(false);
    expect(mediaRequest.safeParse({ ...req, duration: Infinity }).success).toBe(false);
    expect(mediaCommand.safeParse({ type: "seek", seconds: -1 }).success).toBe(false);
  });
  it("links to the video on YouTube, and tells a removed video from one that may not play on other sites", () => {
    expect(watchUrl("_Rzp6vC-cgI")).toBe("https://www.youtube.com/watch?v=_Rzp6vC-cgI");
    expect(videoErrorKind(100)).toBe("removed");
    expect([101, 150].map(videoErrorKind)).toEqual(["blocked", "blocked"]);
    expect([2, 5, 153, undefined].map(videoErrorKind)).toEqual(["error", "error", "error", "error"]);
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
