/** The settings pages' addresses and titles, without their words (strings.tsx), which load only with the page itself. */
export type SettingsTab = "account" | "library-assistant" | "developer";

export const SETTINGS_HREF: Record<SettingsTab, string> = {
  account: "/settings/account",
  "library-assistant": "/settings/library-assistant",
  developer: "/settings/developer",
};

export const projectHref = (id: string) => `${SETTINGS_HREF.developer}/projects/${encodeURIComponent(id)}`;

/** Which settings page an address is, or null: the pages of one settings visit, which stay mounted while the reader moves among them. */
export function settingsPageOf(pathname: string): { tab: SettingsTab; projectId: string | null } | null {
  const m = /^\/settings\/(?:(account|library-assistant|developer)|developer\/projects\/([^/]+))\/?$/.exec(pathname);
  if (!m) return null;
  if (m[1]) return { tab: m[1] as SettingsTab, projectId: null };
  try {
    return { tab: "developer", projectId: decodeURIComponent(m[2]!) };
  } catch {
    return null; // not a well-formed escape: no project has such an id
  }
}

/** The tab titles, as sefaria.org's (get_page_title(<title>, module=library)), and the pages' descriptions. */
export const SETTINGS_HEAD: Record<SettingsTab, { english: string; hebrew: string; description: string }> = {
  account: {
    english: "Account Settings | Sefaria Library",
    hebrew: "הגדרות חשבון | ספריית ספריא",
    description: "Manage your Sefaria account settings.",
  },
  "library-assistant": {
    english: "Library Assistant Settings | Sefaria Library",
    hebrew: "הגדרות עוזר הספרייה | ספריית ספריא",
    description: "Choose how the Library Assistant answers you.",
  },
  developer: {
    english: "Developer Settings | Sefaria Library",
    hebrew: "הגדרות מפתחים | ספריית ספריא",
    description: "Register your projects and manage keys for the Sefaria API.",
  },
};

export const settingsHead = (tab: SettingsTab) => ({
  meta: [{ title: SETTINGS_HEAD[tab].english }, { name: "description", content: SETTINGS_HEAD[tab].description }],
});
