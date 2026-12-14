# Approved by Penina Levy in chat, 2026-12-14.
# Shortcut: https://app.shortcut.com/sefaria/story/49379
# Implementation: https://github.com/Sefaria/Sefaria-Project/pull/4279
#
# Interface text is written as its Weblate key, never its wording, so a copy change in Weblate doesn't break a story.
# The keys come from Weblate PR #4278 (reader_controls.change_translation, reader_controls.change_translation_short).
# The steps "I see the interface text {key}", "I do not see the interface text {key}" and "I click the interface
# text {key}" look the key up in the current interface language (en.json / he.json) and find that wording on the page.
# Quoted values that are not keys (refs, URLs) are plain text. The removed banner's question is plain text: its
# string leaves the codebase with it.
#
# Phone = a phone-sized window with a phone user agent (@mobile); desktop = 1280px wide unless a scenario says otherwise.
@sc-49379
Feature: Change translation link in the reader header
  Readers switch translations from a "Change translation" link next to the version title in the reader header.
  It replaces the "Want to change the translation?" banner, which took space under the header.

  Background:
    Given I am a logged-out visitor

  # ─── Where the link shows ──────────────────────────────────────────────────────────────────────────────────────

  Scenario Outline: The link shows when a translation is shown
    When I open the Library page "<path>"
    Then I see the interface text "reader_controls.change_translation" next to the version title

    Examples:
      | path               |
      | /Genesis.1?lang=en |
      | /Genesis.1?lang=bi |

  Scenario: No link when only the Hebrew is shown
    When I open the Library page "/Genesis.1?lang=he"
    Then I do not see the interface text "reader_controls.change_translation"

  Scenario: No link on a sheet
    When I open a source sheet
    Then I do not see the interface text "reader_controls.change_translation"

  Scenario: No link in a Siddur, but the version title still shows
    When I open the Library page "/Siddur_Ashkenaz,_Weekday,_Shacharit,_Preparatory_Prayers,_Modeh_Ani?lang=en"
    Then I see the version title in the reader header
    But I do not see the interface text "reader_controls.change_translation"

  # Only the Siddurim lose the link; other books in the Liturgy category keep it.
  Scenario: Liturgy that isn't a Siddur keeps the link
    When I open the Library page "/Pesach_Haggadah,_Kadesh?lang=en"
    Then I see the interface text "reader_controls.change_translation"

  Scenario: The link is in Hebrew in the Hebrew interface
    Given the interface language is Hebrew
    When I open the Library page "/Genesis.1?lang=en"
    Then I see the interface text "reader_controls.change_translation"

  # ─── What it does ──────────────────────────────────────────────────────────────────────────────────────────────

  Scenario: Clicking the link opens the list of translations
    When I open the Library page "/Genesis.1?lang=en"
    And I click the interface text "reader_controls.change_translation"
    Then the resources panel opens on the list of translations for "Genesis 1"

  Scenario: The link works from the keyboard
    When I open the Library page "/Genesis.1?lang=en"
    And I move focus to the interface text "reader_controls.change_translation" and press Enter
    Then the resources panel opens on the list of translations for "Genesis 1"

  # ─── Short label ───────────────────────────────────────────────────────────────────────────────────────────────

  @mobile
  Scenario: On a phone the link shows the short label, and screen readers hear the full one
    When I open the Library page "/Genesis.1?lang=en"
    Then I see the interface text "reader_controls.change_translation_short"
    And a screen reader hears the interface text "reader_controls.change_translation" for the link

  Scenario: In a desktop window 842px wide or less the link shows the short label
    Given the window is 842px wide
    When I open the Library page "/Genesis.1?lang=en"
    Then I see the interface text "reader_controls.change_translation_short"

  # The label follows each reader panel's width, not how many panels are open: 600px or less gets the short label.
  Scenario Outline: A reader panel 600px wide or less shows the short label
    Given I have <panels> reader panels open side by side, each <width>px wide
    When I open "Genesis 1" in English in each panel
    Then each reader panel shows the interface text "<label>"

    Examples:
      | panels | width | label                                    |
      | 2      | 640   | reader_controls.change_translation       |
      | 2      | 600   | reader_controls.change_translation_short |
      | 3      | 427   | reader_controls.change_translation_short |

  # ─── Long version titles ───────────────────────────────────────────────────────────────────────────────────────

  Scenario: A long version title is cut off and the link stays visible
    Given the reader panel is narrow enough to cut off the version title of "Berakhot 2a"
    When I open "Berakhot 2a" in English
    Then the version title ends with "…"
    And I see the interface text "reader_controls.change_translation_short"

  Scenario: Hovering a cut-off version title shows the full name
    Given the reader panel is narrow enough to cut off the version title of "Berakhot 2a"
    When I open "Berakhot 2a" in English
    And I hover over the version title
    Then I see a tooltip with the full version title

  Scenario: Escape hides the version title tooltip
    Given the reader panel is narrow enough to cut off the version title of "Berakhot 2a"
    And I open "Berakhot 2a" in English
    And I hover over the version title
    When I press Escape
    Then I do not see the version title tooltip

  Scenario: A version title that fits has no tooltip
    When I open the Library page "/Genesis.1?lang=en"
    And I hover over the version title
    Then I do not see the version title tooltip

  # ─── Banners ───────────────────────────────────────────────────────────────────────────────────────────────────

  # The banner used to show on Tanakh, Mishnah and Talmud when a translation was displayed.
  Scenario Outline: The "Want to change the translation?" banner no longer appears
    When I open the Library page "<path>"
    Then I do not see "Want to change the translation?"

    Examples:
      | path                        |
      | /Genesis.1?lang=en          |
      | /Mishnah_Berakhot.1?lang=bi |
      | /Berakhot.2a?lang=en        |

  Scenario: The translation-language preference banner is kept
    Given I am visiting from France
    When I open the Library page "/Genesis.1?lang=en"
    Then I see the banner asking whether I prefer French translations when available
    And I see the interface text "reader_controls.change_translation"
