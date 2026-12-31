"""
history.py
Writes to MongoDB Collection: history

"add index"     done
"add link"      done
"add note"      done
"add text"      done
"delete link"   done
"delete note"   done
"edit index"    done
"edit link"     done
"edit note"     done
"edit text"     done
"edit version_metadata"  done
"publish sheet"
"revert text"
"review"

"""

from datetime import datetime

import regex as re
from diff_match_patch import diff_match_patch

dmp = diff_match_patch()

from sefaria.system.database import db
from sefaria.system.progress_context import report_progress

from . import abstract as abst


def diff_strings(old_string, new_string):
    """Returns (diff_html, revert_patch) for two plain/HTML strings: an HTML-rendered
    forward diff for display, and a patch that turns new_string back into old_string."""
    backwards_diff = dmp.diff_main(new_string, old_string)
    revert_patch = dmp.patch_toText(dmp.patch_make(backwards_diff))
    forwards_diff = dmp.diff_main(old_string, new_string)
    dmp.diff_cleanupSemantic(forwards_diff)
    diff_html = dmp.diff_prettyHtml(forwards_diff)
    return diff_html, revert_patch


def _is_unreleased_change(old_dict, new_dict):
    """True if the record is unreleased after the change (or, for a deletion, was before it)."""
    state = new_dict if new_dict is not None else old_dict
    return bool(state and state.get("unreleased"))


def log_text(user, action, oref, lang, vtitle, old_text, new_text, **kwargs):
    if "_unreleased" not in kwargs:  # computed once, then passed down the per-segment recursion
        from .text import is_unreleased_version

        kwargs["_unreleased"] = is_unreleased_version(oref.index, vtitle, lang)

    if isinstance(new_text, list):
        if not isinstance(old_text, list):  # is this necessary? the TextChunk should handle it.
            old_text = [old_text]
        maxlength = max(len(old_text), len(new_text))
        for i in reversed(list(range(maxlength))):
            subref = oref.subref(i + 1)
            subold = old_text[i] if i < len(old_text) else [] if isinstance(new_text[i], list) else ""
            subnew = new_text[i] if i < len(new_text) else [] if isinstance(old_text[i], list) else ""
            log_text(user, action, subref, lang, vtitle, subold, subnew, **kwargs)
        return

    if old_text == new_text:
        return

    diff_html, patch = diff_strings(old_text, new_text)

    log = {
        "ref": oref.normal(),
        "version": vtitle,
        "language": lang,
        "diff_html": diff_html,
        "revert_patch": patch,
        "user": user,
        "date": datetime.now(),
        # "revision": next_revision_num(),
        "message": kwargs.get("message", ""),  # is this used?
        "rev_type": f"{action} text",
        "method": kwargs.get("method", "Site"),
    }
    if kwargs.get("_unreleased"):
        log["unreleased"] = True

    History(log).save()


def log_update(user, klass, old_dict, new_dict, **kwargs):
    kind = klass.history_noun
    rev_type = f"edit {kind}"
    return _log_general(user, kind, old_dict, new_dict, rev_type, **kwargs)


def log_delete(user, klass, old_dict, **kwargs):
    kind = klass.history_noun
    rev_type = f"delete {kind}"
    return _log_general(user, kind, old_dict, None, rev_type, **kwargs)


def log_add(user, klass, new_dict, **kwargs):
    kind = klass.history_noun
    rev_type = f"add {kind}"
    return _log_general(user, kind, None, new_dict, rev_type, **kwargs)


def log_version_metadata(user, old_dict, new_dict, **kwargs):
    """
    Log version metadata changes (license, status, priority, etc.).

    Unlike log_update which uses klass.history_noun, this creates a distinct
    'edit version_metadata' rev_type to differentiate from text content edits.

    Args:
        user: User ID making the change
        old_dict: Version contents before changes
        new_dict: Version contents after changes
        **kwargs: Optional 'method' (defaults to "Site")
    """
    log = {
        "user": user,
        "old": old_dict,
        "new": new_dict,
        "rev_type": "edit version_metadata",
        "date": datetime.now(),
        # Queryable fields for filtering/display (following index pattern)
        "title": new_dict.get("title"),
        "version": new_dict.get("versionTitle"),
        "language": new_dict.get("language"),
        "method": kwargs.get("method", "Site"),
    }
    if _is_unreleased_change(old_dict, new_dict):
        log["unreleased"] = True
    return History(log).save()


def _log_general(user, kind, old_dict, new_dict, rev_type, **kwargs):
    log = {
        # "revision": next_revision_num(),
        "user": user,
        "old": old_dict,
        "new": new_dict,
        "rev_type": rev_type,
        "date": datetime.now(),
    }

    # Need a better way to handle variations in handling of different objects in history
    if kind == "note":
        # Don't log any changes to private notes, even notes that had been previously private - since the old version will be shown in history
        if (new_dict and not new_dict.get("public")) or (old_dict and not old_dict.get("public")):
            return None

    # TODO: added just for link, but should check if this can be added for any object
    # Appears to be conflict with text.method
    if kind == "link":
        log["method"] = kwargs.get("method", "Site")

    if kind == "index":
        log["title"] = new_dict["title"]

    if kind == "lexicon_entry":
        log["method"] = kwargs.get("method", "Site")
        for key in ("ref", "diff_html", "revert_patch", "version", "language"):
            if kwargs.get(key):
                log[key] = kwargs[key]

    if _is_unreleased_change(old_dict, new_dict):
        log["unreleased"] = True

    return History(log).save()


"""
def next_revision_num():
    #todo: refactor to use HistorySet? May add expense for no gain.
    last_rev = db.history.find().sort([['revision', -1]]).limit(1)
    revision = last_rev.next()["revision"] + 1 if last_rev.count() else 1
    return revision
"""


class History(abst.AbstractMongoRecord):
    collection = "history"
    # Text history moves with the text (complete-model.md Decided 14, 29): on Postgres a text record is a
    # CHUNK_EDITION_HISTORY row and any other record a CHANGE_LOG row (text_model/repository/write_history.py), and
    # HistorySet reads both back as these documents.
    storage_domain = "text"
    postgres_writes = True
    has_release_flag = (
        True  # set when the change is to an unreleased record; never cleared, so edits made while hidden stay hidden
    )
    required_attrs = ["rev_type", "user", "date"]
    optional_attrs = [
        "revision",  # do we need this at all? Could use _id
        "message",
        "revert_patch",
        "language",
        "diff_html",
        "version",
        "ref",
        "method",
        "old",
        "new",
        "link_id",
        "title",  # .25%
        "note_id",  # .05%
        "comment",  # rev_type: review
        "score",  # rev_type: review
        "sheet",  # rev_type: publish sheet
        "unreleased",  # bool. the change was to an unreleased record
    ]

    def _sanitize(self):
        # History should only ever be called internally with clean text. No need to sanitize
        pass

    def _write_postgres(self, is_new_obj):
        from text_model.repository.mongo_face import PostgresWriteNotImplemented
        from text_model.repository.write_history import save_history_document

        if not is_new_obj:
            # history records are never rewritten on Postgres: renames follow by key (no ref strings are stored)
            raise PostgresWriteNotImplemented("History: rewriting a history record is not supported on Postgres")
        row_id = save_history_document(self._saveable_attrs())
        if row_id is not None:
            from bson import ObjectId

            self._id = (
                ObjectId(f"{row_id:024x}")
                if self.rev_type.endswith(" text")
                else ObjectId(f"{(1 << 63) + row_id:024x}")
            )

    def _delete_postgres(self):
        from text_model.repository.mongo_face import PostgresWriteNotImplemented

        raise PostgresWriteNotImplemented("History: deleting a history record is not supported on Postgres")

    def pretty_print(self):
        pass


class HistorySet(abst.AbstractMongoSet):
    recordClass = History


def process_index_title_change_in_history(indx, **kwargs):

    def construct_query(attribute, queries):
        query_list = [{attribute: {"$regex": query}} for query in queries]
        return {"$or": query_list}

    report_progress("Cascading History {} to {}".format(kwargs["old"], kwargs["new"]))
    """
    Update all history entries which reference 'old' to 'new'.
    """
    if History._on_postgres():
        # text rows name the chunk and the edition: the new title is what the ref is built from. Link and note
        # records keep their refs as text: those are rewritten (text_model/repository/write_history.py)
        from text_model.repository.write_history import rename_title_in_logged_refs

        rename_title_in_logged_refs(kwargs["old"], kwargs["new"])
        return
    from sefaria.model.text import prepare_index_regex_for_dependency_process

    queries = prepare_index_regex_for_dependency_process(indx, as_list=True)
    queries = [query.replace(re.escape(indx.title), re.escape(kwargs["old"])) for query in queries]
    title_pattern = r"(^{}$)".format(re.escape(kwargs["old"]))

    text_hist = HistorySet(construct_query("ref", queries), sort=[("ref", 1)])
    report_progress("Cascading Text History {} to {}".format(kwargs["old"], kwargs["new"]))
    for h in text_hist:
        h.ref = h.ref.replace(kwargs["old"], kwargs["new"], 1)
        h.save()

    link_hist = HistorySet(construct_query("new.refs", queries), sort=[("new.refs", 1)])
    report_progress("Cascading Link History {} to {}".format(kwargs["old"], kwargs["new"]))
    for h in link_hist:
        h.new["refs"] = [r.replace(kwargs["old"], kwargs["new"], 1) for r in h.new["refs"]]
        h.save()

    note_hist = HistorySet(construct_query("new.ref", queries), sort=[("new.ref", 1)])
    report_progress("Cascading Note History {} to {}".format(kwargs["old"], kwargs["new"]))
    for h in note_hist:
        h.new["ref"] = h.new["ref"].replace(kwargs["old"], kwargs["new"], 1)
        h.save()

    title_hist = HistorySet({"title": {"$regex": title_pattern}}, sort=[("title", 1)])
    report_progress("Cascading Index History {} to {}".format(kwargs["old"], kwargs["new"]))
    for h in title_hist:
        h.title = h.title.replace(kwargs["old"], kwargs["new"], 1)
        h.save()


def process_version_title_change_in_history(ver, **kwargs):
    """
    Rename a text version title in history records
    'old' and 'new' are the version title names.
    """
    if History._on_postgres():
        return  # rows name the edition: its new title is what is read back
    query = {
        "ref": {"$regex": r"^%s(?= \d)" % ver.title},
        "version": kwargs["old"],
        "language": ver.language,
    }
    db.history.update_many(query, {"$set": {"version": kwargs["new"]}})
