"""2026-12-27, Currently Learning in the old client: three new features (USL-014 to USL-016), the entries it changed, and their
rebuild status. Idempotent: run twice, nothing changes."""

import json
import os
import pathlib

T = pathlib.Path(os.environ.get("ATLAS_DIR") or pathlib.Path(__file__).resolve().parents[1])
atlas = json.load(open(T / "features.json", encoding="utf-8"))
by = {f["id"]: f for f in atlas}
status = json.load(open(T / "rebuild-status.json", encoding="utf-8"))

MARK = "CHANGED 2026-12-27 (Currently Learning): "
SRC = "Sefaria-Project master 33b40c2b54"


def new(feature, after):
    if feature["id"] in by:
        print(feature["id"], "- already there")
        return
    i = next(n for n, f in enumerate(atlas) if f["id"] == after) + 1
    atlas.insert(i, feature)
    by[feature["id"]] = feature
    print(feature["id"], "- added:", feature["name"])


def changed(fid, text, status_value=None):
    feature = by[fid]
    if not any(d.startswith(MARK) for d in feature["details"]):
        feature["details"].append(MARK + text)
        print(fid, "- detail added")
    else:
        print(fid, "- detail already there")
    if status_value:
        feature["status"] = status_value


def set_status(fid, value):
    print(fid, "-", by[fid]["name"], "->", value["status"])
    status[fid] = value


common = {"area": "user-library", "audience": "all", "platform": "both", "status": "live", "tier": "core", "src": SRC}
common["area"] = by["USL-010"]["area"]

new(
    {
        "id": "USL-014",
        "group": "Currently learning",
        "name": "Currently learning: recent books",
        "summary": "The reader's most recently read books, each at its last place: a section on the library home above Browse the Library, and a history icon in the header whose list opens as a drop-down on desktop and a drawer on phones (also from the phone reader bar).",
        "details": [
            "GET /api/profile/recent_books?limit=<n>&skip=<n> -> {items: [{book, title{en,he}, category, ref, he_ref, versions, time_stamp}], total}; total is counted only up to 21 and shown as '20+' (reader/views.py recent_books_api, UserLastPlace.as_recent_book).",
            "Library home (currentlyLearning/HomeSection.jsx): three cards on desktop and tablet (two columns from 843 to 1086px), compact one-line rows on a tinted band on phones; fewer than three texts leaves a dashed 'What you learn next will appear here.' slot. Nothing with no texts or with reading history off. It took the place of Recently Viewed (LIB-025).",
            "Signed out: only the latest text, from the user_history cookie (one place a book, five books, fourteen days), with 'Sign up or log in for free to save your spot in all your texts.'; no All history link.",
            "History icon (currentlyLearning/HistoryList.jsx): desktop drop-down 480px wide with five texts and 'All history (n)'; phone drawer from the trailing edge (85%, 420px at most) with as many rows as fit, focus kept inside, Escape and the scrim close it. Loaded again on each open, after the place being saved is sent. States: loading (the panel keeps its size), empty, one text, load failed with Try again, reading history off with a link to account settings, signed out with a sign-up pitch.",
            "Each row: a category-colour stripe, the title, 'Left off at {place} . {day}' (Today, 'Nov 29', or with the year once that month has come round again), an arrow; a link to the place in the versions it was read in.",
            "Analytics: section_viewed on the home section (attributes {state, books_shown, books_total}); section_clicked on its cards and links; nav_clicked in the history list, with item_type book and the position.",
        ],
        "refs": [
            "static/js/currentlyLearning/HomeSection.jsx",
            "static/js/currentlyLearning/HistoryList.jsx",
            "static/js/currentlyLearning/parts.jsx",
            "static/css/currently-learning.css",
        ],
        **common,
    },
    "USL-012",
)
new(
    {
        "id": "USL-015",
        "group": "Currently learning",
        "name": "History page: Texts and All activity",
        "summary": "The Library's /history has two views: Texts, one row per book at its last place, and All activity, everything read newest first; each shows ten at a time with Show more.",
        "details": [
            "Tabs Texts / All activity (UserHistoryPanel.jsx HistoryTabs, role=tablist); Texts is first. With no texts read the tabs show only if All activity has something (sheets, say).",
            "Texts: GET /api/profile/recent_books?limit=10&skip=<shown>; Show more while a full page came back and more are counted; a failed page offers Try again in place of Show more. Empty: 'Texts you learn will appear here, with your place saved as you move through each one.'",
            "All activity: the old history list, ten shown at a time with Show more in place of loading on scroll.",
            "Reading history off: 'You turned off reading history in settings. Turn it back on to see the texts you're currently learning.', the link to /settings/account, and no tabs.",
            "Analytics: section_viewed history_texts / history_activity; section_clicked on a tab (it belongs to the list it leaves), on rows and on Show more.",
        ],
        "refs": ["static/js/currentlyLearning/HistoryPage.jsx", "static/js/UserHistoryPanel.jsx"],
        **common,
    },
    "USL-014",
)
new(
    {
        "id": "USL-016",
        "group": "Currently learning",
        "name": "Currently learning: welcome back and first-read prompts",
        "summary": "Prompts that hang from the history icon while reading: a one-time note when the reader's first place is saved, a Welcome back card with Take me there when they open a text away from their saved place, and, signed out, a sign-up step after it.",
        "details": [
            "First-read note: once ever, when the server (first_place=1 on the sync) or the cookie says this was the reader's first saved place and they have been in a text 30 s; closes itself after 8 s unless hovered or focused.",
            "Welcome back: the saved place in the opened book (GET /api/profile/user_history?book=...&last_place=1&secondary=0&limit=1, looked up before this page's first save replaces it; signed out, the cookie) is over 30 minutes old and 3 or more segments from where the reader landed; shown 3 s after landing. Not on a page load that showed a modal.",
            "Take me there opens the place and ends the card for good, as does its close button or opening the history list; a signed-in reader who leaves it alone three times stops getting it; signed out it shows once a day per book.",
            "Signed out, 1.5 s after Take me there: 'Back at {place}' with sign-up.",
            "What was seen is kept in profile.settings.currently_learning_prompts (POST /api/profile) or, signed out, localStorage currently_learning_prompts; on signing in, what was used or seen and the cookie's places move into the account.",
            "Analytics: message_presented / message_clicked / message_dismissed with project currently_learning and message_name first_read, welcome_back, welcome_back_followup_signup.",
        ],
        "refs": ["static/js/currentlyLearning/Prompts.jsx", "static/js/sefaria/sefaria.js"],
        **common,
    },
    "USL-015",
)

changed(
    "LIB-025",
    "the Recently Viewed module is gone from the library home, on desktop and phones: Currently Learning (USL-014) shows the reader's last texts above Browse the Library.",
    "legacy",
)
changed(
    "USL-010",
    "the place saved is the segment at the reading line, not the section; the sync asks first_place=1 so the first-read note can show (USL-016); a place still waiting is sent as a beacon when the page is hidden; the signed-out cookie keeps one place a book, five books, fourteen days, and is merged into the account on signing in.",
)
changed(
    "USL-008", "the Library's History page has Texts and All activity views, ten at a time with Show more (USL-015)."
)

BY = "src/features/currently-learning, src/ui/CurrentlyLearning, src/lib/user/recent-books.ts"
set_status(
    "USL-014",
    {
        "status": "done",
        "note": "Home section, header drop-down, phone drawer (site header and reader bar). Signed out, the list offers Sign up / Log in links to this client's own pages in place of the round Google / Apple / email buttons; a signed-out reader's section is in the first paint (the server reads the cookie)",
        "by": BY,
    },
)
set_status(
    "USL-015",
    {
        "status": "done",
        "note": "Texts and All activity, ten at a time with Show more",
        "by": "src/features/user-history/UserHistoryRoute.tsx, src/features/currently-learning/CurrentlyLearningHistory.tsx",
    },
)
set_status(
    "USL-016",
    {
        "status": "done",
        "note": "First-read note, welcome back card and the signed-out sign-up step (Sign up / Log in links), for the first panel. Not checked against a live session",
        "by": "src/features/currently-learning/CurrentlyLearningPrompts.tsx, src/ui/CurrentlyLearning/Prompts.tsx, src/lib/user/currently-learning-prompts.ts",
    },
)
set_status(
    "LIB-025",
    {
        "status": "replaced",
        "note": "Removed with the old client's: Currently Learning (USL-014) took its place",
        "by": "src/features/currently-learning/CurrentlyLearningHome.tsx",
    },
)
set_status(
    "GUI-001",
    {
        "status": "done",
        "note": "Hamburger, logo and the Currently Learning history icon; no content-language toggle, as sefaria.org now",
        "by": "src/ui/SiteHeader",
    },
)
u = dict(status["USL-008"])
u["status"] = "done"
u["note"] = u["note"].split(" History's Texts")[0].rstrip() + " History has the Texts and All activity views (USL-015)."
set_status("USL-008", u)
u = dict(status["USL-010"])
u["note"] = (
    "Primary and sidebar (secondary) history, at the segment being read; signed out in the cookie (one place a book), merged into the account on signing in"
)
set_status("USL-010", u)

with open(T / "features.json", "w", encoding="utf-8") as out:
    json.dump(atlas, out, ensure_ascii=False, indent=1)
    out.write("\n")
with open(T / "rebuild-status.json", "w", encoding="utf-8") as out:
    json.dump(status, out, ensure_ascii=False, indent=1)
