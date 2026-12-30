/**
 * The developer profile as the forms hold it ("About you", and the publish form's copy of it).
 *
 * @feature ACC-018 Developer settings: setting up
 */
import type { DeveloperProfile, TechnicalLevel } from "~/lib/settings/developer/api";
import type { StringKey } from "~/lib/settings/strings";

/** The form's "What best describes you?" is stored as technicalLevel. */
export type PersonFields = Omit<DeveloperProfile, "technicalLevel"> & { role: TechnicalLevel };

/** "Tell us about yourself": 250 characters (the server allows up to 300). */
export const ABOUT_MAX = 250;
/** Names, organization and current role stop at the server's limit. */
export const TEXT_MAX = 255;
export const EMAIL_PATTERN = /^\S+@\S+\.\S+$/;

export const ROLES: { value: Exclude<TechnicalLevel, "">; key: StringKey }[] = [
  { value: "very", key: "developer.about_you.role.option_01" },
  { value: "somewhat", key: "developer.about_you.role.option_02" },
  { value: "not", key: "developer.about_you.role.option_03" },
];

export const personFields = (profile: DeveloperProfile | null | undefined): PersonFields => {
  const { technicalLevel, ...rest } = profile ?? ({} as Partial<DeveloperProfile>);
  return { developerName: "", description: "", additionalEmail: "", termsAccepted: false, developerNews: false, ...rest, role: technicalLevel || "" };
};

/** The profile as saved. Continuing accepts the terms, and the account's own name wins over a typed one. */
export const cleanProfile = ({ role, ...fields }: PersonFields, accountName: string): DeveloperProfile => ({
  ...fields,
  termsAccepted: true,
  technicalLevel: role,
  developerName: accountName || fields.developerName.trim(),
  description: fields.description.trim(),
  additionalEmail: fields.additionalEmail.trim(),
});
