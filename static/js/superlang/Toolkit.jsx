import React, { useEffect, useState } from 'react';
import { CONCEPT_IDS, setConcept, useConcept } from './store';
import { CONCEPTS } from './concepts';

// Floating switcher for the superlang POC: pick a concept, jump to the pages where it shows.
const OPEN_KEY = 'superlang.toolkitOpen';

const JUMPS = [
  { label: 'Library', href: '/texts' },
  { label: 'Book page', href: '/Genesis' },
  { label: 'Reader', href: '/Genesis.1?lang=bi' },
  { label: 'Translations', href: '/Genesis.1.1?lang=bi&with=Translations' },
];

const withConcept = (href, id) => href + (href.includes('?') ? '&' : '?') + 'superlang=' + id;

const Toolkit = () => {
  const concept = useConcept();
  const [open, setOpen] = useState(false);
  const [mounted, setMounted] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setMounted(true);
    try {
      setOpen(window.localStorage.getItem(OPEN_KEY) !== '0');
    } catch (e) {
      setOpen(true);
    }
  }, []);

  if (!mounted) {
    return null;
  }

  const toggle = () => {
    const next = !open;
    setOpen(next);
    try {
      window.localStorage.setItem(OPEN_KEY, next ? '1' : '0');
    } catch (e) {
      // ignore
    }
  };

  const copyLink = () => {
    const url = new URL(window.location.href);
    url.searchParams.set('superlang', concept);
    navigator.clipboard
      ?.writeText(url.toString())
      .then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => {});
  };

  const here = window.location.pathname + window.location.search;
  const active = CONCEPTS[concept];

  return (
    <aside className={`slToolkit ${open ? 'slToolkitOpen' : ''}`} aria-label="Superlang concept switcher" dir="ltr">
      <button type="button" className="slToolkitToggle" aria-expanded={open} onClick={toggle}>
        <span className="slToolkitMark" aria-hidden="true">
          A<span lang="he">א</span>
        </span>
        <span className="slToolkitToggleText">
          Superlang · <strong>{active.label}</strong>
        </span>
        <span className="slToolkitChevron" aria-hidden="true">
          {open ? '▾' : '▴'}
        </span>
      </button>
      {open && (
        <div className="slToolkitBody">
          <fieldset className="slToolkitConcepts">
            <legend>Concept</legend>
            {CONCEPT_IDS.map((id) => {
              const c = CONCEPTS[id];
              return (
                <label key={id} className={`slToolkitConcept ${concept === id ? 'slActive' : ''}`}>
                  <input
                    type="radio"
                    name="superlangConcept"
                    value={id}
                    checked={concept === id}
                    onChange={() => setConcept(id)}
                  />
                  <span className="slToolkitBadge">{c.label}</span>
                  <span className="slToolkitConceptText">
                    <span className="slToolkitName">{c.name}</span>
                    <span className="slToolkitBlurb">{c.blurb}</span>
                  </span>
                </label>
              );
            })}
          </fieldset>
          <div className="slToolkitRow">
            <span className="slToolkitRowLabel">Try it on</span>
            <span className="slToolkitLinks">
              {JUMPS.map((j) => (
                <a key={j.href} href={withConcept(j.href, concept)}>
                  {j.label}
                </a>
              ))}
            </span>
          </div>
          <div className="slToolkitRow">
            <span className="slToolkitRowLabel">Site</span>
            <span className="slToolkitLinks">
              <a href={`/interface/english?next=${encodeURIComponent(here)}`}>English</a>
              <a href={`/interface/hebrew?next=${encodeURIComponent(here)}`} lang="he">
                עברית
              </a>
            </span>
            <button type="button" className="slToolkitCopy" onClick={copyLink}>
              {copied ? 'Copied' : 'Copy link'}
            </button>
          </div>
        </div>
      )}
    </aside>
  );
};

export default Toolkit;
