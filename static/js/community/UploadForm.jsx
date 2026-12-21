import React from 'react';
import ReactTags from 'react-tag-autocomplete';
import Sefaria from '../sefaria/sefaria';
import { InterfaceText } from '../Misc';
import { LICENSE_OPTIONS } from '../communityBooksApi';

const UploadForm = ({
  values,
  setters,
  topicHandlers,
  fileInputRef,
  onFileChange,
  validationErrors,
  uploading,
  error,
  onSubmit,
}) => {
  const selectedLicense = LICENSE_OPTIONS.find((opt) => opt.value === values.license);
  const hasFile = !!values.file;

  return (
    <>
      <h1>
        <InterfaceText text={{ en: 'Upload Your Book', he: 'העלאת ספר' }} />
      </h1>

      {error && (
        <div className="errorBanner" role="alert">
          {error}{' '}
          <a href="/contact">
            <InterfaceText text={{ en: 'Contact Us', he: 'צרו קשר' }} />
          </a>
        </div>
      )}

      <form className="uploadForm" onSubmit={onSubmit} noValidate>
        {/* Book title (English) */}
        <div className={`formField${validationErrors.titleEn ? ' hasError' : ''}`}>
          <label htmlFor="titleEn">
            <InterfaceText text={{ en: 'Book Title (English)', he: 'כותרת הספר (אנגלית)' }} />
            {' *'}
          </label>
          <input
            id="titleEn"
            type="text"
            value={values.titleEn}
            onChange={(e) => setters.setTitleEn(e.target.value)}
            placeholder="Enter English title"
            aria-describedby={validationErrors.titleEn ? 'titleEn-error' : undefined}
            aria-invalid={!!validationErrors.titleEn}
          />
          {validationErrors.titleEn && (
            <span id="titleEn-error" className="fieldError" role="alert">
              {validationErrors.titleEn}
            </span>
          )}
        </div>

        {/* Book title (Hebrew) */}
        <div className={`formField${validationErrors.titleHe ? ' hasError' : ''}`}>
          <label htmlFor="titleHe">
            <InterfaceText text={{ en: 'Book Title (Hebrew)', he: 'כותרת הספר (עברית)' }} />
            {' *'}
          </label>
          <input
            id="titleHe"
            type="text"
            value={values.titleHe}
            onChange={(e) => setters.setTitleHe(e.target.value)}
            placeholder="הכנס כותרת עברית"
            dir="rtl"
            aria-describedby={validationErrors.titleHe ? 'titleHe-error' : undefined}
            aria-invalid={!!validationErrors.titleHe}
          />
          {validationErrors.titleHe && (
            <span id="titleHe-error" className="fieldError" role="alert">
              {validationErrors.titleHe}
            </span>
          )}
        </div>

        {/* Structure type */}
        <fieldset className="formField">
          <legend>
            <InterfaceText text={{ en: 'Structure Type', he: 'סוג המבנה' }} />
          </legend>
          <div className="radioGroup">
            <label>
              <input
                type="radio"
                name="structureType"
                value="depth1"
                checked={values.structureType === 'depth1'}
                onChange={() => setters.setStructureType('depth1')}
              />
              <InterfaceText text={{ en: 'Chapters only', he: 'פרקים בלבד' }} />
            </label>
            <label>
              <input
                type="radio"
                name="structureType"
                value="depth2"
                checked={values.structureType === 'depth2'}
                onChange={() => setters.setStructureType('depth2')}
              />
              <InterfaceText text={{ en: 'Chapters + Sections', he: 'פרקים וסעיפים' }} />
            </label>
          </div>
        </fieldset>

        {/* Language of text */}
        <div className="formField">
          <label htmlFor="language">
            <InterfaceText text={{ en: 'Language of Text', he: 'שפת הטקסט' }} />
          </label>
          <select id="language" value={values.language} onChange={(e) => setters.setLanguage(e.target.value)}>
            <option value="en">English</option>
            <option value="he">Hebrew / עברית</option>
            <option value="other">Other</option>
          </select>
        </div>

        {/* Description (English) */}
        <div className="formField">
          <label htmlFor="descEn">
            <InterfaceText text={{ en: 'Description (English)', he: 'תיאור (אנגלית)' }} />
          </label>
          <textarea
            id="descEn"
            value={values.descEn}
            onChange={(e) => setters.setDescEn(e.target.value)}
            placeholder="Briefly describe your book in English…"
          />
        </div>

        {/* Description (Hebrew) */}
        <div className="formField">
          <label htmlFor="descHe">
            <InterfaceText text={{ en: 'Description (Hebrew)', he: 'תיאור (עברית)' }} />
          </label>
          <textarea
            id="descHe"
            value={values.descHe}
            onChange={(e) => setters.setDescHe(e.target.value)}
            placeholder="תאר את הספר בקצרה בעברית…"
            dir="rtl"
          />
        </div>

        {/* Topics */}
        <div className="formField" role="group" aria-labelledby="topics-label" style={{ position: 'relative' }}>
          <span id="topics-label">
            <InterfaceText text={{ en: 'Topics', he: 'נושאים' }} />
          </span>
          <ReactTags
            allowNew={false}
            tags={values.topics}
            suggestions={topicHandlers.topicSuggestions}
            onDelete={topicHandlers.onTopicDelete}
            onAddition={topicHandlers.onTopicAddition}
            onValidate={topicHandlers.onTopicValidate}
            onInput={topicHandlers.updateTopicSuggestions}
            placeholderText={values.topics.length === 0 ? Sefaria._('Search for a topic…') : Sefaria._('Add another…')}
            delimiters={['Enter', ',']}
            minQueryLength={2}
          />
          <p className="topicsHint">
            <InterfaceText
              text={{ en: 'Type to search Sefaria topics (e.g. "Torah", "Prayer")', he: 'הקלד/י לחיפוש נושאים' }}
            />
          </p>
        </div>

        {/* File upload */}
        <div className={`formField${validationErrors.file ? ' hasError' : ''}`}>
          <label>
            <InterfaceText text={{ en: 'Book File (.docx)', he: 'קובץ הספר (.docx)' }} />
            {' *'}
          </label>
          <div
            className={`fileUpload${hasFile ? ' hasFile' : ''}`}
            onClick={() => fileInputRef.current && fileInputRef.current.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') fileInputRef.current && fileInputRef.current.click();
            }}
            aria-describedby={validationErrors.file ? 'file-error' : undefined}
            aria-invalid={!!validationErrors.file}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              style={{ display: 'none' }}
              onChange={onFileChange}
            />
            {hasFile ? (
              <span className="fileName">
                {values.file.name}{' '}
                <span className="fileSize">({(values.file.size / (1024 * 1024)).toFixed(2)} MB)</span>
              </span>
            ) : (
              <>
                <div className="uploadIcon">📄</div>
                <div className="uploadPrompt">
                  <InterfaceText text={{ en: 'Click to select a .docx file', he: 'לחץ לבחירת קובץ .docx' }} />
                </div>
                <div className="uploadHint">
                  <InterfaceText text={{ en: 'Maximum file size: 10 MB', he: 'גודל מרבי: 10 MB' }} />
                </div>
              </>
            )}
          </div>
          {validationErrors.file && (
            <span id="file-error" className="fieldError" role="alert">
              {validationErrors.file}
            </span>
          )}
        </div>

        {/* License */}
        <div className={`formField${validationErrors.license ? ' hasError' : ''}`}>
          <label htmlFor="license">
            <InterfaceText text={{ en: 'License', he: 'רישיון' }} />
            {' *'}
          </label>
          <select
            id="license"
            className="licenseSelect"
            value={values.license}
            onChange={(e) => setters.setLicense(e.target.value)}
          >
            {LICENSE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          {selectedLicense && <p className="licenseDescription">{selectedLicense.description}</p>}
          {validationErrors.license && <span className="fieldError">{validationErrors.license}</span>}
        </div>

        {/* Formatting guide checkbox */}
        <div className="checkboxField">
          <input
            id="guideChecked"
            type="checkbox"
            checked={values.guideChecked}
            onChange={(e) => setters.setGuideChecked(e.target.checked)}
            aria-describedby={validationErrors.guide ? 'guide-error' : undefined}
            aria-invalid={!!validationErrors.guide}
          />
          <label htmlFor="guideChecked">
            <InterfaceText
              text={{
                en: (
                  <>
                    I have read the{' '}
                    <a href="/community-upload-guide" target="_blank" rel="noopener noreferrer">
                      formatting guide
                    </a>{' '}
                    and my document follows the required format.
                  </>
                ),
                he: (
                  <>
                    קראתי את{' '}
                    <a href="/community-upload-guide" target="_blank" rel="noopener noreferrer">
                      מדריך העיצוב
                    </a>{' '}
                    והמסמך שלי עומד בדרישות.
                  </>
                ),
              }}
            />
          </label>
        </div>
        {validationErrors.guide && (
          <span id="guide-error" className="fieldError validationError" role="alert">
            {validationErrors.guide}
          </span>
        )}

        {/* TOS checkbox */}
        <div className="checkboxField">
          <input
            id="tosChecked"
            type="checkbox"
            checked={values.tosChecked}
            onChange={(e) => setters.setTosChecked(e.target.checked)}
            aria-describedby={validationErrors.tos ? 'tos-error' : undefined}
            aria-invalid={!!validationErrors.tos}
          />
          <label htmlFor="tosChecked">
            <InterfaceText
              text={{
                en: 'I agree to the Sefaria Terms of Service and confirm that I have the right to publish this content.',
                he: 'אני מסכים לתנאי השימוש של ספריא ומאשר שיש לי זכות לפרסם תוכן זה.',
              }}
            />
          </label>
        </div>
        {validationErrors.tos && (
          <span id="tos-error" className="fieldError validationError" role="alert">
            {validationErrors.tos}
          </span>
        )}

        {/* Submit */}
        <button type="submit" className="submitButton" disabled={uploading}>
          {uploading ? (
            <InterfaceText text={{ en: 'Uploading…', he: 'מעלה…' }} />
          ) : (
            <InterfaceText text={{ en: 'Upload & Preview', he: 'העלאה ותצוגה מקדימה' }} />
          )}
        </button>
      </form>
    </>
  );
};

export default UploadForm;
