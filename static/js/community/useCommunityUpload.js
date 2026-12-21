import { useState, useRef, useCallback } from 'react';
import Sefaria from '../sefaria/sefaria';
import { uploadCommunityBook, confirmCommunityBook, LICENSE_OPTIONS } from '../communityBooksApi';

const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024; // 10 MB

/**
 * Holds the whole upload state machine: form fields, validation, upload, preview and confirm.
 * The page renders `confirmed`, then `preview`, then the form, in that order of precedence.
 */
export function useCommunityUpload() {
  // Form state
  const [titleEn, setTitleEn] = useState('');
  const [titleHe, setTitleHe] = useState('');
  const [structureType, setStructureType] = useState('depth2');
  const [language, setLanguage] = useState('en');
  const [descEn, setDescEn] = useState('');
  const [descHe, setDescHe] = useState('');
  const [topics, setTopics] = useState([]);
  const [topicSuggestions, setTopicSuggestions] = useState([]);
  const [file, setFile] = useState(null);
  const [license, setLicense] = useState(LICENSE_OPTIONS[0].value);
  const [guideChecked, setGuideChecked] = useState(false);
  const [tosChecked, setTosChecked] = useState(false);

  // Flow state
  const [uploading, setUploading] = useState(false);
  const [preview, setPreview] = useState(null); // { chapters, totalWordCount, detectedDepth, uploadToken }
  const [confirming, setConfirming] = useState(false);
  const [confirmed, setConfirmed] = useState(null); // { index_title, url }
  const [error, setError] = useState('');
  const [validationErrors, setValidationErrors] = useState({});

  const fileInputRef = useRef(null);

  // Topic autocomplete handlers (mirrors PublishMenu pattern)
  const updateTopicSuggestions = useCallback((input) => {
    if (!input) return;
    Sefaria.getName(input, 5, ['Topic']).then((d) => {
      const suggestions = (d.completion_objects || []).map((obj, index) => ({
        id: index,
        name: obj.title,
        slug: obj.key,
      }));
      setTopicSuggestions(suggestions);
    });
  }, []);

  const onTopicDelete = (i) => {
    setTopics((prev) => {
      const next = prev.slice();
      next.splice(i, 1);
      return next;
    });
  };

  const onTopicAddition = (tag) => {
    setTopics((prev) => [...prev, tag]);
  };

  const onTopicValidate = (newTag) => {
    const isSuggestion = topicSuggestions.some((s) => s.slug === newTag.slug);
    const isNew = topics.every((t) => t.name !== newTag.name);
    return isNew && isSuggestion;
  };

  // File input handlers
  const validateAndSetFile = (chosen) => {
    const errs = { ...validationErrors };
    const ext = chosen.name.split('.').pop().toLowerCase();
    if (ext !== 'docx') {
      errs.file = 'Only .docx files are accepted.';
      setValidationErrors(errs);
      return;
    }
    if (chosen.size > MAX_FILE_SIZE_BYTES) {
      errs.file = 'File must be smaller than 10 MB.';
      setValidationErrors(errs);
      return;
    }
    delete errs.file;
    setValidationErrors(errs);
    setFile(chosen);
  };

  const handleFileChange = (e) => {
    const chosen = e.target.files && e.target.files[0];
    if (!chosen) return;
    validateAndSetFile(chosen);
  };

  // Client-side validation
  const validate = () => {
    const errs = {};
    if (!titleEn.trim()) errs.titleEn = 'English title is required.';
    if (!titleHe.trim()) errs.titleHe = 'Hebrew title is required.';
    if (!file) errs.file = 'Please select a .docx file to upload.';
    if (!license) errs.license = 'Please select a license.';
    if (!guideChecked) errs.guide = 'Please confirm you have read the formatting guide.';
    if (!tosChecked) errs.tos = 'Please accept the terms of service.';
    setValidationErrors(errs);
    return Object.keys(errs).length === 0;
  };

  // Upload & confirm handlers
  const handleUpload = async (e) => {
    e.preventDefault();
    setError('');
    if (!validate()) return;

    const formData = new FormData();
    formData.append('file', file);
    formData.append('title_en', titleEn.trim());
    formData.append('title_he', titleHe.trim());
    formData.append('depth', structureType === 'depth1' ? '1' : '2');
    formData.append('language', language);
    formData.append('description_en', descEn.trim());
    formData.append('description_he', descHe.trim());
    formData.append('topics', JSON.stringify(topics.map((t) => ({ asTyped: t.name, slug: t.slug }))));
    formData.append('license', license);

    setUploading(true);
    try {
      const result = await uploadCommunityBook(formData);
      setPreview({ ...result.preview, uploadToken: result.uploadToken });
    } catch (err) {
      setError(err.message || 'Upload failed. Please try again.');
    } finally {
      setUploading(false);
    }
  };

  const handleConfirm = async () => {
    setError('');
    setConfirming(true);
    try {
      const result = await confirmCommunityBook({ upload_token: preview.uploadToken });
      setConfirmed({
        ...result,
        url: result.index_title ? '/' + result.index_title.replace(/ /g, '_') : null,
      });
    } catch (err) {
      setError(err.message || 'Submission failed. Please try again.');
    } finally {
      setConfirming(false);
    }
  };

  const handleBackToForm = () => {
    setPreview(null);
    setError('');
  };

  return {
    values: {
      titleEn,
      titleHe,
      structureType,
      language,
      descEn,
      descHe,
      topics,
      file,
      license,
      guideChecked,
      tosChecked,
    },
    setters: {
      setTitleEn,
      setTitleHe,
      setStructureType,
      setLanguage,
      setDescEn,
      setDescHe,
      setLicense,
      setGuideChecked,
      setTosChecked,
    },
    topicHandlers: {
      topicSuggestions,
      updateTopicSuggestions,
      onTopicDelete,
      onTopicAddition,
      onTopicValidate,
    },
    fileInputRef,
    handleFileChange,
    validationErrors,
    uploading,
    confirming,
    preview,
    confirmed,
    error,
    handleUpload,
    handleConfirm,
    handleBackToForm,
  };
}
