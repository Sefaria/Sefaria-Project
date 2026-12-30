/**
 * The developer settings API (powered_by/developer_views.py). Every write answers with the account's whole developer state, so the page
 * renders straight from the answer. Neither the state nor a key's value goes through TanStack Query: this app keeps its query cache on
 * disk, and a key must never be stored there.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { deleteRequest, postJson, sameOrigin, type PostResult } from "~/lib/auth/http";

export const DEVELOPER_API_URL = "/api/developer/";
export const MAX_DESCRIPTION_LENGTH = 150;
/** The confirmation page sets this, so a settings tab in the same browser checks at once rather than at its next poll. */
export const CONFIRMATION_SIGNAL_KEY = "sefariaDeveloperEmailConfirmed";

export type TechnicalLevel = "" | "very" | "somewhat" | "not";

export interface DeveloperProfile {
  developerName: string;
  description: string;
  additionalEmail: string;
  technicalLevel: TechnicalLevel;
  termsAccepted: boolean;
  developerNews: boolean;
}

/** A key as listed: its first characters only. The value comes from `revealKey`, or with the answer that created the key. */
export interface DeveloperKey {
  id: string;
  label: string;
  prefix: string;
  created: string | null;
  restrictToWebsite: boolean;
}

/** The Powered by form's own answers, kept on the project. */
export interface PoweredByAnswers {
  showName: boolean;
  currentRole: string;
  technicalLevel?: TechnicalLevel;
  categories: string[];
  sourceCode: string;
  tools: string[];
  otherTech: string;
  inspiration: string;
  monthlyUsers: string;
  anythingElse: string;
  addedLogo: boolean;
  addedDonateLink: boolean;
}

export interface ProjectFields {
  name: string;
  purpose: string | null;
  description: string;
  organization: string;
  websiteUrl: string;
  aiAssisted: boolean;
  visibility: "private" | "public";
}
export type ProjectBody = Partial<ProjectFields> & { poweredBy?: PoweredByAnswers };

export interface DeveloperProject extends Partial<ProjectFields> {
  id: string;
  name: string;
  keys: DeveloperKey[];
  poweredBy?: Partial<PoweredByAnswers> | null;
}

export interface DeveloperState {
  developerEnabled: boolean;
  ssoConnected: boolean;
  emailVerified: boolean;
  confirmationSentAt: string | null;
  profile: DeveloperProfile | null;
  projects: DeveloperProject[];
  maxKeysPerProject?: number;
  maxProjects?: number;
}
export type ProjectCreated = DeveloperState & { projectId: string };
/** The one state answer that carries a key's value: the new key's, so its owner can copy it without a second request. */
export type KeyCreated = DeveloperState & { keyId: string; keyValue?: string };

export const emptyState = (): DeveloperState => ({
  developerEnabled: false,
  ssoConnected: false,
  emailVerified: false,
  confirmationSentAt: null,
  profile: null,
  projects: [],
  maxKeysPerProject: 5,
});

/** A refused or failed request: the server's English message (possibly empty) and the status (0 when no answer came). */
export class DeveloperApiError extends Error {
  constructor(message: string, readonly status: number, /** The answer wasn't the API's JSON. */ readonly notJson: boolean) {
    super(message);
    this.name = "DeveloperApiError";
  }
}

const answer = <T>(res: PostResult): T => {
  if (res.ok) return res.data as T;
  const error = res.data.error;
  // the API's own refusals always carry `error`; without one it was a page (Django's CSRF failure, staff-only mode's 404)
  throw new DeveloperApiError(typeof error === "string" ? error : "", res.status, !res.networkError && error === undefined);
};

const post = async <T>(path: string, body?: unknown): Promise<T> => answer<T>(await postJson(DEVELOPER_API_URL + path, body));
const remove = async <T>(path: string): Promise<T> => answer<T>(await deleteRequest(DEVELOPER_API_URL + path));

/**
 * Did the request fail because the visitor is no longer logged in? The API's own 401, or a 403 or 404 page that isn't the API's JSON
 * (Django's CSRF failure after a logout or login elsewhere, and staff-only mode's 404).
 */
export const sessionGone = (err: unknown): boolean =>
  err instanceof DeveloperApiError && (err.status === 401 || ((err.status === 403 || err.status === 404) && err.notJson));

export async function readState(): Promise<DeveloperState> {
  const res = await fetch(sameOrigin(`${DEVELOPER_API_URL}state`), { credentials: "same-origin", cache: "no-store" }).catch(() => null);
  if (!res) throw new DeveloperApiError("", 0, false);
  const data = (await res.json().catch(() => null)) as Record<string, unknown> | null;
  return answer<DeveloperState>({ ok: res.ok && data !== null, status: res.status, data: data ?? {}, networkError: false });
}

export const enableDeveloper = () => post<DeveloperState>("enable");
export const saveProfile = (profile: DeveloperProfile) => post<DeveloperState>("profile", { profile });
export const sendConfirmation = () => post<DeveloperState>("confirmation");
/** From an expired emailed link, with no login: a new link for that link's account. */
export const requestNewLink = (key: string) => post<Record<string, unknown>>("confirmation/new-link", { key });
export const createProject = (project: ProjectBody) => post<ProjectCreated>("projects", { project });
export const updateProject = (projectId: string, project: ProjectBody) => post<DeveloperState>(`projects/${projectId}`, { project });
export const deleteProject = (projectId: string) => remove<DeveloperState>(`projects/${projectId}`);
export const createKey = (projectId: string, label: string) => post<KeyCreated>(`projects/${projectId}/keys`, { label });
export const setKeyRestriction = (keyId: string, restrictToWebsite: boolean) => post<DeveloperState>(`keys/${keyId}`, { restrictToWebsite });
/** The one request that returns an existing key's value: when its owner clicks Show or Copy. */
export const revealKey = async (keyId: string): Promise<string> => (await post<{ value: string }>(`keys/${keyId}/value`)).value;
export const deleteKey = (keyId: string) => remove<DeveloperState>(`keys/${keyId}`);

/** Developer settings need a verified email: Google or Apple sign-in verifies it, and so does the emailed confirmation link. */
export const accountVerified = (state: DeveloperState): boolean => !!state.ssoConnected || !!state.emailVerified;

/** Room for one more project: under the limit and with a confirmed email. */
export const canAddProject = (state: DeveloperState): boolean => state.projects.length < (state.maxProjects || 10) && accountVerified(state);

/** An update that only sets the website, with the project's other details as they are. */
export const withWebsite = (project: DeveloperProject, websiteUrl: string): ProjectBody => ({
  name: project.name,
  description: project.description,
  organization: project.organization || "",
  websiteUrl,
  aiAssisted: !!project.aiAssisted,
  visibility: project.visibility || "private",
});

/** A confirmation link works for 3 days (the server's EMAIL_CONFIRMATION_EXPIRE_DAYS). */
export const CONFIRMATION_LINK_MS = 3 * 24 * 60 * 60 * 1000;
export const linkLive = (sentAt: string | null | undefined): boolean => !!sentAt && Date.now() - new Date(sentAt).getTime() < CONFIRMATION_LINK_MS;
