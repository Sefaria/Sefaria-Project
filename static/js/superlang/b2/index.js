// Slot components for concept b2 ("Running Heads"). Keys are slot names from ../README.md.
import { HeaderLang, MobileHeaderLang } from './SiteLang';
import { BookHeads, BookTitles } from './Book';
import { ReaderTools, RunningHeads } from './Reader';
import { TranslationShelf } from './Translations';

export default {
  headerLang: HeaderLang,
  mobileHeaderLang: MobileHeaderLang,
  bookLang: BookTitles,
  bookBar: BookHeads,
  readerDisplay: ReaderTools,
  readerBar: RunningHeads,
  translations: TranslationShelf,
};
