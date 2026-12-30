import { useEffect, useRef, useState, type ReactNode } from "react";
import { clearReaderCookie, reloadWithoutFollow } from "~/features/shell/reader-choice";
import { clearSocialCookie } from "~/features/shell/social-optin";
import { clearFollowCookie } from "~/features/reader-state/follow/params";
import { uaEvent } from "~/lib/analytics/core";
import { useInterfaceLang } from "~/lib/i18n/interface-lang";
import { SETTINGS_UPDATED_EVENT } from "~/lib/integration/legacy-events";
import { changeEmail, disconnectGoogleDrive, profileSettings, saveProfileSettings, type AccountChoices, type SaveOutcome } from "~/lib/settings/account";
import type { AccountSettings } from "~/lib/settings/state";
import { useStrings } from "~/lib/settings/strings";
import { Button } from "~/ui/Button/Button";
import { InterfaceText } from "~/ui/InterfaceText/InterfaceText";
import { LangText } from "~/ui/LangText/LangText";
import { SegmentedControl } from "~/ui/SegmentedControl/SegmentedControl";
import { TextField } from "~/ui/TextField/TextField";
import styles from "./AccountTab.module.css";

interface Bi {
  en: string;
  he: string;
}

function useBi(): (b: Bi) => string {
  const he = useInterfaceLang() === "hebrew";
  return (b) => (he ? b.he : b.en);
}

/** One setting: its name and its choices. */
function ChoiceSection<T extends string>({ id, label, value, options, onChange, children }: { id: string; label: Bi; value: T; options: { value: T; label: ReactNode }[]; onChange: (value: T) => void; children?: ReactNode }) {
  const text = useBi();
  return (
    <div id={id} className={styles.section}>
      <div className={styles.label}><InterfaceText {...label} /></div>
      <SegmentedControl block label={text(label)} value={value} onValueChange={onChange} options={options} />
      {children}
    </div>
  );
}

const loginMethod = (providers: string[]): Bi => {
  const google = providers.includes("google");
  const apple = providers.includes("apple");
  if (google && apple) return { en: "Google & Apple Sign-In with", he: "התחברות דרך גוגל ואפל עם" };
  if (google) return { en: "Google Sign-In with", he: "התחברות דרך גוגל עם" };
  return { en: "Apple Sign-In with", he: "התחברות דרך אפל עם" };
};

const NO_FIELDS = { email: "", confirmEmail: "", confirmPassword: "" };

export interface AccountTabProps {
  account: AccountSettings;
  /** What was saved, for the rest of the page. */
  onSaved: (change: Partial<AccountSettings>) => void;
  onCancel: () => void;
  onSessionEnded: () => void;
  /** Whether something is chosen or typed that is not saved. */
  onUnsaved: (unsaved: boolean) => void;
}

/**
 * The account settings: chosen together and saved with Save, except the login email and the Google Drive connection, which have their
 * own buttons.
 *
 * @feature ACC-003 Account settings
 */
export function AccountTab({ account, onSaved, onCancel, onSessionEnded, onUnsaved }: AccountTabProps) {
  const t = useStrings();
  const lang = useInterfaceLang();
  const saveFailed = t("developer.errors.save_failed.error");
  // The language the site is in, which is what this switch changes. The profile may name another one, chosen on another device.
  const [saved, setSaved] = useState<AccountChoices>(() => ({
    emailNotifications: account.emailNotifications,
    interfaceLanguage: lang,
    // a stored "null" is no choice
    translationLanguage: account.translationLanguagePreference && account.translationLanguagePreference !== "null" ? account.translationLanguagePreference : "",
    readingHistory: account.readingHistory !== false,
    textualCustom: account.textualCustom,
    readerVersion: account.newReaderEnabled ? "next" : "classic",
  }));
  const [chosen, setChosen] = useState(saved);
  // the choices as they are now, for a save that ends after another choice was made
  const newest = useRef(saved);
  const choose = (change: Partial<AccountChoices>) => {
    newest.current = { ...newest.current, ...change };
    setChosen(newest.current);
    setSaveState((s) => (s.kind === "saving" ? s : { kind: "idle" }));
  };
  // the warning belongs to the moment the reader picks Off, not to a history that was already off
  const [warnHistory, setWarnHistory] = useState(false);
  const [saveState, setSaveState] = useState<{ kind: "idle" | "saving" | "ok" } | { kind: "error"; message: string }>({ kind: "idle" });

  const [editingEmail, setEditingEmail] = useState(false);
  const [emailFields, setEmailFields] = useState(NO_FIELDS);
  const [emailState, setEmailState] = useState<{ kind: "idle" | "saving" | "ok" } | { kind: "error"; message: string }>({ kind: "idle" });
  const [driveState, setDriveState] = useState<{ kind: "idle" | "saving" } | { kind: "error"; message: string }>({ kind: "idle" });

  const changed = (Object.keys(saved) as (keyof AccountChoices)[]).some((k) => saved[k] !== chosen[k]);
  const typed = editingEmail && Object.values(emailFields).some(Boolean);
  useEffect(() => onUnsaved(changed || typed), [changed, typed, onUnsaved]);

  /** The message of an answer that is not "done"; null when the reader is on the way to the login page. */
  const errorOf = (outcome: Exclude<SaveOutcome, { kind: "ok" }>): string | null => {
    if (outcome.kind === "refused") return outcome.message;
    if (outcome.kind === "failed") return saveFailed;
    onSessionEnded();
    return null;
  };

  // set at once (state lags a render), so a double click sends one save
  const saving = useRef(false);
  const save = async () => {
    if (saving.current) return;
    saving.current = true;
    setSaveState({ kind: "saving" });
    const languageChanged = account.torahSpecific && chosen.interfaceLanguage !== saved.interfaceLanguage;
    const readerChanged = account.readerChoiceAvailable && chosen.readerVersion !== saved.readerVersion;
    const settings = profileSettings(account, chosen, readerChanged);
    const outcome = await saveProfileSettings(settings);
    saving.current = false;
    if (outcome.kind !== "ok") {
      const message = errorOf(outcome);
      setSaveState(message === null ? { kind: "idle" } : { kind: "error", message });
      return;
    }
    setSaved(chosen);
    setSaveState({ kind: newest.current === chosen ? "ok" : "idle" });
    onSaved({
      emailNotifications: chosen.emailNotifications,
      ...(account.readerChoiceAvailable ? { newReaderEnabled: chosen.readerVersion === "next" } : {}),
      ...(account.torahSpecific
        ? { interfaceLanguage: chosen.interfaceLanguage, textualCustom: chosen.textualCustom, readingHistory: chosen.readingHistory, translationLanguagePreference: chosen.translationLanguage || null }
        : {}),
    });
    uaEvent("Settings", "Settings Save", chosen.emailNotifications);
    if (languageChanged) uaEvent("Settings", "interface language account settings", chosen.interfaceLanguage);
    if (readerChanged && chosen.readerVersion === "classic") {
      // Django has cleared its cookie; the ones that bring a reader here without having opted in go too, or the reload would come back
      clearReaderCookie();
      clearFollowCookie(document);
      clearSocialCookie(document);
    }
    if (languageChanged || readerChanged) {
      onUnsaved(typed); // the page is loading again: what was just saved is not at risk
      if (languageChanged) window.location.assign(`/interface/${chosen.interfaceLanguage}?next=${encodeURIComponent(window.location.pathname + window.location.search)}`);
      else reloadWithoutFollow();
      return;
    }
    const detail: Record<string, unknown> = {};
    if (account.torahSpecific) {
      const preference = chosen.translationLanguage || null;
      if (chosen.translationLanguage !== saved.translationLanguage) uaEvent("Reader", "Set Translation Language Preference", preference ?? undefined);
      detail.readingHistory = chosen.readingHistory;
      if (account.translationLanguages.length) detail.translationLanguagePreference = preference;
      // only when it changed: listeners fetch the calendars again for it
      if (chosen.textualCustom !== saved.textualCustom) Object.assign(detail, { textualCustom: chosen.textualCustom, diaspora: account.diaspora ? "1" : "0" });
    }
    document.dispatchEvent(new CustomEvent(SETTINGS_UPDATED_EVENT, { detail }));
  };

  const updateEmail = async () => {
    if (emailState.kind === "saving") return;
    setEmailState({ kind: "saving" });
    const outcome = await changeEmail(emailFields);
    if (outcome.kind !== "ok") {
      const message = errorOf(outcome);
      setEmailState(message === null ? { kind: "idle" } : { kind: "error", message });
      return;
    }
    onSaved({ email: emailFields.email });
    setEmailState({ kind: "ok" });
    setEmailFields(NO_FIELDS);
    setEditingEmail(false);
  };

  const disconnect = async () => {
    if (driveState.kind === "saving") return;
    setDriveState({ kind: "saving" });
    const outcome = await disconnectGoogleDrive();
    const message = outcome.kind === "ok" ? null : errorOf(outcome);
    if (outcome.kind === "ok") onSaved({ sheetsExport: { gauthEmail: null } });
    setDriveState(message === null ? { kind: "idle" } : { kind: "error", message });
  };

  const saveButton = <Button variant="primary" loading={saveState.kind === "saving"} onClick={() => void save()}><InterfaceText en="Save" he="שמירה" /></Button>;
  const cancelButton = <Button variant="tertiary" onClick={onCancel}><InterfaceText en="Cancel" he="ביטול" /></Button>;
  /** The outcome of Save, beside both Save buttons; only the first is announced. */
  const saveNote = (first: boolean) =>
    saveState.kind === "error" ? (
      <p className={styles.error} role={first ? "alert" : undefined}>{saveState.message}</p>
    ) : saveState.kind === "ok" ? (
      <p className={styles.done} role={first ? "status" : undefined}><InterfaceText en="Settings Saved" he="הגדרות נשמרו" /></p>
    ) : null;

  return (
    <div className={styles.account} data-account-settings="">
      <div className={styles.header}>
        <h1><InterfaceText en="Account Settings" he="הגדרות חשבון" /></h1>
        <div className={styles.headerButtons}>
          {cancelButton}
          {saveButton}
        </div>
      </div>
      {saveNote(true)}

      <ChoiceSection
        id="emailNotifications"
        label={{ en: "Notification Frequency (Maximum)", he: "תדירות שליחת הודעות (מקסימלית)" }}
        value={chosen.emailNotifications}
        onChange={(emailNotifications) => choose({ emailNotifications })}
        options={[
          { value: "daily", label: <InterfaceText en="Daily" he="יומית" /> },
          { value: "weekly", label: <InterfaceText en="Weekly" he="שבועית" /> },
          { value: "never", label: <InterfaceText en="Never" he="לעולם לא" /> },
        ]}
      />

      {account.torahSpecific ? (
        <>
          <ChoiceSection
            id="siteLanguage"
            label={{ en: "Site Language", he: "שפת ממשק" }}
            value={chosen.interfaceLanguage}
            onChange={(interfaceLanguage) => choose({ interfaceLanguage })}
            options={[
              { value: "english", label: <LangText lang="en">English</LangText> },
              { value: "hebrew", label: <LangText lang="he">עברית</LangText> },
            ]}
          />
          {account.translationLanguages.length ? (
            <ChoiceSection
              id="translationLanguagePreference"
              label={{ en: "Preferred Translation Language", he: "שפה מועדפת לתרגום" }}
              value={chosen.translationLanguage}
              onChange={(translationLanguage) => choose({ translationLanguage })}
              options={account.translationLanguages.map(({ code, name }) => ({ value: code, label: name }))}
            />
          ) : null}
          <ChoiceSection
            id="readingHistory"
            label={{ en: "Reading History", he: "היסטורית קריאה" }}
            value={chosen.readingHistory ? "true" : "false"}
            onChange={(value) => {
              choose({ readingHistory: value === "true" });
              setWarnHistory(value === "false");
            }}
            options={[
              { value: "true", label: <InterfaceText en="On" he="פעילה" /> },
              { value: "false", label: <InterfaceText en="Off" he="כבויה" /> },
            ]}
          >
            <p className={styles.warning} role="status">
              {warnHistory ? (
                <InterfaceText en="Turning this feature off will permanently delete your reading history." he="כיבוי אפשרות זו תמחק לצמיתות את היסטורית הקריאה שלך." />
              ) : null}
            </p>
          </ChoiceSection>
          <ChoiceSection
            id="textualCustom"
            label={{ en: "Preferred Custom (Weekly Haftarot)", he: "מנהג מועדף (להפטרות)" }}
            value={chosen.textualCustom}
            onChange={(textualCustom) => choose({ textualCustom })}
            options={[
              { value: "sephardi", label: <InterfaceText en="Sephardi" he="עדות המזרח" /> },
              { value: "ashkenazi", label: <InterfaceText en="Ashkenazi" he="אשכנז" /> },
            ]}
          />
        </>
      ) : null}

      {account.readerChoiceAvailable ? (
        <ChoiceSection
          id="newReaderSetting"
          label={{ en: "New Reader (beta)", he: "הקורא החדש (בטא)" }}
          value={chosen.readerVersion}
          onChange={(readerVersion) => choose({ readerVersion })}
          options={[
            { value: "next", label: <InterfaceText en="On" he="פעיל" /> },
            { value: "classic", label: <InterfaceText en="Off" he="כבוי" /> },
          ]}
        />
      ) : account.newReaderPaused ? (
        <div id="newReaderSetting" className={styles.section}>
          <div className={styles.label}><InterfaceText en="New Reader (beta)" he="הקורא החדש (בטא)" /></div>
          <p className={styles.info}>
            <InterfaceText en="The new reader is switched off for now; you are reading with the classic reader." he="הקורא החדש מושבת כרגע; אתם קוראים בקורא הקלאסי." />
          </p>
        </div>
      ) : null}

      <div id="username-change" className={styles.section}>
        <div className={styles.label}><InterfaceText en="Login Method" he="אמצעי התחברות" /></div>
        {account.socialProviders.length ? (
          <p className={styles.loginMethod}>
            <InterfaceText {...loginMethod(account.socialProviders)} /> <bdi><strong>{account.email}</strong></bdi>
          </p>
        ) : editingEmail ? (
          <form
            className={styles.form}
            onSubmit={(e) => {
              e.preventDefault();
              void updateEmail();
            }}
          >
            <TextField id="new-email" type="text" inputMode="email" inputDir="ltr" autoComplete="off" label={t("account_settings.new_email")} value={emailFields.email} onChange={(e) => setEmailFields((f) => ({ ...f, email: e.target.value }))} />
            <TextField id="confirm-new-email" type="text" inputMode="email" inputDir="ltr" autoComplete="off" label={t("account_settings.confirm_new_email")} value={emailFields.confirmEmail} onChange={(e) => setEmailFields((f) => ({ ...f, confirmEmail: e.target.value }))} />
            <TextField id="confirm-password" type="password" inputDir="ltr" autoComplete="new-password" label={t("account_settings.password")} value={emailFields.confirmPassword} onChange={(e) => setEmailFields((f) => ({ ...f, confirmPassword: e.target.value }))}
              revealLabel={lang === "hebrew" ? "הצגת הסיסמה" : undefined} hideLabel={lang === "hebrew" ? "הסתרת הסיסמה" : undefined} />
            <Button type="submit" variant="primary" block loading={emailState.kind === "saving"}><InterfaceText en="Update Email" he='עדכון כתובת דוא"ל' /></Button>
            {emailState.kind === "error" ? <p className={styles.error} role="alert">{emailState.message}</p> : null}
          </form>
        ) : (
          <div className={styles.form}>
            <p className={styles.value}><bdi>{account.email}</bdi></p>
            <Button
              variant="primary"
              block
              onClick={() => {
                setEmailState({ kind: "idle" });
                setEditingEmail(true);
              }}
            >
              <InterfaceText en="Change Email" he="שינוי כתובת דוא״ל" />
            </Button>
            {emailState.kind === "ok" ? <p className={styles.done} role="status"><InterfaceText en="Email was successfully changed!" he='כתובת הדוא"ל שונתה בהצלחה!' /></p> : null}
          </div>
        )}
      </div>

      <div id="gauth-email" className={styles.section}>
        {account.sheetsExport.gauthEmail ? (
          <>
            <div className={styles.label}><InterfaceText en="Sheets Export: Google Drive Connected" he="ייצוא דפי מקורות: גוגל דרייב מחובר" /></div>
            <div className={styles.form}>
              <p className={styles.value}><bdi>{account.sheetsExport.gauthEmail}</bdi></p>
              <Button variant="primary" block loading={driveState.kind === "saving"} onClick={() => void disconnect()}><InterfaceText en="Disconnect" he="ניתוק" /></Button>
              {driveState.kind === "error" ? <p className={styles.error} role="alert">{driveState.message}</p> : null}
            </div>
          </>
        ) : (
          <>
            <div className={styles.label}><InterfaceText en="Sheets Export: No Google Drive Connected" he="ייצוא דפי מקורות: גוגל דרייב אינו מחובר" /></div>
            <p className={styles.info}>
              <InterfaceText en="No Google Drive connected. You can link one the next time you export a sheet." he="גוגל דרייב אינו מחובר. ניתן לחבר אותו בפעם הבאה שתייצאו דף מקורות." />
            </p>
          </>
        )}
      </div>

      {saveNote(false)}
      <div className={styles.footer}>
        {saveButton}
        {cancelButton}
      </div>
    </div>
  );
}
