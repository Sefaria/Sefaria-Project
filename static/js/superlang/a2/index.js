// Slot components for concept a2 "Site Globe, Text Bar". Keys are slot names from ../README.md.
// mobileHeaderLang is left to today's UI: on phones the site language is in the nav menu (as the board shows),
// and the header's A/א there only switches library title language, which no text bar covers.
import HeaderGlobe from './HeaderGlobe';
import { ReaderBar, ReaderDisplay } from './ReaderBar';
import { BookBar, BookLang } from './BookBar';
import Translations from './Translations';

export default {
  headerLang: HeaderGlobe,
  readerDisplay: ReaderDisplay,
  readerBar: ReaderBar,
  bookLang: BookLang,
  bookBar: BookBar,
  translations: Translations,
};
