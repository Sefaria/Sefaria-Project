import React from 'react';
import Sefaria from './sefaria/sefaria';
import { InterfaceText } from './Misc';
import UploadForm from './community/UploadForm';
import StructurePreview from './community/StructurePreview';
import { useCommunityUpload } from './community/useCommunityUpload';

const SubmittedMessage = ({ url }) => (
  <div className="successMessage" role="status">
    <strong>
      <InterfaceText text={{ en: 'Book Submitted!', he: 'הספר הוגש בהצלחה!' }} />
    </strong>{' '}
    <InterfaceText text={{ en: 'Your book is now under review.', he: 'הספר שלך נמצא כעת בבדיקה.' }} />
    {url && (
      <>
        {' '}
        <a href={Sefaria.util.fullURL(url, Sefaria.LIBRARY_MODULE)} data-target-module={Sefaria.LIBRARY_MODULE}>
          <InterfaceText text={{ en: 'View your book', he: 'צפה בספר' }} />
        </a>
      </>
    )}
  </div>
);

const CommunityUploadPage = () => {
  const upload = useCommunityUpload();

  let content;
  if (upload.confirmed) {
    content = <SubmittedMessage url={upload.confirmed.url} />;
  } else if (upload.preview) {
    content = (
      <StructurePreview
        preview={upload.preview}
        error={upload.error}
        confirming={upload.confirming}
        onConfirm={upload.handleConfirm}
        onBack={upload.handleBackToForm}
      />
    );
  } else {
    content = (
      <UploadForm
        values={upload.values}
        setters={upload.setters}
        topicHandlers={upload.topicHandlers}
        fileInputRef={upload.fileInputRef}
        onFileChange={upload.handleFileChange}
        validationErrors={upload.validationErrors}
        uploading={upload.uploading}
        error={upload.error}
        onSubmit={upload.handleUpload}
      />
    );
  }

  return (
    <div className="readerNavMenu communityUploadPage">
      <div className="content">
        <div className="sidebarLayout">
          <div className="contentInner">{content}</div>
        </div>
      </div>
    </div>
  );
};

export default CommunityUploadPage;
