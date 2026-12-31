"""Run the mobile offline exporter's per-book export (text JSON + index JSON, no zip, no last_updated, no network)
for a few books against the worktree's code. MongoDB is read through a guard that refuses every write.

Environment: MOBILE_CONTENT_SERVER_PATH (a MobileContentServer checkout, required), SEFARIA_PROJECT_PATH (default: this
repository), MOBILE_EXPORT_OUT (the output directory, read by local_settings.py)."""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # local_settings
sys.path.insert(1, os.environ["MOBILE_CONTENT_SERVER_PATH"])
sys.path.insert(2, os.environ.get("SEFARIA_PROJECT_PATH", os.path.abspath(os.path.join(HERE, "..", "..", ".."))))

import pymongo.collection  # noqa: E402

WRITES = (
    "insert_one",
    "insert_many",
    "replace_one",
    "update_one",
    "update_many",
    "delete_one",
    "delete_many",
    "bulk_write",
    "find_one_and_update",
    "find_one_and_replace",
    "find_one_and_delete",
    "drop",
    "rename",
    "create_index",
    "create_indexes",
    "drop_index",
    "drop_indexes",
)
ATTEMPTS = []


def _blocked(name):
    def refuse(self, *args, **kwargs):
        ATTEMPTS.append((self.name, name))
        raise RuntimeError(f"MongoDB write blocked in the export comparison: {self.name}.{name}")

    return refuse


for _name in WRITES:
    setattr(pymongo.collection.Collection, _name, _blocked(_name))

import JsonExporterForIOS as exporter  # noqa: E402  (runs django.setup())

titles = sys.argv[1:]
exporter.model.library.get_toc_tree()  # built in this process only (the exporter itself calls rebuild_toc())
for title in titles:
    t = time.time()
    index = exporter.model.library.get_index(title)
    ok_text = exporter.export_text_json(index)
    ok_index = exporter.export_index(index)
    print(f"{title}: text={ok_text} index={ok_index} {time.time() - t:.1f}s", flush=True)
print("mongo write attempts:", ATTEMPTS)
