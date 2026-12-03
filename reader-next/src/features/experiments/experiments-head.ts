/**
 * The Experiments page's title and description, apart from the page itself so the route's head does not pull the page's code into
 * the up-front bundle.
 *
 * @feature SHL-098 Reader experiments: the Experiments page, feedback and the exit prompt
 */
import { pageMeta, pageTitle } from "~/lib/library/page-head";

export const EXPERIMENTS_DESCRIPTION = {
  english: "Try features the Sefaria team is still building, tell us what works, and leave whenever you like.",
  hebrew: "נסו תכונות שצוות ספריא עדיין בונה, ספרו לנו מה עובד, וצאו מתי שתרצו.",
} as const;

export function experimentsHead(lang: "english" | "hebrew") {
  return { meta: pageMeta(pageTitle(lang === "hebrew" ? "ניסויים" : "Experiments", lang), EXPERIMENTS_DESCRIPTION[lang]) };
}
