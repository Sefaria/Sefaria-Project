<!-- prettier-ignore-start -->

# Hebrew screen reader names in the display menu

The plan as it was approved: its goal, decisions, checks, steps and scope. Code wrote this file, and an edit here changes nothing. A change of the plan needs an addition and a person's yes.

## Goal

In the Hebrew interface, a person using a screen reader hears the display menu's font size buttons, its Font size and Layout sections, and its Source and Translation choices in Hebrew. The English interface keeps today's names.

reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.tsx:123 and lines 81, 124 and 128 give fixed English aria-labels, whatever the interface language is. Source and Translation are different: their English ariaLabel is never put on the button, so their name is already the visible Hebrew word.

## Who said yes

- The plan, version 1, approved by yotam on 2026-12-30 09:14 UTC. Hash: `8dfa09cb6c90181fd7455beb5ee8fc8b328b0c77d2ba0e2f5776b8f4caac4c9d`

## Decisions

- D1 Hebrew words for the two font size buttons **a, The words of the current reader: הקטן גופן and הגדל גופן** (suggested, and accepted with the plan)
  - The buttons show only an icon, so there is no visible Hebrew word to copy. The current sefaria.org reader already has Hebrew names for the same two buttons.
  - These are the words a Hebrew screen reader user hears.
  - a, The words of the current reader: הקטן גופן and הגדל גופן; gain: Same words as sefaria.org, already in its Hebrew strings, and they match the visible גודל גופן.; cost: They say "font", where the English names here say "text".; this was suggested
  - b, New words, closer to the English: טקסט קטן יותר and טקסט גדול יותר; gain: A literal match of "Smaller text" and "Larger text".; cost: New wording that differs from sefaria.org and needs a Hebrew reader's check.

## How we know that it works

- V1 In the Hebrew interface the two font size buttons, the Font size and Layout sections, and the Source and Translation choices have Hebrew accessible names.
  - Checked: `unit-targets`, `stories-targets`, `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.names.test.tsx`, `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.stories.tsx`
  - One sees: In the Hebrew interface, the menu's controls and sections are found by role with the names הקטן גופן, הגדל גופן, גודל גופן, פריסה, מקור and תרגום, and none is found by the six English names.
  - Passes when: The new test and the HebrewInterface story, which looks the names up in a browser, both pass.
  - If not: Correct the name that is still English in DisplaySettingsMenu.tsx, and run both again.
- V2 In the English interface the six names are unchanged: Smaller text, Larger text, Font size, Layout, Source, Translation.
  - Checked: `unit-targets`, `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.names.test.tsx`, `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.test.tsx`
  - One sees: In the English interface, the same controls and sections are found by role with exactly today's English names.
  - Passes when: The English cases of the new test pass, and the existing test file passes without an edit.
  - If not: Put back the exact English name; do not change the existing tests.
- V3 The display menu looks and works as before.
  - Checked: `unit-targets`, `stories-targets`, `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.test.tsx`, `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.stories.tsx`
  - One sees: The existing tests of the menu's controls pass, every story of the menu renders with its accessibility checks, and the diff has no change to CSS, visible words or handlers.
  - Passes when: All pass, with the existing test file unedited.
  - If not: Undo whatever changed beyond the four aria-labels.

## Steps

### S1 Make the four fixed English names follow the interface language

In DisplaySettingsMenu.tsx use the \`he\` value the component already has for the aria-labels of the Layout section (פריסה, its visible word), the Font size section (גודל גופן, its visible word) and the two font size buttons (words of D1). Keep the English strings as they are. Leave Source and Translation as they are: SegmentedControl names them from the visible text. In a new test file, tagged with the atlas ids TXD-036 and TXD-041, check all six names by role in both interface languages, and that the English ones are absent in Hebrew. Give the existing HebrewInterface story a play function that looks up the six Hebrew names.

Files: `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.tsx`, `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.names.test.tsx`, `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.stories.tsx`

Proves V1, V2, V3.

Done when: The six names are Hebrew in the Hebrew interface and unchanged in the English one.

- `unit-targets` `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.names.test.tsx` `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.test.tsx`, fails before the change
- `stories-targets` `reader-next/src/ui/DisplaySettingsMenu/DisplaySettingsMenu.stories.tsx`
- `types`
- `atlas-tags`

## In scope

- The accessible names of the two font size buttons and of the Font size and Layout sections, in Hebrew in the Hebrew interface
- Tests that the names of Source and Translation are Hebrew in the Hebrew interface; they already are, so their code stays as it is

## Out of scope

- The other English names in the same menu: the names of the two choice groups ("Source-translation toggle", "text layout toggle") and of the layout icon buttons (such as "Show Text Segmented").: The story lists six names and these are not among them. The layout icon names are also visible tooltips, so changing them changes what people see. Look again when: A person wants the whole menu in Hebrew for screen readers; sefaria.org already has Hebrew words for all of them.
- The English names of the "Session recording" and "Interactive page" sections.: The story does not list them, and they belong to optional entries that are not in sefaria.org's menu. Look again when: These entries are offered to readers in the Hebrew interface.

<!-- prettier-ignore-end -->
