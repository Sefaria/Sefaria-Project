"""2026-12-30, what the old client gained and the new reader had missed: the Change translation link, the phone menu's sign-up row, and
the smaller changes; then the settings pages and the newsletter page. Idempotent: run twice, nothing changes."""

import json
import os
import pathlib

T = pathlib.Path(os.environ.get("ATLAS_DIR") or pathlib.Path(__file__).resolve().parents[1])
atlas = json.load(open(T / "features.json", encoding="utf-8"))
by = {f["id"]: f for f in atlas}
status = json.load(open(T / "rebuild-status.json", encoding="utf-8"))

MARK = "CHANGED 2026-12-30: "


def changed(fid, text, name=None, summary=None, group=None):
    feature = by[fid]
    if not any(d.startswith(MARK) for d in feature["details"]):
        feature["details"].append(MARK + text)
    if name:
        feature["name"] = name
    if summary:
        feature["summary"] = summary
    if group:
        feature["group"] = group


def new(feature, after):
    if feature["id"] in by:
        return
    i = next(n for n, f in enumerate(atlas) if f["id"] == after) + 1
    atlas.insert(i, feature)
    by[feature["id"]] = feature


def set_status(fid, value):
    print(fid, "-", by[fid]["name"], "->", value["status"])
    status[fid] = value


changed(
    "TXD-064",
    "the strip ('Want to change the translation?') is gone from the old client (#4279). In its place the text header's version line ends with a link, 'Change translation' / 'החלפת תרגום' ('Change' / 'החלפה' on a phone or in a panel 600px wide or less; the accessible name is always the full one), which opens the sidebar's Translations. Shown in English and bilingual when the book has more than one translation and the one shown is among them; never in the Siddurim (Liturgy > Siddur). The version line is one line: a name too long for it ends in an ellipsis and shows whole in a card on hover. No cookie.",
    name="Change translation link",
    summary="Beside the translation's name in the text header, a link opens the list of translations.",
    group="Text header",
)
set_status(
    "TXD-064",
    {
        "status": "done",
        "note": "A name that is cut shows whole for a mouse only: there is no hover on a touch screen",
        "by": "src/ui/PanelHeader/VersionLine.tsx, src/lib/reader/change-translation.ts, src/features/reader/TextPanel.tsx",
    },
)
changed(
    "VER-005",
    "the attribution and the version's name share one line, cut with an ellipsis, with the Change translation link (TXD-064) after it.",
)
set_status("VER-005", {"status": "done", "by": "src/lib/reader/header.ts, src/ui/PanelHeader/VersionLine.tsx"})
changed(
    "GUI-011",
    "signed out, the phone menu starts with a row under the search, 'Sign Up • Log In' / 'להרשמה • להתחברות' beside a profile icon, and the two items at the menu's end are gone; signed in, its last item reads 'Log Out' / 'ניתוק' (#4298).",
)
changed(
    "BOK-005",
    "the second tab reads 'Versions & Licenses' / 'מהדורות ורשיונות' (#4266); its address is still ?tab=versions.",
)
changed("GUI-007", "the notice has data-nosnippet, so search engines leave its words out of a page's snippet (#4293).")
changed("TOP-028", "the AI disclosure's hover card has no Feedback link (#4361).")
changed("CON-063", "offered on dictionaries too (#4145).")
changed("CON-072", "the two lexicon tools are offered only where the index has a lexiconName (#4145).")
changed(
    "AI-011",
    "a signed-in reader's 'Hide Ask button' choice is saved to their account (#4004): GET /api/library-assistant answers floatingButtonHidden, the widget gets it as hide-launcher, and chatbot:launcher_visibility posts it to /api/profile.",
)

# ---- the settings pages ----

changed(
    "RTE-013",
    "/settings/account, /settings/library-assistant, /settings/developer and /settings/developer/projects/<id> are this client's on the Library host, one page with a menu of tabs; signed out, they go to log in and back. The developer addresses are a 404 where Django has developer settings off (DEVELOPER_SETTINGS_ENABLED, off by default; DEVELOPER_SETTINGS_STAFF_ONLY). /settings/account/user (POST), /settings/profile and the emailed link /settings/developer/confirm-email/<key> stay Django's.",
    name="Settings URLs",
    summary="Signed-in users manage their account, the Library Assistant and developer settings under /settings.",
)
set_status(
    "RTE-013",
    {"status": "done", "by": "src/routes/_settings.tsx, src/lib/settings/pages.ts, src/lib/routing/django-paths.ts"},
)
changed(
    "ACC-003",
    "the first tab of the settings page (#3774, #4042). GET /api/settings/state answers what the page shows; saving posts the old page's own requests. The Library Assistant's switch moved to its own tab (ACC-017). A page kept by the browser's back/forward cache hides the account until the server has said whose session it is.",
    summary="The settings page's first tab: notification frequency, languages, reading history, customs, email, Google Drive and the choice of reader.",
)
by["ACC-003"]["status"] = "live"
set_status(
    "ACC-003",
    {
        "status": "done",
        "by": "src/features/settings/SettingsPage.tsx, src/features/settings/AccountTab.tsx, src/lib/settings/state.ts",
    },
)
changed("ACC-004", "on this client's account tab; the email change still posts to Django's /settings/account/user.")
by["ACC-004"]["status"] = "live"
set_status("ACC-004", {"status": "done", "by": "src/features/settings/AccountTab.tsx"})


def settings_feature(fid, name, summary, details, by_, refs, after, audience="signed-in"):
    new(
        {
            "id": fid,
            "area": "accounts",
            "group": "Developer settings" if fid != "ACC-017" else "Account settings",
            "name": name,
            "summary": summary,
            "details": details,
            "audience": audience,
            "platform": "all",
            "status": "live",
            "tier": "standard",
            "refs": refs,
            "src": "static/js/SettingsPage.jsx",
        },
        after,
    )
    set_status(fid, {"status": "done", "by": by_})


settings_feature(
    "ACC-017",
    "Library Assistant settings",
    "A settings tab turns the Library Assistant on or off and holds what it knows about the reader and how it should answer.",
    [
        "/settings/library-assistant (#4316): the assistant's switch, the personal profile it keeps (on or off, edit, clear) and custom instructions.",
        "The profile and instructions are read from and saved to the assistant's own service with the reader's token (AI-003), never through Django. Unsaved text asks before the page is left.",
    ],
    "src/features/settings/assistant, src/lib/assistant/personalization.ts",
    ["static/js/LibraryAssistantSettings.jsx"],
    "ACC-016",
)
settings_feature(
    "ACC-018",
    "Developer settings: setting up",
    "A reader turns on developer settings by confirming their email, saying who they are, and making a first project and key.",
    [
        "/settings/developer (#3774, #4042), only where Django has DEVELOPER_SETTINGS_ENABLED. Welcome, confirm your email (skipped when Google or Apple vouches for it), about you, a project, a key.",
        "While a confirmation email is out the page asks the server every few seconds, less often after a minute, and at once when the link is opened in another tab.",
        "?share (the Powered by site's link) ends setup at the publishing form; ?continue goes on with setup.",
    ],
    "src/features/settings/developer/DeveloperSettings.tsx, welcome.tsx, confirm-email.tsx",
    ["static/js/SettingsPage.jsx", "powered_by/developer_views.py"],
    "ACC-017",
)
settings_feature(
    "ACC-019",
    "Developer settings: projects and API keys",
    "A developer keeps projects and, in each, API keys that can be shown, copied, limited to a website and deleted.",
    [
        "The home lists every project with its keys. A key's value is shown once when made and on request after; it is kept only in the component that shows it: never in an address, the browser history, a stored cache, the log or analytics.",
        "The tab is on the page only while it is open. Leaving the page clears it, and a page the browser kept checks with the server before showing anything.",
    ],
    "src/features/settings/developer/home.tsx, keys-table.tsx, key-form.tsx, src/lib/settings/developer/api.ts",
    ["static/js/SettingsPage.jsx", "static/js/developerSettingsApi.js"],
    "ACC-018",
)
settings_feature(
    "ACC-020",
    "Developer settings: publishing to Powered by Sefaria",
    "A developer submits a project to the Powered by Sefaria gallery from its settings.",
    [
        "A form for the listing's words, links and categories; staff review it. A project made in this form is created and submitted in one request."
    ],
    "src/features/settings/developer/publish.tsx",
    ["static/js/SettingsPage.jsx", "powered_by/developer.py"],
    "ACC-019",
)
settings_feature(
    "ACC-021",
    "Developer settings: the emailed link's pages",
    "Opening the confirmation link shows that the email is confirmed, or why the link no longer works, with a way to get a new one.",
    [
        "Django opens /settings/developer/confirm-email/<key> and redirects: to /settings/developer/email-confirmed, or, in a browser on the new reader, to /settings/developer/email-link for a link that is used, expired or for another address. The outcome is kept in the session and read from GET /api/developer/email-link, so the key is never in that page's address. No login; never framed.",
        "While the new reader is offered to staff only, a signed-out browser is taken off it by Django's first response, and Django draws the same page.",
    ],
    "src/features/settings/developer/link-pages.tsx, src/lib/settings/developer/email-link.ts",
    ["powered_by/developer_views.py"],
    "ACC-020",
    audience="all",
)
changed(
    "AI-003",
    "the token is also sent with the Library Assistant settings' own requests to the assistant's service (ACC-017).",
)
set_status(
    "AI-003",
    {
        "status": "done",
        "note": "Eligibility and the encrypted user token read for the widget and the assistant's settings",
        "by": "src/lib/assistant/access.ts, src/lib/assistant/personalization.ts",
    },
)
changed(
    "ANL-016",
    "the old client's flow events (flowAnalytics.js: flow_started, flow_ended, step_started, step_completed, action_completed, element_clicked) are sent for the Library Assistant and developer settings, with fixed values only (src/lib/analytics/flow.ts).",
)

# ---- the newsletter page ----

changed(
    "STA-012",
    "/newsletter is this client's (#3120): choose newsletters, confirm, then a short survey; a signed-in reader manages the subscriptions they have. It uses the same /api/newsletter addresses. /word-by-word and /ramban-sponsorships are still Django's pages.",
)
set_status(
    "STA-012",
    {
        "status": "partial",
        "note": "/educators and /newsletter ported; /word-by-word and the sponsorship pages are still Django's",
        "by": "src/routes/$page.tsx, src/features/static-page, src/lib/static-page, src/features/static-page/ports/EducatorsPage.tsx, src/features/static-page/ports/newsletter",
    },
)
changed("PRM-016", "the newsletter page itself is STA-012's.")

with open(T / "features.json", "w", encoding="utf-8") as out:
    json.dump(atlas, out, ensure_ascii=False, indent=1)
    out.write("\n")
with open(T / "rebuild-status.json", "w", encoding="utf-8") as out:
    json.dump(status, out, ensure_ascii=False, indent=1)
