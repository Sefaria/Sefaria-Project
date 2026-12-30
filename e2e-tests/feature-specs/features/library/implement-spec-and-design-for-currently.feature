# Approved by Penina Levy in the review sheet "Currently Learning behavior stories: test review", 2026-12-14.
# Product spec: https://docs.google.com/document/d/1B-EQ_rU-dXZvU5g3lUNJ6sfWV3_4Ctv9Vo1XV2uVmUc (Spec tab).
#
# Interface text is written as its Weblate key, never its wording, so a copy change in Weblate doesn't break a story.
# The steps "I see the interface text {key}", "I do not see the interface text {key}" and "I click the interface
# text {key}" look the key up in the current interface language (en.json / he.json) and find that wording on the page.
# Quoted values that are not keys (refs, URLs, places like "6:3") are plain text.
# The Save sign-up modal's copy is not in Weblate (signupModalContent.js), so MODAL-1 names no wording.
#
# Phone = a phone-sized window with a phone user agent (@mobile); desktop = 1280px wide unless a scenario says otherwise.
# "N minutes/hours ago" needs the test to control the clock or the saved place's time.
@sc-49385
Feature: Currently Learning
  Sefaria keeps the reader's place in every text they're learning and brings them back to it: on the library
  homepage, from a history icon in the header, on the History page, and with a welcome back card. Logged-out
  readers get only their most recent text and are invited to sign up to keep their place in all of them.

  # ─── Rows ──────────────────────────────────────────────────────────────────────────────────────────────────────

  # ROW-1
  Scenario: A row shows the title, the place without the book name, and the day
    Given I am logged in
    And I read "Genesis 6:3" today
    When I open the history list
    Then the row for "Genesis" shows the place "6:3"
    And the row for "Genesis" shows the interface text "currently_learning.today"

  # ROW-1
  @mobile
  Scenario: Phone homepage rows show the title and place only
    Given I am logged in
    And I read "Genesis 6:3" today
    When I open the Library page "/texts"
    Then the row for "Genesis" shows the place "6:3"
    And the row for "Genesis" does not show the day or the interface text "currently_learning.place_label"
    But a screen reader hears the day and the interface text "currently_learning.place_label" for that row

  # ROW-2
  # Amended 2026-12-22 (sc-49385): the year shows only once that month has come round again (12+ calendar months back), not whenever it isn't this year, approved by Penina Levy
  Scenario: The day is a date when it isn't today, with the year only from 12 calendar months back
    Given I am logged in
    And today is December 21, 2026
    And I read "Genesis 6:3" on November 29, 2026
    And I read "Exodus 3:1" on January 5, 2026
    And I read "Leviticus 1:1" on December 30, 2025
    When I open the history list
    Then the row for "Genesis" shows "Nov 29"
    And the row for "Exodus" shows "Jan 5"
    And the row for "Leviticus" shows "Dec 30, 2025"

  # ROW-2
  # Amended 2026-12-22 (sc-49385): new scenario, last month's date has no year in January, approved by Penina Levy
  Scenario: In January, last December's date has no year
    Given I am logged in
    And today is January 5, 2027
    And I read "Genesis 6:3" on December 30, 2026
    When I open the history list
    Then the row for "Genesis" shows "Dec 30"
    And the row for "Genesis" does not show "2026"

  # ROW-3
  Scenario: A complex text's place drops the book name before the comma
    Given I am logged in
    And I read "Zohar, Bereshit 102:448"
    When I open the history list
    Then the row for "Zohar" shows the place "Bereshit 102:448"

  # ROW-4
  Scenario: Long titles and places are cut off with an ellipsis and no hover text
    Given I am logged in
    And I read a text with a title too long for its row
    When I open the history list
    Then the row's title ends with "…"
    And the row has no hover text

  # ROW-5
  Scenario: Clicking a row opens the text at the saved place in the version that was open
    Given I am logged in
    And I read "Genesis 6:3" in a non-default English version
    When I open the history list
    And I click the row for "Genesis"
    Then the reader opens at "Genesis 6:3"
    And the same English version is open

  # ROW-6
  Scenario: Most recently read text comes first, one row per text
    Given I am logged in
    And I read "Genesis 1:1", then "Exodus 3:1", then "Genesis 6:3"
    When I open the history list
    Then the rows are "Genesis" then "Exodus"
    And there is one row for "Genesis"

  # ROW-7
  Scenario: Sheets and texts read only in the resources panel are left out
    Given I am logged in
    And I read a source sheet
    And I read "Rashi on Genesis 1:1" only in the resources panel beside "Genesis 1"
    When I open the history list
    Then I do not see a row for the sheet
    And I do not see a row for "Rashi on Genesis"

  # ROW-8
  Scenario: The saved place is the last segment the reader settled on
    Given I am logged in
    When I open the Library page "/Genesis.6"
    And I scroll to "Genesis 6:5" and stay there
    And I open the history list
    Then the row for "Genesis" shows the place "6:5"

  # ROW-8
  # Amended 2026-12-22 (sc-49385): logged out too (the build saved the chapter, "6", not "6:1"), approved by Penina Levy
  Scenario Outline: A whole-section read is saved as its first segment
    Given I am <who>
    When I open the Library page "/Genesis.6" without moving
    And I open the history list
    Then the row for "Genesis" shows the place "6:1"

    Examples:
      | who                  |
      | logged in            |
      | a logged-out visitor |

  # ROW-8
  # Amended 2026-12-22 (sc-49385): new scenario, a text opened from inside the site is saved once the reader stays on it, without scrolling (the build saved nothing until a scroll), approved by Penina Levy
  Scenario Outline: A chapter opened from the book's page is saved once I stay on it, without scrolling
    Given I am <who>
    And I have read nothing
    When I open the Library page "/Genesis"
    And I click the chapter "6" link
    And I stay on it without scrolling for 10 seconds
    And I open the history list
    Then the row for "Genesis" shows the place "6:1"

    Examples:
      | who                  |
      | logged in            |
      | a logged-out visitor |

  # ─── Library homepage ──────────────────────────────────────────────────────────────────────────────────────────

  # HOME-1
  Scenario: The section sits at the top of the library homepage
    Given I am logged in
    And I have read "Genesis 6:3"
    When I open the Library page "/texts"
    Then I see the interface text "currently_learning.title" above the interface text "texts_page.browse_the_library"

  # HOME-2
  Scenario: Logged in with 3 or more texts, desktop shows 3 cards and All history
    Given I am logged in
    And I have read 4 texts
    When I open the Library page "/texts"
    Then I see 3 Currently Learning cards
    And I see the interface text "currently_learning.all_history_link" with the count "(4)"

  # HOME-2
  @mobile
  Scenario: Logged in with 3 or more texts, phone shows 3 rows and All history
    Given I am logged in
    And I have read 4 texts
    When I open the Library page "/texts"
    Then I see 3 Currently Learning rows
    And I see the interface text "currently_learning.all_history_link" with the count "(4)"

  # HOME-3
  Scenario: Logged in with 1 or 2 texts, desktop fills the row with a dashed box
    Given I am logged in
    And I have read 1 text
    When I open the Library page "/texts"
    Then I see 1 Currently Learning card
    And I see the interface text "currently_learning.empty_slot"

  # HOME-4
  @mobile
  Scenario: Logged in with 1 text, phone shows the row and All history only
    Given I am logged in
    And I have read 1 text
    When I open the Library page "/texts"
    Then I see 1 Currently Learning row
    And I see the interface text "currently_learning.all_history_link"
    And I do not see the interface text "currently_learning.empty_slot"

  # HOME-5
  Scenario: Logged out, desktop shows the most recent text and the sign-up box
    Given I am a logged-out visitor
    And I read "Genesis 6:3", then "Exodus 3:1"
    When I open the Library page "/texts"
    Then I see 1 Currently Learning card, for "Exodus"
    And I see the interface text "currently_learning.signup_slot.title"
    And I see the interface text "currently_learning.signup_link"
    And I see the interface text "currently_learning.signup_slot.after_link"
    And I do not see the interface text "currently_learning.all_history_link"

  # HOME-5
  @mobile
  Scenario: Logged out, phone shows the most recent text and one sign-up line
    Given I am a logged-out visitor
    And I read "Genesis 6:3", then "Exodus 3:1"
    When I open the Library page "/texts"
    Then I see 1 Currently Learning row, for "Exodus"
    And I see the interface text "currently_learning.signup_link"
    And I see the interface text "currently_learning.signup_slot.after_link"
    And I do not see the interface text "currently_learning.all_history_link"

  # HOME-5
  @mobile
  Scenario: Logged out in Hebrew, the phone sign-up line starts with its lead-in
    Given I am a logged-out visitor
    And the interface language is Hebrew
    And I have read "Genesis 6:3"
    When I open the Library page "/texts"
    Then the sign-up line starts with the interface text "currently_learning.signup_link_lead"

  # HOME-6
  Scenario: The homepage sign-up link goes to sign-up and back, and can't be dismissed
    Given I am a logged-out visitor
    And I have read "Genesis 6:3"
    When I open the Library page "/texts"
    Then the sign-up prompt has no close button
    When I click the interface text "currently_learning.signup_link"
    Then I am on the sign-up page
    And signing up brings me back to "/texts"

  # HOME-7
  Scenario Outline: Nothing read hides the section
    Given I am <who>
    And I have read nothing
    When I open the Library page "/texts"
    Then I do not see the interface text "currently_learning.title"

    Examples:
      | who                 |
      | logged in           |
      | a logged-out visitor |

  # HOME-8
  Scenario: Tablet width shows one row of 2 cards
    Given I am logged in
    And my window is 1000 pixels wide
    And I have read 3 texts
    When I open the Library page "/texts"
    Then I see 2 Currently Learning cards in one row
    And the third text is not shown

  # HOME-9
  Scenario: No section in a compare panel
    Given I am logged in
    And I have read "Genesis 6:3"
    When I open the Library page "/Genesis.1"
    And I open the library homepage in a compare panel
    Then the compare panel does not show the interface text "currently_learning.title"

  # HOME-10
  Scenario: All history counts texts up to 20 and goes to the History page
    Given I am logged in
    And I have read 12 texts
    When I open the Library page "/texts"
    Then I see the interface text "currently_learning.all_history_link" with the count "(12)"
    When I click the interface text "currently_learning.all_history_link"
    Then the address contains "/history"

  # HOME-10
  Scenario: All history reads 20+ past 20 texts
    Given I am logged in
    And I have read 25 texts
    When I open the Library page "/texts"
    Then I see the interface text "currently_learning.all_history_link" with the count "(20+)"

  # ─── History icon ──────────────────────────────────────────────────────────────────────────────────────────────

  # ICON-1
  Scenario: Desktop, the history icon is in the site header next to Saved and opens a dropdown
    Given I am logged in
    When I open the Library page "/texts"
    Then I see the history icon in the site header next to the interface text "common.saved"
    When I click the history icon
    Then the history list opens as a dropdown

  # ICON-1
  Scenario Outline: The history icon is on every library page
    Given I am logged in
    When I open the Library page "<path>"
    Then I see the history icon

    Examples:
      | path                 |
      | /texts               |
      | /texts/Tanakh        |
      | /Genesis             |
      | /Genesis.1           |
      | /saved               |

  # ICON-2
  @mobile
  Scenario: Phone, the history icon ends the mobile site header and opens a side sheet
    Given I am logged in
    When I open the Library page "/texts"
    Then I see the history icon at the end of the site header
    When I click the history icon
    Then the history list opens as a side sheet from the trailing edge over a dimmed page

  # ICON-2
  @mobile
  Scenario: Phone, in the reader the history icon is in the reader bar
    Given I am logged in
    When I open the Library page "/Genesis.1"
    Then I see the history icon in the reader bar

  # ICON-3
  Scenario: No history icon in Voices
    Given I am logged in
    When I open the Voices page "/topics"
    Then I do not see the history icon

  # ICON-4
  Scenario: The list reloads on every open
    Given I am logged in
    And I have read "Genesis 6:3"
    When I open the history list
    And I close the history list
    And I read "Exodus 3:1"
    And I open the history list
    Then the first row is "Exodus"

  # ICON-5
  Scenario: Opening the list closes the welcome back card
    Given I am logged in
    And I see the welcome back card
    When I open the history list
    Then I do not see the interface text "currently_learning.welcome.title"

  # ICON-5
  Scenario: Opening the list closes the first-read note
    Given I am logged in
    And I see the first-read note
    When I open the history list
    Then I do not see the interface text "currently_learning.first_read.title"

  # ─── The list (desktop dropdown and phone sheet) ───────────────────────────────────────────────────────────────

  # LIST-1
  Scenario: Logged in with 2 or more texts, the dropdown shows up to 5 rows and All history
    Given I am logged in
    And I have read 7 texts
    When I open the history list
    Then I see 5 rows
    And I see the interface text "currently_learning.all_history_link" with the count "(7)"

  # LIST-2
  @mobile
  Scenario: The phone sheet shows as many rows as fit above All history
    Given I am logged in
    And I have read 20 texts
    When I open the history list
    Then the rows fill the sheet above the interface text "currently_learning.all_history_link" without overlapping it
    When I rotate the phone to landscape
    Then the rows are measured again and still fit above the interface text "currently_learning.all_history_link"

  # LIST-3
  Scenario: Logged in with 1 text, the list shows the row, the dashed box and All history
    Given I am logged in
    And I have read 1 text
    When I open the history list
    Then I see 1 row
    And I see the interface text "currently_learning.empty_slot"
    And I see the interface text "currently_learning.all_history_link"

  # LIST-4
  Scenario: Logged in with nothing read, the list explains and shows 3 sample rows
    Given I am logged in
    And I have read nothing
    When I open the history list
    Then I see the interface text "currently_learning.empty_state"
    And I see the interface text "currently_learning.sample_row.title_1"
    And I see the interface text "currently_learning.sample_row.title_2"
    And I see the interface text "currently_learning.sample_row.title_3"
    And I see the interface text "currently_learning.sample_row.place"
    And I do not see the interface text "currently_learning.all_history_link"

  # LIST-5
  Scenario: Logged out with 1 text, the list shows the row, the sign-up line and the buttons
    Given I am a logged-out visitor
    And I have read "Genesis 6:3"
    When I open the history list
    Then I see 1 row, for "Genesis"
    And I see the interface text "currently_learning.logged_out_panel.signup_prompt"
    And I see the Google, Apple and email sign-in buttons

  # LIST-6
  Scenario: Logged out with nothing read, the list explains and pitches an account
    Given I am a logged-out visitor
    And I have read nothing
    When I open the history list
    Then I see the interface text "currently_learning.logged_out_panel.note"
    And I see the interface text "currently_learning.sample_row.title_1"
    And I see the interface text "currently_learning.sample_row.place"
    And I see the interface text "currently_learning.logged_out_panel.signup_prompt"
    And I see the Google, Apple and email sign-in buttons

  # LIST-7
  Scenario Outline: The list's sign-in buttons go to sign-in and come back to this page
    Given I am a logged-out visitor
    And I have read "Genesis 6:3"
    When I open the Library page "/Exodus.1"
    And I open the history list
    And I click the <button> sign-in button
    Then I am on <destination>
    And finishing brings me back to "/Exodus.1"

    Examples:
      | button | destination           |
      | email  | the registration page |

    # Amended 2026-12-22 (sc-49385): Google and Apple can't run in CI (real accounts, captcha), so they're checked by hand, approved by Penina Levy
    @manual
    Examples:
      | button | destination                                          |
      | Google | Google's log-in, which logs in or creates an account |
      | Apple  | Apple's log-in, which logs in or creates an account  |

  # LIST-8
  @mobile
  Scenario Outline: The phone sheet closes
    Given I am logged in
    And I have read "Genesis 6:3"
    And the history list is open
    When I <action>
    Then the history list is closed

    Examples:
      | action                    |
      | click the × button        |
      | press Escape              |
      | tap outside the sheet     |
      | click the row for "Genesis" |

  # LIST-9
  Scenario: Screen readers skip the sample rows
    Given I am logged in
    And I have read nothing
    When I open the history list
    Then the sample rows are hidden from screen readers

  # LIST-10
  @mobile
  Scenario: Keyboard focus stays inside the open phone sheet
    Given I am logged in
    And I have read "Genesis 6:3"
    When I open the history list
    And I press Tab past the last control in the sheet
    Then focus moves to the first control in the sheet

  # ─── Loading and errors ────────────────────────────────────────────────────────────────────────────────────────

  # LOAD-1
  # Amended 2026-12-22 (sc-49385): new scenario, an opened list shows what's on hand at once and refreshes quietly, with no "Loading…" (the build flashed it on every open), approved by Penina Levy
  Scenario: Reopening the list shows the last list at once, with no loading text
    Given I am logged in
    And I have read "Genesis 6:3"
    And I opened the history list earlier on this page
    And my history is slow to load
    When I open the history list
    Then I see the row for "Genesis" at once
    And I never see the interface text "currently_learning.loading"

  # LOAD-1
  # Amended 2026-12-22 (sc-49385): new scenario, a quiet refresh swaps in what changed, approved by Penina Levy
  Scenario: The quiet refresh brings in a text read since the list last showed
    Given I am logged in
    And I have read "Genesis 6:3"
    And I opened the history list earlier on this page
    And since then I read "Exodus 3:1" in another tab
    When I open the history list
    Then I see the row for "Genesis" at once
    And then the first row is "Exodus"
    And I see the interface text "currently_learning.all_history_link" with the count "(2)"

  # LOAD-2
  # Amended 2026-12-22 (sc-49385): new scenario, with nothing on hand the list keeps its size, heading and All history while it loads, approved by Penina Levy
  Scenario: The first open with nothing on hand shows the list's frame, not loading text
    Given I am logged in
    And I have read "Genesis 6:3"
    And my history is slow to load
    When I open the Library page "/Genesis.1"
    And I open the history list
    Then I see the interface text "currently_learning.title"
    And I see the interface text "currently_learning.all_history_link"
    And I do not see the interface text "currently_learning.loading"
    And I do not see the interface text "currently_learning.empty_state"
    And when my history arrives I see the row for "Genesis"

  # ERR-1
  # Amended 2026-12-22 (sc-49385): new scenario, a failed load shows an error with Try again instead of the empty state, approved by Penina Levy
  Scenario Outline: A failed load shows an error with Try again
    Given I am logged in
    And I have read "Genesis 6:3"
    And my history fails to load
    When I open <where>
    Then I see the interface text "currently_learning.load_error"
    And I see the interface text "currently_learning.try_again"
    And I do not see the interface text "currently_learning.empty_state"
    When my history loads again
    And I click the interface text "currently_learning.try_again"
    Then I see the row for "Genesis"

    Examples:
      | where                         |
      | the history list              |
      | the Library page "/history"   |

  # ERR-1
  # Amended 2026-12-22 (sc-49385): new scenario, the same error in the phone sheet, approved by Penina Levy
  @mobile
  Scenario: A failed load in the phone sheet shows an error with Try again
    Given I am logged in
    And I have read "Genesis 6:3"
    And my history fails to load
    When I open the history list
    Then I see the interface text "currently_learning.load_error"
    And I see the interface text "currently_learning.try_again"

  # ERR-2
  # Amended 2026-12-22 (sc-49385): new scenario, a failed refresh keeps a list already shown, approved by Penina Levy
  Scenario: A failed refresh keeps the list already shown
    Given I am logged in
    And I have read "Genesis 6:3"
    And I opened the history list earlier on this page
    And my history now fails to load
    When I open the history list
    Then I see the row for "Genesis"
    And I do not see the interface text "currently_learning.load_error"

  # ERR-3
  # Amended 2026-12-22 (sc-49385): new scenario, a failed load hides the homepage section, as when there's nothing to show, approved by Penina Levy
  Scenario: A failed load hides the homepage section
    Given I am logged in
    And I have read "Genesis 6:3"
    And my history fails to load
    When I open the Library page "/Genesis.1"
    And I click the Texts link in the site header
    Then I see the interface text "texts_page.browse_the_library"
    And I do not see the interface text "currently_learning.title"
    And I do not see the interface text "currently_learning.load_error"

  # ─── History page ──────────────────────────────────────────────────────────────────────────────────────────────

  # HIST-1
  Scenario: The History page opens on Texts, 10 at first
    Given I am logged in
    And I have read 15 texts
    When I open the Library page "/history"
    Then the interface text "currently_learning.history_tabs.texts" tab is selected
    And I see 10 rows, one per text

  # HIST-2
  Scenario: Show more adds 10 rows and disappears when there are no more
    Given I am logged in
    And I have read 15 texts
    When I open the Library page "/history"
    And I click the interface text "currently_learning.show_more"
    Then I see 15 rows
    And I do not see the interface text "currently_learning.show_more"

  # HIST-3
  Scenario: All activity lists every saved place, joining back-to-back saves in one text
    Given I am logged in
    And I read "Genesis 1:1", then "Genesis 1:5", then "Exodus 3:1", then "Genesis 6:3"
    When I open the Library page "/history"
    And I click the interface text "currently_learning.history_tabs.activity"
    Then I see the entries "Genesis 6:3", "Exodus 3:1", "Genesis 1:5" in that order
    And I do not see an entry for "Genesis 1:1"

  # HIST-3
  Scenario: All activity shows 10 at a time
    Given I am logged in
    And I have 15 activity entries
    When I open the Library page "/history"
    And I click the interface text "currently_learning.history_tabs.activity"
    Then I see 10 entries
    When I click the interface text "currently_learning.show_more"
    Then I see 15 entries

  # HIST-4
  Scenario: Texts rows match the list's rows and don't expand
    Given I am logged in
    And I read "Genesis 6:3" today
    When I open the Library page "/history"
    Then the row for "Genesis" shows the place "6:3" and the interface text "currently_learning.today"
    And the row for "Genesis" has no expand control

  # HIST-5
  # Amended 2026-12-22 (sc-49385): with nothing read there are no Texts / All activity tabs, only the line under the page title, approved by Penina Levy
  Scenario: Nothing read shows an empty-state line and no tabs
    Given I am logged in
    And I have read nothing
    When I open the Library page "/history"
    Then I see an empty-state line instead of rows
    And I do not see the interface text "currently_learning.history_tabs.texts"
    And I do not see the interface text "currently_learning.history_tabs.activity"

  # HIST-5
  # Amended 2026-12-22 (sc-49385): new scenario, the tabs come back once there's a text, approved by Penina Levy
  Scenario: The tabs show once a text has been read
    Given I am logged in
    And I have read nothing
    When I read "Genesis 6:3"
    And I open the Library page "/history"
    Then the interface text "currently_learning.history_tabs.texts" tab is selected
    And the row for "Genesis" shows the place "6:3"

  # HIST-6
  Scenario: Logged out, the History page asks to log in
    Given I am a logged-out visitor
    When I open the Library page "/history"
    Then I am asked to log in

  # HIST-7
  # Amended 2026-12-30 (sc-49385): the Notes tab is only in the Library (Voices has just Saved and History), so its icon is checked there only, approved by Penina Levy
  Scenario Outline: The Saved and History tabs use the new icons
    Given I am logged in
    When I open the <site> page "/history"
    Then the interface text "common.saved" tab has a star icon
    And the interface text "common.history" tab has a history icon

    Examples:
      | site    |
      | Library |
      | Voices  |

  # HIST-7
  # Amended 2026-12-30 (sc-49385): split out of the scenario above, Library only, approved by Penina Levy
  Scenario: The Library's Notes tab uses the new icon
    Given I am logged in
    When I open the Library page "/history"
    Then the interface text "user_history_panel.notes" tab has a pen icon

  # HIST-8
  Scenario: Voices History is unchanged
    Given I am logged in
    When I open the Voices page "/history"
    Then I see one history list that loads more as I scroll
    And I do not see the interface text "currently_learning.history_tabs.texts"

  # ─── First-read note ───────────────────────────────────────────────────────────────────────────────────────────

  # FIRST-1
  Scenario Outline: The first saved place ever shows the first-read note
    Given I am <who>
    And no place has ever been saved for me
    When I open the Library page "/Genesis.1"
    And I stay 30 seconds
    Then I see the interface text "currently_learning.first_read.title"
    And I see the interface text "currently_learning.first_read.body"
    And the note points to the history icon

    Examples:
      | who                 |
      | logged in           |
      | a logged-out visitor |

  # FIRST-1
  Scenario: No first-read note before 30 seconds
    Given I am logged in
    And no place has ever been saved for me
    When I open the Library page "/Genesis.1"
    And I stay 20 seconds
    Then I do not see the interface text "currently_learning.first_read.title"

  # FIRST-2
  Scenario Outline: The first-read note shows only once, in any text
    Given I am <who>
    And I have seen the first-read note
    When I open the Library page "/Exodus.1"
    And I stay 30 seconds
    Then I do not see the interface text "currently_learning.first_read.title"

    Examples:
      | who                 |
      | logged in           |
      | a logged-out visitor |

  # FIRST-3
  Scenario: The first-read note closes after about 8 seconds
    Given I am logged in
    And I see the first-read note
    When 9 seconds pass
    Then I do not see the interface text "currently_learning.first_read.title"

  # FIRST-3
  Scenario: The first-read note waits while hovered
    Given I am logged in
    And I see the first-read note
    When I hover over the note for 10 seconds
    Then I see the interface text "currently_learning.first_read.title"

  # FIRST-3
  Scenario: The first-read note closes with ✕
    Given I am logged in
    And I see the first-read note
    When I click the note's close button
    Then I do not see the interface text "currently_learning.first_read.title"

  # FIRST-4
  Scenario: The history icon is active while the first-read note shows
    Given I am logged in
    When I see the first-read note
    Then the history icon is in its active state

  # ─── Welcome back card ─────────────────────────────────────────────────────────────────────────────────────────

  # WB-1
  Scenario: Returning to a text away from my place shows the welcome back card
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.12"
    Then I see the interface text "currently_learning.welcome.title"
    And I see the interface text "currently_learning.welcome.book_lead" followed by "Exodus 3:1"
    And I see the interface text "currently_learning.welcome.go_button"
    And the card has a close button
    And the card points to the history icon

  # WB-1
  # Amended 2026-12-22 (sc-49385): new scenario, the card waits about 3 seconds so it doesn't land as the page does (was: right away), approved by Penina Levy
  Scenario: The welcome back card waits about 3 seconds before it shows
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.12"
    Then I do not see the interface text "currently_learning.welcome.title" for the first 2 seconds
    And within 5 seconds I see the interface text "currently_learning.welcome.title"

  # WB-2
  Scenario: Logged in, the card's last line points to the history icon
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.12"
    Then I see the interface text "currently_learning.welcome.icon_hint_before"
    And I see the history icon inside the card
    And I see the interface text "currently_learning.welcome.icon_hint_after"

  # WB-3
  Scenario: Logged out, the card's last line invites sign-up
    Given I am a logged-out visitor
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.12"
    Then I see a link with the interface text "currently_learning.welcome.signup_link"
    And I see the interface text "currently_learning.welcome.signup_after_link"

  # WB-4
  Scenario: No card when the saved place is under 30 minutes old
    Given I am logged in
    And I read "Exodus 3:1" 20 minutes ago
    When I open the Library page "/Exodus.3.12"
    Then I do not see the interface text "currently_learning.welcome.title"

  # WB-5
  Scenario: No card when I land fewer than 3 segments from my place
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.3"
    Then I do not see the interface text "currently_learning.welcome.title"

  # WB-5
  Scenario: The card shows when I land 3 or more segments before my place
    Given I am logged in
    And I read "Exodus 3:12" 2 hours ago
    When I open the Library page "/Exodus.3.1"
    Then I see the interface text "currently_learning.welcome.title"

  # WB-6
  Scenario: Arriving on a verse from outside still shows the card
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    When I arrive at "/Exodus.3.12" from a Google search result
    Then I see the interface text "currently_learning.welcome.title"

  # WB-7
  Scenario: Take me there goes to the place from before this visit
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.12"
    And I stay long enough for this visit's place to be saved
    And I click the interface text "currently_learning.welcome.go_button"
    Then the reader is at "Exodus 3:1"

  # WB-8
  Scenario Outline: Logged in, one interaction stops the card for good, for every text
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    And I read "Genesis 6:3" 2 hours ago
    And I open the Library page "/Exodus.3.12"
    When I <interaction>
    And I open the Library page "/Genesis.1.1"
    Then I do not see the interface text "currently_learning.welcome.title"

    Examples:
      | interaction                                                       |
      | click the interface text "currently_learning.welcome.go_button"  |
      | click the card's close button                                     |
      | open the history list                                             |

  # WB-8
  Scenario: Logged in, the stop is kept on the account
    Given I am logged in
    And I closed the welcome back card on another device
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.12"
    Then I do not see the interface text "currently_learning.welcome.title"

  # WB-9
  Scenario: Logged in, 3 ignored appearances stop the card for good
    Given I am logged in
    And the welcome back card has appeared 3 times and I did nothing with it
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.12"
    Then I do not see the interface text "currently_learning.welcome.title"

  # WB-10
  # Amended 2026-12-22 (sc-49385): the card's "Sign up" link also stops the card for good, approved by Penina Levy
  Scenario Outline: Logged out, one interaction stops the card for good in this browser
    Given I am a logged-out visitor
    And I read "Exodus 3:1" 2 hours ago
    And I read "Genesis 6:3" 2 hours ago
    And I open the Library page "/Exodus.3.12"
    When I <interaction>
    And I open the Library page "/Genesis.1.1"
    Then I do not see the interface text "currently_learning.welcome.title"

    Examples:
      | interaction                                                         |
      | click the interface text "currently_learning.welcome.go_button"    |
      | click the card's close button                                       |
      | open the history list                                               |
      | click the interface text "currently_learning.welcome.signup_link"  |

  # WB-10
  # Amended 2026-12-22 (sc-49385): new scenario, "Sign up" closes the card before going to registration, and a card stopped while logged out stays stopped on the account, approved by Penina Levy
  Scenario: Logged out, signing up from the card closes it, and it stays closed on the new account
    Given I am a logged-out visitor
    And I read "Exodus 3:1" 2 hours ago
    And I read "Genesis 6:3" 2 hours ago
    And I open the Library page "/Exodus.3.12"
    When I click the interface text "currently_learning.welcome.signup_link"
    Then I am on the registration page
    When I sign up
    And I open the Library page "/Genesis.1.1"
    Then I do not see the interface text "currently_learning.welcome.title"

  # WB-11
  Scenario: Logged out, the card shows at most once per text per day
    Given I am a logged-out visitor
    And I read "Exodus 3:1" 2 hours ago
    And I opened "/Exodus.3.12" earlier today, saw the welcome back card and did nothing with it
    When I open the Library page "/Exodus.3.20"
    Then I do not see the interface text "currently_learning.welcome.title"

  # WB-12
  Scenario: Logged out, no card for a text read more than 14 days ago
    Given I am a logged-out visitor
    And I read "Exodus 3:1" 15 days ago
    When I open the Library page "/Exodus.3.12"
    Then I do not see the interface text "currently_learning.welcome.title"

  # WB-12
  Scenario: Logged out, no card for a text no longer among the 5 kept
    Given I am a logged-out visitor
    And I read "Exodus 3:1" 2 hours ago
    And then I read 5 other texts
    When I open the Library page "/Exodus.3.12"
    Then I do not see the interface text "currently_learning.welcome.title"

  # WB-13
  Scenario Outline: A site-wide modal or banner skips the card for the whole page load
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    And a <message> shows on the next page load
    When I open the Library page "/Exodus.3.12"
    And I close the <message>
    Then I do not see the interface text "currently_learning.welcome.title"

    Examples:
      | message                |
      | sign-up modal          |
      | campaign banner        |
      | interrupting message   |

  # WB-14
  Scenario: With several panels, the card uses the main panel's text
    Given I am logged in
    And the interface language is English
    And I read "Exodus 3:1" 2 hours ago
    When I open "Exodus 3:12" in the left panel and "Genesis 1" in the right panel
    Then I see the interface text "currently_learning.welcome.book_lead" followed by "Exodus 3:1"

  # WB-14
  Scenario: In Hebrew with several panels, the main panel is the right one
    Given I am logged in
    And the interface language is Hebrew
    And I read "Exodus 3:1" 2 hours ago
    When I open "Genesis 1" in the left panel and "Exodus 3:12" in the right panel
    Then the welcome back card names "Exodus 3:1"

  # WB-15
  Scenario: The card has no timeout
    Given I am logged in
    And I see the welcome back card
    When 60 seconds pass
    Then I see the interface text "currently_learning.welcome.title"

  # WB-16
  Scenario: The card shows above the translation banner
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    When I open a page of "Exodus 3:12" that shows the translation banner
    Then the welcome back card is in front of the translation banner

  # ─── Sign-up step (logged out, after Take me there) ────────────────────────────────────────────────────────────

  # SIGNUP-1
  Scenario: Logged out, Take me there brings the card back as the sign-up step
    Given I am a logged-out visitor
    And I read "Exodus 3:1" 2 hours ago
    And I open the Library page "/Exodus.3.12"
    When I click the interface text "currently_learning.welcome.go_button"
    Then the card hides while the reader moves to "Exodus 3:1"
    And after 1.5 seconds I see the interface text "currently_learning.welcome.signup_step_place" followed by "3:1"
    And I see the interface text "currently_learning.welcome.signup_step_title"
    And I see the Google, Apple and email sign-in buttons
    And the card has a close button

  # SIGNUP-2
  Scenario: Logged in, Take me there just closes the card
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    And I open the Library page "/Exodus.3.12"
    When I click the interface text "currently_learning.welcome.go_button"
    And 3 seconds pass
    Then I do not see the interface text "currently_learning.welcome.signup_step_title"

  # SIGNUP-3
  Scenario: The sign-up step's buttons go to sign-up and back, and the place moves into the account
    Given I am a logged-out visitor
    And I see the sign-up step on "/Exodus.3.1"
    When I click the email sign-in button
    And I sign up
    Then I am back on "/Exodus.3.1"
    And my account's history has "Exodus" at "3:1"

  # SIGNUP-4
  Scenario: The sign-up step closes after about 8 seconds
    Given I am a logged-out visitor
    And I see the sign-up step
    When 9 seconds pass
    Then I do not see the interface text "currently_learning.welcome.signup_step_title"

  # SIGNUP-4
  Scenario: The sign-up step waits while focused
    Given I am a logged-out visitor
    And I see the sign-up step
    When I move keyboard focus into the sign-up step and wait 10 seconds
    Then I see the interface text "currently_learning.welcome.signup_step_title"

  # SIGNUP-4
  Scenario Outline: The sign-up step closes with ✕ or when the list opens
    Given I am a logged-out visitor
    And I see the sign-up step
    When I <action>
    Then I do not see the interface text "currently_learning.welcome.signup_step_title"

    Examples:
      | action                         |
      | click the card's close button  |
      | open the history list          |

  # SIGNUP-4
  Scenario: The sign-up step shows once per welcome back card
    Given I am a logged-out visitor
    And I saw the sign-up step on "/Exodus.3.1"
    When I reload the page
    Then I do not see the interface text "currently_learning.welcome.signup_step_title"

  # ─── Logged out ────────────────────────────────────────────────────────────────────────────────────────────────

  # LO-1
  Scenario: The browser keeps the last place in up to 5 texts, for 14 days
    Given I am a logged-out visitor
    And I read 6 texts, the oldest 2 hours ago
    And I read one more text 15 days ago
    When I log in
    Then my account's history has the 5 most recent texts
    And it does not have the oldest of the 6 or the one from 15 days ago

  # LO-2
  Scenario: Logged out, only the most recent text is shown everywhere
    Given I am a logged-out visitor
    And I read "Genesis 6:3", then "Exodus 3:1"
    When I open the Library page "/texts"
    Then I see "Exodus" and not "Genesis" in Currently Learning
    When I open the history list
    Then I see 1 row, for "Exodus"

  # ─── Log in / sign up ──────────────────────────────────────────────────────────────────────────────────────────

  # MERGE-1
  Scenario: Places read logged out move into the account on the first page load
    Given I am a logged-out visitor
    And I read "Genesis 6:3", "Exodus 3:1" and "Leviticus 1:1"
    When I log in
    And I open the Library page "/texts"
    Then my Currently Learning shows "Leviticus", "Exodus" and "Genesis"
    And the browser no longer keeps logged-out places

  # MERGE-2
  Scenario: Moving places into the account asks no questions
    Given I am a logged-out visitor
    And I have read "Genesis 6:3"
    When I log in
    Then no dialog asks which texts to move

  # MERGE-3
  Scenario: With reading history off, nothing moves and the browser's places are dropped
    Given I am a logged-out visitor
    And I have read "Genesis 6:3"
    When I log in to an account with reading history off
    Then my account's history does not have "Genesis"
    And the browser no longer keeps logged-out places

  # ─── Reading history off ───────────────────────────────────────────────────────────────────────────────────────

  # OFF-1
  Scenario: Reading history off hides the homepage section
    Given I am logged in with reading history off
    When I open the Library page "/texts"
    Then I do not see the interface text "currently_learning.title"

  # OFF-2
  Scenario: Reading history off, the history icon opens a note with a link to settings
    Given I am logged in with reading history off
    When I open the history list
    Then I see the interface text "currently_learning.history_off.before_link"
    And I see a link with the interface text "currently_learning.history_off.link" that goes to "/settings/account"
    And I see the interface text "currently_learning.history_off.after_link"
    And I see no rows

  # OFF-3
  Scenario: Reading history off, the History page shows the same note and no tabs
    Given I am logged in with reading history off
    When I open the Library page "/history"
    Then I see the interface text "currently_learning.history_off.before_link"
    And I do not see the interface text "currently_learning.history_tabs.texts"

  # OFF-4
  Scenario: Reading history off, no interceptors
    Given I am logged in with reading history off
    And no place has ever been saved for me
    When I open the Library page "/Exodus.3.12"
    And I stay 30 seconds
    Then I do not see the interface text "currently_learning.first_read.title"
    And I do not see the interface text "currently_learning.welcome.title"

  # ─── Saving: the bookmark becomes a star ───────────────────────────────────────────────────────────────────────

  # STAR-1
  Scenario: Saving uses a star on desktop
    Given I am logged in
    When I open the Library page "/Genesis.1"
    Then the reader's save button is an outline star
    When I click the reader's save button
    Then it becomes a filled star
    And the site header's Saved icon is a star

  # STAR-1
  @mobile
  Scenario: The mobile menu's Saved item uses a star
    Given I am logged in
    When I open the Library page "/texts"
    And I open the mobile menu
    Then the interface text "common.saved" item has a star icon

  # STAR-2
  # Amended 2026-12-22 (sc-49385): the empty Saved page uses the star text's own key, approved by Penina Levy
  Scenario: The empty Saved page points to the star
    Given I am logged in
    And I have saved nothing
    When I open the Library page "/saved"
    Then I see the interface text "user_history_panel.saved_empty.star_hint"

  # ─── Phones: Save to Favorites in the resources panel ──────────────────────────────────────────────────────────

  # FAV-1
  @mobile
  Scenario: The phone reader bar has no save button
    Given I am logged in
    When I open the Library page "/Genesis.1"
    Then the reader bar has the menu, the title, the history icon and display settings
    And the reader bar has no save button

  # FAV-2
  @mobile
  Scenario: Save to Favorites saves the selected passage in the versions open
    Given I am logged in
    And I open the Library page "/Genesis.1"
    And I open the resources panel for "Genesis 1:3"
    Then I see the interface text "connections_panel.save_to_favorites" above the interface text "user_history_panel.notes"
    When I click the interface text "connections_panel.save_to_favorites"
    Then "Genesis 1:3" in the versions open is in my Saved

  # FAV-3
  @mobile
  Scenario: The saved state is in the label, and tapping again removes it
    Given I am logged in
    And I have saved "Genesis 1:3" from the resources panel
    Then I see the interface text "connections_panel.saved_to_favorites" with a filled star and a check
    And there is no tooltip
    When I click the interface text "connections_panel.saved_to_favorites"
    Then "Genesis 1:3" is no longer in my Saved
    And I see the interface text "connections_panel.save_to_favorites"

  # FAV-4
  @mobile
  Scenario: Logged out, Save to Favorites opens the Save sign-up modal
    Given I am a logged-out visitor
    And I open the Library page "/Genesis.1"
    And I open the resources panel for "Genesis 1:3"
    When I click the interface text "connections_panel.save_to_favorites"
    Then the Save sign-up modal opens

  # FAV-5
  Scenario: Desktop has no Save to Favorites in the resources panel
    Given I am logged in
    And I open the Library page "/Genesis.1"
    And I open the resources panel for "Genesis 1:3"
    Then I do not see the interface text "connections_panel.save_to_favorites"
    And the reader header still has its star save button

  # ─── Save sign-up modal ────────────────────────────────────────────────────────────────────────────────────────

  # MODAL-1
  # Amended 2026-12-22 (sc-49385): "Already have an account?" was too faint on the navy (fails WCAG AA); now readable, with "Sign in" underlined, approved by Penina Levy
  Scenario Outline: Every save entry point opens the same Save sign-up modal
    Given I am a logged-out visitor
    When I save from <entry point>
    Then the Save sign-up modal opens with the Currently Learning pitch and the white star and history icons
    And the modal's line for readers who already have an account has at least 4.5:1 contrast
    And that line's sign-in link is underlined

    Examples:
      | entry point                         |
      | the desktop reader's star           |
      | a topic page                        |
      | a sheet in Voices                   |

  # ─── Library language toggle ───────────────────────────────────────────────────────────────────────────────────

  # LANG-1
  @mobile
  Scenario: The language toggle leaves the phone site header
    Given the interface language is English
    When I open the Library page "/texts"
    Then the site header has no language toggle
    And the history icon is where the toggle was

  # LANG-2
  @mobile
  Scenario Outline: On phones the language toggle sits beside the page title
    Given the interface language is English
    When I open the Library page "<path>"
    Then the language toggle is beside the page title

    Examples:
      | path          |
      | /texts        |
      | /texts/Tanakh |
      | /Genesis      |

  # LANG-3
  # Amended 2026-12-22 (sc-49385): the Notes page is at /texts/notes, approved by Penina Levy
  Scenario Outline: No language toggle on Library Saved, History and Notes
    Given I am logged in
    And the interface language is English
    When I open the Library page "<path>"
    Then there is no language toggle

    Examples:
      | path         |
      | /saved       |
      | /history     |
      | /texts/notes |

  # LANG-4
  Scenario Outline: On Voices Saved and History the language toggle sits beside the title
    Given I am logged in
    And the interface language is English
    When I open the Voices page "<path>"
    Then the language toggle is beside the page title

    Examples:
      | path      |
      | /saved    |
      | /history  |

  # ─── Hebrew ────────────────────────────────────────────────────────────────────────────────────────────────────

  # HE-1
  @mobile
  Scenario: In Hebrew, Currently Learning is in Hebrew and the sheet opens from the left
    Given I am logged in
    And the interface language is Hebrew
    And I have read "Genesis 6:3"
    When I open the history list
    Then I see the interface text "currently_learning.title"
    And the side sheet opens from the left edge
    And the row for "Genesis" shows its place in Hebrew numbering

  # ─── Keyboard and screen readers ───────────────────────────────────────────────────────────────────────────────

  # A11Y-1
  # Amended 2026-12-22 (sc-49385): new scenario, the browser's blue focus ring on the history icon (not a gray one) and the All history link; the homepage card keeps its own outline around the whole card, approved by Penina Levy
  Scenario Outline: The history icon and All history link show the browser's blue focus ring from the keyboard
    Given I am logged in
    And I have read "Genesis 6:3"
    When I open the Library page "/texts"
    And I move keyboard focus to <control>
    Then it shows the browser's blue focus ring

    Examples:
      | control                                                         |
      | the history icon                                                |
      | the interface text "currently_learning.all_history_link"        |

  # A11Y-2
  # Amended 2026-12-22 (sc-49385): new scenario, the prompts are a polite status, not a dialog: announced without moving focus, approved by Penina Levy
  Scenario: The welcome back card is announced without taking keyboard focus
    Given I am logged in
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.12"
    And I see the welcome back card
    Then a screen reader hears the interface text "currently_learning.welcome.title"
    And keyboard focus has not moved into the card

  # ─── Breakpoints ───────────────────────────────────────────────────────────────────────────────────────────────

  # WIDTH-1
  Scenario: A desktop window under 843px gets the mobile header with interceptors on the header icon
    Given I am logged in
    And my desktop window is 800 pixels wide
    And I read "Exodus 3:1" 2 hours ago
    When I open the Library page "/Exodus.3.12"
    Then I see the mobile site header and the multi-panel reader
    And the welcome back card points to the history icon in the site header
