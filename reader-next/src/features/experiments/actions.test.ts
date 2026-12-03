import { QueryClient } from "@tanstack/react-query";
import { activeSlugOf } from "./active-slug";
import { enterOncePerDay, startExperiment } from "./actions";
import { adaptExperiment } from "~/lib/experiments/catalogue";

const api = vi.hoisted(() => ({ enterExperiment: vi.fn(), exitExperiment: vi.fn() }));
vi.mock("~/lib/experiments/api", () => api);

const e = adaptExperiment({ slug: "sample_reading_time", title: { en: "Reading time" }, status: "live", can_enter: true, start_path: "/Genesis.1" })!;
const clearCookie = () => (document.cookie = "reader_exp=; max-age=0; path=/");

// @feature SHL-098
describe("entering an experiment", () => {
  beforeEach(() => {
    clearCookie();
    api.enterExperiment.mockReset();
    api.exitExperiment.mockReset();
  });

  it("signed in: the server enrols first, then the cookie, the active slug and the start page (from the Experiments page)", async () => {
    api.enterExperiment.mockResolvedValue({ ok: true, status: 200, data: {}, networkError: false });
    const qc = new QueryClient();
    const navigate = vi.fn();
    const r = await startExperiment(e, { via: "page", signedIn: true, qc, previous: null, here: { pathname: "/experiments", href: "/experiments" }, navigate });
    expect(r).toEqual({ ok: true });
    expect(api.enterExperiment).toHaveBeenCalledWith("sample_reading_time");
    expect(document.cookie).toContain("reader_exp=sample_reading_time");
    expect(activeSlugOf(qc)).toBe("sample_reading_time");
    expect(navigate).toHaveBeenCalledWith("/Genesis.1");
  });

  it("signed in and refused (403): nothing is set", async () => {
    api.enterExperiment.mockResolvedValue({ ok: false, status: 403, data: { error: "not_live" }, networkError: false });
    const qc = new QueryClient();
    const navigate = vi.fn();
    const r = await startExperiment(e, { via: "page", signedIn: true, qc, previous: null, here: { pathname: "/experiments", href: "/experiments" }, navigate });
    expect(r).toEqual({ ok: false, why: "refused" });
    expect(document.cookie).not.toContain("reader_exp=");
    expect(activeSlugOf(qc)).toBeNull();
    expect(navigate).not.toHaveBeenCalled();
  });

  it("signed out: no enrolment request; a link on a text stays on that text; the one it replaces is told it was left", async () => {
    const qc = new QueryClient();
    const navigate = vi.fn();
    await startExperiment(e, { via: "link", signedIn: false, qc, previous: "other_one", here: { pathname: "/Exodus.2", href: "/Exodus.2?lang=bi" }, navigate });
    expect(api.enterExperiment).not.toHaveBeenCalled();
    expect(api.exitExperiment).not.toHaveBeenCalled();
    expect(navigate).toHaveBeenCalledWith("/Exodus.2?lang=bi");
  });
});

// @feature SHL-095
describe("return visits: entering again once a day", () => {
  const DAY = 86_400_000;
  const t0 = Date.UTC(2026, 11, 3, 9);
  beforeEach(() => {
    localStorage.clear();
    api.enterExperiment.mockReset();
    api.enterExperiment.mockResolvedValue({ ok: true, status: 200, data: { enrolled: true }, networkError: false });
  });

  it("enters on the first visit of a day and not again that day", async () => {
    expect(await enterOncePerDay("sample_reading_time", 7, t0)).toBe("entered");
    expect(await enterOncePerDay("sample_reading_time", 7, t0 + 3_600_000)).toBe("already");
    expect(api.enterExperiment).toHaveBeenCalledTimes(1);
  });

  it("a visit on the next UTC day enters again (the server adds the day)", async () => {
    await enterOncePerDay("sample_reading_time", 7, t0);
    expect(await enterOncePerDay("sample_reading_time", 7, t0 + DAY)).toBe("entered");
    expect(api.enterExperiment).toHaveBeenCalledTimes(2);
  });

  it("signing in while inside enrols: a new account enters even on a day this browser already entered", async () => {
    await enterOncePerDay("sample_reading_time", 7, t0);
    expect(await enterOncePerDay("sample_reading_time", 8, t0)).toBe("entered");
    expect(api.enterExperiment).toHaveBeenLastCalledWith("sample_reading_time");
  });

  it("a refusal or an outage is not remembered, so the next load asks again", async () => {
    api.enterExperiment.mockResolvedValueOnce({ ok: false, status: 0, data: {}, networkError: true });
    expect(await enterOncePerDay("sample_reading_time", 7, t0)).toBe("failed");
    expect(await enterOncePerDay("sample_reading_time", 7, t0)).toBe("entered");
  });

  it("one request at a time: two calls at once send one", async () => {
    await Promise.all([enterOncePerDay("sample_reading_time", 7, t0), enterOncePerDay("sample_reading_time", 7, t0)]);
    expect(api.enterExperiment).toHaveBeenCalledTimes(1);
  });

  it("starting signed in counts as today's entry", async () => {
    await startExperiment(e, { via: "page", signedIn: true, uid: 7, qc: new QueryClient(), previous: null, here: { pathname: "/experiments", href: "/experiments" }, navigate: vi.fn() });
    expect(await enterOncePerDay("sample_reading_time", 7)).toBe("already");
    expect(api.enterExperiment).toHaveBeenCalledTimes(1);
  });
});
