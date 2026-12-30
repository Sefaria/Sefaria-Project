/** The emailed link's outcome is told once by the server, so it is asked for once per page load. */
// @feature ACC-021
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { server } from "../../../../test/msw/server";
import { readEmailLink, resetEmailLinkForTests } from "./email-link";

describe("readEmailLink", () => {
  beforeEach(() => resetEmailLinkForTests());

  it("asks the server once, however many pages read it", async () => {
    let calls = 0;
    server.use(http.get("*/api/developer/email-link", () => { calls += 1; return HttpResponse.json({ link: { status: "confirmed", account: 7 } }); }));
    expect(await readEmailLink()).toEqual({ status: "confirmed", account: 7 });
    expect(await readEmailLink()).toEqual({ status: "confirmed", account: 7 });
    expect(calls).toBe(1);
  });
  it("is null when this browser opened no link", async () => {
    server.use(http.get("*/api/developer/email-link", () => HttpResponse.json({ link: null })));
    expect(await readEmailLink()).toBeNull();
  });
  it("rejects when the server answers with a page instead of JSON", async () => {
    server.use(http.get("*/api/developer/email-link", () => HttpResponse.html("<h1>Error</h1>", { status: 500 })));
    await expect(readEmailLink()).rejects.toMatchObject({ status: 500 });
  });
});
