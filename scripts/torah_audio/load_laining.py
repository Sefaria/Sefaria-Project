"""
Loads recordings of Torah reading, with verse and word timings, into the `media` collection.

    python scripts/torah_audio/load_laining.py genesis_1.json            # say what would change
    python scripts/torah_audio/load_laining.py genesis_1.json --apply    # add or update
    python scripts/torah_audio/load_laining.py genesis_1.json --remove   # undo

It touches only the recordings named in the file (unlike scripts/load_media.py, which drops the whole collection).
The file has two lists:

- `recordings`: whole `Media` records to add, recognized by `source` and `media_url`
- `word_timings`: for recordings that are in the collection already, the `words` to add to their verses

`words` holds a [start, end] in seconds for each word, a maqaf separating two words. The reader counts words in the same
way (static/js/sefaria/wordHighlight.js), and marks none in a verse where the numbers differ.
"""

import argparse
import json
import os

import django

django.setup()

from sefaria.model.media import Media
from sefaria.model.text import Ref
from sefaria.system.database import db


def check(ref, words, start, end):
    times = [time for word in words for time in word]
    if times != sorted(times) or times[0] < start - 0.01 or times[-1] > end + 0.01:
        raise ValueError(f"{ref}: word timings are out of order, or outside the verse")


def load_recording(data, apply):
    for clip in data["ref"]:
        check(clip["sefaria_ref"], clip["words"], clip["start_time"], clip["end_time"])
    key = {"source": data["source"], "media_url": data["media_url"]}
    media = Media().load(key)
    print(f"{'update' if media else 'add'}: {data['source']}, {len(data['ref'])} verses")
    if apply:
        media = media or Media()
        media.load_from_dict(data)
        media.save()


def load_word_timings(data, apply):
    media = Media().load({"source": data["source"], "media_url": data["media_url"]})
    if not media:
        print(f"skip: {data['source']} is not in the collection")
        return
    matched = 0
    for clip in media.ref:
        words = data["words"].get(Ref(clip["sefaria_ref"]).normal())
        if words:
            check(clip["sefaria_ref"], words, float(clip["start_time"]), float(clip["end_time"]))
            clip["words"] = words
            matched += 1
    print(f"add word timings: {data['source']}, {matched} verses")
    if apply:
        media.save()


def remove(data):
    for recording in data["recordings"]:
        key = {"source": recording["source"], "media_url": recording["media_url"]}
        print(f"remove: {recording['source']}, {db.media.delete_many(key).deleted_count} recording(s)")
    for timings in data["word_timings"]:
        key = {"source": timings["source"], "media_url": timings["media_url"]}
        db.media.update_many(key, {"$unset": {"ref.$[].words": ""}})
        print(f"remove word timings: {timings['source']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", help="a file in scripts/torah_audio")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--apply", action="store_true")
    group.add_argument("--remove", action="store_true")
    args = parser.parse_args()
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), args.file), encoding="utf-8") as f:
        data = json.load(f)
    if args.remove:
        remove(data)
    else:
        for recording in data["recordings"]:
            load_recording(recording, args.apply)
        for timings in data["word_timings"]:
            load_word_timings(timings, args.apply)
        if not args.apply:
            print("Nothing was changed. Use --apply to load.")
