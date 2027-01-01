"""
Load the draft Hebrew Jastrow entries into the LOCAL database.   Usage, from the project root:
    DJANGO_SETTINGS_MODULE=sefaria.settings PYTHONPATH=. python jastrow_hebrew/load.py [check|load|rollback]
"""
import os, re, sys
import django
django.setup()
from bson import json_util
from sefaria import settings
from sefaria.model import *
from sefaria.model.lexicon import JastrowDictionaryEntry
from sefaria.system.database import db
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from entries import ENTRIES

LEX, INDEX = "Jastrow Dictionary", "Jastrow"
VTITLE = "Sefaria Hebrew Jastrow, 2026 (Claude Opus 5.6, unreviewed draft) ✧"
BACKUP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backup.json")
assert settings.MONGO_HOST in ("localhost", "127.0.0.1"), "This script is only for a local database"
problems = []

def link(tref, text):
    try:
        oref = Ref(tref)
        if oref.is_empty() or not oref.text('he').as_string().strip():
            problems.append(f"EMPTY {tref}")
    except Exception as e:
        problems.append(f"BAD {tref}: {e!r}"[:200])
        return text
    return f'<a class="refLink" href="/{oref.url()}" data-ref="{oref.normal()}">{text}</a>'

def entry_link(hw, text):
    if not db.lexicon_entry.find_one({"parent_lexicon": LEX, "headword": hw}):
        problems.append(f"NO ENTRY {hw}")
    oref = Ref(f"{INDEX}, {hw} 1")
    return f'<a dir="rtl" class="refLink" href="/{oref.url()}" data-ref="{oref.normal()}">{text}</a>'

def render(s):
    s = re.sub(r'\{\{([^|]+)\|([^}]+)\}\}', lambda m: link(m[1], m[2]), s)
    return re.sub(r'\[\[([^|\[]+)\|([^\]]+)\]\]', lambda m: entry_link(m[1], m[2]), s)

def build():
    out = {}
    for hw, e in ENTRIES.items():
        entry = JastrowDictionaryEntry().load({"parent_lexicon": LEX, "headword": hw})
        src = entry.content["senses"]
        senses = [{"definition": render(d), **({"number": n} if n else {})} for n, d in e["senses"]]
        if [s.get("number") for s in src] != [s.get("number") for s in senses]:
            problems.append(f"SENSES NOT PARALLEL {hw}")
        links = lambda ss: sum(s["definition"].count("data-ref") for s in ss)
        print(hw, "senses", len(src), "/", len(senses), " links en/he", links(src), "/", links(senses))
        out[hw] = {"content": {"morphology": e["morphology"], "senses": senses}}
    return out

def rollback():
    old = json_util.loads(open(BACKUP, encoding="utf-8").read())
    db.lexicon.replace_one({"_id": old["lexicon"]["_id"]}, old["lexicon"])
    for e in old["entries"]:
        db.lexicon_entry.replace_one({"_id": e["_id"]}, e)
    v = Version().load({"title": INDEX, "versionTitle": VTITLE})
    if v:
        v.delete()
    print("rolled back")

def load(translations):
    if not os.path.exists(BACKUP):
        with open(BACKUP, "w", encoding="utf-8") as f:
            f.write(json_util.dumps({"lexicon": db.lexicon.find_one({"name": LEX}),
                                     "entries": list(db.lexicon_entry.find({"parent_lexicon": LEX, "headword": {"$in": list(translations)}}))},
                                    ensure_ascii=False, indent=1))
    lex = Lexicon().load({"name": LEX})
    lex.translations = [{"version_title": VTITLE, "version_lang": "he"}]
    lex.save()
    for hw, he in translations.items():
        entry = JastrowDictionaryEntry().load({"parent_lexicon": LEX, "headword": hw})
        entry.translations = {"he": he}
        entry.save()
    if not Version().load({"title": INDEX, "versionTitle": VTITLE}):
        original = Version().load({"title": INDEX, "versionTitle": lex.version_title})
        Version({"title": INDEX, "versionTitle": VTITLE, "versionSource": "https://www.sefaria.org",
                 "language": "he", "actualLanguage": "he", "languageFamilyName": "hebrew", "direction": "rtl",
                 "isSource": False, "isPrimary": False, "status": "locked",
                 "versionNotes": "Experimental machine translation of six entries, for internal review.",
                 "chapter": {k: ([] if isinstance(c, list) else {}) for k, c in original.chapter.items()}}).save()
    print("loaded", len(translations))

if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    if mode == "rollback":
        rollback()
    else:
        t = build()
        print("PROBLEMS:", *(problems or ["none"]), sep="\n  ")
        if mode == "load" and not problems:
            load(t)
