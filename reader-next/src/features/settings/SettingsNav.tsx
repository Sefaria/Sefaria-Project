import type { ReactNode } from "react";
import { SETTINGS_HREF, type SettingsTab } from "~/lib/settings/pages";
import { useStrings, type StringKey } from "~/lib/settings/strings";
import styles from "./SettingsPage.module.css";

const LABELS: Record<SettingsTab, { label: StringKey; short: StringKey }> = {
  account: { label: "developer.frame.account_tab.label", short: "developer.frame.account_tab.short_label" },
  "library-assistant": { label: "developer.frame.library_assistant_tab.label", short: "developer.frame.library_assistant_tab.short_label" },
  developer: { label: "developer.frame.developer_tab.label", short: "developer.frame.developer_tab.short_label" },
};

/** Lucide's circle-user-round and code-xml, and the assistant's own star. */
const ICONS: Record<SettingsTab, ReactNode> = {
  account: (
    <>
      <path d="M17.925 20.056a6 6 0 0 0-11.851.001" />
      <circle cx="12" cy="11" r="4" />
      <circle cx="12" cy="12" r="10" />
    </>
  ),
  "library-assistant": <path fill="currentColor" stroke="none" d="M12 0C12.6 6.6 17.4 11.4 24 12C17.4 12.6 12.6 17.4 12 24C11.4 17.4 6.6 12.6 0 12C6.6 11.4 11.4 6.6 12 0Z" />,
  developer: (
    <>
      <path d="m18 16 4-4-4-4" />
      <path d="m6 8-4 4 4 4" />
      <path d="m14.5 4-5 16" />
    </>
  ),
};

/** The list of settings tabs. Real links, so each can be opened in another browser tab; a plain click moves within the page. */
export function SettingsNav({ tabs, tab, onSelect }: { tabs: SettingsTab[]; tab: SettingsTab; onSelect: (tab: SettingsTab) => void }) {
  const t = useStrings();
  const title = t("developer.frame.settings_nav.aria");
  return (
    <nav className={styles.nav} aria-label={title}>
      <div className={styles.navTitle}>{title}</div>
      {tabs.map((id) => (
        <a
          key={id}
          href={SETTINGS_HREF[id]}
          aria-current={tab === id ? "page" : undefined}
          aria-label={t(LABELS[id].label)}
          data-agent-action={`open-${id}-settings`}
          onClick={(e) => {
            if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button) return;
            e.preventDefault();
            onSelect(id);
          }}
        >
          <svg className={styles.navIcon} viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
            {ICONS[id]}
          </svg>
          {/* phones show the short label */}
          <span className={styles.navLong}>{t(LABELS[id].label)}</span>
          <span className={styles.navShort}>{t(LABELS[id].short)}</span>
        </a>
      ))}
    </nav>
  );
}
