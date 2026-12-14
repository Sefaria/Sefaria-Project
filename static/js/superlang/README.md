# Superlang POC

Four concepts for unifying Sefaria's language controls, switchable at runtime. Lives only on the `superlang`
branch and the `superlang` cauldron; not for production.

**Today** there are four separate controls: the header globe (site language: sefaria.org ↔ sefaria.org.il),
the A/א toggle on a book page (book metadata language), the reader's "A" menu (source / translation / both,
layout, size, vowels, cantillation, aliyot) and Resources › Translations (version picker).

## Switching concepts

- The **toolkit** (bottom-left, `Toolkit.jsx`) switches between `today`, `a1`, `a2`, `b1`, `b2`.
- `?superlang=<id>` on any URL does the same. The choice is kept in `localStorage['superlang.concept']`.
- The server render and the first client render always show today's UI; the concept swaps in after mount
  (`store.js`), so concept components never run on the server.
- `body[data-superlang="<id>"]` is set for concept CSS.

## Files

| Path                                             | What                                                                                                                                                                                                                |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `store.js`                                       | active concept, `useConcept()`                                                                                                                                                                                      |
| `concepts.js`                                    | registry: name, one-line blurb, `slots` per concept                                                                                                                                                                 |
| `Slot.jsx`                                       | `<SuperlangSlot name fallback …props>`: renders the concept's component for `name`, else `fallback` (today's UI). An error in a concept component falls back to today's UI                                          |
| `app.js`                                         | app actions any concept may call: `setTranslationLanguagePreference`, `setDefaultOption`, `getTranslationLanguagePreference`, `getDefaultPanelSettings`, `selectVersion(panelIndex, versionTitle, versionLanguage)` |
| `<id>/index.js`                                  | the concept's slot map, `export default { headerLang: Comp, … }`                                                                                                                                                    |
| `static/css/superlang.css`, `superlang-<id>.css` | toolkit styles; each concept's styles                                                                                                                                                                               |

## Slots

Every slot component also receives `fallback` (today's element), so a concept can wrap or reuse it.

| Slot               | Where                                                                     | Props                                                                                                                                                                                                                                                                                                                                                          |
| ------------------ | ------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `headerLang`       | Desktop header icons, where the globe is (today: logged-out users only)   | `interfaceLang` ('english'\|'hebrew'), `loggedIn`, `firstPanel` (panel state: `mode`, `menuOpen`, `refs`, `settings`, `currVersions`, `bookRef`), `toggleLanguage` (first panel), `translationLanguagePreference`, `setTranslationLanguagePreference`, `setDefaultOption(option, value)`, `defaultPanelSettings`                                               |
| `mobileHeaderLang` | Right side of the narrow-screen header                                    | as `headerLang`, plus `hasLanguageToggle`                                                                                                                                                                                                                                                                                                                      |
| `bookLang`         | Book page, beside the title (today: the struck A/א)                       | `title`, `heTitle`, `category`, `language` ('english'\|'hebrew'\|'bilingual'), `settingsLanguage` ('en'\|'he'), `toggleLanguage`, `setOption(option, value)`, `settings`, `multiPanel`, `currVersions`, `selectVersion`, `tab`, `setTab`, `indexDetails`                                                                                                       |
| `bookBar`          | Book page, under the title row (today: nothing)                           | as `bookLang`                                                                                                                                                                                                                                                                                                                                                  |
| `readerDisplay`    | Reader header, right (today: the "A" menu)                                | `settings`, `setOption`, `toggleLanguage`, `multiPanel`, `mode`, `currentRef`, `currentBook`, `currentCategory`, `currVersions`, `data` (text API data), `displayVersionTitle` ({en, he}), `openTranslations()`, `openConnectionsPanel`, `setConnectionsMode`, `interfaceLang`, `translationLanguagePreference`, `setTranslationLanguagePreference`, `sheetID` |
| `readerBar`        | Under the reader header (today: "Want to change the translation?" banner) | as `readerDisplay`                                                                                                                                                                                                                                                                                                                                             |
| `translations`     | Resources › Translations sidebar body                                     | `versionLangMap` ({lang: [version]}), `currObjectVersions`, `currentRef`, `srefs`, `openVersionInReader(versionTitle, language)`, `openVersionInSidebar(versionTitle, language)`, `onRangeClick`, `setConnectionsMode`, `translationLanguagePreference`, `VersionsBlocksList`, `TranslationsHeader`                                                            |

Inside the reader, `ReaderPanelContext` (`../context`) also gives `language`, `setOption`, `textsData`, `layout`,
`panelMode`, `aliyotShowStatus`, `vowelsAndCantillationState`, `punctuationState`, `width`, `panelPosition`.

Settings, as `setOption` takes them:

- `language`: `'english'` (translation only) \| `'hebrew'` (source only) \| `'bilingual'`.
- Layout: `setOption('biLayout', 'stacked'|'heLeft'|'heRight')` when bilingual; else `setOption('layout', …)`.
- `setOption('fontSize', 'smaller'|'larger')`.
- `vowels`: `'all'` (vowels + cantillation) \| `'partial'` (vowels) \| `'none'`.
- `aliyotTorah`: `'aliyotOn'|'aliyotOff'`; `punctuationTalmud`: `'punctuationOn'|'punctuationOff'`.
- Site language: navigate to `/interface/english?next=<path>` or `/interface/hebrew?next=<path>`.
- Translations sidebar: `openTranslations()` from reader slots.

## Rules for concept code

- Only `static/js/superlang/<id>/` and `static/css/superlang-<id>.css`. Class names start `sl-<id>-`.
- No `window`/`document` at module top level (the server bundle imports these files).
- Real behaviour, not pictures: every control changes the real setting.
- English and Hebrew interface (RTL; `Sefaria.interfaceLang`), desktop and narrow screens (`multiPanel` false).
- Real `<button>`, `<a href>`, `<input>`; `aria-label` on icon-only buttons; `aria-expanded` on disclosures;
  Escape and outside click close popovers.
