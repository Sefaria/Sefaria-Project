// The top of an endpoint page in the editor: the title and description edited in place (the overlay, DECISIONS Q7),
// and what docs/openAPI.json defines (method, path, parameters, responses) shown read-only, so editors see the page
// they are writing for. The extra Markdown is edited in the canvas below.
import { useEffect, useId, useState } from 'react';
import type { EditorPage, EndpointOverlay, OperationSpec, RevisionContent } from '../../contracts';
import { loadOperationSpec } from '../../reference/spec/load';
import { emptyOverlay } from './overlay';
import styles from './EndpointHeader.module.css';

/** Where the build writes an operation's spec file (devportal/views/reference.py SPEC_FILE_URL). */
const specFileUrl = (operationId: string) => `/static/bundles/devportal/spec/${operationId}.json`;

export interface EndpointHeaderProps {
  page: EditorPage;
  content: RevisionContent;
  onChange(content: RevisionContent): void;
}

function ApiDefinition({ operationId }: { operationId: string }) {
  const [spec, setSpec] = useState<OperationSpec | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let cancelled = false;
    loadOperationSpec(specFileUrl(operationId))
      .then((s) => {
        if (!cancelled) setSpec(s);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [operationId]);
  if (failed) return null;
  if (spec === null) return <p className={styles.muted}>Loading what the API definition says…</p>;
  const bodyFields = Object.values(spec.requestBody?.content ?? {})[0]?.schema?.properties;
  return (
    <>
      {spec.parameters.length > 0 && (
        <div>
          <h3 className={styles.cardHeading}>Parameters</h3>
          <ul className={styles.params}>
            {spec.parameters.map((p) => (
              <li key={`${p.in}:${p.name}`}>
                <code>{p.name}</code> <span className={styles.muted}>{p.in}</span>
                {p.required && <span className={styles.required}>required</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {bodyFields && Object.keys(bodyFields).length > 0 && (
        <div>
          <h3 className={styles.cardHeading}>Body fields</h3>
          <ul className={styles.params}>
            {Object.keys(bodyFields).map((name) => (
              <li key={name}>
                <code>{name}</code>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <h3 className={styles.cardHeading}>Responses</h3>
        <p className={styles.muted}>{spec.responses.map((r) => r.status).join(', ')}</p>
      </div>
    </>
  );
}

export function EndpointHeader({ page, content, onChange }: EndpointHeaderProps) {
  const ids = { title: useId(), description: useId(), hint: useId() };
  const overlay = emptyOverlay(content);
  const spec = page.spec;
  const set = (patch: Partial<EndpointOverlay>) => onChange({ ...content, endpoint: { ...overlay, ...patch } });
  return (
    <header className={styles.header}>
      <label className={styles.visuallyHidden} htmlFor={ids.title}>
        Title
      </label>
      <input
        id={ids.title}
        className={`dp-docs-header__title ${styles.title}`}
        value={overlay.titleOverride ?? ''}
        placeholder={spec?.title ?? content.title}
        onChange={(e) => set({ titleOverride: e.target.value || null })}
      />
      {spec && (
        <p className={styles.route}>
          <span className={`${styles.method} ${styles[`method${spec.method.toUpperCase()}`] ?? ''}`}>
            {spec.method.toUpperCase()}
          </span>
          <code>{spec.path}</code>
          {spec.deprecated && <span className={styles.deprecated}>Deprecated</span>}
        </p>
      )}
      <div className={styles.field}>
        <label htmlFor={ids.description}>Description</label>
        <textarea
          id={ids.description}
          className={styles.description}
          rows={4}
          value={overlay.descriptionOverrideMd ?? ''}
          placeholder={spec?.description ?? ''}
          aria-describedby={ids.hint}
          onChange={(e) => set({ descriptionOverrideMd: e.target.value || null })}
        />
        <p id={ids.hint} className={styles.muted}>
          {overlay.descriptionOverrideMd
            ? 'Your text replaces the description from the API definition. '
            : 'Shown: the description from the API definition. Type to replace it on this page. '}
          {overlay.descriptionOverrideMd && (
            <button type="button" className={styles.reset} onClick={() => set({ descriptionOverrideMd: null })}>
              Use the API definition’s description again
            </button>
          )}
        </p>
      </div>
      {page.page.operationId && (
        <section className={styles.card} aria-label="From the API definition">
          <p className={styles.cardTitle}>
            From the API definition <span className={styles.muted}>(read-only: developers change it in the code)</span>
          </p>
          <ApiDefinition key={page.page.operationId} operationId={page.page.operationId} />
        </section>
      )}
      <h2 className={styles.notesHeading}>Extra notes</h2>
      <p className={styles.muted}>Optional. Shown on the page after the description, before the parameters.</p>
    </header>
  );
}
