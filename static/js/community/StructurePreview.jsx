import React from 'react';
import { InterfaceText } from '../Misc';

const StructurePreview = ({ preview, error, confirming, onConfirm, onBack }) => (
  <>
    <h1>
      <InterfaceText text={{ en: 'Upload Preview', he: 'תצוגה מקדימה של העלאה' }} />
    </h1>

    {error && (
      <div className="errorBanner" role="alert">
        {error}{' '}
        <a href="/contact">
          <InterfaceText text={{ en: 'Contact Us', he: 'צרו קשר' }} />
        </a>
      </div>
    )}

    <div className="structurePreview">
      <h3>
        <InterfaceText text={{ en: 'Detected Structure', he: 'מבנה שזוהה' }} />
      </h3>
      <ul className="chapterList">
        {preview.chapters.map((ch, i) => (
          <li key={i} className="chapterItem">
            <span className="chapterTitle">{ch.title}</span>
            <span className="chapterMeta">
              <span>
                {ch.sectionCount} <InterfaceText text={{ en: 'sections', he: 'קטעים' }} />
              </span>
              <span>
                {ch.wordCount.toLocaleString()} <InterfaceText text={{ en: 'words', he: 'מילים' }} />
              </span>
            </span>
          </li>
        ))}
      </ul>
      <p style={{ marginTop: '12px', fontSize: '13px', color: '#555' }}>
        <InterfaceText text={{ en: 'Total words:', he: 'סך מילים:' }} />{' '}
        <strong>{preview.totalWordCount.toLocaleString()}</strong>
      </p>
    </div>

    <div style={{ marginTop: '20px', display: 'flex', gap: '12px' }}>
      <button className="submitButton" onClick={onConfirm} disabled={confirming}>
        {confirming ? (
          <InterfaceText text={{ en: 'Submitting…', he: 'שולח…' }} />
        ) : (
          <InterfaceText text={{ en: 'Confirm Submission', he: 'אישור הגשה' }} />
        )}
      </button>
      <button className="submitButton" style={{ background: '#888' }} onClick={onBack} disabled={confirming}>
        <InterfaceText text={{ en: 'Back to Form', he: 'חזרה לטופס' }} />
      </button>
    </div>
  </>
);

export default StructurePreview;
