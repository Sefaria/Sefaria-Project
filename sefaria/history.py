"""
history.py - managing the revision/activity history.

Writes to MongoDB collection: history
"""

from datetime import datetime
from urllib.parse import quote

from bson.code import Code
from diff_match_patch import diff_match_patch

from sefaria.constants.model import get_direction_from_legacy_lang
from sefaria.model import *
from sefaria.model.abstract import public_query
from sefaria.system.database import db

dmp = diff_match_patch()


def get_activity(query=None, page_size=100, page=1, filter_type=None, initial_skip=0):
    """
    Returns a list of activity items matching query,
    joins with user info on each item and sets urls.
    """
    if query is None:
        query = {}
    query.update(filter_type_to_query(filter_type))
    skip = initial_skip + (page - 1) * page_size
    projection = {"revert_patch": 0}
    # MongoDB's `history`, or on Postgres the same documents rebuilt from CHUNK_EDITION_HISTORY and CHANGE_LOG
    activity = list(
        History._collection()
        .find(History.visible_query(query), projection)
        .sort([["date", -1]])
        .skip(skip)
        .limit(page_size)
    )

    for i in range(len(activity)):
        a = activity[i]
        # rev_type is "<action> <kind>" -- "edit text", "add lexicon_entry" -- so the kind is
        # the last word. These are the kinds whose history is browsable per ref/version.
        kind = a["rev_type"].rsplit(" ", 1)[-1]
        if kind in ("text", "lexicon_entry") or a["rev_type"] == "review":
            try:
                a["history_url"] = "/activity/%s/%s/%s" % (
                    Ref(a["ref"]).url(),
                    a["language"],
                    quote(a["version"].replace(" ", "_"), safe="_"),
                )
            except:
                a["history_url"] = "#"
    return activity


def text_history(oref, version, lang, filter_type=None, page=1):
    """
    Return a complete list of changes to a segment of text (identified by ref/version/lang)
    """
    regex_list = oref.regex(as_list=True)
    text_ref_clauses = [{"ref": {"$regex": r}, "version": version, "language": lang} for r in regex_list]
    link_ref_clauses = [{"new.refs": {"$regex": r}} for r in regex_list]
    query = {"$or": text_ref_clauses + link_ref_clauses}
    query.update(filter_type_to_query(filter_type))

    return get_activity(query, page_size=100, page=page, filter_type=filter_type)


def filter_type_to_query(filter_type):
    """
    Translates an activity filter string into a query that searches for it.
    Most strings search for filter_type in the rev_type field, but others may have different behavior:

    'translate'        - version is SCT and type is 'add text'
    'index_change'     - matches both 'add index' and 'edit index' rev_types
    'flagged'          - type is review and score is less than 0.4
    'version_metadata' - version metadata edits (license, status, priority, etc.)
    """
    q = {}

    if filter_type == "translate":
        q = {
            "$and": [
                dict(list(q.items()) + list({"rev_type": "add text"}.items())),
                {"version": "Sefaria Community Translation"},
            ]
        }
    elif filter_type == "index_change":
        q = {"rev_type": {"$in": ["add index", "edit index"]}}
    elif filter_type == "version_metadata":
        q = {"rev_type": "edit version_metadata"}
    elif filter_type == "flagged":
        q = {"$and": [dict(list(q.items()) + list({"rev_type": "review"}.items())), {"score": {"$lte": 0.4}}]}
    elif filter_type:
        q["rev_type"] = filter_type.replace("_", " ")

    return q


def collapse_activity(activity):
    """
    Returns a list of activity items in which edits / additions to consecutive segments are collapsed
    into a single entry.
    """

    def continues_streak(a, streak):
        """Returns True if 'a' continues the streak in 'streak'"""
        if not len(streak):
            return False
        b = streak[-1]

        try:
            if (
                a["user"] != b["user"]
                or a["rev_type"] not in ("edit text", "add text")
                or b["rev_type"] not in ("edit text", "add text")
                or a["version"] != b["version"]
                or Ref(a["ref"]).section_ref() != Ref(b["ref"]).section_ref()
            ):
                return False
        except:
            return False

        return True

    def collapse_streak(streak):
        """Returns a single summary activity item that collapses 'streak'"""
        if not len(streak):
            return None
        if len(streak) == 1:
            return streak[0]

        act = streak[0]
        act.update(
            {
                "summary": True,
                # "contents": streak[1:],
                # add the update count form first item if it exists, in case that item was a sumamry itself
                "updates_count": len(streak) + act.get("updates_count", 1) - 1,
                "history_url": "/activity/%s/%s/%s"
                % (
                    Ref(act["ref"]).section_ref().url(),
                    act["language"],
                    quote(act["version"].replace(" ", "_"), safe="_"),
                ),
            }
        )
        return act

    collapsed = []
    current_streak = []

    for a in activity:
        if continues_streak(a, current_streak):  # The current item continues
            current_streak.append(a)
        else:
            if len(current_streak):
                collapsed.append(collapse_streak(current_streak))
            current_streak = [a]

    if len(current_streak):
        collapsed.append(collapse_streak(current_streak))

    return collapsed


def get_maximal_collapsed_activity(query=None, page_size=100, page=1, filter_type=None):
    """
    Returns (activity, page) where
    activity is the collasped set of activity items, counting multiple consecutive actions as one
    page is the page number for the next page of queries to search, or None if there are no more results.

    Makes repeat DB calls to return more activity items so a full page_size of items cen returned.
    """
    activity = get_activity(query=query, page_size=page_size, page=page, filter_type=filter_type)
    enough = False
    if len(activity) < page_size:
        enough = True
        page = None

    activity = collapse_activity(activity)

    if len(activity) >= page_size:
        enough = True

    while not enough:
        new_activity = get_activity(
            query=query, page_size=page_size * 5, page=page, filter_type=filter_type, initial_skip=page_size
        )
        if len(new_activity) < page_size:
            page = None
            enough = True
        else:
            page += 1
        activity = collapse_activity(activity + new_activity)
        enough = enough or len(activity) >= page_size  # don't set enough to False if already set to True above

    return (activity, page)


def text_at_revision(tref, version, lang, revision):
    """
    Returns the state of a text (identified by ref/version/lang) at revision number 'revision'
    """
    if History._on_postgres():
        # `revision` is a CHUNK_EDITION_HISTORY row id (the `revision` of the history documents on Postgres): the
        # text as that change left it (text_model/repository/write_history.py)
        from text_model.repository.write_history import text_at_revision as postgres_text_at_revision

        return postgres_text_at_revision(tref, version, lang, revision)
    changes = db.history.find(public_query({"ref": tref, "version": version, "language": lang})).sort(
        [["revision", -1]]
    )
    direction = get_direction_from_legacy_lang(lang)
    current = TextChunk(Ref(tref), direction=direction, vtitle=version)
    text = str(current.text)  # needed?

    for r in changes:
        if r["revision"] == revision:
            break
        patch = dmp.patch_fromText(r["revert_patch"])
        text = dmp.patch_apply(patch, text)[0]

    return text


'''
def next_revision_num():
    """
    Deprecated in favor of sefaria.model.history.next_revision_num()
    """
    last_rev = db.history.find().sort([['revision', -1]]).limit(1)
    revision = last_rev.next()["revision"] + 1 if last_rev.count() else 1
    return revision
'''


def _insert_history(log):
    """Insert a history document built here (not through `History.save`): a CHANGE_LOG row when history is stored in
    Postgres (text_model/repository/write_history.py), a `history` document otherwise."""
    from text_model.backend import uses_postgres

    if uses_postgres("text"):
        from text_model.repository.write_history import save_history_document

        save_history_document(log)
    else:
        db.history.insert_one(log)


def record_index_deletion(title, uid, unreleased=False):
    """
    Records the deletion of an index record. `unreleased`: the deleted index was unreleased.
    """
    log = {
        "user": uid,
        "title": title,
        "date": datetime.now(),
        "rev_type": "delete index",
    }
    if unreleased:
        log["unreleased"] = True
    _insert_history(log)


def record_version_deletion(title, version, lang, uid, unreleased=False):
    """
    Records the deletion of a text version. `unreleased`: the deleted version was unreleased.
    """
    log = {
        "user": uid,
        "title": title,
        "version": version,
        "language": lang,
        "date": datetime.now(),
        "rev_type": "delete text",
    }
    if unreleased:
        log["unreleased"] = True
    _insert_history(log)


def record_sheet_publication(sheet_id, uid):
    """
    Records the publications of a new Source Sheet.
    """
    log = {
        "user": uid,
        "sheet": sheet_id,
        "date": datetime.now(),
        "rev_type": "publish sheet",
    }
    _insert_history(log)


def delete_sheet_publication(sheet_id, user_id):
    """
    Deletes the activity feed item for a sheet publication
    (for when a user unpublishes a sheet)
    """
    if History._on_postgres():
        from text_model.repository.write_history import delete_sheet_publications

        delete_sheet_publications(sheet_id, user_id)
        return
    db.history.delete_many({"user": user_id, "sheet": sheet_id, "rev_type": "publish sheet"})


def top_contributors(days=None):
    """
    Returns a list of users and their activity counts, either in the previous
    'days' if present or across all time.
    Assumes counts have been precalculated and stored in the DB.
    """
    if days:
        collection = "leaders_%d" % days
    else:
        collection = "leaders_alltime"

    leaders = db[collection].find().sort([["count", -1]])

    return [{"user": l["_id"], "count": l["count"]} for l in leaders]


def make_leaderboard_condition(start=None, end=None, ref_regex=None, version=None, actions=(), api=False):

    condition = {}

    # Time Conditions
    if start and end:
        condition["date"] = {"$gt": start, "$lt": end}
    elif start and not end:
        condition["date"] = {"$gt": start}
    elif end and not start:
        condition["date"] = {"$lt": end}

    # Regular Expression to search Ref
    if ref_regex:
        condition["ref"] = {"$regex": ref_regex}

    # Limit to a specific text version
    if version:
        condition["version"] = version

    # Count acitvity from API?
    if not api:
        condition["method"] = {"$ne": "API"}

    return condition


def make_leaderboard(condition):
    """
    Returns a list of user and activity counts for activity that
    matches the conditions of 'condition' - an object used to query
    the history collection.

    This function queries and calculates for all currently matching history.
    """
    if History._on_postgres():
        from text_model.repository.mongo_face import UnsupportedQuery

        # `Collection.group` runs JavaScript inside MongoDB (and no longer exists in pymongo 4, so this function
        # raises on MongoDB as well): there is nothing to port; a leaderboard would be a new SQL aggregate
        raise UnsupportedQuery("make_leaderboard: MongoDB's server-side group() is not available on Postgres")

    reducer = Code(r"""
                    function(obj, prev) {

                        // Total Points
                        switch(obj.rev_type) {
                            case "add text":
                                if (obj.language !== 'he' && obj.version === "Sefaria Community Translation") {
                                    prev.count += Math.max(obj.revert_patch.length / 10, 10);
                                    prev.translateCount += 1
                                } else if(obj.language !== 'he') {
                                    prev.count += Math.max(obj.revert_patch.length / 400, 2);
                                    prev.addCount += 1
                                } else {
                                    prev.count += Math.max(obj.revert_patch.length / 800, 1);
                                    prev.addCount += 1
                                }
                                break;
                            case "edit text":
                                prev.count += Math.max(obj.revert_patch.length / 1200, 1);
                                prev.editCount += 1
                                break;
                            case "revert text":
                                prev.count += 1;
                                break;
                            case "review":
                                prev.count += 15;
                                prev.reviewCount += 1;
                                break;
                            case "add index":
                                prev.count += 5;
                                break;
                            case "edit index":
                                prev.count += 1;
                                prev.editCount += 1
                                break;
                            case "add link":
                                prev.count += 2;
                                prev.linkCount += 1;
                                break;
                            case "edit link":
                                prev.editCount += 1
                                prev.count += 1;
                                break;
                            case "delete link":
                                prev.count += 1;
                                break;
                            case "add note":
                                prev.count += 1;
                                prev.noteCount += 1;
                                break;
                            case "edit note":
                                prev.count += 1;
                                break;
                            case "delete note":
                                prev.count += 1;
                                break;
                        }

                        // Texts worked on
                        var refs = []
                        if ("ref" in obj && obj.ref) {
                            refs.push(obj.ref);
                        } else if ("refs" in obj && obj.refs[0] && obj.refs[1]) {
                            refs.push(obj.refs[0]);
                            refs.push(obj.refs[1]);
                        }
                        refs.forEach(function(ref) {
                            var text = ref;
                            var i = text.search(/\d/);
                            var text = text.slice(0,i).trim()

                            if (prev.texts[text]) {
                                prev.texts[text] += 1;
                            } else {
                                prev.texts[text] = 1;
                            }
                        });
                    }
                """)

    leaders = db.history.group(
        ["user"],
        condition,
        {
            "count": 0,
            "translateCount": 0,
            "addCount": 0,
            "editCount": 0,
            "linkCount": 0,
            "noteCount": 0,
            "reviewCount": 0,
            "texts": {},
        },
        reducer,
    )

    return sorted(leaders, key=lambda x: -x["count"])
