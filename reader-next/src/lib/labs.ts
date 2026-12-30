/**
 * Labs: features that are built but not yet on for everyone (follow me, recording, the social surface, the Labs skin, the
 * Library Assistant's findings in the sidebar, the YouTube player above an asset). Off unless switched on, two ways:
 *  - PUBLIC_LABS on the server: the deployment's default, a comma-separated list of lab names ("follow_me,recording") — a cauldron or
 *    a local dev server turns its labs on here.
 *  - Remote config (Django admin, /admin/remote_config/remoteconfigentry/): a bool entry `feature.reader.labs.<name>`, active, overrides
 *    the deployment's default either way — on for staging or production without a deploy, or off at once (the kill switch).
 *  - This browser's own opt-in: a lab a browser opted in to (today only `social`, by opening a /social link:
 *    src/features/shell/social-optin.ts) is on for it even where the deployment's default is off. Remote config's false still wins.
 *  - A default of the place itself (today only `asset_video`, on the reader's test hosts: features/assets/media-protocol.ts). Remote
 *    config's false still wins.
 * Pure, so it can be tested; useLab (src/features/reader-state/labs.ts) reads it in components.
 */
export const LABS = ["follow_me", "recording", "social", "labs_skin", "findings", "linked_panels", "asset_video"] as const;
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

/** Is this lab on? A remote-config bool wins (false is the kill switch, even for a browser that opted in); otherwise this browser's
 * opt-in, otherwise the deployment's default or the caller's own (`onHere`). */
export function labEnabled(
  name: LabName,
  remote: Record<string, unknown> | undefined,
  deploymentDefault: readonly string[] | undefined,
  optedIn?: readonly LabName[],
  onHere?: boolean,
): boolean {
  const v = remote?.[labKey(name)];
  if (typeof v === "boolean") return v;
  return !!onHere || !!optedIn?.includes(name) || !!deploymentDefault?.includes(name);
}
