/**
 * The developer API in memory, with its fixtures, for the Developer tab's tests and stories.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import type { DeveloperKey, DeveloperProfile, DeveloperProject, DeveloperState } from "~/lib/settings/developer/api";
import type { EmailLink } from "~/lib/settings/developer/email-link";

/* ---- fixtures ---- */

export const PROFILE: DeveloperProfile = { developerName: "Reader One", description: "", additionalEmail: "", termsAccepted: true, developerNews: false, technicalLevel: "very" };
/** An account signed in with Google or Apple, never set up. */
export const SSO_NEW = { developerEnabled: false, ssoConnected: true, emailVerified: true };
/** An email account whose address isn't confirmed yet. */
export const EMAIL_NEW = { developerEnabled: false, ssoConnected: false, emailVerified: false };
/** Set up, with a profile. */
export const READY = { developerEnabled: true, ssoConnected: true, emailVerified: true, profile: PROFILE };

/** A key as the server stores it: its value goes out only when asked for. */
export type StoredKey = DeveloperKey & { value: string };
export type StoredProject = Omit<DeveloperProject, "keys"> & { keys: StoredKey[] };
export type Stored = Partial<Omit<DeveloperState, "projects">> & { projects?: StoredProject[] };

export const key = (n: number, extra: Partial<StoredKey> = {}): StoredKey => ({ id: `k${n}`, label: `Key ${n}`, prefix: "", value: `sfr_${n}_secret_value_${n}xyz9`, created: "2026-11-05T10:00:00Z", restrictToWebsite: false, ...extra });
export const project = (n: number, extra: Partial<StoredProject> = {}): StoredProject => ({
  id: `p${n}`, name: `Project ${n}`, purpose: "personal", description: `What project ${n} does`, organization: "", websiteUrl: "", visibility: "private", aiAssisted: false,
  poweredBy: { showName: false, currentRole: "", categories: [], sourceCode: "", tools: [], otherTech: "", inspiration: "", monthlyUsers: "", anythingElse: "", addedLogo: false, addedDonateLink: false },
  keys: [],
  ...extra,
});

const BLANK = { developerEnabled: false, ssoConnected: false, emailVerified: false, confirmationSentAt: null, profile: null, projects: [], maxKeysPerProject: 5, maxProjects: 10 };
/** Like the server: a key is listed with its first 10 characters only. */
export const listed = (stored: Stored): DeveloperState => ({
  ...BLANK,
  ...stored,
  projects: (stored.projects ?? []).map((p) => ({ ...p, keys: p.keys.map(({ value, ...k }) => ({ ...k, prefix: value.slice(0, 10) })) })),
});

/* ---- the developer API, in memory ---- */

/* eslint-disable-next-line @typescript-eslint/no-explicit-any -- whatever a request carried, for the tests to compare */
type Body = any;
interface Failure { method: string; path: RegExp; status: number; error?: string; times: number; html: boolean }

/** Answers like powered_by/developer_views.py: every call returns the whole state. `fail()` makes the next matching call fail with the
 * server's message, or with a page instead of JSON (`html`), as Django answers a CSRF failure. */
export function createFakeApi(initial: Stored = {}, link: EmailLink | null = null) {
  const state = structuredClone({ ...BLANK, ...initial }) as Required<Stored>;
  const requests: { method: string; path: string; body: Body }[] = [];
  const failures: Failure[] = [];
  let seq = 0;
  const projectById = (id: string) => state.projects.find((p) => p.id === id)!;
  const keyById = (id: string) => state.projects.flatMap((p) => p.keys).find((k) => k.id === id);
  const routes: [string, RegExp, (body: Body, id: string) => object | void][] = [
    ["GET", /^state$/, () => {}],
    ["GET", /^email-link$/, () => ({ link })],
    ["POST", /^enable$/, () => void (state.developerEnabled = true)],
    ["POST", /^profile$/, (body) => void (state.profile = body.profile)],
    ["POST", /^confirmation$/, () => void (state.confirmationSentAt = new Date().toISOString())],
    ["POST", /^confirmation\/new-link$/, () => {}],
    ["POST", /^projects$/, (body) => {
      const created = { ...project(0), ...body.project, id: `new${++seq}`, keys: [] };
      state.projects.unshift(created);
      return { projectId: created.id };
    }],
    ["POST", /^projects\/([^/]+)$/, (body, id) => {
      const p = projectById(id);
      const { purpose, ...fields } = body.project;
      Object.assign(p, fields, purpose ? { purpose } : {}); // an empty purpose keeps the saved one
      if (!p.websiteUrl) p.keys.forEach((k) => (k.restrictToWebsite = false));
    }],
    ["DELETE", /^projects\/([^/]+)$/, (_body, id) => void (state.projects = state.projects.filter((p) => p.id !== id))],
    ["POST", /^projects\/([^/]+)\/keys$/, (body, id) => {
      const created = key(0, { id: `newkey${++seq}`, label: body.label, value: `sfr_new${seq}_value_abcd` });
      projectById(id).keys.push(created);
      return { keyId: created.id, keyValue: created.value };
    }],
    ["POST", /^keys\/([^/]+)$/, (body, id) => void (keyById(id)!.restrictToWebsite = body.restrictToWebsite)],
    ["DELETE", /^keys\/([^/]+)$/, (_body, id) => state.projects.forEach((p) => (p.keys = p.keys.filter((k) => k.id !== id)))],
  ];
  const answer = (status: number, body: unknown) => ({ ok: status < 400, status, json: async () => structuredClone(body) });
  const fetch = async (url: string, options: RequestInit = {}) => {
    const method = options.method || "GET";
    const path = new URL(url, "http://localhost").pathname.replace("/api/developer/", "");
    const body: Body = options.body ? JSON.parse(String(options.body)) : null;
    requests.push({ method, path, body });
    const failure = failures.find((f) => f.method === method && f.path.test(path) && f.times > 0);
    if (failure) {
      failure.times -= 1;
      if (failure.html) return { ok: false, status: failure.status, json: () => Promise.reject(new SyntaxError("HTML")) };
      return answer(failure.status, failure.error === undefined ? {} : { error: failure.error });
    }
    const reveal = method === "POST" && /^keys\/([^/]+)\/value$/.exec(path);
    if (reveal) {
      const k = keyById(reveal[1]!);
      return k ? answer(200, { value: k.value }) : answer(404, { error: "No such key." });
    }
    for (const [m, pattern, handle] of routes) {
      const match = m === method && pattern.exec(path);
      if (!match) continue;
      const extra = handle(body, match[1]!);
      return answer(200, { ...listed(state), ...extra });
    }
    return answer(404, { error: "No such route." });
  };
  return {
    state,
    requests,
    fetch,
    fail(method: string, path: string | RegExp, status: number, error?: string, { times = 1, html = false } = {}) {
      failures.push({ method, path: path instanceof RegExp ? path : new RegExp(`^${path.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")}$`), status, error, times, html });
    },
    /** The bodies sent to METHOD path, in order. */
    sent: (method: string, path: string) => requests.filter((r) => r.method === method && r.path === path).map((r) => r.body),
    count: (method: string, path: string) => requests.filter((r) => r.method === method && r.path === path).length,
    calls: () => requests.map((r) => `${r.method} ${r.path}`),
  };
}
