# Reader Experiments: product document

Text copy of the Claude Doc https://claude.ai/artifact/VemehCnuD1GJNLwdYFgVyh (rev 12, 2026-12-02, Akiva Berger). The doc is the source of truth; the leaderboard wireframe embed is not reproduced here.

## Summary

Reader Experiments is a third tier of the new reader: a user picks one unfinished feature, tries it in the real reader on the real library, always sees that they are in it, and leaves with one click.

It ships five things:

- An **Experiments page** at `/experiments` that lists what can be tried, with a leaderboard.
- A **try-link** (`?exp=<name>` on any reader address) so an experiment can be shared.
- An **experiment bar** that stays on screen while an experiment is active, with Feedback and Exit.
- **Votes and feedback**, so we learn which experiments deserve to graduate.
- **Plumbing for builders**: a team adds an experiment as a folder and a catalogue entry, without changing core reader code, and its data stays in its own store.

The opt-in to the new reader and its Social experience already exist and are not rebuilt here. The companion document, *Reader Experiments: architecture document*, says how to build this.

## Problem, goals and non-goals

Today a new reader feature is either off, or on for a whole deployment as a "lab" switched by staff in remote config. One user cannot choose a rough feature for themselves, cannot tell that they are in one, and cannot leave it. We also get no signal about which unfinished ideas people want.

### Goals

- A user finds, enters and exits an experiment on their own, in three clicks or fewer each way.
- While an experiment is active, the screen always says so and names it.
- A team adds an experiment without changing core reader code or asking for a deploy of anything but their own folder.
- An experiment cannot edit or delete a user's sheets, notes, saved texts or profile.
- Any experiment, or all of them, can be switched off in under a minute without a deploy.
- Usage, votes and feedback tell us which experiments to graduate and which to retire.

### Non-goals

- Random A/B assignment. Users choose; nobody is placed in an experiment.
- The classic reader and the mobile apps. Experiments run only in the new reader.
- Replacing the existing labs flags. Those stay as the deployment-wide switch.
- A separate site or a separate database for experiments.
- Experiments that write to core user data. Not in this version.

## The three tiers

Experiments sit on top of the two tiers that exist, and a feature moves down the table as it matures: experiment, then lab, then default.

| Tier | What it is | Who can use it | How you get in | Where its data lives | Status |
|---|---|---|---|---|---|
| Standard reader | The classic reader today; the new reader once it replaces it | Everyone | Default | Production | Exists |
| Opt-in reader | The new reader, with the labs switched on for the deployment, such as Social | Signed-in users in the opt-in audience, and anyone who arrives by a Social link | Account settings, or a Social link | Production | Exists |
| Experiments | One rough feature at a time, chosen by the user, on top of the new reader | Everyone, signed in or not, whichever reader they normally use. Experiments that save ask for sign-in | The Experiments page, or a try-link | The experiment's own store, which can be deleted | This document |

Entering an experiment puts the user in the new reader for as long as it is active, even if they normally use the classic one. Exiting returns them to the reader they had.

## User experience

One experiment is active at a time per browser, so the user always knows what is changing their reader and we always know which experiment a piece of feedback is about.

### Finding experiments

The Experiments page lives at `/experiments`. It is open to everyone, signed in or not. It is linked from the account menu in the new reader, from account settings beside the reader choice, and from the classic reader. Each experiment is a card with:

- its name and a one-line pitch;
- a screenshot or short clip;
- the team that owns it;
- what it saves, if anything;
- how many people have tried it and how many votes it has;
- a **Try** button and a vote button.

### Entering

1. The user presses **Try** on a card, or opens a try-link such as `sefaria.org/Genesis.1?exp=<name>`.
2. A confirmation sheet says what the experiment does, what it stores, and that it may change or disappear. It appears the first time a user enters each experiment, and every time for a try-link. A link never enters an experiment silently.
3. On **Start**, the reader opens where the user was, or at the text the experiment suggests, with the experiment on.

If another experiment was active, the new one replaces it.

### While inside: the experiment bar

A bar sits across the top of the reader, under the site header, on every page while the experiment is active. It shows a flask icon, "Experiment: <name>", a **Feedback** button and an **Exit** button. It has its own colour so it cannot be mistaken for a promotion banner.

- It cannot be dismissed. The only way to remove it is to exit.
- On a phone it shrinks to a pill after the first scroll and expands on tap.
- It works in Hebrew and right-to-left, and with a keyboard and a screen reader.
- When an experiment is due to end, the bar says so at least 14 days ahead.

### Exiting

**Exit** returns the user to the same text in their normal reader. A one-question prompt follows: thumbs up or down, with an optional comment. It can be skipped.

An experiment stays active in that browser until the user exits, for up to 30 days, so a reload or a new tab does not drop them out. If staff pause an experiment, anyone inside sees "This experiment has ended" and is returned to their normal reader.

### Feedback

The **Feedback** button opens a short form at any time. The comment goes to the owning team with the experiment's name and the address the user was on.

### Signed-out visitors

A signed-out visitor can try a read-only experiment. Experiments that save, and voting, ask them to sign in first.

## Leaderboard

The leaderboard is the Experiments page itself: a ranked list, one row per live experiment, that tells a visitor what is worth trying and tells us what is worth keeping. It ranks experiments, never people.

(Wireframe in the doc: sort control and three row states.)

A row reads in one pass, from what the experiment is, to whether people like it, to the button that enters it.

### Three ways to rank

A segmented control above the list switches the order.

| Tab | Order | Why |
|---|---|---|
| Trending (default) | Votes in the last 14 days, then people who tried it in that time | Keeps the board moving and gives a new experiment a fair start against an old one. |
| Most loved | The share of people who tried it who also voted for it, adjusted so a handful of votes cannot top the list. Needs at least 20 people. | Rewards quality over age or traffic. |
| Newest | The date it went live | Makes sure new work gets seen. |

### What a row shows

- Its rank, when three or more experiments are live.
- A thumbnail, the name, the one-line pitch and the owning team.
- How many people tried it, and the share who came back on another day.
- A **Vote** toggle with its count.
- A **Try** button. On the experiment the visitor is in, it reads **Exit**.
- A **New** chip for the first 14 days.

### Rules that keep it honest

- One vote per signed-in account per experiment, only after trying it. A vote can be withdrawn.
- A signed-out visitor who presses Vote is asked to sign up or log in, and the vote is cast when they return.
- A count below 10 is not shown. The row says "New" instead, so nobody reads meaning into three votes.
- Numbers refresh hourly. Signed-out tries are measured in analytics but not shown, because they cannot be counted per person.
- Staff also see the thumbs up and down given on exit, and the feedback comments.

### Design

The page is built from the reader's existing design system: its tokens, its segmented control, buttons, modal, skeleton and sign-up prompt. The architecture document maps each element to a component and tokens.

- One column at the reader's text width. On a phone each row stacks, with full-width buttons.
- English and Hebrew, left-to-right and right-to-left, light and dark.
- Keyboard and screen-reader complete: the list is an ordered list, and the vote button announces its state and count. Nothing is signalled by colour alone.
- Skeleton rows while loading, and a plain "Nothing to try right now" when no experiment is live.

## Experiment lifecycle and data promise

Every experiment has an owner, a start date and a review date, and ends in one of two ways: it graduates or it is retired.

1. **Draft.** Staff only, reachable by try-link. Not listed.
2. **Live.** Listed on the Experiments page for everyone.
3. **Paused.** Hidden and switched off at once. Its data is kept. This is the kill switch.
4. **Graduated.** The feature becomes a lab in the opt-in reader, or part of the default reader. Data worth keeping is migrated.
5. **Retired.** Removed. Its data is deleted 30 days after the end date.

The review date defaults to 60 days after going live. At review the owner graduates the experiment, extends it once, or retires it.

### What we promise users

The confirmation sheet states these in plain words:

- An experiment cannot change or delete your sheets, notes or saved texts.
- Anything you create inside an experiment may be deleted when it ends. You will see a notice at least 14 days before.
- You can exit at any time and your reader goes back to how it was.
- Experiments are unfinished. They may be wrong, slow or break.

## Requirements by phase

Four phases, each usable on its own; the first proves the mechanism with staff before anything is public.

| Phase | What ships | Done when |
|---|---|---|
| 0. Foundation | Catalogue of experiments in admin; enter by try-link; experiment bar; exit; the three kill switches; one read-only sample experiment, kept in draft so only staff can enter it. | Staff on staging enter by link, see the bar on every page, exit to the same text, and are ejected within a minute of a pause. Users of the classic reader see no change. |
| 1. Public page | Experiments page open to everyone; confirmation sheet; feedback form; exit prompt; links from the new reader's account menu, account settings and the classic reader; analytics; English and Hebrew; phone layout. | Any visitor, signed in or not, on either reader, finds, enters and exits an experiment without help, on desktop and phone, in both languages. |
| 2. Leaderboard and saving | Votes; hourly statistics; the three leaderboard orders; the per-experiment data store; ending notices; deletion and export of experiment data. | The leaderboard matches the stored votes and enrolments. An experiment can save per-user data, and retiring it removes that data. |
| 3. Outside builders | Experiments built and released outside the reader's repository, loaded the way Social is; a page for owners showing their experiment's numbers and feedback. | Labs ships an experiment from its own repository without a change to the reader. |

## Success measures and open questions

Targets are left blank until phase 1 gives a baseline.

### Measures

- Share of visitors to the Experiments page who enter an experiment, and the number of people who try at least one in a month.
- Share of entries that end in an exit within 60 seconds.
- Feedback comments and votes per live experiment.
- Days from a team starting an experiment to it being live.
- Time from pausing an experiment to the last user being out of it. Requirement: under one minute.
- Incidents where an experiment touched core user data. Requirement: none.

### Open questions

- **Approval.** Who moves an experiment from draft to live?
- **Public traffic on the new reader.** With experiments open to everyone, any visitor can reach the new reader by entering one. Is the new reader ready for that before its own rollout reaches all users?
- **Classic reader link.** Where the link to the Experiments page sits in the classic reader.
