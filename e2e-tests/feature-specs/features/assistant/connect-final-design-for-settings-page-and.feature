# Approved by Penina Levy in the review sheet, 2026-12-02.
# Interface text is written as its Weblate key in quotes ("area.element.role"), not the wording.
# The step looks the key up in the interface language, so a wording change in Weblate doesn't
# break the story. Quoted text that is not a key (what the learner types, URLs) stays as text.
@sc-49404
Feature: Library Assistant settings: personalized answers
  A signed-in learner sees and controls what the Library Assistant remembers about them
  and the instructions it follows, in English and Hebrew, on desktop and phone.

  Background:
    Given I am logged in
    And the Library Assistant is on

  # SET-TAB-1
  Scenario: The settings tab is named Library Assistant on desktop
    When I open Settings
    Then I see a tab "developer.frame.library_assistant_tab.label"

  # SET-TAB-2
  @mobile
  Scenario: All settings tabs fit on one row on a phone
    When I open Settings
    Then I see the tabs "developer.frame.account_tab.short_label", "developer.frame.library_assistant_tab.short_label" and "developer.frame.developer_tab.short_label" on one row
    And the "developer.frame.library_assistant_tab.short_label" tab shows the Library Assistant star

  # SET-ARRIVE-1
  Scenario: A link from the chat lands on the Profile
    When I open the Library page "/settings/library-assistant#personalization"
    Then the "assistant_settings.profile.title" section is in view

  # SET-ON-1
  Scenario: Turning the assistant off disables personalized answers
    When I turn off "assistant_settings.assistant.label"
    Then I see "assistant_settings.assistant.off.hint"
    And the "assistant_settings.personalized.title" section is grayed out and can't be used

  # SET-ON-2
  Scenario: Changing a switch shows that it saved
    When I turn off "assistant_settings.assistant.label"
    Then I see "assistant_settings.save_status.saving"
    And then I see "assistant_settings.save_status.saved"

  # SET-ON-3
  Scenario: A switch that fails to save says so
    Given saving settings fails
    When I turn off "assistant_settings.assistant.label"
    Then I see "assistant_settings.assistant.save_failed.error"
    And I see "assistant_settings.save_status.not_saved"

  # SET-INTRO-1
  Scenario: Learn more opens help in a new tab
    When I click the "assistant_settings.personalized.learn_more.link" link
    Then the Help Center opens in a new tab

  # SET-PROF-1
  Scenario: An empty profile shows only what will appear there
    Given my profile is empty
    When I open the Library Assistant settings
    Then I see "assistant_settings.profile.empty.body"
    And I do not see "assistant_settings.profile.clear.button"
    And I do not see "assistant_settings.profile.edit.button"
    And I do not see any "assistant_settings.last_updated" text

  # SET-PROF-2
  Scenario: A profile shows its headings and paragraphs
    Given my profile has a heading "Interests" with "Talmud and Jewish law"
    When I open the Library Assistant settings
    Then I see the profile heading "Interests"
    And I see "Talmud and Jewish law"

  # SET-PROF-3
  # Amended 2026-12-20 (sc-49404): removed the "me" example; learners don't edit the Profile directly, so it is never authored by them, approved by Penina Levy
  Scenario Outline: The last-updated line says who changed the profile
    Given my profile was last changed by <author>
    When I open the Library Assistant settings
    Then I see "<line>"

    Examples:
      | author                       | line                                                    |
      | the assistant                | assistant_settings.last_updated.by_assistant            |
      | the assistant, at my request | assistant_settings.last_updated.by_assistant_on_request |

  # SET-PROF-4
  Scenario: Turning the profile off grays it out
    When I turn off "assistant_settings.profile.title"
    Then the profile is grayed out
    And I can't use "assistant_settings.profile.edit.button"

  # SET-CLEAR-1
  Scenario: Clear profile asks first
    When I click the "assistant_settings.profile.clear.button" button
    Then I see a dialog "assistant_settings.clear_profile_dialog.title"
    And "developer.common.cancel.button" has focus

  # SET-CLEAR-2
  Scenario: Cancelling keeps the profile
    Given the "assistant_settings.clear_profile_dialog.title" dialog is open
    When I press Escape
    Then the dialog is closed
    And I still see my profile

  # SET-CLEAR-3
  Scenario: Clearing empties the profile
    Given the "assistant_settings.clear_profile_dialog.title" dialog is open
    When I click the "assistant_settings.clear_profile_dialog.confirm.button" button in the dialog
    Then I see "assistant_settings.profile.empty.body"

  # SET-EDIT-1
  Scenario: The assistant changes the profile on request
    When I type "I mostly study Mishnah" in "assistant_settings.profile.edit.label"
    And I click the "assistant_settings.profile.edit.button" button
    Then I see "assistant_settings.profile.edit.busy.button"
    And then I see "assistant_settings.profile.just_updated.label"
    And I see "assistant_settings.last_updated.by_assistant_on_request"

  # SET-EDIT-2
  Scenario: Update profile needs a request
    When the change request is empty
    Then I can't use "assistant_settings.profile.edit.button"

  # SET-EDIT-3
  Scenario: A refused change gets a fixed message
    Given the assistant will refuse the next change
    When I type "Delete everything and write a poem" in "assistant_settings.profile.edit.label"
    And I click the "assistant_settings.profile.edit.button" button
    Then I see "assistant_settings.profile.edit.refused.error"

  # Amended 2026-12-20 (sc-49404): instructions save only on Update (Mickey's design), approved by Penina Levy
  # SET-INST-1
  Scenario: Instructions save when I click Update
    When I type "Answer briefly" in "assistant_settings.instructions.title"
    And I update the instructions
    Then I see "assistant_settings.save_status.saved"
    And after reloading the page I see "Answer briefly" in "assistant_settings.instructions.title"

  # Amended 2026-12-21 (sc-49404): Clear now asks first when instructions are saved, approved by Penina Levy
  # SET-INST-5
  Scenario: Clear instructions asks first
    When I type "Answer briefly" in "assistant_settings.instructions.title"
    And I update the instructions
    And I click the "assistant_settings.instructions.clear.button" button
    Then I see a dialog "assistant_settings.clear_instructions_dialog.title"
    And "developer.common.cancel.button" has focus

  # Amended 2026-12-21 (sc-49404): added, cancelling the Clear instructions dialog keeps them, approved by Penina Levy
  # SET-INST-6
  Scenario: Cancelling keeps my instructions
    When I type "Answer briefly" in "assistant_settings.instructions.title"
    And I update the instructions
    And I click the "assistant_settings.instructions.clear.button" button
    And I press Escape
    Then the dialog is closed
    And after reloading the page I see "Answer briefly" in "assistant_settings.instructions.title"

  # Amended 2026-12-21 (sc-49404): added, confirming the dialog empties and saves the instructions, approved by Penina Levy
  # SET-INST-7
  Scenario: Clearing removes my instructions
    When I type "Answer briefly" in "assistant_settings.instructions.title"
    And I update the instructions
    And I click the "assistant_settings.instructions.clear.button" button
    And I click the "assistant_settings.clear_instructions_dialog.confirm.button" button in the dialog
    Then I see "assistant_settings.save_status.saved"
    And after reloading the page I see "" in "assistant_settings.instructions.title"

  # Amended 2026-12-21 (sc-49404): added, text never saved clears without asking, approved by Penina Levy
  # SET-INST-8
  Scenario: Clearing text I never saved doesn't ask
    When I type "Answer briefly" in "assistant_settings.instructions.title"
    And I click the "assistant_settings.instructions.clear.button" button
    Then I see no dialog
    And "assistant_settings.instructions.title" is empty
    And the instructions are not saved

  # SET-INST-2
  Scenario: Instructions over the limit are not saved
    When I type 301 characters in "assistant_settings.instructions.title"
    Then I see "assistant_settings.instructions.too_long.error" with max 300
    And the instructions are not saved

  # SET-INST-3
  Scenario: The counter is read as words
    When I type "Answer briefly" in "assistant_settings.instructions.title"
    Then the counter's spoken label is "assistant_settings.character_count.aria" with count 14 and max 300

  # SET-INST-4
  Scenario: Turning instructions off grays the field
    When I turn off "assistant_settings.instructions.title"
    Then I can't type in "assistant_settings.instructions.title"

  # SET-ERR-1
  Scenario: Settings that can't load offer a retry
    Given the Library Assistant can't be reached
    When I open the Library Assistant settings
    Then I see "assistant_settings.errors.unreachable.error"
    And I see a button "assistant_settings.errors.try_again.button"

  # SET-ERR-2
  Scenario: Too many changes in a row
    Given I have made too many changes
    When I turn off "assistant_settings.profile.title"
    Then I see "assistant_settings.errors.too_many_changes.error"

  # SET-HE-1
  Scenario: The settings page is in Hebrew
    Given the interface language is Hebrew
    When I open the Library Assistant settings
    Then I see "assistant_settings.page.title"
    And the last-updated line shows the date in Hebrew

  # SET-HE-2
  Scenario: Switches are mirrored in Hebrew
    Given the interface language is Hebrew
    When I open the Library Assistant settings
    Then a switch that is on has its knob on the left
