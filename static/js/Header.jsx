import React, { useState, useEffect, useRef } from 'react';
import PropTypes from 'prop-types';
import classNames from 'classnames';
import Sefaria from './sefaria/sefaria';
import {
  GlobalWarningMessage,
  InterfaceLanguageMenu,
  InterfaceText,
  LanguageToggleButton,
  DonateLink,
  useOnceFullyVisible,
} from './Misc';
import { ProfilePic } from './ProfilePic';
import { HeaderAutocomplete } from './HeaderAutocomplete';
import {
  DropdownMenu,
  DropdownMenuSeparator,
  DropdownMenuItem,
  DropdownModuleItem,
  DropdownLanguageToggle,
  NextRedirectAnchor,
} from './common/DropdownMenu';
import Util from './sefaria/util';
import Button from './common/Button';
import LibraryAssistantStar from './LibraryAssistantStar';
import { isViewingText } from './sefaria/panelMode';
import { savedSiddur, siddurUrl } from './sefaria/siddur';
import MySiddurMenuNote from './MySiddurMenuNote';
import { trackNavClick } from './uiAnalytics';

// The "✦ Library Assistant" pill in the header, just before search: opens the assistant widget
const LibraryAssistantHeaderLink = () => {
  const open = (e) => {
    e.preventDefault(); // tells ReaderApp's in-app link handler to leave this click alone
    document.dispatchEvent(new CustomEvent('chatbot:open', { detail: { source: 'header' } }));
  };
  return (
    <a
      href="#"
      role="button"
      className="textLink libraryAssistantLink libraryAssistantPill"
      onClick={open}
      onKeyDown={Util.handleKeyboardClick}
    >
      <LibraryAssistantStar />
      <span className="libraryAssistantLabel">
        <InterfaceText>header.library_assistant</InterfaceText>
      </span>
      <span className="libraryAssistantShortLabel">
        <InterfaceText>header.library_assistant_short</InterfaceText>
      </span>
    </a>
  );
};

// The desktop account dropdown's item classes; the mobile menu passes its own
const AUTH_NAV_LINK_DROPDOWN_CLASSES = 'interfaceLinks-option int-bi dropdownItem';

const AuthNavLink = ({ flow, openURL, close, className = AUTH_NAV_LINK_DROPDOWN_CLASSES, children }) => {
  const href = `/${flow}`;
  return (
    <a
      className={className}
      href={href}
      onClick={(e) => {
        e.preventDefault();
        openURL(href, undefined, undefined, undefined, 'nav_bar');
        close?.();
      }}
    >
      {children}
    </a>
  );
};
AuthNavLink.propTypes = {
  flow: PropTypes.oneOf(['login', 'register']).isRequired,
  openURL: PropTypes.func.isRequired,
  close: PropTypes.func,
  className: PropTypes.string,
  children: PropTypes.node.isRequired,
};

const LoggedOutDropdown = ({ module, openURL }) => {
  return (
    <DropdownMenu
      positioningClass="headerDropdownMenu"
      buttonComponent={
        <Button variant="icon-only" icon="profile_loggedout_mdl" ariaLabel={Sefaria._('header.account_menu')} />
      }
    >
      <div className="dropdownLinks-options">
        <AuthNavLink flow="login" openURL={openURL}>
          <InterfaceText text={{ en: 'Log in', he: 'התחברות' }} />
        </AuthNavLink>
        <AuthNavLink flow="register" openURL={openURL}>
          <InterfaceText text={{ en: 'Sign up', he: 'להרשמה' }} />
        </AuthNavLink>
        <DropdownMenuSeparator />
        <DropdownLanguageToggle />
        <DropdownMenuSeparator />
        {module === Sefaria.LIBRARY_MODULE && (
          <DropdownMenuItem url={'/updates'}>
            <InterfaceText text={{ en: 'New Additions', he: 'חידושים בארון הספרים של ספריא' }} />
          </DropdownMenuItem>
        )}
        <DropdownMenuItem
          url={Sefaria._v({
            he: Sefaria._siteSettings.HELP_CENTER_URLS.HE,
            en: Sefaria._siteSettings.HELP_CENTER_URLS.EN_US,
          })}
          newTab={true}
        >
          <InterfaceText text={{ en: 'Help', he: 'עזרה' }} />
        </DropdownMenuItem>
      </div>
    </DropdownMenu>
  );
};

const LoggedInDropdown = ({ module }) => {
  return (
    <DropdownMenu
      positioningClass="headerDropdownMenu"
      buttonComponent={<ProfilePic url={Sefaria.profile_pic_url} name={Sefaria.full_name} len={24} />}
    >
      <div className="dropdownLinks-options">
        {module === Sefaria.LIBRARY_MODULE && (
          <DropdownMenuItem preventClose={true}>
            <strong>{Sefaria.full_name}</strong>
          </DropdownMenuItem>
        )}
        {module === Sefaria.VOICES_MODULE && (
          <DropdownMenuItem url={`/profile/${Sefaria.slug}`} preventClose={true} targetModule={Sefaria.VOICES_MODULE}>
            <strong>{Sefaria.full_name}</strong>
          </DropdownMenuItem>
        )}
        <DropdownMenuSeparator />

        {module === Sefaria.LIBRARY_MODULE && (
          <>
            <DropdownMenuItem url={'/settings/account'} targetModule={Sefaria.LIBRARY_MODULE}>
              <InterfaceText>header.settings</InterfaceText>
            </DropdownMenuItem>
            <DropdownMenuItem url={'/torahtracker'}>
              <InterfaceText text={{ en: 'Torah Tracker', he: 'לימוד במספרים' }} />
            </DropdownMenuItem>
          </>
        )}

        {module === Sefaria.VOICES_MODULE && (
          <>
            <DropdownMenuItem url={`/profile/${Sefaria.slug}`} targetModule={Sefaria.VOICES_MODULE}>
              <InterfaceText>header.profile</InterfaceText>
            </DropdownMenuItem>
            <DropdownMenuItem url={'/saved'} targetModule={Sefaria.VOICES_MODULE}>
              <InterfaceText>common.saved</InterfaceText>
            </DropdownMenuItem>
            <DropdownMenuItem url={'/history'} targetModule={Sefaria.VOICES_MODULE}>
              <InterfaceText>common.history</InterfaceText>
            </DropdownMenuItem>
            <DropdownMenuItem url={'/settings/account'} targetModule={Sefaria.LIBRARY_MODULE}>
              <InterfaceText>header.settings</InterfaceText>
            </DropdownMenuItem>
          </>
        )}

        <DropdownMenuSeparator />
        <DropdownLanguageToggle />
        <DropdownMenuSeparator />

        {module === Sefaria.LIBRARY_MODULE && (
          <DropdownMenuItem url={'/updates'}>
            <InterfaceText text={{ en: 'New Additions', he: 'חידושים בארון הספרים של ספריא' }} />
          </DropdownMenuItem>
        )}

        <DropdownMenuItem
          url={Sefaria._v({
            he: Sefaria._siteSettings.HELP_CENTER_URLS.HE,
            en: Sefaria._siteSettings.HELP_CENTER_URLS.EN_US,
          })}
          newTab={true}
        >
          <InterfaceText text={{ en: 'Help', he: 'עזרה' }} />
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem url={Sefaria.getLogoutUrl()}>
          <InterfaceText text={{ en: 'Log Out', he: 'ניתוק' }} />
        </DropdownMenuItem>
      </div>
    </DropdownMenu>
  );
};

const ModuleSwitcher = () => {
  const logoPath = Sefaria.interfaceLang === 'hebrew' ? '/static/img/logo-hebrew.png' : '/static/img/logo.svg';
  const button = <Button variant="icon-only" icon="moduleswitcher_mdl" ariaLabel={Sefaria._('header.library')} />;

  const handleClose = (event) => {
    if (event?.type === 'passive') {
      gtag('event', 'modswitch_close', {
        feature_name: 'module_switcher',
      });
    }
  };

  return (
    <DropdownMenu
      positioningClass="headerDropdownMenu"
      analyticsFeatureName="module_switcher"
      buttonComponent={button}
      onClose={handleClose}
    >
      <div className="dropdownLinks-options moduleDropdown">
        <DropdownMenuItem
          url={'/about'}
          newTab={false}
          customCSS="dropdownItem dropdownLogoItem"
          analyticsEventName="modswitch_item_click:click"
          analyticsEventText="About Sefaria"
        >
          <img src={logoPath} alt={Sefaria._('common.site_name')} className="dropdownLogo" />
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownModuleItem
          url={'/'}
          newTab={Sefaria.activeModule !== Sefaria.LIBRARY_MODULE}
          targetModule={Sefaria.LIBRARY_MODULE}
          dotColor={'--sefaria-blue'}
          text={{ en: 'Library', he: Sefaria._('header.library') }}
        />
        <DropdownMenuSeparator />
        <DropdownModuleItem
          url={'/'}
          newTab={Sefaria.activeModule !== Sefaria.VOICES_MODULE}
          targetModule={Sefaria.VOICES_MODULE}
          dotColor={'--sheets-green'}
          text={{ en: 'Voices', he: Sefaria._('header.voices') }}
        />
        <DropdownMenuSeparator />
        <DropdownModuleItem
          url={'https://developers.sefaria.org'}
          newTab={true}
          dotColor={'--devportal-purple'}
          text={{ en: 'Developers', he: Sefaria._('header.developers') }}
        />
        <DropdownMenuSeparator />
        <DropdownMenuItem
          url={'/products'}
          newTab={true}
          customCSS="dropdownItem dropdownMoreItem"
          analyticsEventName="modswitch_item_click:click"
          analyticsEventText="More"
        >
          <InterfaceText text={{ en: 'More from Sefaria' + ' ›', he: Sefaria._('header.more_from_sefaria') + ' ›' }} />
        </DropdownMenuItem>
      </div>
    </DropdownMenu>
  );
};

const Header = (props) => {
  useEffect(() => {
    const handleFirstTab = (e) => {
      if (e.keyCode === 9) {
        // tab (i.e. I'm using a keyboard)
        document.body.classList.add('user-is-tabbing');
        window.removeEventListener('keydown', handleFirstTab);
      }
    };

    window.addEventListener('keydown', handleFirstTab);

    return () => {
      window.removeEventListener('keydown', handleFirstTab);
    };
  }, []);

  // The breakpoint is unknown during SSR, so the server renders both the mobile and the desktop headers, and CSS media
  // queries (header.scss) show the right one until the client renders. CSS alone isn't enough, because keeping the
  // hidden header mounted would leave duplicate DOM and its components' document-level listeners (e.g. the dropdowns'
  // click-outside and Escape handlers) running. So after mount, only the header matching the breakpoint is rendered.
  // The first client render still includes both, so that it matches the server markup for hydration.
  const [isMounted, setIsMounted] = useState(false);
  useEffect(() => setIsMounted(true), []);
  const isMobile = isMounted && Sefaria.getBreakpoint() === Sefaria.breakpoints.MOBILE;
  const shouldShowMobile = !isMounted || isMobile;
  const shouldShowDesktop = !isMounted || !isMobile;

  const headerRef = useOnceFullyVisible(() => {
    sa_event('header_viewed', { impression_type: 'regular_header' });
    gtag('event', 'header_viewed', { impression_type: 'regular_header' });
    if (Sefaria._debug) console.log('sa: we got a view event! (regular header)');
  }, 'sa.header_viewed');

  // Determines whether or not this component should be displayed on mobile.
  // When the component is hidden, there are two cases: (1) the ReaderControls component is displayed instead of this component, essentially
  // functioning as the header.  This case occurs when viewing a library text in mode "Text"
  // and (2) there is simply no header at all.  This case occurs when viewing a library text in mode "TextAndConnections".
  // shouldHideOnMobile is true when the header should be hidden (a) in the single panel layout (mobile devices) (b) while viewing library texts
  // (c) when the mobile nav menu is not open. The multi panel layout keeps space for the header above the panels, so hiding it there
  // would leave an empty bar on narrow screens.
  // It doesn't check the breakpoint, so it's also used for the CSS class that hides the header on mobile before the client renders.
  const shouldHideOnMobile = !props.multiPanel && !props.mobileNavMenuOpen && isViewingText(props.firstPanel);
  if (isMobile && shouldHideOnMobile) return null;

  const hasUnreadNotifications = !!props.notificationCount;

  const logo = <a href="/" className="home" aria-label={Sefaria._(`header.sefaria_${Sefaria.activeModule}_logo`)} />;

  const librarySavedIcon = (
    <Button
      variant="icon-only"
      icon="bookmarkset_outline_mdl"
      ariaLabel={Sefaria._('Saved items')}
      href="/saved"
      targetModule={Sefaria.LIBRARY_MODULE}
    />
  );

  const voicesNotificationIcon = (
    <Button
      variant="icon-only"
      icon={hasUnreadNotifications ? 'notifications-1_mdl' : 'notifications_mdl'}
      ariaLabel={Sefaria._('common.notifications')}
      href="/notifications"
      targetModule={Sefaria.VOICES_MODULE}
    />
  );

  const showAssistantLink = props.libraryAssistant && props.module === Sefaria.LIBRARY_MODULE;

  const links = props.module === Sefaria.LIBRARY_MODULE ? ['Texts', 'Topics'] : ['Topics', 'Collections'];
  const linkIds = { Topics: 'common.topics', Collections: 'common.collections' }; // 'Texts' translates via the terms dictionary
  const textLinks = (
    <div className="textLinks">
      {links.map((link) => (
        <a
          key={link}
          href={`/${link.toLowerCase()}`}
          data-target-module={Sefaria.activeModule}
          className="textLink"
          onKeyDown={Util.handleKeyboardClick}
        >
          <InterfaceText>{linkIds[link] || link}</InterfaceText>
        </a>
      ))}
      <a href="/open-shelf" className="textLink">
        <InterfaceText text={{ en: 'Open Shelf', he: 'המדף הפתוח' }} />
      </a>
      <DonateLink classes={'textLink donate'} source={'Header'}>
        <InterfaceText>header.donate</InterfaceText>
      </DonateLink>
    </div>
  );

  const headerContent = (
    <>
      <nav className="headerNavSection" aria-label="Primary navigation">
        {Sefaria._siteSettings.TORAH_SPECIFIC && logo}
        {textLinks}
      </nav>

      <div className="headerLinksSection">
        {showAssistantLink && <LibraryAssistantHeaderLink />}
        <HeaderAutocomplete
          onRefClick={props.onRefClick}
          showSearch={props.showSearch}
          openTopic={props.openTopic}
          openURL={props.openURL}
        />

        {!Sefaria._uid && props.module === Sefaria.LIBRARY_MODULE && <SignUpButton />}
        {props.module === Sefaria.VOICES_MODULE && <CreateButton />}
        <div className={'header-icons'}>
          {Sefaria._siteSettings.TORAH_SPECIFIC && <HelpButton />}

          {!Sefaria._uid && Sefaria._siteSettings.TORAH_SPECIFIC ? (
            <InterfaceLanguageMenu
              currentLang={Sefaria.interfaceLang}
              translationLanguagePreference={props.translationLanguagePreference}
              setTranslationLanguagePreference={props.setTranslationLanguagePreference}
            />
          ) : null}

          {Sefaria._uid && (props.module === Sefaria.LIBRARY_MODULE ? librarySavedIcon : voicesNotificationIcon)}

          <ModuleSwitcher />

          {Sefaria._uid ? (
            <LoggedInDropdown module={props.module} />
          ) : (
            <LoggedOutDropdown module={props.module} openURL={props.openURL} />
          )}
        </div>
      </div>
    </>
  );

  // Language toggle logic - show on mobile for specific menu pages
  const languageToggleMenus = ['navigation', 'saved', 'history', 'notes'];
  const hasLanguageToggle =
    Sefaria.interfaceLang !== 'hebrew' && languageToggleMenus.includes(props?.firstPanel?.menuOpen);

  const mobileHeaderContent = (
    <>
      <div>
        <button onClick={props.onMobileMenuButtonClick} aria-label={Sefaria._('header.menu')} className="menuButton">
          <i className="fa fa-bars"></i>
        </button>
        <MySiddurMenuNote anchorSelector=".menuButton" />
      </div>

      <div className="mobileHeaderCenter">{Sefaria._siteSettings.TORAH_SPECIFIC && logo}</div>

      {hasLanguageToggle ? (
        <div className={props.firstPanel?.settings?.language + ' mobileHeaderLanguageToggle'}>
          <LanguageToggleButton toggleLanguage={props.toggleLanguage} />
        </div>
      ) : (
        <div></div>
      )}
    </>
  );

  // In "book toc" mode, we want to show a color line below the header.  In all other cases, we want to show a box shadow.
  const hasColorLine = props?.firstPanel?.menuOpen === 'book toc';
  const hasBoxShadow = !hasColorLine;
  return (
    <div className={classNames({ header: 1, hiddenOnMobile: shouldHideOnMobile })} role="banner" ref={headerRef}>
      {shouldShowDesktop && (
        <div className={classNames({ headerInner: 1, desktopHeaderInner: 1, boxShadow: hasBoxShadow })}>
          {headerContent}
        </div>
      )}
      {shouldShowMobile && (
        <div className={classNames({ headerInner: 1, mobile: 1, boxShadow: hasBoxShadow })}>{mobileHeaderContent}</div>
      )}

      {shouldShowMobile && (
        <MobileNavMenu
          visible={props.mobileNavMenuOpen}
          onRefClick={props.onRefClick}
          showSearch={props.showSearch}
          openTopic={props.openTopic}
          openURL={props.openURL}
          close={props.onMobileMenuButtonClick}
          module={props.module}
          hasUnreadNotifications={hasUnreadNotifications}
          libraryAssistant={props.libraryAssistant}
        />
      )}
      <GlobalWarningMessage />
    </div>
  );
};

Header.propTypes = {
  multiPanel: PropTypes.bool.isRequired,
  headerMode: PropTypes.bool.isRequired,
  onRefClick: PropTypes.func.isRequired,
  showSearch: PropTypes.func.isRequired,
  openTopic: PropTypes.func.isRequired,
  openURL: PropTypes.func.isRequired,
  firstPanel: PropTypes.shape({
    menuOpen: PropTypes.string,
    mode: PropTypes.string,
    settings: PropTypes.shape({
      language: PropTypes.string,
    }),
  }),
  module: PropTypes.string.isRequired,
  mobileNavMenuOpen: PropTypes.bool,
  onMobileMenuButtonClick: PropTypes.func,
  toggleLanguage: PropTypes.func,
  translationLanguagePreference: PropTypes.string,
  setTranslationLanguagePreference: PropTypes.func,
  notificationCount: PropTypes.number,
  libraryAssistant: PropTypes.bool,
};

// Sign up / Log in as one row at the top of the mobile menu, so logged-out users see them as soon as the menu opens.
// common.sign_up + auth.log_in_link: a matching pair in both languages (Sign Up / Log In, להרשמה / להתחברות)
const MobileAuthRow = ({ openURL, close }) => (
  <div className="mobileAuthRow">
    <img src="/static/icons/profile.svg" alt="" />
    <AuthNavLink flow="register" openURL={openURL} close={close} className="signupLink">
      <InterfaceText>common.sign_up</InterfaceText>
    </AuthNavLink>
    <span className="mobileAuthRowSeparator" aria-hidden="true">
      •
    </span>
    <AuthNavLink flow="login" openURL={openURL} close={close} className="loginLink">
      <InterfaceText>auth.log_in_link</InterfaceText>
    </AuthNavLink>
  </div>
);
MobileAuthRow.propTypes = {
  openURL: PropTypes.func.isRequired,
  close: PropTypes.func,
};

// My Siddur in the mobile menu: for a logged-in reader who saved a siddur in the My Siddur sheet, the
// siddur's first section (the book's table of contents until that is known). Null for anyone else,
// including a logged-in reader who only continued without saving.
const useMySiddurMenuHref = (visible) => {
  const book = savedSiddur();
  const [firstSection, setFirstSection] = useState(null); // {book, ref}
  useEffect(() => {
    if (!visible || !book) {
      return;
    }
    let current = true;
    Sefaria.getIndexDetails(book).then(
      (details) => current && details?.firstSectionRef && setFirstSection({ book, ref: details.firstSectionRef }),
      () => {}
    );
    return () => {
      current = false;
    };
  }, [visible, book]);
  if (!book) {
    return null;
  }
  return firstSection?.book === book ? siddurUrl(firstSection.ref, book) : '/' + Sefaria.normRef(book);
};

const MobileNavMenu = ({
  onRefClick,
  showSearch,
  openTopic,
  openURL,
  close,
  visible,
  module,
  hasUnreadNotifications,
  libraryAssistant,
}) => {
  const classes = classNames({
    mobileNavMenu: 1,
    closed: !visible,
  });
  const openLibraryAssistant = (e) => {
    e.preventDefault(); // tells ReaderApp's in-app link handler to leave this click alone
    close();
    document.dispatchEvent(new CustomEvent('chatbot:open', { detail: { source: 'mobile_nav_menu' } }));
  };
  const mySiddurHref = useMySiddurMenuHref(visible);

  return (
    <nav className={classes} aria-label="Mobile navigation menu">
      <div className="searchLine">
        <HeaderAutocomplete
          onRefClick={onRefClick}
          showSearch={showSearch}
          openTopic={openTopic}
          openURL={openURL}
          onNavigate={close}
          hideHebrewKeyboard={true}
        />
      </div>
      {!Sefaria._uid && <MobileAuthRow openURL={openURL} close={close} />}
      {module === Sefaria.LIBRARY_MODULE && (
        <>
          <a href="/texts" onClick={close} className="textsPageLink">
            <img src="/static/icons/book.svg" alt={Sefaria._('Texts')} />
            <InterfaceText>header.texts</InterfaceText>
          </a>
          {mySiddurHref && (
            <a
              href={mySiddurHref}
              onClick={() => {
                trackNavClick('mobile_menu', 'page', 'my_siddur');
                close();
              }}
              className="mySiddurMenuLink"
              data-testid="my-siddur-menu-link"
            >
              <img src="/static/icons/book-bookmark.svg" alt={Sefaria._('my_siddur.title')} />
              <InterfaceText>my_siddur.title</InterfaceText>
            </a>
          )}
          <a href={'/topics'} onClick={close}>
            <img src="/static/icons/topic.svg" alt={Sefaria._('common.topics')} />
            <InterfaceText>common.topics</InterfaceText>
          </a>
          {libraryAssistant && (
            <a
              href="#"
              role="button"
              className="libraryAssistantMenuItem"
              onClick={openLibraryAssistant}
              onKeyDown={Util.handleKeyboardClick}
            >
              <LibraryAssistantStar className="libraryAssistantMenuStar" />
              <InterfaceText>header.library_assistant</InterfaceText>
            </a>
          )}
          <a href="/calendars" onClick={close}>
            <img src="/static/icons/calendar.svg" alt={Sefaria._('header.learning_schedules')} />
            <InterfaceText>header.learning_schedules</InterfaceText>
          </a>
        </>
      )}
      {module === Sefaria.VOICES_MODULE && (
        <>
          <a href="/topics" data-target-module={Sefaria.VOICES_MODULE} onClick={close}>
            <img src="/static/icons/topic.svg" alt={Sefaria._('common.topics')} />
            <InterfaceText>common.topics</InterfaceText>
          </a>
          <a href="/collections" onClick={close} className="textsPageLink" data-target-module={Sefaria.VOICES_MODULE}>
            <img src="/static/icons/collection.svg" alt={Sefaria._('common.collections')} />
            <InterfaceText>common.collections</InterfaceText>
          </a>
        </>
      )}
      <a href="/open-shelf" onClick={close}>
        <img src="/static/icons/book.svg" alt="" />
        <InterfaceText text={{ en: 'Open Shelf', he: 'המדף הפתוח' }} />
      </a>
      <DonateLink classes={'blue'} source="MobileNavMenu">
        <img src="/static/img/heart.png" alt={Sefaria._('common.donation_icon')} />
        <InterfaceText>header.donate</InterfaceText>
      </DonateLink>
      <div className="mobileAccountLinks">
        {Sefaria._uid && (
          <>
            {module === Sefaria.LIBRARY_MODULE && (
              <>
                <Button
                  variant="secondary"
                  icon="bookmarkset_outline_mdl"
                  alt={Sefaria._('header.bookmarks')}
                  href="/saved"
                  onClick={close}
                  targetModule={Sefaria.LIBRARY_MODULE}
                >
                  <InterfaceText>header.saved_history_and_notes</InterfaceText>
                </Button>
              </>
            )}
            {module === Sefaria.VOICES_MODULE && (
              <>
                <a href={`/profile/${Sefaria.slug}`} onClick={close} data-target-module={Sefaria.VOICES_MODULE}>
                  <div className="mobileProfileFlexContainer">
                    <ProfilePic url={Sefaria.profile_pic_url} name={Sefaria.full_name} len={25} />
                    <InterfaceText>header.profile</InterfaceText>
                  </div>
                </a>
                <Button
                  variant="secondary"
                  icon="bookmarkset_outline_mdl"
                  alt={Sefaria._('header.bookmarks')}
                  href="/saved"
                  onClick={close}
                  targetModule={Sefaria.VOICES_MODULE}
                >
                  <InterfaceText>header.saved_and_history</InterfaceText>
                </Button>
                <Button
                  variant="secondary"
                  icon={hasUnreadNotifications ? 'notifications-1_mdl' : 'notifications_mdl'}
                  alt={Sefaria._('common.notifications')}
                  href="/notifications"
                  onClick={close}
                  targetModule={Sefaria.VOICES_MODULE}
                >
                  <InterfaceText>common.notifications</InterfaceText>
                </Button>
              </>
            )}
          </>
        )}

        {Sefaria._uid && (
          <>
            <a href="/settings/account" data-target-module={Sefaria.LIBRARY_MODULE}>
              <img src="/static/icons/settings.svg" alt={Sefaria._('header.settings')} />
              <InterfaceText>header.settings</InterfaceText>
            </a>
          </>
        )}

        <MobileInterfaceLanguageToggle />

        <hr />

        <Button
          variant="secondary"
          icon="help_mdl"
          href={Sefaria._v({
            he: Sefaria._siteSettings.HELP_CENTER_URLS.HE,
            en: Sefaria._siteSettings.HELP_CENTER_URLS.EN_US,
          })}
          target="_blank"
        >
          <InterfaceText>header.get_help</InterfaceText>
        </Button>

        <a href="/mobile-about-menu">
          <img src="/static/icons/info.svg" alt={Sefaria._('common.about')} />
          <InterfaceText>header.about_sefaria</InterfaceText>
        </a>

        <hr />

        {module === Sefaria.LIBRARY_MODULE && (
          <a href="/" className="mobileModuleSwitcher" data-target-module={Sefaria.VOICES_MODULE}>
            <span className="dropdownDot" style={{ backgroundColor: `var(--sheets-green)` }}></span>
            <InterfaceText>header.voices_on_sefaria</InterfaceText>
          </a>
        )}

        {module === Sefaria.VOICES_MODULE && (
          <a href="/texts" className="mobileModuleSwitcher" data-target-module={Sefaria.LIBRARY_MODULE}>
            <span className="dropdownDot" style={{ backgroundColor: `var(--sefaria-blue)` }}></span>
            <InterfaceText>common.library_name</InterfaceText>
          </a>
        )}

        <a href="https://developers.sefaria.org" className="mobileModuleSwitcher" target="_blank" rel="noreferrer">
          <span className="dropdownDot" style={{ backgroundColor: `var(--devportal-purple)` }}></span>
          <InterfaceText>header.developers_on_sefaria</InterfaceText>
        </a>

        <a href="/products" data-target-module={Sefaria.LIBRARY_MODULE}>
          <img className="chevron" src="/static/icons/chevron-right.svg" />
          <InterfaceText>header.more_from_sefaria</InterfaceText>
        </a>

        {Sefaria._uid && (
          <>
            <hr />
            <a href={Sefaria.getLogoutUrl()} className="logout">
              <img src="/static/icons/logout.svg" alt="" />
              <InterfaceText>header.log_out</InterfaceText>
            </a>
          </>
        )}

        <hr />
      </div>
    </nav>
  );
};

const MobileInterfaceLanguageToggle = () => {
  const links =
    Sefaria.interfaceLang == 'hebrew' ? (
      <>
        <NextRedirectAnchor url="/interface/hebrew" className="int-he">
          עברית
        </NextRedirectAnchor>
        <span className="separator">•</span>
        <NextRedirectAnchor url="/interface/english" className="int-en inactive">
          English
        </NextRedirectAnchor>
      </>
    ) : (
      <>
        <NextRedirectAnchor url="/interface/english" className="int-en">
          English
        </NextRedirectAnchor>
        <span className="separator">•</span>
        <NextRedirectAnchor url="/interface/hebrew" className="int-he inactive">
          עברית
        </NextRedirectAnchor>
      </>
    );

  return (
    <div className="mobileInterfaceLanguageToggle">
      <img src="/static/icons/globallanguageswitcher_mdl.svg" alt={Sefaria._('header.language')} />
      {links}
    </div>
  );
};

const HelpButton = () => {
  const url = Sefaria._v({
    he: Sefaria._siteSettings.HELP_CENTER_URLS.HE,
    en: Sefaria._siteSettings.HELP_CENTER_URLS.EN_US,
  });
  return (
    <Button
      variant="icon-only"
      icon="help_mdl"
      ariaLabel={Sefaria._('header.help')}
      href={url}
      targetModule={Sefaria.VOICES_MODULE}
    />
  );
};

const SignUpButton = () => {
  return (
    <span data-signup-source="nav_bar" style={{ display: 'contents' }}>
      <Button className="auto-width-button" href="/register" targetModule={Sefaria.LIBRARY_MODULE}>
        <InterfaceText>common.sign_up</InterfaceText>
      </Button>
    </span>
  );
};

const CreateButton = () => {
  return (
    <Button className="auto-width-button" href="/sheets/new" targetModule={Sefaria.VOICES_MODULE}>
      <InterfaceText text={{ en: 'Create', he: 'דף חדש' }} />
    </Button>
  );
};

export { Header, MobileNavMenu };
