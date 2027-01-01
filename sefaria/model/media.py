from collections import defaultdict
from datetime import datetime
from urllib.parse import urlparse

import regex as re
import structlog

from sefaria.model.text import Ref
from sefaria.system.database import db

from . import abstract as abst
from . import text

logger = structlog.get_logger(__name__)


class Media(abst.AbstractMongoRecord):
    """
    Media for sidebar connection panel.
    """

    collection = "media"
    required_attrs = [
        "media_url",
        "source_he",
        "source",
        "media_type",
        "ref",
        "license",
        "source_site",
        "description",
        "description_he",
    ]

    def _normalize(self):
        # `ref` is a list of clips: where in the audio file each passage is read.
        # A clip may also have `words`: the [start, end] in seconds of each word read in the passage.
        for clip in self.ref:
            clip["sefaria_ref"] = Ref(clip["sefaria_ref"]).normal()

    def client_contents(self, ref):
        d = self.contents()
        t = {}
        t["media_url"] = d["media_url"]
        t["source"] = d["source"]
        t["source_he"] = d["source_he"]
        t["start_time"] = ref["start_time"]
        t["end_time"] = ref["end_time"]
        t["anchorRef"] = ref["sefaria_ref"]
        t["license"] = d["license"]
        t["source_site"] = d["source_site"]
        t["description"] = d["description"]
        t["description_he"] = d["description_he"]
        if ref.get("words"):
            t["words"] = ref["words"]
        return t


class MediaSet(abst.AbstractMongoSet):
    recordClass = Media


def get_media_for_ref(tref):
    oref = text.Ref(tref)
    regex_list = oref.regex(as_list=True)
    ref_clauses = [{"ref.sefaria_ref": {"$regex": r}} for r in regex_list]
    query = {"$or": ref_clauses}
    results = MediaSet(query=query)
    client_results = []
    ref_re = "(" + "|".join(regex_list) + ")"
    for media in results:
        for r in media.ref:
            if re.match(ref_re, r["sefaria_ref"]):
                client_results.append(media.client_contents(r))

    return client_results
