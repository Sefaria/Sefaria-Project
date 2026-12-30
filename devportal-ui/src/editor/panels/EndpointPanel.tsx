// An endpoint page's settings drawer (PLAN §2.7, §2.11; DECISIONS Q7): its name in the sidebar, and what
// docs/openAPI.json says about it, read-only. The title and description are edited in place on the page
// (EndpointHeader), the extra Markdown in the canvas.
import { useId } from 'react';
import type { EditorPage, RevisionContent } from '../../contracts';
import { emptyOverlay } from './overlay';
import styles from './Panels.module.css';

export interface EndpointPanelProps {
  page: EditorPage;
  content: RevisionContent;
  onChange(content: RevisionContent): void;
}

export function EndpointPanel({ page, content, onChange }: EndpointPanelProps) {
  const labelId = useId();
  const hintId = useId();
  const overlay = emptyOverlay(content);
  const spec = page.spec;
  return (
    <section className={styles.panel} aria-labelledby="dp-endpoint-title">
      <h2 id="dp-endpoint-title">API endpoint</h2>
      <div className={styles.field}>
        <label htmlFor={labelId}>Name in the sidebar</label>
        <input
          id={labelId}
          type="text"
          value={overlay.sidebarLabel ?? ''}
          placeholder={overlay.titleOverride ?? spec?.title ?? ''}
          aria-describedby={hintId}
          onChange={(e) => onChange({ ...content, endpoint: { ...overlay, sidebarLabel: e.target.value || null } })}
        />
        <span id={hintId} className={styles.hint}>
          Leave empty to use the page title. To move it, drag the page in the tree.
        </span>
      </div>
      <details className={styles.group}>
        <summary>From the API definition</summary>
        {spec ? (
          <dl className={styles.spec}>
            <dt>Method and path</dt>
            <dd>
              <code>
                {spec.method.toUpperCase()} {spec.path}
              </code>
            </dd>
            <dt>Title in the API definition</dt>
            <dd>{spec.title}</dd>
            <dt>Tags</dt>
            <dd>{spec.tags.join(', ') || '—'}</dd>
            <dt>Description in the API definition</dt>
            <dd className={styles.specDescription}>{spec.description || '—'}</dd>
            {spec.deprecated && (
              <>
                <dt>Status</dt>
                <dd>Deprecated in the API definition</dd>
              </>
            )}
          </dl>
        ) : (
          <p className={styles.hint}>This endpoint is not in the API definition (docs/openAPI.json) any more.</p>
        )}
        <p className={styles.hint}>
          Parameters, schemas and examples come from the API definition, which developers change in the code.
        </p>
      </details>
    </section>
  );
}
