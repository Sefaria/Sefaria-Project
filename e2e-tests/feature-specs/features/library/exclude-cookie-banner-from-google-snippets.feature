@sc-48451
Feature: Search snippets show the page, not the cookie notice
  Search results show a snippet of the page under its link. It must come from the page's
  content, never from the cookie notice.

  Scenario: The cookie notice is left out of search snippets
    Given I am a logged-out visitor
    When I open the Library page "/Siddur_Sefard,_Weekday_Mincha,_Amidah"
    Then I see the cookie notice
    And the cookie notice is hidden from search snippets
