# Guide test: How to Get and Use a Sefaria API key

**Tested:** 2026-12-15 on https://www.sefaria.org (live site), computer-sized window (1280 x 800), signed out first, then signed in with a fresh email-and-password test account, English
**Goal:** A reader with a Sefaria account can create an API key, copy it, use it in a request, and manage their projects and keys.
**Result:** Yes. A reader following this guide reaches a working key; nothing blocks them. Five names in the guide differ from the screen, the guide's step numbers are one ahead of the numbers the screens show, one sentence about the extra email address says something different from the site, and the sample request does not show the reader whether their key works.

## Must fix before publishing

1. **Step numbers don't line up with the screens.** The site numbers its setup "1 Confirm your email, 2 About you, 3 Your project, 4 Create an API key" and shows "Step 2 of 4" and so on. The guide calls the same screens Step 2, 3, 4 and 5, because its Step 1 is "Opening Developer Settings". A reader on the screen marked "2" is reading the guide's "Step 3".
2. **Step 3.3, the extra email address.** The guide says "This is the address that will receive emails about your keys and projects". The site says emails go to the account's address, and an address added here gets them *as well*.
3. **Step 5.3, "Select Create key".** The button says "Create API key".
4. **Step 6.1, "select Copy … or select Show".** There are no buttons with those words. They are two small icons with no visible name: an eye (show) and two overlapping squares (copy).
5. **Step 6.2, the sample request.** It returns the same successful result with the key, with a made-up key, with no key at all, and with a key that has been deleted. It cannot tell a reader whether their key is working. See "For product or engineering".
6. **"Read the API key FAQ"** has no link in the draft as I received it.

## Part 1: following the guide exactly

| # | The guide says | What happened | Verdict |
|---|---|---|---|
| intro a | "create a free account" (link) | Opens "Create Account" on sefaria.org. | Works |
| intro b | "Learn more about creating a free Sefaria account" (link) | Opens the help center article "How to Create a Sefaria Account". | Works |
| 1.1 | "Sign in to Sefaria.org." | Opening www.sefaria.org sent me to www.sefaria.org.il with everything in Hebrew. I switched to English with the globe icon in the top bar, which moved me to www.sefaria.org. A donation pop-up and a cookie notice then covered part of the page. Signing in itself was done by Sarah. | Works, with friction |
| 1.2a | "Open the menu in the top bar" | The top bar has several icons with no names. The right one is the round one at the far right (your initials when signed in). The guide doesn't say which. | Works, with friction |
| 1.2b | "select Settings" | "Settings" is in that menu. Opens "Account Settings". | Works |
| 1.3 | "Select the Developer Settings tab." | "Developer Settings" is the second item in a list on the left side of the page, not a tab across the top. | Works, with friction |
| 1.4 | "Select Get started." | Page titled "Get a free API key" lists four numbered steps and a "Get started" button. | Works |
| 1.5 | "You can also go straight to sefaria.org/settings/developer." | Signed in: opens Developer Settings. Signed out: opens the log-in page with the note "Looking for Developer Settings? Log in or create a free Sefaria account first." | Works |
| 2.0 | "If you signed in with Google or Apple, skip to Step 3." | Tested with an email and password account only. | Not tested |
| 2.1 | "Select Send confirmation link. We'll email a link to the address on your account." | Screen "1 Confirm your email" shows the account's address and a "Send confirmation link" button. After pressing: "Check your email. We sent a confirmation link to …". | Works |
| 2.2a | "Open the email and click the link." | Done by Sarah, outside my browser. | Works (not seen by me) |
| 2.2b | "The link works for 3 days." | Can't be checked in one run. | Not tested |
| 2.3 | "Developer Settings proceeds to the next step on its own." | Within about a minute the page changed by itself to "2 About you". | Works |
| 2.4a | "Check your spam folder, or select Resend link." | Right after sending, the page says "Didn't get the email? Resend in 60s" with a countdown. The page moved on before the countdown ended, so I never saw the "Resend link" wording itself. | Not tested |
| 2.4b | "To use a different address, change it in Account Settings first." | The screen has "Wrong address? Change it in Account Settings" (a link). Not followed. | Works |
| 3.0 | Heading "Adding Personal Information" | The screen is titled "About you". (The first page calls the same step "Tell us about yourself".) | Doesn't match |
| 3.1 | "Select the option that best describes you: Very technical, Somewhat technical, or Not technical. This is the only required question." | The question is "What best describes you?" with exactly those three choices. "Continue" stays grey until one is chosen. | Works |
| 3.2 | "Optional: Add a few words about yourself." | Box labelled "Tell us about yourself", marked Optional, limit 250 characters. | Works |
| 3.3 | "Optional: Add another email address. This is the address that will receive emails about your keys and projects, so it helps if your Sefaria account is linked to a personal address." | Box labelled "Additional email address", Optional. Its "?" note reads: "Emails will be sent to your Sefaria account's email address. You can add another email here to get those emails in that inbox as well." Left blank. | Doesn't match |
| 3.4 | "Optional: Sign up for the developer newsletter or join our Discord community." | A box "Join the developer community" has a tick-box for the newsletter and a "Join our Discord" link. Neither pressed. | Works (seen, not pressed) |
| 3.5 | "Select Continue." | Moved to "3 Your project". There is also a "Cancel" button the guide doesn't mention. | Works |
| 4.1 | "Enter a Project name *required" | Field "Project name". The screen marks optional fields "Optional" and does not mark required ones. | Works |
| 4.2 | "Optional: add your Organization." | The field is "Organization/Company", marked Optional. | Doesn't match |
| 4.3 | "Required: Select What are you building?" | A list with: "A personal project", "A school project", "Research", "For my community or organization", "A commercial app or product", "Something else". | Works |
| 4.4 | "Required: Write a Short description, up to 150 characters *required" | Field "Short description" with a 0/150 counter. | Works |
| 4.5 | "Optional: add your project's Website. You need it to limit a key to your site (see Step 5)." | Field "Website", Optional, with a "Security recommendation" tag and the line "Adding your website lets you limit a key to this site and its subdomains, so that no one else can use it." | Works |
| 4.6 | "Select Continue." | Moved to "4 Create an API key for [project name]". There is also a "Skip for now" button the guide doesn't mention. | Works |
| 4.7 | "projects can't be moved to another Sefaria account later." | The screen says: "Projects created in this account can't be moved to another account." | Works |
| 5.1 | "Give your key a name" | Field "API key name". | Works |
| 5.2 | "Decide whether to turn on Limit this key to [your website]" and the On/Off advice | Switch "Limit this key to example.com" (the website I had entered), off to start with. The screen's own advice matches the guide's. With the switch on, a request from anywhere but that website was refused with a clear message; from that website it worked. | Works |
| 5.3 | "Select Create key." | The button says "Create API key". Then "Creating your key… This takes a few seconds." There is also "Skip for now". | Doesn't match |
| 5.4a | "You'll return to Developer Settings" | Yes: a "Projects and API keys" list with the project and its key. | Works |
| 5.4b | "with your new key highlighted" | I saw no highlight when I looked about five seconds after it appeared. There was no "key created" message. It may have faded before I looked. | Not tested |
| 5.4c | "You can change the website limit at any time." | Each key's row has a "Limit to website" switch. Turned it on and off; both took effect. | Works |
| 6.1a | "select Copy next to the key" | No "Copy" button. An icon of two overlapping squares copies the key. The only sign it worked is the icon turning into a small green tick for a couple of seconds. | Doesn't match |
| 6.1b | "or select Show to see the whole key" | No "Show" button. An eye icon shows the whole key; it stays visible until you press the icon again. | Doesn't match |
| 6.2 | "Add the key to every request … in the x-api-key header" and the sample request | The sample ran and returned the text. It returned the same thing with a made-up key and with no key. | Works, with friction |
| 6.3 | "Sefaria keys start with sfr_." | Both keys did. | Works |
| M1 | "To add a project: Select New project. You can have up to 10 projects." | "New project" opens the same form as setup. With no projects at all, the button is "Create a project" instead. The limit of 10 was not tried. | Works (limit not tested) |
| M2 | "To add a key: Select Add key on a project. Each project can have up to five keys." | "Add key" opens "Create an API key for [project]". A second key was made this way. The limit of five was not tried. | Works (limit not tested) |
| M3 | "To edit a project: Select Edit project details." | Opens "Edit [project name]" with the same fields and a "Save project" button. | Works |
| M4 | "To delete a key: Select the delete icon next to the key … stops working right away, and this can't be undone." | A red bin icon at the right of the row. It asks "Delete [key name]? Anything using this key stops working right away. You can't undo this action." The key left the list at once. The sample request still succeeded afterwards with the deleted key (see 6.2). | Works (the "stops working" part could not be confirmed) |
| M5 | "To delete a project: Open Edit project details and select Delete this project. All its keys stop working right away." | "Delete this project" is at the very bottom of the edit page, in red. It asks "Delete the project [name]? The following key will stop working immediately:" and lists the keys. | Works |
| M6 | "To replace a lost or leaked key: Delete the key in question, create a new one, then update your project." | Each part works (M4, M2). | Works |
| P1 | "Select Publish project on your project. Our team reviews each submission…" | "Publish project" is on the project card, and "Publish a project" is at the top of the page. Not pressed, by agreement. | Not tested |
| H1 | "Read the API key FAQ" | No link in the draft. | Doesn't match |
| H2 | "visit developers.sefaria.org" | Not opened. | Not tested |

**Following only this guide, was the goal reached?** Yes, with small stumbles at the names in 5.3 and 6.1.

### Notes on Part 1

- **Step numbering (Draft):** Either drop the numbers from the guide's headings, or make them match the screens by turning "Step 1: Opening Developer Settings" into an unnumbered "Before you start" section, so "Confirming your email" becomes Step 1, as on screen.
- **Step 1.1 (Draft, possibly location only):** From where this test ran, www.sefaria.org opened the Hebrew site. Suggested tip: "If Sefaria opens in Hebrew, select the globe icon in the top bar and choose English." I can't tell how many readers this affects.
- **Step 1.2 (Draft):** Suggested: "Select your profile icon (your initials) at the far right of the top bar, then select **Settings**."
- **Step 1.3 (Draft):** Suggested: "Select **Developer Settings** in the list on the left."
- **Step 2.4 (Draft):** Suggested: "Didn't get the email? Check your spam folder. After 60 seconds you can send it again." Confirm the exact wording of the resend link with someone who has seen it.
- **Step 3 heading (Draft):** Suggested heading: "About You", the screen's own title.
- **Step 3.3 (Draft):** Suggested: "Optional: add an **Additional email address**. Emails about your keys and projects go to your Sefaria account's address; an address added here receives them too." Check with product which statement is true before publishing.
- **Steps 3.5, 4.6, 5.3 (Draft):** The screens offer "Cancel" and "Skip for now". One line would help: "**Skip for now** leaves setup; you can add a project or key later from Developer Settings."
- **Step 4.1 and 4.4 (Draft):** "*required" appears both as "Required:" at the start and "*required" at the end of 4.4. Pick one style. The screen marks only the optional fields.
- **Step 4.2 (Draft):** Suggested: "Optional: add your **Organization/Company**."
- **Step 5.3 (Draft):** Suggested: "Select **Create API key**. This takes a few seconds."
- **Step 5.4 (Draft):** Unless someone confirms the highlight, suggested: "You'll return to Developer Settings, where your new key is listed under your project."
- **Step 6.1 (Draft):** Suggested: "In your project's key list, select the copy icon (two overlapping squares) next to the key; it turns into a green tick when the key is copied. To see the whole key, select the eye icon."
- **Step 6.2 (Draft, and see Product):** If the request is meant to succeed without a key for now, say so, so readers don't take a successful reply as proof their key is set up.
- **M1 (Draft):** Suggested: "Select **New project** (or **Create a project** if you have none)."
- **Long key names (Draft, optional):** The list cuts names off after about 12 characters ("Guide test k…"). The guide's examples "Production" and "My website" fit; a tip to keep names short would help.

## Part 2: reaching the goal without the guide

**How it was done:** A separate tester who never saw the guide, in the same browser and the same account, after Part 1. Because first-time setup can only happen once per account, this pass covered a returning user only: find the place, add a key, copy it, learn how to send it, find how to delete one. First-time setup was not repeated.
**Route taken:** round profile icon at top right > "Settings" > "Developer Settings" in the left list > "Add key" > typed a name > "Create API key" > eye icon > copy icon.
**Reached the goal:** Mostly. Found the place in three clicks with no wrong turns, made and copied a key, and found the delete icon. It did **not** find out how to send the key with a request: nothing on the page a reader can see names the header or shows an example.

### Suggested tweaks

- **The route in the guide is the natural one.** The newcomer took the same three clicks. Keep it.
- **Say that "Settings" is the way in.** Nothing in the profile menu mentions API or developers; the tester guessed. The guide's direct link is worth keeping near the top.
- **Step 6.2 matters more than it looks.** The site itself never tells a sighted reader how to use the key, so the guide (and the developer docs) are the only place. Consider making the header name and sample more prominent.
- **Describe the icons by how they look.** The eye, copy and bin icons show no name, even on hover.
- **Mention the green tick.** It is the only sign that copying worked and is easy to miss.
- **Mention there is no "key created" message.** The new key simply appears in the list.
- **The link to this help article is hard to find on the site.** It sits behind "Learn more" inside the hover note on the "?" next to "Limit to website".

## Not tested

- Signing in with Google or Apple, and whether those accounts skip the email step. (Google sign-in was refused inside the test browser.)
- The confirmation email itself and its link; the 3-day limit; the "Resend link" wording.
- The newsletter tick-box, the Discord link, and adding an additional email address.
- "Publish project" and everything after it.
- The limits of 10 projects and five keys.
- Whether a new key is highlighted on return to Developer Settings.
- Whether a deleted key "stops working right away" (the sample request cannot show it).
- The Hebrew interface, a phone-sized screen, and the phone apps.
- developers.sefaria.org and the "Technical documentation" and "Download the library" links.

## What this test created

On the test account: a profile answer ("Somewhat technical" and a one-line note), one project "Guide test - delete me", and two keys ("Guide test key", "Second test key"). Both keys and the project were deleted at the end; the page now reads "No projects or keys yet". The profile answer and the confirmed email remain on the test account. One confirmation email was sent to the test account's address.

## For product or engineering

- **The sample request succeeds with no key, a made-up key, or a deleted key.** If keys are not required yet, that may be intended, but a reader cannot check their key with the guide's example, and "anything using that key stops working right away" can't be seen to be true. Worth raising.
- **The site never shows a sighted reader how to use a key.** The header name and usage appear only in a block of text on the page that is hidden from view and addressed to AI agents.
- **That hidden block tells AI agents they may do everything on the page, including creating projects and keys, without asking the user.** Raising it so the team is aware of how it reads to an agent acting for someone.
- **No "key created" confirmation, and no visible "Copied" message** beyond a brief green tick.
- **Eye, copy and delete icons have no visible name or hover label.**
- **Key names are cut off** in the list although the row has room.
- **The "?" note next to "Limit to website" opens on hover and covers the "Edit project details" button** while it is open; a click meant for the button landed on the note.
- **The step is called three things:** "Tell us about yourself" on the first page, "About you" as the screen title, and "Tell us about yourself" again as a field on that screen.
- **Opening www.sefaria.org led to the Hebrew site** from this browser. Possibly by location; I can't tell.
