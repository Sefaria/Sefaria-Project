"""Give the behavior specs' site public sheets: the public dump has none, and Voices is made of them.

Run by build/ci/start-e2e-app.sh, inside `manage.py shell`, when E2E_BDD_SITE=1. Only for the throwaway
database of that run.

  SHEETS sheets       enough for a Voices history longer than one page (20)
  the first ON_TOPIC  are on the topic page /topics/shabbat
"""

from sefaria.sheets import save_sheet
from sefaria.system.database import db

SHEETS = 45
ON_TOPIC = 3
TOPIC = {"slug": "shabbat", "asTyped": "Shabbat"}
OWNER = 900000001  # the PLAYWRIGHT_USER account

if db.sheets.count_documents({}, limit=1):
    print("sheets: the database already has some; leaving them as they are")
else:
    # The dump keeps the topic's links to production's sheets, which aren't in it.
    db.topic_links.delete_many({"toTopic": TOPIC["slug"], "is_sheet": True})
    for n in range(1, SHEETS + 1):
        save_sheet(
            {
                "title": f"Test sheet {n}",
                "summary": "",
                "status": "public",
                "datePublished": f"2026-01-01T00:{n:02d}:00",
                "options": {"language": "bilingual", "layout": "stacked", "langLayout": "heRight"},
                "sources": [{"outsideText": f"<p>Text of test sheet {n}</p>"}],
                "topics": [dict(TOPIC)] if n <= ON_TOPIC else [],
            },
            OWNER,
            search_override=True,
        )
    print(f"sheets: created {SHEETS}, {ON_TOPIC} of them on /topics/{TOPIC['slug']}")
