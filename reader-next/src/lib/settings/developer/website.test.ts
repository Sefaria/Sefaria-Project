/** Which website addresses a project accepts, and how they are shown and cleaned. */
// @feature ACC-003
import { describe, expect, it } from "vitest";
import { droppedPath, parseWebsite, toDomain, websiteHost } from "./website";

describe("website addresses", () => {
  it("accepts a bare domain, and leaves an address with a scheme as typed", () => {
    expect(parseWebsite("daftracker.org")).toEqual({ valid: true, url: "https://daftracker.org" });
    expect(parseWebsite(" http://daftracker.org/app ")).toEqual({ valid: true, url: "http://daftracker.org/app" });
    expect(parseWebsite("")).toEqual({ valid: true, url: "" });
  });
  it.each(["not a site", "localhost", "ftp://daftracker.org", "javascript://daftracker.org", "daf_tracker", "https://"])("refuses %s", (input) => {
    expect(parseWebsite(input).valid).toBe(false);
  });
  it("shows only the host", () => {
    expect(websiteHost("https://www.daftracker.org/app")).toBe("www.daftracker.org");
    expect(websiteHost("daftracker.org")).toBe("daftracker.org");
    expect(websiteHost("")).toBe("");
  });
  it("cleans an address to the domain it is matched on, and leaves anything else as typed", () => {
    expect(toDomain("https://www.DafTracker.org:8080/app?x=1")).toBe("daftracker.org");
    expect(toDomain("not a site")).toBe("not a site");
    expect(toDomain("localhost")).toBe("localhost");
  });
  it("says when cleaning dropped more than the scheme and www", () => {
    expect(droppedPath("https://www.daftracker.org/", "daftracker.org")).toBe(false);
    expect(droppedPath("daftracker.org/app", "daftracker.org")).toBe(true);
    expect(droppedPath("daftracker.org:8080", "daftracker.org")).toBe(true);
  });
});
