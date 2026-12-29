"""2026-12-27, the save redesign of the old client (the star, and "Save to Favorites" on a phone): one new feature (CON-076), the
entries the redesign changed, and their rebuild status. Idempotent: run twice, nothing changes."""

import json
import os
import pathlib

T = pathlib.Path(os.environ.get("ATLAS_DIR") or pathlib.Path(__file__).resolve().parents[1])
atlas = json.load(open(T / "features.json", encoding="utf-8"))
by = {f["id"]: f for f in atlas}
status = json.load(open(T / "rebuild-status.json", encoding="utf-8"))

MARK = "CHANGED 2026-12-27 (the star redesign): "


def new(feature, after):
    if feature["id"] in by:
        print(feature["id"], "- already there")
        return
    i = next(n for n, f in enumerate(atlas) if f["id"] == after) + 1
    atlas.insert(i, feature)
    by[feature["id"]] = feature
    print(feature["id"], "- added:", feature["name"])


def changed(fid, text, name=None, summary=None):
    """Appends the dated detail once, and sets the name and summary the redesign made out of date."""
    feature = by[fid]
    if not any(d.startswith(MARK) for d in feature["details"]):
        feature["details"].append(MARK + text)
        print(fid, "- detail added")
    else:
        print(fid, "- detail already there")
    if name:
        feature["name"] = name
    if summary:
        feature["summary"] = summary


def set_status(fid, value):
    print(fid, "-", by[fid]["name"], "->", value["status"])
    status[fid] = value


new(
    {
        "id": "CON-076",
        "area": "connections",
        "group": "Resources view",
        "name": "Save to Favorites in the Tools list (phones)",
        "summary": "In the single-panel (phone) layout the Tools list has a Save to Favorites button that saves the selected passage, or removes it; its words say whether it is saved. It stands in for the reader bar's Save button, which a phone no longer has.",
        "details": [
            "SaveToFavoritesButton in ToolsList, after Compare Text and before Notes, given only when not multiPanel: savedItem = {ref: Sefaria.humanRef(srefs), versions: currVersions} (ConnectionsPanel.jsx).",
            'A button with aria-pressed: the star (lucide_star.svg, lucide_star_filled.svg once saved), "Save to Favorites" / "Saved to Favorites" (connections_panel.save_to_favorites, connections_panel.saved_to_favorites; Hebrew "שמירה במועדפים" / "נשמר במועדפים") and, once saved, checkmark.svg 8px after the words (.saveToFavoritesCheck). No tooltip: a phone has no hover, so the words carry the state.',
            "Shares useSavedItem with the reader bar's SaveButton: one post at a time, the event Saved / saving, and signed out the Save sign-up modal (static/js/tests/saveButtons.test.js).",
        ],
        "audience": "all",
        "platform": "mobile",
        "status": "live",
        "tier": "core",
        "refs": ["static/js/ConnectionsPanel.jsx:852", "static/js/Misc.jsx:1512"],
        "src": "Sefaria-Project master 33b40c2b54",
    },
    "CON-015",
)

changed(
    "USL-011",
    'the Save icon is a star (getSaveButtonImage: /static/icons/lucide_star.svg, lucide_star_filled.svg once saved), and the saving logic is the useSavedItem hook, shared with the Tools list\'s Save to Favorites (CON-076). Sefaria._isSavedItemOf: a saved item is this one when its versions are the same and its ref is the item\'s as given or its human form (the server saves "Genesis.1.4-6" as "Genesis 1:4-6"); getSavedItem and removeSavedItem both use it.',
    name="Save (star) button",
    summary="Users can save texts and sheets to their saved list with a star button; anonymous users are prompted to sign up.",
)
changed(
    "USL-001",
    "the button is a star, and only the multi-panel layout has it in the text header; in the single-panel (phone) layout saving is the Tools list's Save to Favorites (CON-076).",
    name="Save (star) button in text header",
)
changed(
    "SHL-074",
    "multi-panel: Close and the hidden placeholder SaveButton on the left, Save (a star) and the display 'A' on the right. Single-panel: the menu button on the left and no Save button on either side. Signed out, Save opens the 'Want to save this?' modal (GUI-004).",
)
changed(
    "SHL-062",
    "the phone's panel header no longer has the Save button: hamburger, title and version, the display 'A' (and the history icon of Currently Learning before it). Saving is in the sidebar (CON-076).",
)
changed(
    "GUI-001",
    "the mobile header has no language toggle on any page; the box at its right holds the Currently Learning history icon in the Library. The .mobileHeaderLanguageToggle rules are gone from s2.css.",
    summary="The mobile header shows hamburger, logo and, in the Library, the history icon.",
)
changed(
    "LIB-002",
    "the page's own toggle shows at every width: the rule that hid .navTitle .languageToggle at 842px or less is gone, and the category and book pages no longer require multiPanel for theirs (TextCategoryPage.jsx, BookPage.jsx).",
)
changed(
    "USL-008",
    'the tabs\' icons are lucide_star.svg, lucide_history.svg and lucide_square_pen.svg; the Saved page\'s empty message is user_history_panel.saved_empty.star_hint, "Click the star icon on texts or sheets to save them here." / "לחיצה על סמל הכוכב בתוך מקורות או דפי מקורות תשמור אותם כאן."; Saved, History and Notes say they are empty in one style (.savedHistoryMessage.sans-serif: 16px, upright, --text-muted); the language toggle is not shown in the Library module.',
)
changed(
    "USL-003",
    "the empty message has the class savedHistoryMessage, so it reads as the Saved and History pages' (16px, upright, --text-muted).",
)
changed(
    "GUI-004",
    "the Save kind reads 'Want to save this?' / 'רוצים לשמור את זה?', with the bullets 'Save passages and source sheets' / 'שמרו קטעים ודפי מקורות' (lucide-star-white.svg) and 'View the texts you are currently learning' / 'צפייה בטקסטים שבלימוד כעת' (history-white.svg) in place of 'Save texts' and 'View your reading history'. The other kinds are unchanged.",
)

set_status(
    "CON-076",
    {
        "status": "done",
        "note": "Shown at 842px or less by CSS, as this client decides every phone layout. It is the panel's own Save (the chosen verses while the sidebar is open). Its star is this client's icon set's, drawn in the row's colour, as the other tools' icons",
        "by": "src/ui/ConnectionsPanel/FilterRow.tsx, src/ui/ConnectionsPanel/ResourcesView.tsx, src/features/reader/TextPanel.tsx",
    },
)
SAVE_NOTE = "Save/remove on the server, state from the saved list (a ref matched in its normal form too); the star; sheets wait for Voices"
set_status(
    "USL-011",
    {
        "status": "done",
        "note": SAVE_NOTE,
        "by": "src/features/reader/use-reader-history.ts, src/lib/user/history.ts, src/ui/ReaderControls",
    },
)
set_status(
    "USL-001",
    {
        "status": "done",
        "note": SAVE_NOTE
        + ". Hidden at 842px or less, where Save to Favorites (CON-076) saves. No hidden placeholder on the left: the bar's grid centres the title",
        "by": "src/features/reader/use-reader-history.ts, src/features/reader/TextPanel.tsx",
    },
)
set_status(
    "GUI-001",
    {
        "status": "partial",
        "note": "Hamburger and logo; no content-language toggle, as sefaria.org now. The right-hand box is empty: the Currently Learning history icon is not built",
        "by": "src/ui/SiteHeader",
    },
)
set_status(
    "LIB-002",
    {
        "status": "done",
        "note": "Heading, aleph/ayin content-language toggle (on the page at every width) and moderator buttons (Add Category, Reorder) built",
        "by": "src/ui/LibraryHome, src/ui/ContentLanguage, src/ui/AdminButtons, src/ui/CategoryEditor",
    },
)
set_status(
    "GUI-004",
    {
        "status": "done",
        "note": "Modal, all eight kinds; links to the client's own auth page. Bullet icons are this client's icon set's (the Save kind: star and history), not the old white image files",
        "by": "src/ui/SignUpModal, src/ui/Modal",
    },
)
set_status(
    "USL-008",
    {
        "status": "partial",
        "note": "Saved and History pages with per-item Save; no language toggle (sefaria.org's Library no longer has one here). The tabs' star, history and square-pen icons are drawn in the tab's colour from this client's icon set. History's Texts / All activity views are not built",
        "by": "src/routes/saved.tsx, src/routes/history.tsx, src/features/user-history, src/ui/UserHistoryPage",
    },
)

with open(T / "features.json", "w", encoding="utf-8") as out:
    json.dump(atlas, out, ensure_ascii=False, indent=1)
    out.write("\n")
with open(T / "rebuild-status.json", "w", encoding="utf-8") as out:
    json.dump(status, out, ensure_ascii=False, indent=1)
