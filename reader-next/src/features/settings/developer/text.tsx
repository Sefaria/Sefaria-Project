/**
 * The Developer tab's words and small text helpers: a string as an element, an error in the reader's language, which way typed text reads.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { langCode, useInterfaceLang } from "~/lib/i18n/interface-lang";
import { errorText, type FieldErrorKey } from "~/lib/settings/developer/errors";
import { bi, type StringKey, type StringParams } from "~/lib/settings/strings";
import { AuthText } from "~/ui/AuthText/AuthText";
import styles from "./developer.module.css";

/** A settings string by its key, in the interface language. */
export function T({ k, params }: { k: StringKey; params?: StringParams }) {
  return <>{bi(k, params)[langCode(useInterfaceLang())]}</>;
}

/** The name and email the account itself carries, which the developer profile shows locked. */
export interface DeveloperAccount {
  email: string;
  fullName: string;
  imageUrl?: string;
}
const AccountContext = createContext<DeveloperAccount>({ email: "", fullName: "" });
export const AccountProvider = AccountContext.Provider;
export const useAccount = () => useContext(AccountContext);

/** What to say about a failed request (src/lib/settings/developer/errors.ts), in the reader's language. */
export function useErrorMessage(): (err: unknown, fallback?: StringKey) => string {
  const lang = langCode(useInterfaceLang());
  return (err, fallback) => errorText(err, lang, fallback);
}

const isAuthKey = (error: FieldErrorKey): error is "auth.required_field" | "auth.invalid_email" => error.startsWith("auth.");
export const FieldErrorText = ({ error }: { error: FieldErrorKey }) => (isAuthKey(error) ? <AuthText k={error} /> : <T k={error} />);

/**
 * Text in one script reads in that script's direction; mixed or empty text follows the interface. Every free-text field uses this
 * rather than dir="auto"; email and URL fields stay left to right.
 */
export function useTextDir(): (text: string | null | undefined) => "ltr" | "rtl" {
  const hebrew = useInterfaceLang() === "hebrew";
  return (text) => {
    const hasHe = /[\u0590-\u05FF]/.test(text ?? "");
    const hasLatin = /[A-Za-z]/.test(text ?? "");
    if (hasHe === hasLatin) return hebrew ? "rtl" : "ltr";
    return hasHe ? "rtl" : "ltr";
  };
}

/** Counted and capped by code point, as the server does, so an emoji counts as 1. */
export const textLength = (text: string | null | undefined): number => [...(text || "")].length;
export const clampText = (text: string, max: number): string => (textLength(text) > max ? [...text].slice(0, max).join("") : text);

export function useDate(): (iso: string | null) => string {
  const locale = useInterfaceLang() === "hebrew" ? "he-IL" : "en-GB";
  return (iso) => {
    const date = iso ? new Date(iso) : null;
    if (!date) return "";
    return Number.isNaN(date.getTime()) ? iso! : date.toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" });
  };
}

/**
 * A status line that stays in the page, so screen readers announce what is put in it; a live region added together with its text may
 * not be read. Saying the same thing twice still announces it.
 */
export function useAnnounce(): [line: ReactNode, say: (text: string) => void] {
  const [message, setMessage] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const say = useCallback((text: string) => {
    setMessage("");
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setMessage(text), 100);
  }, []);
  return [<p className={styles.srOnly} role="status" key="announce">{message}</p>, say];
}

/** Counts down a second at a time, for "Resend in 60s". */
export function useCountdown(): [seconds: number, start: (seconds: number) => void] {
  const [wait, setWait] = useState(0);
  useEffect(() => {
    if (!wait) return;
    const t = setTimeout(() => setWait((w) => Math.max(0, w - 1)), 1000);
    return () => clearTimeout(t);
  }, [wait]);
  return [wait, setWait];
}

/** " (opens in a new tab)", for screen readers only. */
export const OpensInNewTab = () => <span className={styles.srOnly}> <T k="developer.common.opens_in_new_tab.aria" /></span>;

/** Does the reader ask for less motion? */
export const reducedMotion = (): boolean => typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
export const scrollToCenter = (el: Element) => el.scrollIntoView?.({ block: "center", behavior: reducedMotion() ? "auto" : "smooth" });
