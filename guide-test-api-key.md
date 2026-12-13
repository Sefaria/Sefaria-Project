# Guide test: How to Get and Use a Sefaria API key

**Tested:** 2026-12-15, www.sefaria.org (live site), computer-sized screen, fresh email-and-password test account, English
**Result:** A reader can get a working key with this guide as written; nothing stops them. Six small fixes, mostly names that differ from the screen.
**Covered:** 30 of 47 checks worked as written. A second tester who never saw the guide found Developer Settings in three clicks and made a key, but could not find out how to use it from the site alone.

## Fix before publishing

1. **Step numbers:** the guide's Steps 2 to 5 are the screens the site numbers 1 to 4 ("Step 2 of 4: About you" is the guide's Step 3). Use: make "Opening Developer Settings" an unnumbered "Before you start" section, so "Confirming Your Email" becomes Step 1.
2. **Step 3.3:** the guide says "This is the address that will receive emails about your keys and projects". The screen says "Emails will be sent to your Sefaria account's email address. You can add another email here to get those emails in that inbox as well." Use: "Optional: add an **Additional email address**. Emails about your keys and projects go to your account's address; an address added here receives them too."
3. **Step 5.3:** the guide says "Select Create key". The button says "Create API key". Use: "Select **Create API key**. This takes a few seconds."
4. **Step 6.1:** the guide says "select Copy … or select Show". There are no buttons with those words, only two unnamed icons. Use: "Select the copy icon (two overlapping squares) next to the key; it turns into a green tick when the key is copied. To see the whole key, select the eye icon."
5. **Step 6.2:** the sample request gives the same successful result with no key, a made-up key, or a deleted key, so it does not show readers their key works. Use: add a line saying so, once product confirms this is intended.
6. **Need help?:** "Read the API key FAQ" has no link.

## Smaller suggestions

- **Step 1.2:** "the menu in the top bar" is one of several unnamed icons. Use: "Select your profile icon (your initials) at the far right of the top bar, then **Settings**."
- **Step 1.3:** Developer Settings is in a list on the left, not a tab.
- **Step 3 heading:** the screen is titled "About you", not "Adding Personal Information".
- **Step 4.2:** the field is "Organization/Company".
- **Step 4:** "required" is marked two different ways in 4.1, 4.3 and 4.4; pick one.
- **Steps 4 and 5:** the screens have a "Skip for now" button the guide doesn't mention.
- **Managing:** with no projects, the button reads "Create a project", not "New project".
- **Step 5.4:** there is no "key created" message; the key just appears in the list.
- **Step 1.1:** from this browser, sefaria.org opened the Hebrew site. A tip to switch language with the globe icon may help.

## Could not check

- Google or Apple sign-in (Google refused the test browser).
- The confirmation email, its 3-day limit, and the "Resend link" wording.
- Whether the new key is "highlighted" (I saw no highlight).
- Whether a deleted key "stops working right away" (see fix 5).
- Publish project, the newsletter and Discord, the limits of 10 projects and five keys.
- Hebrew, phone size, developers.sefaria.org.

## For product or engineering

- Requests succeed without a valid key, including with a deleted one.
- The site never shows a sighted reader how to use a key; that is only in page text hidden from view and addressed to AI agents, which also says agents may create projects and keys without asking the user.
- Copy, show and delete icons have no visible names; copying shows only a brief green tick.
- Key names are cut off after about 12 characters.

## What this test created

One project and two keys on the test account, all deleted. A profile answer and the confirmed email remain. One confirmation email was sent.

Step-by-step record: guide-test-api-key-detail.md
