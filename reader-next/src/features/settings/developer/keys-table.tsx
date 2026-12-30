/**
 * A project's keys: names, the start of each key, and copy, show, restrict and delete.
 *
 * Key values live only in this component's memory, fetched one key at a time on Show or Copy. Hiding a key forgets its value, and Copy
 * keeps nothing. A key just made arrives with its value.
 *
 * @feature ACC-019 Developer settings: projects and API keys
 */
import { useEffect, useRef, useState } from "react";
import { developerAnalytics } from "~/lib/settings/developer/analytics";
import { revealKey, setKeyRestriction, type DeveloperKey, type DeveloperProject } from "~/lib/settings/developer/api";
import { websiteHost } from "~/lib/settings/developer/website";
import { SlotText, useStrings } from "~/lib/settings/strings";
import { copyFetched, copyText } from "./clipboard";
import { ToggleSwitch } from "./fields";
import { CopyCheckIcon, CopyIcon, TrashIcon } from "./icons";
import { OutLink } from "./step";
import { scrollToCenter, T, useDate } from "./text";
import { InfoTip, useIsPhone } from "./tips";
import type { Run } from "./use-developer-state";
import styles from "./developer.module.css";

/** The table's column heads, repeated over each project's keys; fixed widths keep the columns lined up. */
export function KeyColumns({ id }: { id: string }) {
  const str = useStrings();
  const isPhone = useIsPhone(); // phones hide the head row visually only, so its ? stays out of the tab order there
  return (
    <>
      <colgroup>
        <col className={styles.cName} />
        <col className={styles.cKey} />
        <col className={styles.cDate} />
        <col className={styles.cLimit} />
        <col className={styles.cEnd} />
      </colgroup>
      <thead>
        <tr>
          <th scope="col"><T k="developer.home.keys_table.name.label" /></th>
          <th scope="col"><T k="developer.home.keys_table.key.label" /></th>
          <th scope="col"><T k="developer.home.keys_table.created.label" /></th>
          <th scope="col">
            <span className={styles.thTip}>
              <InfoTip lead={<T k="developer.home.keys_table.restrict.label" />} fieldId={`devEWebsiteOnly-${id}`} icon="help" above wide interactive={!isPhone} label={str("developer.home.keys_table.restrict_tooltip.aria")}>
                <SlotText
                  id="developer.home.keys_table.restrict_tooltip.body"
                  slots={{
                    on: <strong><T k="developer.home.keys_table.restrict_tooltip.on.emphasis" /></strong>,
                    learn_more_link: <OutLink url={str("developer.common.site_security_learn_more.url")}><T k="developer.home.keys_table.restrict_tooltip.learn_more_link" /></OutLink>,
                  }}
                />
              </InfoTip>
            </span>
          </th>
          <th scope="col"><span className={styles.srOnly}><T k="developer.home.keys_table.actions.aria" /></span></th>
        </tr>
      </thead>
    </>
  );
}

/** One line, ending in "…"; when it is cut off, hovering it or tabbing into its row shows the whole name. Phones wrap it instead (CSS). */
function KeyName({ name }: { name: string }) {
  const textRef = useRef<HTMLSpanElement>(null);
  const [cut, setCut] = useState(false);
  const measure = () => {
    const el = textRef.current;
    if (el) setCut(el.scrollWidth > el.clientWidth + 1);
  };
  // measured up front and on resize, so the tip is ready when a keyboard user tabs into the row
  useEffect(() => {
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [name]);
  return (
    <span className={`${styles.tipWrap} ${styles.keyName}`} onMouseEnter={measure}>
      <span className={styles.keyNameText} ref={textRef} dir="auto">{name}</span>
      {cut ? <span className={`${styles.popover} ${styles.tip}`} aria-hidden="true" dir="auto">{name}</span> : null}
    </span>
  );
}

/** The copy button's check stays this long; a new copy starts it over. */
const COPIED_MS = 8000;

export interface KeyRowProps {
  apiKey: DeveloperKey;
  /** Without a website the switch stays off, and turning it on asks for one first. */
  host: string;
  run: Run;
  /** Made during this visit: scrolled to, and with its value when the answer carried it. */
  fresh?: { value: string | null };
  onDelete: () => void;
  onNeedSite: () => void;
}

function KeyRow({ apiKey, host, run, fresh, onDelete, onNeedSite }: KeyRowProps) {
  const str = useStrings();
  const date = useDate();
  const item = { itemType: "key", itemId: apiKey.id } as const;
  const names = { key_name: apiKey.label };
  const rowRef = useRef<HTMLTableRowElement>(null);
  const [value, setValue] = useState<string | null>(fresh?.value ?? null);
  const [shown, setShown] = useState(false);
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const isFresh = !!fresh;
  useEffect(() => {
    if (!isFresh) return;
    // after the page's own scroll to the top when the home opens, which runs later in the same commit
    const t = setTimeout(() => { if (rowRef.current) scrollToCenter(rowRef.current); }, 0);
    return () => clearTimeout(t);
  }, [isFresh]);

  const fetchValue = () => run(revealKey(apiKey.id), { quiet: true });
  const show = async () => {
    try {
      setValue(value ?? (await fetchValue()));
      setShown(true);
    } catch {
      /* the key just stays hidden */
    }
  };
  const toggle = () => {
    if (shown) {
      setShown(false);
      setValue(null);
      return;
    }
    developerAnalytics.clicked("show_key", item);
    void show();
  };
  const copy = async () => {
    developerAnalytics.clicked("copy_key", item);
    // a key already here is copied inside the tap (needed on plain http); otherwise it is fetched first
    let ok: boolean;
    try {
      ok = await (value ? copyText(value) : copyFetched(fetchValue()));
    } catch {
      return; // the key couldn't be fetched, so there is nothing to show either
    }
    if (!ok) {
      if (!shown) void show(); // the browser refused: show the key, so it can be copied by hand
      return;
    }
    setCopied(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopied(false), COPIED_MS);
  };
  const restrict = (on: boolean) => {
    if (!host) {
      developerAnalytics.clicked("limit_key", { elementType: "switch", ...item });
      onNeedSite();
      return;
    }
    run(developerAnalytics.track(setKeyRestriction(apiKey.id, on), on ? "key_restricted" : "key_unrestricted", item)).catch(() => {}); // the notice says why
  };

  const visible = shown && value ? value : null;
  return (
    <tr ref={rowRef} className={styles.keyRowT} data-fresh-key={isFresh ? "" : undefined}>
      <td data-l={str("developer.home.keys_table.name.label")}>
        <KeyName name={apiKey.label} />
        {/* narrow desktop tables fold the Created column into this caption */}
        <span className={styles.keyDateSub} aria-hidden="true"><T k="developer.home.keys_table.created.label" /> <span className={styles.nowrap}>{date(apiKey.created)}</span></span>
      </td>
      <td data-l={str("developer.home.keys_table.key.label")}>
        <span className={`${styles.keyCell} ${visible ? styles.isShown : ""}`}>
          {/* the class and the attribute keep a shown key out of session recordings */}
          <code className={`${styles.keyText} nls_protected`} dir="ltr" data-hj-suppress="">{visible ?? `${apiKey.prefix}••••`}</code>
          {/* the label names the action and changes with the state, so there is no aria-pressed */}
          <button type="button" className={styles.ico} data-agent-action="show-key" aria-label={str(shown ? "developer.home.key.hide.aria" : "developer.home.key.show.aria", names)} onClick={toggle}>
            <span className={`${styles.eye} ${shown ? styles.isOff : ""}`} aria-hidden="true" />
          </button>
          <button type="button" className={`${styles.ico} ${copied ? styles.isCopied : ""}`} data-agent-action="copy-key" aria-label={str("developer.home.key.copy.aria", names)} onClick={copy}>
            {copied ? <CopyCheckIcon /> : <CopyIcon />}
          </button>
          <span className={styles.srOnly} aria-live="polite">{copied ? <T k="developer.home.key.copied.aria" /> : null}</span>
        </span>
      </td>
      <td data-l={str("developer.home.keys_table.created.label")}>{date(apiKey.created)}</td>
      <td data-l={str("developer.home.keys_table.restrict.label")}>
        <span className={styles.tog}>
          <span className={styles.srOnly} id={`devERes-${apiKey.id}-label`}><T k="developer.home.key.restrict.aria" params={names} /></span>
          <ToggleSwitch id={`devERes-${apiKey.id}`} checked={!!host && apiKey.restrictToWebsite} onChange={restrict} />
        </span>
        {/* phone cards have no column head, so its Learn more sits here (hidden at desktop widths) */}
        <OutLink className={styles.limitLearn} url={str("developer.common.site_security_learn_more.url")}><T k="developer.home.key.restrict_learn_more.link" /></OutLink>
      </td>
      <td className={styles.end}>
        <button
          type="button"
          className={`${styles.ico} ${styles.icoDanger}`}
          data-agent-action="delete-key"
          aria-label={str("developer.home.key.delete.aria", names)}
          aria-haspopup="dialog"
          onClick={() => {
            developerAnalytics.clicked("delete_key", item);
            onDelete();
          }}
        >
          <TrashIcon />
        </button>
      </td>
    </tr>
  );
}

/** A key made during this visit. Its value is held in memory only. */
export interface FreshKey {
  id: string;
  value: string | null;
}

export interface KeysTableProps {
  project: DeveloperProject;
  run: Run;
  freshKey: FreshKey | null;
  onDeleteKey: (key: DeveloperKey) => void;
  onNeedSite: (key: DeveloperKey) => void;
}

export function KeysTable({ project, run, freshKey, onDeleteKey, onNeedSite }: KeysTableProps) {
  const host = websiteHost(project.websiteUrl);
  return (
    <div className={styles.board}>
      <table className={styles.table} aria-labelledby={`devEProj-${project.id}`}>
        <KeyColumns id={project.id} />
        <tbody>
          {project.keys.map((k) => (
            <KeyRow key={k.id} apiKey={k} host={host} run={run} fresh={k.id === freshKey?.id ? freshKey : undefined} onDelete={() => onDeleteKey(k)} onNeedSite={() => onNeedSite(k)} />
          ))}
        </tbody>
      </table>
    </div>
  );
}
