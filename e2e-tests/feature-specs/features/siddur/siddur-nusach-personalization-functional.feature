# Every scenario runs on a phone (@mobile on the feature): the desktop design is still Mickey's to decide,
# so no desktop behaviour is locked in yet.
@sc-49312 @mobile
Feature: My Siddur: choose a nusach and siddur, and switch between them
  A reader who reaches a siddur text picks their nusach and siddur once, can save the
  choice to their account, and can switch siddur later without losing their place.

  # The first siddur text

  # Amended 2026-12-21 (sc-49312): version names match Mickey's naming table, approved by Penina
  Scenario Outline: My Siddur opens on my first siddur text, with that page's nusach and siddur selected
    Given I have never chosen a siddur
    When I open the Library page "<page>"
    Then My Siddur opens
    And "<nusach>" is the selected nusach
    And "<siddur>" is the selected siddur

    Examples:
      | page                                                             | nusach   | siddur         |
      | /The_Koren_Shalem_Siddur;_Ashkenaz,_Weekdays,_Minha_for_Weekdays | Ashkenaz | Koren          |
      | /Siddur_Ashkenaz,_Weekday,_Minchah,_Amida,_Patriarchs            | Ashkenaz | Metsuda        |
      | /Siddur_Sefard,_Weekday_Mincha,_Amidah                           | Sefard   | Standard       |
      | /Weekday_Siddur_Sefard_Linear,_Mincha,_Ashrei                    | Sefard   | Weekday Linear |
      | /Shabbat_Siddur_Sefard_Linear,_The_Morning_Prayers,_Yigdal       | Sefard   | Shabbat Linear |

  Scenario Outline: My Siddur opens with a single-siddur nusach selected
    Given I have never chosen a siddur
    When I open the Library page "<page>"
    Then My Siddur opens
    And "<nusach>" is the selected nusach

    Examples:
      | page                                          | nusach         |
      | /Siddur_Edot_HaMizrach,_Weekday_Mincha,_Amida | Edot HaMizrach |
      | /Weekday_Siddur_Chabad,_Mincha,_Amidah        | Chabad         |

  Scenario: My Siddur does not open on a siddur's table of contents
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard"
    Then My Siddur does not open

  # Amended 2026-12-30 (sc-49312): no bookmark in the phone header, matching Currently Learning (sc-49385, FAV-1), approved by Penina
  Scenario: Nothing changes on texts outside the siddur
    Given I have never chosen a siddur
    When I open the Library page "/Genesis.1"
    Then My Siddur does not open
    And the page header has the usual text display button

  # Choosing

  Scenario: My Siddur offers four nusachim
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    Then My Siddur offers these nusachim:
      | Ashkenaz       |
      | Sefard         |
      | Edot HaMizrach |
      | Chabad         |

  # Amended 2026-12-21 (sc-49312): version names match Mickey's naming table, approved by Penina
  Scenario Outline: Choosing a nusach lists its siddurim by nickname
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I choose the nusach "<nusach>"
    Then My Siddur lists the siddurim "<siddurim>"

    Examples:
      | nusach   | siddurim                                      |
      | Ashkenaz | Koren, Metsuda                                |
      | Sefard   | Standard, Weekday Linear, Shabbat Linear      |

  Scenario Outline: Choosing a nusach with one siddur lists no siddurim
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I choose the nusach "<nusach>"
    Then My Siddur lists no siddurim

    Examples:
      | nusach         |
      | Edot HaMizrach |
      | Chabad         |

  Scenario: Choosing another nusach selects its first siddur
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I choose the nusach "Ashkenaz"
    Then "Koren" is the selected siddur

  # Continue without saving

  Scenario: Continue without saving keeps my choice for this visit
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I continue without saving
    And I open the Library page "/Siddur_Sefard,_Weekday_Shacharit,_Hodu"
    Then My Siddur does not open

  Scenario: After continuing without saving, My Siddur asks again on my next visit
    Given I continued without saving "Siddur Sefard" on an earlier visit
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    Then My Siddur opens

  Scenario: Continuing with another siddur takes me to the same prayer in it
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I choose the nusach "Edot HaMizrach"
    And I continue without saving
    Then I am reading "Siddur Edot HaMizrach, Weekday Mincha, Amida"

  Scenario: Continuing without saving while logged in leaves my saved siddur as it was
    Given I am logged in with "Siddur Sefard" saved as my siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I change my siddur from the text display settings
    And I choose the nusach "Edot HaMizrach"
    And I continue without saving
    Then I am reading "Siddur Edot HaMizrach, Weekday Mincha, Amida"
    And my account's saved siddur is "Siddur Sefard"

  # Save
  # "Save to my account"; the step checks that by its key).

  Scenario: Saving while logged out asks me to log in or sign up
    Given I am a logged-out visitor
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I save to my account
    Then I am asked to log in or sign up

  Scenario: Saving from the text display settings while logged out asks me to log in or sign up
    Given I have chosen "Siddur Sefard" for this visit
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I change my siddur from the text display settings
    And I save to my account
    Then I am asked to log in or sign up

  Scenario: After logging in to save, I return to my prayer with my choice saved
    Given I am a logged-out visitor
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I choose the nusach "Edot HaMizrach"
    And I save to my account
    And I log in
    Then I am reading "Siddur Edot HaMizrach, Weekday Mincha, Amida"
    And my account's saved siddur is "Siddur Edot HaMizrach"

  # Manual: these go through Google's and Apple's sign-in pages and real sign-up email.
  @manual
  Scenario Outline: Saving works through every way of logging in or signing up
    Given I am a logged-out visitor
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I save to my account
    And I <finish>
    Then I am reading "Siddur Sefard, Weekday Mincha, Amidah"
    And my account's saved siddur is "Siddur Sefard"

    Examples:
      | finish                    |
      | log in with Google        |
      | log in with Apple         |
      | sign up for a new account |

  Scenario: Saving while logged in needs no login step
    Given I am logged in
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I choose the nusach "Ashkenaz"
    And I choose the siddur "Metsuda"
    And I save to my account
    Then I am reading "Siddur Ashkenaz, Weekday, Minchah, Amida, Patriarchs"
    And my account's saved siddur is "Siddur Ashkenaz"

  Scenario: After my first save, a note shows me where My Siddur is in the menu
    Given I am logged in
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I save to my account
    Then a note points to My Siddur in the menu

  Scenario: The note about My Siddur in the menu shows only once
    Given I am logged in
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I save to my account
    And I close the note about My Siddur in the menu
    And I open the Library page "/Siddur_Sefard,_Weekday_Shacharit,_Hodu"
    Then no note points to My Siddur in the menu

  # Closing

  Scenario: Closing My Siddur keeps me on the page I opened
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I close My Siddur
    Then I am reading "Siddur Sefard, Weekday Mincha, Amidah"

  Scenario: After I close My Siddur, it does not open by itself again this visit
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I close My Siddur
    And I open the Library page "/Siddur_Sefard,_Weekday_Shacharit,_Hodu"
    Then My Siddur does not open

  # Returning readers

  Scenario: A reader with a saved siddur is not asked again
    Given I am logged in with "Siddur Sefard" saved as my siddur
    When I open the Library page "/Siddur_Edot_HaMizrach,_Weekday_Mincha,_Amida"
    Then My Siddur does not open

  Scenario: My saved siddur follows me to another browser
    Given I am logged in with "Siddur Edot HaMizrach" saved as my siddur
    When I log in on another browser
    And I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    Then My Siddur does not open
    And my account's saved siddur is "Siddur Edot HaMizrach"

  Scenario: My saved siddur is in the menu and opens at its start
    Given I am logged in with "Siddur Sefard" saved as my siddur
    When I open the Library page "/texts"
    And I open My Siddur from the menu
    Then I am reading the start of "Siddur Sefard"

  Scenario: My Siddur is not in the menu until I save a siddur
    Given I have chosen "Siddur Sefard" for this visit
    When I open the Library page "/texts"
    Then the menu has no My Siddur

  # While in a siddur: the text display settings
  # settings, whose My Siddur section names the current siddur and has Change.

  Scenario: Siddur pages have the siddur settings button in the header before I choose
    Given I have never chosen a siddur
    When I open the Library page "/Siddur_Edot_HaMizrach,_Weekday_Mincha,_Amida"
    And I close My Siddur
    Then the page header has the siddur settings button

  Scenario: The siddur settings button stays in the header after I have chosen
    Given I am logged in with "Siddur Sefard" saved as my siddur
    When I open the Library page "/Siddur_Edot_HaMizrach,_Weekday_Mincha,_Amida"
    Then the page header has the siddur settings button

  Scenario: A siddur's table of contents keeps the usual header
    Given I am logged in with "Siddur Sefard" saved as my siddur
    When I open the Library page "/Siddur_Sefard"
    Then the page header has no siddur settings button

  Scenario: Siddur pages have no bookmark button
    Given I am logged in with "Siddur Sefard" saved as my siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    Then the page header has no bookmark button

  # Amended 2026-12-21 (sc-49312): version names match Mickey's naming table, approved by Penina
  Scenario Outline: The text display settings name the siddur I am reading
    Given I am logged in with "Siddur Sefard" saved as my siddur
    When I open the Library page "<page>"
    And I open the text display settings
    Then the current siddur is "<current>"

    Examples:
      | page                                                  | current                 |
      | /Siddur_Sefard,_Weekday_Mincha,_Amidah                | Sefard · Standard       |
      | /Siddur_Ashkenaz,_Weekday,_Minchah,_Amida,_Patriarchs | Ashkenaz · Metsuda      |
      | /Siddur_Edot_HaMizrach,_Weekday_Mincha,_Amida         | Edot HaMizrach          |

  Scenario: Change opens My Siddur with the page I am on selected
    Given I am logged in with "Siddur Sefard" saved as my siddur
    When I open the Library page "/Siddur_Ashkenaz,_Weekday,_Minchah,_Amida,_Patriarchs"
    And I change my siddur from the text display settings
    Then My Siddur opens
    And "Ashkenaz" is the selected nusach
    And "Metsuda" is the selected siddur

  # While in a siddur: switching

  Scenario: Switching siddur part-way through a prayer lands on the same prayer
    Given I have chosen "Siddur Sefard" for this visit
    When I open the Library page "/Siddur_Sefard,_Weekday_Shacharit,_Hodu.5"
    And I switch to "Siddur Edot HaMizrach" using My Siddur
    Then I am reading "Siddur Edot HaMizrach, Weekday Shacharit, Hodu"

  # Yigdal begins at paragraph 16 of this section, so paragraph 20 is inside Yigdal.
  Scenario: Switching from inside a prayer that starts mid-section lands at the start of that prayer
    Given I have chosen "Siddur Sefard" for this visit
    When I open the Library page "/Siddur_Sefard,_Upon_Arising,_Upon_Entering_Synagogue.20"
    And I switch to "Siddur Ashkenaz" using My Siddur
    Then I am reading "Siddur Ashkenaz, Weekday, Shacharit, Preparatory Prayers, Yigdal"

  Scenario: Switching to another siddur of the same nusach lands on the same prayer
    Given I have chosen "Siddur Sefard" for this visit
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I switch to "Weekday Siddur Sefard Linear" using My Siddur
    Then I am reading "Weekday Siddur Sefard Linear, Mincha, Shemoneh Esrei"

  # Siddur Ashkenaz has no Beit Yaakov. The section map sends it to the Song of the Day.
  Scenario: Switching to a siddur that lacks my prayer lands nearby
    Given I have chosen "Siddur Sefard" for this visit
    When I open the Library page "/Siddur_Sefard,_Weekday_Shacharit,_Beit_Yaakov"
    And I switch to "Siddur Ashkenaz" using My Siddur
    Then I am reading "Siddur Ashkenaz, Weekday, Shacharit, Concluding Prayers, Song of the Day"

  Scenario: Switching from a page outside every prayer opens the other siddur's table of contents
    Given I have chosen "The Koren Shalem Siddur; Ashkenaz" for this visit
    When I open the Library page "/The_Koren_Shalem_Siddur;_Ashkenaz,_Preface"
    And I switch to "Siddur Sefard" using My Siddur
    Then I see the table of contents of "Siddur Sefard"

  # Interface language

  Scenario: My Siddur works in the Hebrew interface
    Given the interface language is Hebrew
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    Then My Siddur opens
    And "ספרד" is the selected nusach

  Scenario: In the Hebrew interface, nusachim are named only in Hebrew
    Given the interface language is Hebrew
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    Then My Siddur offers these nusachim:
      | אשכנז     |
      | ספרד      |
      | עדות המזרח |
      | חב"ד      |

  # Amended 2026-12-21 (sc-49312): version names match Mickey's naming table, approved by Penina
  Scenario Outline: In the Hebrew interface, siddurim are listed by their Hebrew nicknames
    Given the interface language is Hebrew
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    And I choose the nusach "<nusach>"
    Then My Siddur lists the siddurim "<siddurim>"

    Examples:
      | nusach | siddurim                     |
      | אשכנז  | קורן, מצודה                  |
      | ספרד   | רגיל, לינארי לימות החול, לינארי לשבת |

  # Turned off

  # Amended 2026-12-30 (sc-49312): no bookmark in the phone header, matching Currently Learning (sc-49385, FAV-1), approved by Penina
  Scenario: With My Siddur turned off, siddur pages behave as they do today
    Given My Siddur is turned off
    And I have never chosen a siddur
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    Then My Siddur does not open
    And the page header has the usual text display button
