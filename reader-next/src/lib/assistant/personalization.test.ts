// @feature AI-003
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../../../test/msw/server";
import { callPersonalization, changedSectionIndex, isRefusedEdit, isState, parseSections } from "./personalization";

describe("the profile's text", () => {
  it("is split at its headings, keeping line breaks and paragraphs", () => {
    expect(parseSections("intro\n# A\none\ntwo\n\n\n\nthree\n## B\n")).toEqual([
      { heading: null, body: "intro" },
      { heading: "A", body: "one\ntwo\n\nthree" },
      { heading: "B", body: "" },
    ]);
    expect(parseSections(null)).toEqual([]);
  });
  it("names the part a change touched: new, edited, untitled, or one of two with the same heading", () => {
    expect(changedSectionIndex("# A\nx", "# A\nx")).toBeNull();
    expect(changedSectionIndex("# A\nx", "# A\nx\n# B\ny")).toBe(1);
    expect(changedSectionIndex("intro\n# A\nx", "other\n# A\nx")).toBe(0);
    expect(changedSectionIndex("# A\nx\n# A\ny", "# A\nx\n# A\nz")).toBe(1);
  });
});

describe("a call", () => {
  const BASE = "https://assistant.example.org/api/";
  const URL_ = "https://assistant.example.org/api/v2/personalization/settings";
  it("names the reader by the token in the body, which no field can replace, with no cookie and no extra header", async () => {
    let seen: { body: unknown; csrf: string | null; credentials: string } | undefined;
    server.use(
      http.post(URL_, async ({ request }) => {
        seen = { body: await request.json(), csrf: request.headers.get("X-CSRFToken"), credentials: request.credentials };
        return HttpResponse.json({ ok: 1 });
      }),
    );
    await callPersonalization(BASE, "tok", "toggle", { target: "profile", userId: "someone", action: "get" }, { timeoutMs: 1000 });
    expect(seen).toEqual({ body: { target: "profile", userId: "tok", action: "toggle" }, csrf: null, credentials: "same-origin" });
  });
  it("fails with the status and the answer's body, or 0 without an answer", async () => {
    server.use(http.post(URL_, () => HttpResponse.json({ error: "too_long", max: 300 }, { status: 400 })));
    await expect(callPersonalization(BASE, "t", "get", {}, { timeoutMs: 1000 })).rejects.toMatchObject({ status: 400, body: { error: "too_long", max: 300 } });
    server.use(http.post(URL_, () => HttpResponse.error()));
    await expect(callPersonalization(BASE, "t", "get", {}, { timeoutMs: 1000 })).rejects.toMatchObject({ status: 0 });
    server.use(http.post(URL_, () => new Promise<never>(() => {})));
    await expect(callPersonalization(BASE, "t", "get", {}, { timeoutMs: 20 })).rejects.toMatchObject({ status: 0 });
  });
  it("only a whole state is a state", () => {
    expect(isState({ profile: {}, instructions: {} })).toBe(true);
    for (const x of [null, {}, { profile: {} }, "x"]) expect(isState(x)).toBe(false);
    expect(isRefusedEdit({ edit: { status: "refused" } })).toBe(true);
  });
});
