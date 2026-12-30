/**
 * The Powered by form's questions and how its answers are kept on the project.
 *
 * @feature ACC-020 Developer settings: publishing to Powered by Sefaria
 */
import type { DeveloperProject, PoweredByAnswers } from "~/lib/settings/developer/api";
import { parseWebsite } from "~/lib/settings/developer/website";
import type { StringKey } from "~/lib/settings/strings";

/** `id` is what's stored (powered_by.developer.PUBLISH_CATEGORIES). */
export const CATEGORIES: { id: string; key: StringKey }[] = [
  { id: "learning", key: "developer.publish_form.category.option_01" },
  { id: "ai", key: "developer.publish_form.category.option_02" },
  { id: "visualization", key: "developer.publish_form.category.option_03" },
  { id: "community", key: "developer.publish_form.category.option_04" },
  { id: "extensions", key: "developer.publish_form.category.option_05" },
  { id: "other", key: "developer.publish_form.category.option_06" },
];

/** Each links to its repo or its developer portal page. `value` keeps the live form's wording for the intake. */
export const TOOLS: { value: string; key: StringKey; url?: string }[] = [
  { value: "Sefaria API", key: "developer.publish_form.sefaria_tools.option_01", url: "https://developers.sefaria.org/reference" },
  { value: "Sefaria MCP", key: "developer.publish_form.sefaria_tools.option_02", url: "https://developers.sefaria.org/docs/the-sefaria-mcp" },
  { value: "Sefaria-Export", key: "developer.publish_form.sefaria_tools.option_03", url: "https://github.com/Sefaria/Sefaria-Export" },
  { value: "Sefaria-Project code", key: "developer.publish_form.sefaria_tools.option_04", url: "https://github.com/Sefaria/Sefaria-Project" },
  { value: "Sefaria ai-chatbot code", key: "developer.publish_form.sefaria_tools.option_05", url: "https://github.com/Sefaria/ai-chatbot" },
  { value: "Sefaria Embedded code", key: "developer.publish_form.sefaria_tools.option_06", url: "https://github.com/Sefaria/Sefaria-Embedded" },
  { value: "Sefaria ML models on HuggingFace", key: "developer.publish_form.sefaria_tools.option_07", url: "https://huggingface.co/Sefaria" },
  { value: "Tutorials", key: "developer.publish_form.sefaria_tools.option_08", url: "https://developers.sefaria.org/reference/tutorials" },
  { value: "Documentation", key: "developer.publish_form.sefaria_tools.option_09", url: "https://developers.sefaria.org/docs/welcome" },
  { value: "Sefaria Patot", key: "developer.publish_form.sefaria_tools.option_10", url: "https://developers.sefaria.org/docs/patot" },
  { value: "Other", key: "developer.publish_form.sefaria_tools.option_11" },
];

export const MONTHLY_USERS: { value: string; key: StringKey }[] = [
  { value: "poc", key: "developer.publish_form.monthly_users.option_01" },
  { value: "10", key: "developer.publish_form.monthly_users.option_02" },
  { value: "100", key: "developer.publish_form.monthly_users.option_03" },
  { value: "1000", key: "developer.publish_form.monthly_users.option_04" },
  { value: "other", key: "developer.publish_form.monthly_users.option_05" },
];

export interface PublishAnswers {
  showName: boolean;
  currentRole: string;
  builtWithAi: "" | "yes" | "no";
  categories: string[];
  sourceUrl: string;
  tools: string[];
  otherTech: string;
  inspired: string;
  users: string;
  /** The number typed for "Other". */
  usersOther: string;
  anythingElse: string;
  logo: boolean;
  donateLink: boolean;
}

/** Monthly users is stored as the option's value, or for Other as the number typed ("other" if none was). */
function usersFromStored(stored: string | undefined): Pick<PublishAnswers, "users" | "usersOther"> {
  if (!stored) return { users: "", usersOther: "" };
  if (stored === "other" || !MONTHLY_USERS.some((o) => o.value === stored)) return { users: "other", usersOther: stored === "other" ? "" : stored };
  return { users: stored, usersOther: "" };
}

/**
 * A project's saved answers, as the form's starting values. A saved "no" to built with AI can't be told from never answered except by the
 * project having been submitted (it then has a category).
 */
export function savedAnswers(project: DeveloperProject | null): PublishAnswers {
  const pb = project?.poweredBy ?? {};
  const categories = (pb.categories ?? []).filter((c) => CATEGORIES.some((o) => o.id === c));
  return {
    showName: !!pb.showName,
    currentRole: pb.currentRole ?? "",
    builtWithAi: project?.aiAssisted ? "yes" : categories.length ? "no" : "",
    categories,
    sourceUrl: pb.sourceCode ?? "",
    tools: (pb.tools ?? []).filter((t) => TOOLS.some((o) => o.value === t)),
    otherTech: pb.otherTech ?? "",
    inspired: pb.inspiration ?? "",
    ...usersFromStored(pb.monthlyUsers),
    anythingElse: pb.anythingElse ?? "",
    logo: !!pb.addedLogo,
    donateLink: !!pb.addedDonateLink,
  };
}

export const answersToStore = (a: PublishAnswers, technicalLevel: PoweredByAnswers["technicalLevel"]): PoweredByAnswers => ({
  showName: a.showName,
  currentRole: a.currentRole.trim(),
  technicalLevel,
  categories: a.categories,
  sourceCode: parseWebsite(a.sourceUrl).url,
  tools: a.tools,
  otherTech: a.otherTech.trim(),
  inspiration: a.inspired.trim(),
  monthlyUsers: a.users === "other" ? a.usersOther.trim() || "other" : a.users,
  anythingElse: a.anythingElse.trim(),
  addedLogo: a.logo,
  addedDonateLink: a.donateLink,
});
