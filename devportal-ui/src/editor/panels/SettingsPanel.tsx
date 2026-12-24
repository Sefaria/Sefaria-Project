// Page settings (PLAN §2.11): page type, visibility, subtitle, SEO metadata, next pages, link URL and new-tab flag,
// and the slug. Everything but the slug is part of the draft; the slug is changed at once (a 301 is left behind).
import { useId, useState } from 'react';
import type { EditorPage, NextPageRef, RevisionContent } from '../../contracts';
import styles from './Panels.module.css';

export interface SettingsPanelProps {
  page: EditorPage;
  content: RevisionContent;
  onChange(content: RevisionContent): void;
  onSlug(slug: string): Promise<void>;
}

function TextField(props: {
  label: string;
  value: string;
  onChange(value: string): void;
  multiline?: boolean;
  hint?: string;
  placeholder?: string;
}) {
  const id = useId();
  const hintId = useId();
  return (
    <div className={styles.field}>
      <label htmlFor={id}>{props.label}</label>
      {props.multiline ? (
        <textarea
          id={id}
          rows={3}
          value={props.value}
          placeholder={props.placeholder}
          aria-describedby={props.hint ? hintId : undefined}
          onChange={(e) => props.onChange(e.target.value)}
        />
      ) : (
        <input
          id={id}
          type="text"
          value={props.value}
          placeholder={props.placeholder}
          aria-describedby={props.hint ? hintId : undefined}
          onChange={(e) => props.onChange(e.target.value)}
        />
      )}
      {props.hint && (
        <span id={hintId} className={styles.hint}>
          {props.hint}
        </span>
      )}
    </div>
  );
}

function Check(props: { label: string; checked: boolean; onChange(value: boolean): void; hint?: string }) {
  const hintId = useId();
  return (
    <div className={styles.check}>
      <label>
        <input
          type="checkbox"
          checked={props.checked}
          aria-describedby={props.hint ? hintId : undefined}
          onChange={(e) => props.onChange(e.target.checked)}
        />
        <span>{props.label}</span>
      </label>
      {props.hint && (
        <span id={hintId} className={styles.hint}>
          {props.hint}
        </span>
      )}
    </div>
  );
}

const PAGE_TYPES: Record<string, string> = {
  category: 'Category',
  page: 'Page',
  link: 'Link',
  tag_group: 'Tag group',
  endpoint: 'API endpoint',
  api_config: 'API reference stub',
};

export function SettingsPanel({ page, content, onChange, onSlug }: SettingsPanelProps) {
  const [slug, setSlug] = useState(page.page.slug ?? '');
  const [slugStatus, setSlugStatus] = useState('');
  const set = (patch: Partial<RevisionContent>) => onChange({ ...content, ...patch });
  const isCategory = page.page.kind === 'category';
  const slugId = useId();
  const slugHintId = useId();
  const prefix = page.page.path ? page.page.path.slice(0, page.page.path.lastIndexOf('/') + 1) : '/';

  async function saveSlug() {
    setSlugStatus('Saving…');
    try {
      await onSlug(slug);
      setSlugStatus('Saved. The old address now redirects here.');
    } catch (error) {
      setSlugStatus(error instanceof Error ? error.message : 'Could not change the address.');
    }
  }

  const nextPages = content.next.pages;
  const setNext = (pages: NextPageRef[]) => set({ next: { ...content.next, pages } });

  return (
    <section className={styles.panel} aria-labelledby="dp-settings-title">
      <h2 id="dp-settings-title">Page settings</h2>
      <p className={styles.meta}>
        Type: <strong>{PAGE_TYPES[page.page.kind] ?? page.page.kind}</strong>
        {page.page.path && page.page.publishedRevision !== null && (
          <>
            {' · '}
            <a href={page.page.path} target="_blank" rel="noreferrer">
              View the live page
            </a>
          </>
        )}
      </p>
      <Check
        label="Hide this page"
        hint="It won't appear in the sidebar, search or llms.txt. Anyone with the link can still open it."
        checked={content.hidden}
        onChange={(hidden) => set({ hidden })}
      />
      {!isCategory && (
        <Check
          label="Mark as outdated (deprecated)"
          hint="The sidebar and the page show it as deprecated."
          checked={content.deprecated}
          onChange={(deprecated) => set({ deprecated })}
        />
      )}
      {page.page.kind === 'link' && (
        <>
          <TextField
            label="Link address"
            value={content.linkUrl ?? ''}
            placeholder="https://…"
            onChange={(linkUrl) => set({ linkUrl: linkUrl || null })}
            hint="Where the sidebar entry goes: a web address (https://…), an email (mailto:…) or a page here (/docs/…)."
          />
          <Check
            label="Open in a new tab"
            checked={content.linkNewTab}
            onChange={(linkNewTab) => set({ linkNewTab })}
          />
        </>
      )}
      {page.page.slug !== null && page.page.kind !== 'endpoint' && (
        <div className={styles.field}>
          <label htmlFor={slugId}>Page address</label>
          <div className={styles.address}>
            <span className={styles.addressPrefix} aria-hidden="true">
              {prefix}
            </span>
            <input
              id={slugId}
              type="text"
              value={slug}
              aria-describedby={slugHintId}
              onChange={(e) => setSlug(e.target.value)}
            />
          </div>
          <div className={styles.inline}>
            <button
              type="button"
              className={styles.button}
              onClick={saveSlug}
              disabled={!slug || slug === page.page.slug}
            >
              Change address
            </button>
          </div>
          <span id={slugHintId} className={styles.hint}>
            Takes effect at once. The old address keeps working: it sends visitors here.
          </span>
          <span className={styles.hint} role="status">
            {slugStatus}
          </span>
        </div>
      )}
      {!isCategory && page.page.kind !== 'link' && (
        <details className={styles.group}>
          <summary>Search engines (optional)</summary>
          <p className={styles.hint}>
            How the page shows in Google and when shared. Leave empty to use the page title and subtitle.
          </p>
          <TextField
            label="Title in search results"
            value={content.metadata.title}
            placeholder={content.title}
            onChange={(title) => set({ metadata: { ...content.metadata, title } })}
          />
          <TextField
            label="Description in search results"
            value={content.metadata.description}
            placeholder={content.excerpt}
            multiline
            onChange={(description) => set({ metadata: { ...content.metadata, description } })}
          />
          <Check
            label="Hide from search engines (noindex)"
            checked={content.metadata.robots === 'noindex'}
            onChange={(noindex) => set({ metadata: { ...content.metadata, robots: noindex ? 'noindex' : 'index' } })}
          />
        </details>
      )}
      {!isCategory && page.page.kind !== 'link' && (
        <details
          className={styles.group}
          open={nextPages.length > 0 || content.next.description !== '' ? true : undefined}
        >
          <summary>“Next” links at the end (optional)</summary>
          <p className={styles.hint}>
            Suggest pages to read next. Each one needs the other page&apos;s address (the part after /docs/).
          </p>
          <TextField
            label="Intro text"
            value={content.next.description}
            onChange={(description) => set({ next: { ...content.next, description } })}
          />
          <ul className={styles.nextList}>
            {nextPages.map((ref, index) => (
              <li key={index}>
                <TextField
                  label={`Page ${index + 1} address`}
                  value={ref.slug}
                  onChange={(value) => setNext(nextPages.map((r, i) => (i === index ? { ...r, slug: value } : r)))}
                />
                <TextField
                  label={`Page ${index + 1} title`}
                  value={ref.title}
                  onChange={(value) => setNext(nextPages.map((r, i) => (i === index ? { ...r, title: value } : r)))}
                />
                <button
                  type="button"
                  className={styles.linkButton}
                  onClick={() => setNext(nextPages.filter((_, i) => i !== index))}
                >
                  Remove page {index + 1}
                </button>
              </li>
            ))}
          </ul>
          <button
            type="button"
            className={styles.button}
            onClick={() => setNext([...nextPages, { type: 'basic', slug: '', title: '' }])}
          >
            Add a next page
          </button>
        </details>
      )}
    </section>
  );
}
