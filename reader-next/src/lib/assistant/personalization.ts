/**
 * The Library Assistant's own service for what it knows about a reader: their profile and their instructions
 * (`POST <api>/v2/personalization/settings`). It is another origin: the reader is named by the signed token in the body, exactly as the
 * widget sends it, with no cookie and no extra header (its CORS list refuses one).
 *
 * @feature AI-003 Chatbot user token and props
 */
export type ProfileAuthor = "la" | "you_la" | "you";
export interface PersonalizationState {
  profile: { enabled: boolean; text?: string | null; updatedAt?: string | null; updatedBy?: ProfileAuthor | null };
  instructions: { enabled: boolean; text?: string | null; updatedAt?: string | null };
  edit?: { status?: string } | null;
}
export type PersonalizationReply = PersonalizationState | { edit: { status: "refused" } };
export type PersonalizationAction = "get" | "toggle" | "set_instructions" | "clear_profile" | "edit_profile";

/** A failed call: the HTTP status (0: no answer) and the parsed error reply, if any. */
export class PersonalizationError extends Error {
  constructor(
    readonly status: number,
    readonly body: { error?: unknown; max?: unknown } | null = null,
  ) {
    super(`Library Assistant settings call failed (${status})`);
    this.name = "PersonalizationError";
  }
}

export async function callPersonalization(
  base: string,
  token: string,
  action: PersonalizationAction,
  body: Record<string, unknown> = {},
  { timeoutMs, keepalive }: { timeoutMs: number; keepalive?: boolean },
): Promise<unknown> {
  // aborted by hand rather than with AbortSignal.timeout, so the answer's body is under the same limit and tests can move the clock
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    let res: Response;
    try {
      res = await fetch(`${base.replace(/\/+$/, "")}/v2/personalization/settings`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        // the token and the action come last, so no field of `body` can replace them
        body: JSON.stringify({ ...body, userId: token, action }),
        signal: controller.signal,
        ...(keepalive ? { keepalive: true } : {}),
      });
    } catch {
      throw new PersonalizationError(0);
    }
    const data = (await res.json().catch(() => {
      if (controller.signal.aborted) throw new PersonalizationError(0);
      return null;
    })) as unknown;
    if (!res.ok) throw new PersonalizationError(res.status, data as PersonalizationError["body"]);
    return data;
  } finally {
    clearTimeout(timer);
  }
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;
/** Whether an answer is a whole state: everything the page reads must be there. */
export const isState = (r: unknown): r is PersonalizationState => isObject(r) && isObject(r.instructions) && isObject(r.profile);
export const isRefusedEdit = (r: unknown): boolean => isObject(r) && isObject(r.edit) && r.edit.status === "refused";

export interface ProfileSection {
  heading: string | null;
  body: string;
}

/** The profile is markdown-like: "# Heading" lines with paragraphs under them. Shown as plain text, never as HTML. */
export function parseSections(text: string | null | undefined): ProfileSection[] {
  const sections: { heading: string | null; body: string[] }[] = [];
  for (const line of (text ?? "").split("\n")) {
    const heading = /^\s*#{1,6}\s+(.*\S)\s*$/.exec(line);
    if (heading) sections.push({ heading: heading[1]!, body: [] });
    else if (line.trim() || sections.length) {
      if (!sections.length) sections.push({ heading: null, body: [] });
      sections.at(-1)!.body.push(line.trimEnd());
    }
  }
  return sections.map((s) => ({ heading: s.heading, body: s.body.join("\n").replace(/\n{3,}/g, "\n\n").trim() }));
}

/** Sections are matched by heading and by how often it has appeared so far, so a repeated heading does not collide. */
function sectionKeys(sections: ProfileSection[]): string[] {
  const seen = new Map<string | null, number>();
  return sections.map((s) => {
    const n = seen.get(s.heading) ?? 0;
    seen.set(s.heading, n + 1);
    return `${s.heading === null ? "" : `#${s.heading}`}@${n}`;
  });
}

/** The first section of the new profile that is new or whose text changed; null when none is. */
export function changedSectionIndex(before: string | null | undefined, after: string | null | undefined): number | null {
  const prev = parseSections(before);
  const prevKeys = sectionKeys(prev);
  const old = new Map(prev.map((s, i) => [prevKeys[i]!, s.body]));
  const next = parseSections(after);
  const nextKeys = sectionKeys(next);
  const hit = next.findIndex((s, i) => old.get(nextKeys[i]!) !== s.body);
  return hit === -1 ? null : hit;
}
