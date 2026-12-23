import datetime
import os
import sys

import django
from pymongo.errors import DuplicateKeyError

django.setup()

from sefaria.model import *
from sefaria.system.database import db

he = VersionSet({"language": "he"}).word_count()
trans = VersionSet({"language": {"$ne": "he"}}).word_count()
sct = VersionSet({"versionTitle": "Sefaria Community Translation"}).word_count()

reference = (
    Lexicon().load({"name": "Jastrow Dictionary"}).word_count()
    + Lexicon().load({"name": "Klein Dictionary"}).word_count()
)

# Number of Contributors
# MongoDB's `history` / `links`, or the Postgres face when those domains are served there
contributors = set(History._collection().distinct("user"))
contributors = contributors.union(set(db.sheets.find({"status": "public"}).distinct("owner")))
contributors = len(contributors)

# Number of Links
links = Link._collection().count_documents({})

# Number of Source sheets
sheets = db.sheets.count_documents({})

metrics = {
    "timestamp": datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0),
    "heWords": he,
    "transWords": trans + reference,
    "sctWords": sct,
    "contributors": contributors,
    "links": links,
    "sheets": sheets,
}

try:
    db.metrics.insert_one(metrics)
except DuplicateKeyError:
    pass
