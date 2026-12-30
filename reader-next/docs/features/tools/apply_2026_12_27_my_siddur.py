"""Atlas entries for My Siddur (siddur personalization): six features and their rebuild status. Safe to run again."""

import json
import pathlib

T = pathlib.Path(__file__).resolve().parents[1]
FEATURES = T / "features.json"
STATUS = T / "rebuild-status.json"

FLAG = "Behind the remote-config switch `siddur_personalization` (off by default); phones only."


def entry(fid, area, group, name, summary, details, src, audience="all", tier="standard"):
    return {
        "id": fid,
        "area": area,
        "group": group,
        "name": name,
        "summary": summary,
        "details": details,
        "tier": tier,
        "src": src,
        "audience": audience,
        "platform": "mobile",
        "status": "live",
        "refs": [],
    }


NEW = [
    entry(
        "SHL-097",
        "reader-shell",
        "Reader controls",
        "My Siddur sheet",
        "A sheet to choose a nusach and a siddur: four nusachim (Ashkenaz, Sefard, Edot HaMizrach, Chabad), and under a nusach "
        "with several siddurim, a list of them by nickname. Two buttons: Save to my account, Continue without saving.",
        [
            FLAG,
            "A dialog (role=dialog, aria-modal, labelled by its title) rendered into <body>: a bottom sheet at 540px and under, a "
            "centred 420px dialog above. 44px tap targets.",
            "Opens with the page's nusach and siddur selected, not the saved choice. Choosing a nusach selects its first siddur; a "
            "nusach with one siddur shows no list. The English interface shows each nusach's English and Hebrew name, the Hebrew "
            "interface its Hebrew name.",
            "Focus moves to the dialog itself on open, stays inside it (Tab and Shift+Tab wrap) and returns on close to where it "
            "was, or to the settings button. ×, Escape and a tap outside close it; Escape never reaches the panel behind.",
            "The siddurim, their ids, order, nicknames and pinned versions come from the server (sefaria/helper/siddur.py "
            "SIDDUR_BOOKS).",
        ],
        "static/js/MySiddurSheet.jsx; static/css/my-siddur.scss",
    ),
    entry(
        "SHL-098",
        "reader-shell",
        "Reader controls",
        "My Siddur opens by itself, once",
        "The sheet opens by itself on a reader's first siddur text: when the reader has no choice yet, has not closed it this "
        "visit, and nothing else covers the page. Never on a table of contents, never in the server's render.",
        [
            FLAG,
            "A choice is a siddur's id the server still offers: saved in the profile (settings.siddur) when signed in, else the "
            "visit cookie `siddur_choice`.",
            "Closing or answering the sheet sets the session cookie `siddur_picker_seen`; the sheet also stays closed for the page "
            "where cookies are refused.",
            "The sheet and the promo (interrupting) modal never cover each other: each says when it covers the page and waits "
            "for the other (usePageCover).",
        ],
        "static/js/MySiddur.jsx; static/js/context.js (PageCoverProvider)",
    ),
    entry(
        "SHL-099",
        "reader-shell",
        "Reader controls",
        "Saving and switching siddur",
        "Save to my account saves the siddur to the profile; signed out, it goes through login or registration and returns the "
        "reader to their prayer with the choice saved. Continue without saving opens the chosen siddur. A switch lands on the "
        "same prayer, or near it.",
        [
            FLAG,
            "Signed in: POST /api/profile with settings.siddur = the siddur's id. An invalid id is dropped by the server.",
            "Signed out: the choice is kept in the session cookie `siddur_choice`, the sheet stays up with its controls off, and "
            "login opens with next=/api/siddur/save-choice?siddur=<id>&next=<where the reader lands>. save-choice saves only a "
            "siddur that matches the reader's own cookie, sets `siddur_saved` for five minutes and redirects.",
            "Continue without saving: signed out, the choice lasts for the visit; signed in, the account's saved siddur is never "
            "changed.",
            "Switching: GET /api/siddur/switch?ref=<the ref being read>&book=<title> answers {ref, how} (same, prayer, fallback, "
            "service, book). The text opens in place (history entry replaced) with the siddur's pinned version; `book` opens the "
            "table of contents. A failed lookup leaves the reader where they are. A screen reader hears 'Opened in your siddur'.",
        ],
        "static/js/MySiddur.jsx; static/js/sefaria/siddur.js; reader/views.py (save_siddur_choice, siddur_switch_api)",
    ),
    entry(
        "SHL-100",
        "reader-shell",
        "Reading settings menu",
        "My Siddur settings button and Current Siddur",
        "On a siddur's text the reader bar has one settings button in place of the bookmark and the A; its menu ends with "
        "'Current Siddur', the open siddur's name and a Change link that opens the sheet.",
        [
            FLAG,
            "The button's name is Preferences. The bookmark keeps its place, hidden, so the title stays centred.",
            "The open siddur is named by its nusach, and its nickname too where the nusach has several ('Sefard · Standard').",
            "Change's accessible name says what it changes ('Change: Current Siddur, Sefard · Standard') and that it opens a "
            "dialog; it closes the menu first.",
        ],
        "static/js/ReaderPanel.jsx; static/js/ReaderDisplayOptionsMenu.jsx; static/js/MySiddur.jsx (MySiddurMenuSection)",
    ),
    entry(
        "SHL-101",
        "reader-shell",
        "Single vs multi-panel",
        "My Siddur in the phone menu",
        "The phone's menu has a 'My Siddur' link under Texts for a signed-in reader with a saved siddur. After the first save a "
        "note under the menu button ('Your siddur is saved') points to it, once.",
        [
            FLAG,
            "The link opens the saved siddur at its first section, with its pinned version (its table of contents until the first "
            "section is known; looked up only once the menu is open). A choice kept only for the visit shows no link.",
            "The note is armed by a signed-in save that the server confirmed, or by `siddur_saved` on the way back from login. "
            "localStorage `mySiddurMenuNote` is 'pending', then 'done' once shown: it never shows twice in a browser.",
            "The note fades by itself after eight seconds (held while hovered or focused), and closes on its × or a tap on the "
            "menu button it hangs from; the button has a soft circle behind it meanwhile.",
        ],
        "static/js/Header.jsx (MobileNavMenu); static/js/MySiddurMenuNote.jsx",
        audience="signed-in",
    ),
    entry(
        "ANL-018",
        "analytics",
        "Shell events",
        "My Siddur analytics",
        "GA4 events of My Siddur: the sheet and the menu note as messages (presented, clicked, dismissed with how), the phone "
        "menu as nav_clicked, a save's outcome as action_completed, and the settings button and Change as element_clicked.",
        [
            "message_presented / message_clicked / message_dismissed: project my_siddur; message_name siddur_picker (modal) or "
            "siddur_saved_note (toast); message_view_id pairs a showing with its clicks and its end. exit: close_button, "
            "escape_key, background_clicked, timed_out, menu_opened, navigated, page_closed, or the value of the button clicked.",
            "Clicked values are fixed English snake_case in either interface: a nusach ('edot_hamizrach'), a siddur with its nusach "
            "first ('sefard_weekday_linear'), save_to_my_account, continue_without_saving.",
            "nav_clicked: header/menu/mobile_menu on opening the phone menu; mobile_menu/page/my_siddur on the link.",
            "action_completed: flow my_siddur, action siddur_saved, status success or failure, error http_<status>, network_error "
            "or unknown, item_type book, item_id the siddur's title. Sent once the server has answered.",
            "element_clicked, flow reader: icon/preferences (menu, preferences_menu) on opening the settings menu; "
            "button/change_siddur (setting, my_siddur) for Change. Every event goes by beacon.",
        ],
        "static/js/mySiddurAnalytics.js; static/js/uiAnalytics.js",
        audience="system",
    ),
]

BY = "src/features/siddur, src/lib/siddur, src/ui/MySiddurSheet/MySiddurSheet.tsx"
REBUILT = {
    "SHL-097": {
        "status": "done",
        "note": "Same sheet, words (English and Hebrew), test ids and keyboard behaviour. The primary button is this client's Button, which "
        "marks itself aria-disabled rather than disabled. A siddur with no Hebrew nickname shows its English title (sefaria.org "
        "falls back to the index's Hebrew title); no offered siddur is shown that way today.",
        "by": "src/ui/MySiddurSheet/MySiddurSheet.tsx, src/lib/siddur/books.ts",
    },
    "SHL-098": {
        "status": "done",
        "note": "Deliberate difference: a phone is a screen 842px wide or less (this client's one-panel rule), known after the first "
        "render; sefaria.org decides from the User-Agent on the server. The siddurim and the reader's choice come from "
        "GET /api/siddur/choice (the old client has them in its page props), fetched only while the switch is on. This client "
        "has no promo modal, so the page-cover rule has one participant for now (src/features/shell/page-cover.ts).",
        "by": "src/features/siddur/MySiddur.tsx, src/features/siddur/data.ts, src/features/shell/page-cover.ts",
    },
    "SHL-099": {
        "status": "done",
        "note": "Login and the way back stay in this client: /login is its own page and the landing address is one it serves. A "
        "switch updates the panel through the workspace (replace), so the address is written by the router.",
        "by": BY + ", src/lib/siddur/choice.ts",
    },
    "SHL-100": {
        "status": "done",
        "note": "The icon swap is in CSS (842px), so the server's markup is the same for every screen; the button's name becomes "
        "Preferences after the first render. The section sits after sefaria.org's rows and before this client's own "
        "(session recording, interactive page).",
        "by": "src/ui/ReaderControls/ReaderControls.tsx, src/ui/DisplaySettingsMenu/DisplaySettingsMenu.tsx, src/features/reader/TextPanel.tsx",
    },
    "SHL-101": {
        "status": "done",
        "note": "The menu icon has an empty alt (its label is beside it), as this menu's other items. One note at a time: in the "
        "site header where it shows, in the reader's own bar while reading.",
        "by": "src/features/siddur/MySiddurMenu.tsx, src/ui/MySiddurMenuNote/MySiddurMenuNote.tsx, src/ui/SiteHeader/SiteHeader.tsx",
    },
    "ANL-018": {
        "status": "done",
        "note": "Same event names and fields. Events are asserted on the analytics log; not checked against a live GA4 property.",
        "by": "src/lib/analytics/messages.ts, src/lib/analytics/my-siddur.ts",
    },
}

features = json.loads(FEATURES.read_text(encoding="utf-8"))
have = {f["id"] for f in features}
for f in NEW:
    if f["id"] in have:
        features[next(i for i, x in enumerate(features) if x["id"] == f["id"])] = f
    else:
        features.append(f)
FEATURES.write_text(json.dumps(features, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

status = json.loads(STATUS.read_text(encoding="utf-8"))
status.update(REBUILT)
STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"atlas: {len(features)} features, {len(status)} statuses")
