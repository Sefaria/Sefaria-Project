"""2026-12-30, what the old client gained and the new reader had missed: the Change translation link, the phone menu's sign-up row, and
the smaller changes. The settings pages and the newsletter page have their own part below. Idempotent: run twice, nothing changes."""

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
set_status("TXD-064", {"status": "done", "note": "A name that is cut shows whole for a mouse only: there is no hover on a touch screen", "by": "src/ui/PanelHeader/VersionLine.tsx, src/lib/reader/change-translation.ts, src/features/reader/TextPanel.tsx"})
changed("VER-005", "the attribution and the version's name share one line, cut with an ellipsis, with the Change translation link (TXD-064) after it.")
set_status("VER-005", {"status": "done", "by": "src/lib/reader/header.ts, src/ui/PanelHeader/VersionLine.tsx"})
changed(
    "GUI-011",
    "signed out, the phone menu starts with a row under the search, 'Sign Up • Log In' / 'להרשמה • להתחברות' beside a profile icon, and the two items at the menu's end are gone; signed in, its last item reads 'Log Out' / 'ניתוק' (#4298).",
)
changed("BOK-005", "the second tab reads 'Versions & Licenses' / 'מהדורות ורשיונות' (#4266); its address is still ?tab=versions.")
changed("GUI-007", "the notice has data-nosnippet, so search engines leave its words out of a page's snippet (#4293).")
changed("TOP-028", "the AI disclosure's hover card has no Feedback link (#4361).")
changed("CON-063", "offered on dictionaries too (#4145).")
changed("CON-072", "the two lexicon tools are offered only where the index has a lexiconName (#4145).")
changed("AI-011", "a signed-in reader's 'Hide Ask button' choice is saved to their account (#4004): GET /api/library-assistant answers floatingButtonHidden, the widget gets it as hide-launcher, and chatbot:launcher_visibility posts it to /api/profile.")

with open(T / "features.json", "w", encoding="utf-8") as out:
    json.dump(atlas, out, ensure_ascii=False, indent=1)
    out.write("\n")
with open(T / "rebuild-status.json", "w", encoding="utf-8") as out:
    json.dump(status, out, ensure_ascii=False, indent=1)
