import React, { useState } from 'react';
import Sefaria from './sefaria/sefaria';
import $ from './sefaria/sefariaJquery';
import { CloseButton, InterfaceText, EnglishText, HebrewText } from './Misc';

const cookie = Sefaria._inBrowser ? $.cookie : Sefaria.util.cookie;

export const TextColumnBannerChooser = ({ setTranslationLanguagePreference }) => {
  const [transLangPrefAccepted, setTransLangPrefAccepted] = useState(false);
  const shouldTransPrefBannerRender = () => {
    // we haven't suggested yet and we have a suggestion
    return (
      transLangPrefAccepted ||
      (!cookie('translation_language_preference_suggested') && Sefaria.translation_language_preference_suggestion)
    );
  };

  if (shouldTransPrefBannerRender()) {
    return (
      <TransLangPrefBanner
        accepted={transLangPrefAccepted}
        setAccepted={setTransLangPrefAccepted}
        setTranslationLanguagePreference={setTranslationLanguagePreference}
      />
    );
  }
  return null;
};

const TransLangPrefBanner = ({ accepted, setAccepted, setTranslationLanguagePreference }) => {
  if (accepted) {
    return <TransLangPrefAcceptedBanner />;
  }

  return (
    <TransLangPrefAskBanner
      setAccepted={setAccepted}
      setTranslationLanguagePreference={setTranslationLanguagePreference}
    />
  );
};

const TransLangPrefAcceptedBanner = () => {
  const lang = Sefaria.translateISOLanguageCode(Sefaria.translation_language_preference_suggestion);
  return (
    <TextColumnBanner>
      <InterfaceText>
        <EnglishText> Thanks! We&apos;ll show you {lang} translations first when we have them. </EnglishText>
        <HebrewText>
          תודה! כשנוכל, נציג לכם תרגומים בשפה ה
          <span className="bold">
            {Sefaria.translateISOLanguageName(Sefaria.translation_language_preference_suggestion)}
          </span>{' '}
          כאשר אלו יהיו זמינים.{' '}
        </HebrewText>
      </InterfaceText>
    </TextColumnBanner>
  );
};

const TransLangPrefAskBanner = ({ setAccepted, setTranslationLanguagePreference }) => {
  const reject = () => {
    cookie('translation_language_preference_suggested', JSON.stringify(1), { path: '/' });
    Sefaria.editProfileAPI({ settings: { translation_language_preference_suggested: true } });
  };
  const accept = () => {
    setAccepted(true);
    setTranslationLanguagePreference(Sefaria.translation_language_preference_suggestion);
  };
  const lang = Sefaria.translateISOLanguageCode(Sefaria.translation_language_preference_suggestion);
  const buttons = [
    { text: 'Yes', textId: 'text_column_banner.yes', onClick: accept },
    { text: 'No', textId: 'text_column_banner.no', onClick: reject, sideEffect: 'close' },
  ];

  return (
    <TextColumnBanner buttons={buttons} onClose={reject}>
      <InterfaceText>
        <EnglishText>
          {' '}
          Prefer to see <span className="bold"> {lang} </span> translations when available?{' '}
        </EnglishText>
        <HebrewText>
          האם תעדיפו לראות תרגומים בשפה ה
          <span className="bold">
            {Sefaria.translateISOLanguageName(Sefaria.translation_language_preference_suggestion)}
          </span>{' '}
          כאשר הם זמינים?
        </HebrewText>
      </InterfaceText>
    </TextColumnBanner>
  );
};

/**
 * Banner which appears right above text column and informs a user of an action they can take
 * @param children: React element to display the call-to-action text.
 * @param buttons: List of objects. Each object must have keys "textId" (keyed interface-string ID for the button label), "text" (raw string used for the React key and aria-label), and "onClick". Can optionally have key "sideEffect" whose value can be "close" if the button should close the banner.
 * @param onClose: Optional callback that gets called when the banner is closed.
 * @returns {JSX.Element|null}
 * @constructor
 */
const TextColumnBanner = ({ children, buttons, onClose }) => {
  const [closed, setClosed] = useState(false);
  const closeBanner = () => {
    setClosed(true);
    onClose?.();
  };
  if (closed) {
    return null;
  }
  return (
    <div className="readerControls transLangPrefSuggBann">
      <div className="readerControlsInner transLangPrefSuggBannInner sans-serif">
        <div className="transLangPrefCentered">
          {children}
          <div className="yesNoGroup">
            {buttons?.map((button) => (
              <TextColumnBannerButton key={button.text} button={button} closeBanner={closeBanner} />
            ))}
          </div>
        </div>
        <CloseButton onClick={closeBanner} />
      </div>
    </div>
  );
};

const TextColumnBannerButton = ({ button, closeBanner }) => {
  const onClick = () => {
    button.onClick();
    if (button.sideEffect === 'close') {
      closeBanner(true);
    }
  };
  return (
    <button tabIndex="0" className="yesNoButton" aria-label={button.text} onClick={onClick}>
      <InterfaceText>{button.textId}</InterfaceText>
    </button>
  );
};
