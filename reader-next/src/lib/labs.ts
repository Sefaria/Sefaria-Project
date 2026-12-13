/**
 * Labs: features that are built but not yet on for everyone (follow me, recording, the social surface, the Labs skin, the
 * Library Assistant's findings in the sidebar). Off unless switched on, two ways:
 *  - PUBLIC_LABS on the server: the deployment's default, a comma-separated list of lab names ("follow_me,recording") — a cauldron or
 *    a local dev server turns its labs on here.
 *  - Remote config (Django admin, /admin/remote_config/remoteconfigentry/): a bool entry `feature.reader.labs.<name>`, active, overrides
 *    the deployment's default either way — on for staging or production without a deploy, or off at once (the kill switch).
 *  - This browser's own opt-in: a lab a browser opted in to (today only `social`, by opening a /social link:
 *    src/features/shell/social-optin.ts) is on for it even where the deployment's default is off. Remote config's false still wins.
 *  - Being signed in: the labs in SIGNED_IN_LABS (today `social`) are on for every signed-in reader, with no opt-in, audience or
 *    staff check. Remote config's false still wins (the kill switch).
 * Pure, so it can be tested; useLab (src/features/reader-state/labs.ts) reads it in components.
 */
export const LABS = ["follow_me", "recording", "social", "labs_skin", "findings", "linked_panels"] as const;
export type LabName = (typeof LABS)[number];

/** The remote-config key that switches a lab: "feature.reader.labs.follow_me". */
export const labKey = (name: LabName) => `feature.reader.labs.${name}`;

/** PUBLIC_LABS → the known lab names it lists (unknown names and blanks are dropped). */
export function parseLabs(raw: string | undefined): LabName[] {
  const names = (raw ?? "").split(",").map((s) => s.trim());
  return LABS.filter((l) => names.includes(l));
}

/** The query-cache key holding the labs this browser opted in to (set by the root route from the cookies; read by useLab). */
export const LAB_OPTINS_KEY = ["lab-optins"] as const;

/** Labs that are on for every signed-in reader (unless remote config switches them off). */
export const SIGNED_IN_LABS: readonly LabName[] = ["social"];

/** The labs a reader counts as opted in to: this browser's own opt-ins, plus SIGNED_IN_LABS while someone is signed in. */
export function effectiveOptIns(optedIn: readonly LabName[] | undefined, signedIn: boolean): readonly LabName[] {
  const own = optedIn ?? [];
  if (!signedIn) return own;
  return [...own, ...SIGNED_IN_LABS.filter((l) => !own.includes(l))];
}

/** Is this lab on? A remote-config bool wins (false is the kill switch, even for a browser that opted in); otherwise this browser's
 * opt-in, otherwise the deployment's default. */
export function labEnabled(
  name: LabName,
  remote: Record<string, unknown> | undefined,
  deploymentDefault: readonly string[] | undefined,
  optedIn?: readonly LabName[],
): boolean {
  const v = remote?.[labKey(name)];
  if (typeof v === "boolean") return v;
  return !!optedIn?.includes(name) || !!deploymentDefault?.includes(name);
}
