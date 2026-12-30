// Apart from the page's component, so that the route (part of every page's first load) does not bring the page with it.

/** The page's head (templates/static/updates.html, the same in both interface languages but for the title's translation). */
export const UPDATES_HEAD = {
  english: { title: "New Additions to the Sefaria Library", description: "See texts, translations and connections that have been recently added to Sefaria." },
  hebrew: { title: "חידושים בארון הספרים של ספריא", description: "See texts, translations and connections that have been recently added to Sefaria." },
} as const;
