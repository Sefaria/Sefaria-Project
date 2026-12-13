import hashlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import bleach
from bleach.css_sanitizer import CSSSanitizer

_BIO_ALLOWED_TAGS = [
    "a",
    "strong",
    "em",
    "u",
    "s",
    "sub",
    "sup",
    "p",
    "br",
    "div",
    "span",
    "ul",
    "ol",
    "li",
    "table",
    "tbody",
    "tr",
    "th",
    "td",
    "img",
    "hr",
]
_BIO_ALLOWED_ATTRS = {
    "a": ["href", "target"],
    "img": ["src", "alt", "height", "width", "style"],
    "td": ["colspan", "rowspan", "style"],
    "th": ["colspan", "rowspan", "style"],
    "*": ["style", "dir"],
}
_BIO_CSS_SANITIZER = CSSSanitizer(
    allowed_css_properties=[
        "color",
        "background-color",
        "font-family",
        "font-size",
        "text-align",
        "direction",
    ]
)


def _target_blank_noopener(attrs, new=False):
    if attrs.get((None, "target")) == "_blank":
        rel_key = (None, "rel")
        rel_values = attrs.get(rel_key, "").split()
        for val in ("noopener", "noreferrer"):
            if val not in rel_values:
                rel_values.append(val)
        attrs[rel_key] = " ".join(rel_values)
    return attrs


def sanitize_bio(bio):
    cleaned = bleach.clean(
        bio, tags=_BIO_ALLOWED_TAGS, attributes=_BIO_ALLOWED_ATTRS, css_sanitizer=_BIO_CSS_SANITIZER, strip=True
    )
    return bleach.linkify(cleaned, callbacks=[bleach.callbacks.nofollow, _target_blank_noopener])


import csv
import json
import sys
from datetime import datetime
from random import randint

from django.utils.translation import gettext as _
from django.utils.translation import ngettext_lazy

from sefaria.constants.model import LIBRARY_ASSISTANT_SETTING_KEY, VOICES_MODULE
from sefaria.donors.types import DonorStatus
from sefaria.system.exceptions import BookNameError, InputError, SheetNotFoundError

# Profile fields that save() writes only when it creates the document. Every other save leaves
# them as stored, because the donor webhook can change them while a request holds an older copy
# of the profile: writing that copy's value back, even "unknown", would undo the donation.
DONOR_FIELDS_SAVE_WRITES_ONLY_ON_PROFILE_CREATION = ("donor_status", "became_donor_at")

if not hasattr(sys, "_doc_build"):
    from anymail.exceptions import AnymailRecipientsRefused
    from django.contrib.auth.models import AnonymousUser, Group, User
    from django.core.exceptions import ValidationError
    from django.core.mail import EmailMultiAlternatives
    from django.core.validators import EmailValidator, URLValidator
    from django.template.loader import render_to_string

    from emailusernames.utils import get_user, user_exists

import structlog
from django.utils import translation
from pymongo.errors import DuplicateKeyError

from sefaria.model.blocking import BlockeesSet, BlockersSet
from sefaria.model.following import FolloweesSet, FollowersSet, general_follow_recommendations
from sefaria.model.text import Ref, library
from sefaria.system.cache import gen_cache
from sefaria.system.database import db
from sefaria.system.progress_context import report_progress
from sefaria.utils.util import epoch_time

from . import abstract as abst

logger = structlog.get_logger(__name__)

MAX_SYNC_RESPONSE_HISTORY = 1000  # max recent history items returned by a single profile sync
DAILY_PLACES_DAYS = 30  # the history page loads this many days of daily places at a time


class UserHistory(abst.AbstractMongoRecord):
    collection = "user_history"

    required_attrs = [
        "uid",  # user id
        "ref",  # str
        "he_ref",  # str
        "versions",  # dict: {en: str, he: str}
        "time_stamp",  # int: time this ref was read in epoch time
        "server_time_stamp",  # int: time this was saved on the server in epoch time
        # bool: legacy. Was True on the last ref read in each book. No longer maintained: the last place in each
        # book is now kept in UserLastPlace (the `user_last_place` collection)
        "last_place",
        "book",  # str: index title
        "saved",  # bool: True if saved
        "secondary",  # bool: True when view is from sidebar
    ]

    optional_attrs = [
        "datetime",  # datetime: converted from time_stamp.  Can move to required once legacy records are converted.
        "context_refs",  # list of ref strings: derived from ref.  Can move to required once legacy records are converted.
        "categories",  # list of str: derived from ref.  Can move to required once legacy records are converted.
        "authors",  # list of str: derived from ref.  Can move to required once legacy records are converted.
        "is_sheet",  # bool: is this a sheet ref?  Can move to required once legacy records are converted.
        "language",  # oneOf(english, hebrew, bilingual) didn't exist in legacy model
        "num_times_read",  # int: legacy for migrating old recent views
        "sheet_title",  # str: for sheet history
        "sheet_owner",  # str: ditto
        "sheet_id",  # int: ditto
        "delete_saved",  # bool: True if this item was saved and but then was deleted
    ]

    def __init__(self, attrs=None, load_existing=False, field_updates=None):
        """
        :param attrs:
        :param load_existing: True if you want to load an existing mongo record if it exists to avoid duplicates
        :param field_updates: dict of updates in case load_existing finds a record
        """
        if attrs is None:
            attrs = {}
        # set defaults
        if "saved" not in attrs:
            attrs["saved"] = False
        if "secondary" not in attrs:
            attrs["secondary"] = False
        if "last_place" not in attrs:
            attrs["last_place"] = False
        # remove empty versions
        if not hasattr(attrs.get("versions"), "items"):
            attrs["versions"] = {}  # if versions doesn't have 'items', make it an empty dict
        for k, v in list(attrs.get("versions", {}).items()):
            if v is None:
                del attrs["versions"][k]
        if load_existing:
            temp = UserHistory().load(
                {
                    "uid": attrs["uid"],
                    "ref": attrs["ref"],
                    "versions": attrs["versions"],
                    "secondary": attrs["secondary"],
                }
            )
            if temp is not None:
                attrs = temp._saveable_attrs()
            # in the race-condition case where you're creating the saved item before the history item, do the update outside the previous if
            if field_updates:
                attrs.update(field_updates)
        super().__init__(attrs=attrs)

    def _validate(self):
        if self.secondary and self.saved:
            raise InputError(
                "UserHistory item cannot currently have both saved and secondary flags set at the same time"
            )

    def _normalize(self):
        # Derived values - used to make downstream queries quicker
        self.datetime = datetime.utcfromtimestamp(self.time_stamp)
        try:
            r = Ref(self.ref)
            self.context_refs = [r.normal() for r in r.all_context_refs()]
            self.categories = r.index.categories
            self.authors = getattr(r.index, "authors", [])
            self.is_sheet = r.index.title == "Sheet"
            if self.is_sheet:
                self.sheet_id = r.sections[0]
            if (
                not self.secondary
                and not self.is_sheet
                and getattr(self, "language", None) != "hebrew"
                and r.is_empty("en")
            ):
                # logically, this would be on frontend, but easier here.
                self.language = "hebrew"
        except SheetNotFoundError:
            self.context_refs = [self.ref]
            self.categories = ["_unlisted"]
            self.authors = []
            self.is_sheet = True
        except InputError:  # Ref failed to resolve
            self.context_refs = [self.ref]
            self.categories = []
            self.authors = []
            self.is_sheet = False
        except KeyError:  # is_text_translated() stumbled on a bad version state
            pass

    def contents(self, **kwargs):
        from sefaria.sheets import get_sheet_listing_data

        d = super().contents(**kwargs)
        if kwargs.get("for_api", False):
            keys = {
                "ref": "",
                "he_ref": "",
                "book": "",
                "versions": {},
                "time_stamp": 0,
                "saved": False,
                "delete_saved": False,
                "is_sheet": False,
                "sheet_id": -1,
                "sheet_owner": "",
                "sheet_title": "",
            }
            d = {key: d.get(key, default) for key, default in list(keys.items())}
        if kwargs.get("annotate", False):
            try:
                ref = Ref(d["ref"])
                if ref.is_sheet():
                    d.update(get_sheet_listing_data(d["sheet_id"]))
                else:
                    # Keyed by direction, not real language -- this still carries the old en/he-as-
                    # ltr/rtl dichotomy rather than genuine source/translation, unlike the main reader.
                    d["text"] = {
                        "en": ref.text(direction="ltr").as_sized_string(),
                        "he": ref.text(direction="rtl").as_sized_string(),
                    }
            except Exception:
                logger.warning("Failed to retrieve text for history Ref: {}".format(d["ref"]))
                return d
        return d

    def _sanitize(self):
        # UserHistory API is only open to post for your uid
        pass

    @staticmethod
    def save_history_item(uid, hist, action=None, time_stamp=None):
        if time_stamp is None:
            time_stamp = epoch_time()
        hist["uid"] = uid
        if action is None:
            # A read of a whole section is a read of its start: history is kept per segment.
            start = UserHistory.section_start(hist["ref"])
            if start != hist["ref"]:
                hist["ref"] = start
                hist.pop("he_ref", None)  # recomputed below for the new ref
        # A he_ref with no Hebrew in it is a copy of the URL-form ref ("Esther.2.1"), e.g. from a logged-out place
        # carried into the account: recompute it, or the Hebrew interface shows the raw ref.
        if not re.search(r"[\u0590-\u05FF]", hist.get("he_ref") or ""):
            hist.pop("he_ref", None)
        if "he_ref" not in hist or "book" not in hist:
            oref = Ref(hist["ref"])
            hist["he_ref"] = oref.he_normal()
            hist["book"] = oref.index.title
        hist["server_time_stamp"] = (
            time_stamp if "server_time_stamp" not in hist else hist["server_time_stamp"]
        )  # DEBUG: helpful to include this field for debugging

        saved = True if action == "add_saved" else (False if action == "delete_saved" else hist.get("saved", False))
        uh = UserHistory(
            hist,
            load_existing=(action is not None),
            field_updates={
                "saved": saved,
                "server_time_stamp": hist["server_time_stamp"],
                "delete_saved": action == "delete_saved",
            },
        )
        uh.save()
        return uh

    @staticmethod
    def section_start(tref):
        """
        The first segment of `tref` when `tref` is a whole section (or a range of sections), else `tref`.
        The web reader saves a section only when nothing is highlighted, i.e. when the reader is at its top. The app
        still saves a section wherever the reader is in it (until it saves segments too), and its start is where
        continuing that section opens anyway.
        """
        try:
            oref = Ref(tref)
        except InputError:
            return tref
        if oref.is_sheet() or not oref.is_section_level():
            return tref
        return oref.first_segment_ref().normal()

    @staticmethod
    def remove_history_item(uid, hist):
        hist["uid"] = uid
        uh = UserHistory(hist, load_existing=True)
        uh.delete()

    @staticmethod
    def get_user_history(
        uid=None,
        oref=None,
        saved=None,
        secondary=None,
        last_place=None,
        sheets_only=False,
        serialized=False,
        annotate=False,
        limit=0,
        skip=0,
        book=None,
    ):
        query = {}
        if uid is not None:
            query["uid"] = uid
        if book is not None:
            query["book"] = book
        if oref is not None:
            regex_list = oref.context_ref().regex(as_list=True)
            ref_clauses = [{"ref": {"$regex": r}} for r in regex_list]
            query["$or"] = ref_clauses
        if saved is not None:
            query["saved"] = saved
        query["is_sheet"] = sheets_only
        if secondary is not None:
            query["secondary"] = secondary
        if last_place is not None:
            query["last_place"] = last_place
        if serialized:
            items = [
                uh.contents(for_api=True, annotate=annotate)
                for uh in UserHistorySet(
                    query, proj={"uid": 0, "server_time_stamp": 0}, sort=[("time_stamp", -1)], limit=limit, skip=skip
                )
            ]
            return items
        return UserHistorySet(query, sort=[("time_stamp", -1)], limit=limit, skip=skip)

    @staticmethod
    def delete_user_history(uid, exclude_saved=True, exclude_last_place=False):
        if not uid:
            raise InputError("Cannot delete user history without an id")
        query = {"uid": uid}
        if exclude_saved:
            query["saved"] = False
        if exclude_last_place:
            query["last_place"] = False
        UserHistorySet(query).delete(bulk_delete=True)

    @staticmethod
    def get_sync_items(uid, last_sync, limit=MAX_SYNC_RESPONSE_HISTORY):
        """
        History items to return to a syncing client: the newest `limit` items changed since `last_sync`,
        plus every saved / unsaved item in that window, so saved stays complete.
        A full pull (last_sync == 0) would otherwise return a user's entire history.
        Last places come from UserLastPlace (UserProfile.get_sync_history).
        """
        user_query = {"uid": uid}
        changed_query = user_query | {"server_time_stamp": {"$gt": last_sync}}
        saved_filter = {"saved": True}
        unsaved_filter = {"delete_saved": True}

        by_time_index = "uid_1_server_time_stamp_1"
        recent_items = UserHistorySet(changed_query, sort=[("server_time_stamp", -1)], limit=limit, hint=by_time_index)
        if last_sync:
            flagged_items = UserHistorySet(
                {
                    **changed_query,
                    "$or": [saved_filter, unsaved_filter],
                },  # client has saved items, so it needs unsaved to remove them
                hint=by_time_index,
            )  # changed window is usually small. It's slow only if the user read a lot on the site between two uses of the app
        else:  # full pull: the time index doesn't narrow anything - query separately to use the saved index
            flagged_items = UserHistorySet(user_query | saved_filter)
        return UserHistory.dedupe_and_sort_for_sync([*recent_items, *flagged_items])

    @staticmethod
    def dedupe_and_sort_for_sync(items):
        """`items` (UserHistory records, some possibly repeated) once each, oldest change first."""
        items_by_id = {uh._id: uh for uh in items}
        return sorted(items_by_id.values(), key=lambda uh: uh.server_time_stamp)

    @classmethod
    def get_daily_places(cls, uid, before, utc_offset=0, days=DAILY_PLACES_DAYS):
        """
        The user's reading in the `days` before `before` (epoch seconds), for the history page: the last place
        read in each book on each of the reader's days (`utc_offset`: their offset from UTC in minutes), newest
        first. Sidebar reads and sheets are left out.
        The days start at the beginning of the reader's day, so no day is split between two loads.
        Returns {"places": [...], "older": time stamp of the newest read before those days, or None}, so the next
        load can start there and skip a stretch with no reading.
        Mongo groups the reads, so a heavy reader's thousands of segment reads don't come into Python.
        """
        day = 24 * 60 * 60
        offset = utc_offset * 60
        since = (before - days * day + offset) // day * day - offset
        query = {"uid": uid, "secondary": False, "is_sheet": False}
        collection = getattr(db, cls.collection)
        places = collection.aggregate(
            [
                {"$match": {**query, "time_stamp": {"$gte": since, "$lt": before}}},
                {"$sort": {"time_stamp": -1}},
                {
                    "$group": {
                        "_id": {
                            "book": "$book",
                            "day": {"$floor": {"$divide": [{"$add": ["$time_stamp", offset]}, day]}},
                        },
                        # newest first, so the first is the day's last place
                        "place": {
                            "$first": {
                                "book": "$book",
                                "ref": "$ref",
                                "he_ref": "$he_ref",
                                "versions": "$versions",
                                "time_stamp": "$time_stamp",
                            }
                        },
                    }
                },
                {"$replaceRoot": {"newRoot": "$place"}},
                {"$sort": {"time_stamp": -1}},
            ]
        )
        older = collection.find_one(
            {**query, "time_stamp": {"$lt": since}}, {"time_stamp": 1}, sort=[("time_stamp", -1)]
        )
        return {"places": list(places), "older": older["time_stamp"] if older else None}

    @staticmethod
    def timeclause(start=None, end=None):
        """
        Returns a time range clause, fit for use in a pymongo query
        :param start: datetime
        :param end: datetime
        :return:
        """
        if start is None and end is None:
            return {}

        timerange = {}
        if start:
            timerange["$gte"] = start
        if end:
            timerange["$lte"] = end
        return {"datetime": timerange}


class UserHistorySet(abst.AbstractMongoSet):
    recordClass = UserHistory

    def hits(self):
        # num_times_read is a legacy field from transformOldRecents(); a prod sample measured
        # ~0.09% of user_history docs having it set at all, and summing it instead of counting
        # documents changes the total by ~0.57%, so it's not worth fetching and hydrating every
        # matching document to account for. count() already handles skip/limit/hint correctly.
        return self.count()


def is_excluded_from_recent_books(index):
    """
    Whether `index` is left out of a user's recent books (the "currently learning" lists). Liturgy is read routinely
    rather than learned. Mirrored by Sefaria.isExcludedFromRecentBooks in sefaria.js, for logged-out readers.
    """
    return index.get_primary_category() == "Liturgy"


def recent_book_index(book):
    """The Index of `book`, or None when `book` isn't shown among recent books: excluded, or not in the library."""
    try:
        index = library.get_index(book)
    except BookNameError:
        return None
    return None if is_excluded_from_recent_books(index) else index


class UserLastPlace(abst.AbstractMongoRecord):
    """
    A user's last place in a book: one record per (uid, book).

    Serves "Continue reading" and the sync's last places without scanning user_history, and points at
    the user_history record of that place (`history_id`), which the sync returns.
    Sheets and sidebar (secondary) reads aren't tracked.
    Written only by update_for_read(), an upsert that keeps the newest read when two requests race.
    """

    collection = "user_last_place"

    required_attrs = [
        "uid",
        "book",  # str: index title
        "ref",  # str: the last segment read
        "he_ref",
        "versions",
        "time_stamp",  # int: epoch time of the read, from the client
        "server_time_stamp",  # int: epoch time the read reached the server
        "history_id",  # ObjectId: the user_history record of this read
    ]

    optional_attrs = [
        "language",  # None when the read's user_history record has none (records from before the field existed)
    ]

    @staticmethod
    def tracks(uh):
        return not uh.secondary and uh.book != "Sheet"

    @classmethod
    def update_for_read(cls, uh):
        """Make the saved UserHistory `uh` its book's last place, unless a newer read of the book is already recorded."""
        place = {
            "ref": uh.ref,
            "he_ref": uh.he_ref,
            "versions": uh.versions,
            "time_stamp": uh.time_stamp,
            "server_time_stamp": uh.server_time_stamp,
            "history_id": uh._id,
            "language": getattr(uh, "language", None),  # sent by both the web and the app, but optional on UserHistory
        }
        try:
            getattr(db, cls.collection).update_one(
                {"uid": uh.uid, "book": uh.book, "time_stamp": {"$lte": uh.time_stamp}}, {"$set": place}, upsert=True
            )
        except DuplicateKeyError:
            pass  # the filter missed because a newer read is recorded, and the upsert hit the unique (uid, book) index

    def as_history_item(self):
        """An unsaved UserHistory standing in for this place when its user_history record is gone."""
        attrs = {
            "_id": self.history_id,
            "uid": self.uid,
            "book": self.book,
            "ref": self.ref,
            "he_ref": self.he_ref,
            "versions": self.versions,
            "time_stamp": self.time_stamp,
            "server_time_stamp": self.server_time_stamp,
            "language": getattr(self, "language", None),
        }
        return UserHistory(attrs)

    def as_recent_book(self):
        """This place as a recent book for the "currently learning" lists, or None when its book isn't shown there."""
        index = recent_book_index(self.book)
        if index is None:
            return None
        return {
            "book": self.book,
            "title": {"en": index.get_title("en"), "he": index.get_title("he")},
            "category": index.categories[0] if index.categories else "",
            "ref": self.ref,
            "he_ref": self.he_ref,
            "versions": self.versions,
            "time_stamp": self.time_stamp,
        }

    @staticmethod
    def as_history_items(last_places):
        """The user_history records of `last_places`, in the same order."""
        if not last_places:
            return []
        by_id = {uh._id: uh for uh in UserHistorySet({"_id": {"$in": [lp.history_id for lp in last_places]}})}
        return [by_id.get(lp.history_id) or lp.as_history_item() for lp in last_places]


class UserLastPlaceSet(abst.AbstractMongoSet):
    recordClass = UserLastPlace


"""
Wrapper class for operations on the user object. Currently only for changing primary email.
"""


class UserWrapper:
    def __init__(self, email=None, user_obj=None):
        if email:
            self.user = get_user(email)
        elif user_obj:
            self.user = user_obj
        else:
            raise InputError("No user provided")
        self._errors = []

    def set_email(self, new_email):
        self.email = new_email
        self._errors = []

    def validate(self):
        return not self.errors()

    def errors(self):
        if len(self._errors):
            return self._errors[0]
        if user_exists(self.email):
            u = get_user(self.email)
            if u.id != self.user.id:
                self._errors.append(_("A user with that email already exists"))
        email_val = EmailValidator()
        try:
            email_val(self.email)
        except ValidationError:
            self._errors.append(_("The email address is not valid."))
        return self._errors[0] if len(self._errors) else None

    def save(self):
        if self.validate():
            self.user.email = self.email
            self.user.username = self.email  # this is to conform with our username-as-email library, which doesnt really take care of itself properly as advertised
            self.user.save()
        else:
            raise ValueError(self.errors())

    def has_permission_group(self, group_name):
        try:
            group = Group.objects.get(name=group_name)
            return group in self.user.groups.all()
        except:
            return False


class UserProfile:
    def __init__(self, user_obj=None, id=None, slug=None, email=None, user_registration=False):
        """
        :param user_registration: pass during user registration so as to not create an extra profile record as init side effect
        """
        # TODO: Can we optimize the init to be able to load a profile without a call to user db?
        # say in a case where we already have an id and just want some fields from the profile object
        if slug:  # Load profile by slug, if passed
            profile = db.profiles.find_one({"slug": slug})
            if profile:
                self.__init__(id=profile["id"])
                return

        try:
            if user_obj and not isinstance(user_obj, AnonymousUser):
                user = user_obj
                id = user.id
            elif email and not id:  # Load profile by email, if passed.
                user = User.objects.get(email__iexact=email)
                id = user.id
            else:
                user = User.objects.get(id=id)
            self.first_name = user.first_name
            self.last_name = user.last_name
            self.email = user.email
            self.date_joined = user.date_joined
            self.user = user
        except:
            # These default values allow profiles to function even
            # if the Django User records are missing (for testing)
            self.first_name = "User"
            self.last_name = str(id)
            self.email = "test@sefaria.org"
            self.date_joined = None
            self.user = None

        self._id = None  # Mongo ID of profile doc
        self.id = id  # user ID
        self.slug = ""
        self.position = ""
        self.organization = ""
        self.jewish_education = []
        self.bio = ""
        self.website = ""
        self.location = ""
        self.public_email = ""
        self.youtube = ""
        self.facebook = ""
        self.twitter = ""
        self.linkedin = ""
        self.pinned_sheets = []
        self.last_sync_web = 0  # epoch time for last sync of web app
        self.profile_pic_url = ""
        self.profile_pic_url_small = ""

        self.settings = {
            "email_notifications": "daily",
            "interface_language": "english",
            "textual_custom": "sephardi",
            "reading_history": True,
            "translation_language_preference": None,
        }
        self.version_preferences_by_corpus = {}

        # dict that stores the last time an attr has been modified
        self.attr_time_stamps = {"settings": 0}

        # flags that indicate a change needing a cascade after save
        self._name_updated = False
        self._process_remove_history = False
        self._public_data_updated = False

        # Followers
        self.followers = FollowersSet(self.id)
        self.followees = FolloweesSet(self.id)

        # Blocks
        self.blockees = BlockeesSet(self.id)
        self.blockers = BlockersSet(self.id)

        # Google API token
        self.gauth_token = None
        self.gauth_email = None

        # CRM
        self.nationbuilder_id = None
        self.sf_app_user_id = None

        # Fundraising
        self.is_sustainer = False
        self.experiments = False
        # Only the donor webhook path (sefaria/donors/donor_recording.py) changes these, with one
        # atomic update_one. save() writes them only when it creates the document (see
        # DONOR_FIELDS_SAVE_WRITES_ONLY_ON_PROFILE_CREATION), and user input cannot set them:
        # the profile_api POST in reader/views.py strips both. Kept as the raw stored string, because update()
        # copies Mongo values straight into __dict__; read it through DonorStatus.from_stored_value.
        self.donor_status = DonorStatus.UNKNOWN.value
        self.became_donor_at = None

        # Newsletter preferences
        self.learning_level = None  # numeric 1-5 for user learning level in Sefaria, None if not set
        self.wants_marketing_emails = True  # whether user wants marketing emails; default opted-in

        # Update with saved profile doc in MongoDB
        profile = db.profiles.find_one({"id": id})
        if profile:  # overwrite if fake profile in db
            # TODO: think about how we want to handle the postgres database not being synced
            # with the mongo database. This is an existing issue; a 'new user' will be populated with 'old user'
            # data from a nonexistent user (in postgres)
            self.update(profile, ignore_flags_on_init=True)
        else:
            # A profile being created for the first time starts with the Library Assistant
            # on. Written here, the one point every creation path passes through, and not
            # as a settings default: an existing doc without the key would read a default
            # as its value and persist it on its next save. Reading the key from
            # sefaria.constants rather than from sefaria.helper.library_assistant keeps
            # this module free of an import back from the helper, which imports it.
            self.settings[LIBRARY_ASSISTANT_SETTING_KEY] = True
            if self.exists() and not user_registration:
                # If we encounter a user that has a Django user record but not a profile document
                # create a profile for them. This allows two enviornments to share a user database,
                # while maintaining separate profiles (e.g. Sefaria and S4D).
                self.show_editor_toggle = False
                self.uses_new_editor = True
                self.assign_slug()
                self.save()

    @property
    def full_name(self):
        return self.first_name + " " + self.last_name

    # Profile fields that public_user_data() exposes. A change to one of them bumps the
    # GenCache generation so other servers drop their cached copy; other fields do not.
    public_data_fields = ["first_name", "last_name", "slug", "profile_pic_url_small", "position", "organization"]

    def _set_flags_on_update(self, obj):
        if "first_name" in obj or "last_name" in obj:
            if self.first_name != obj.get("first_name", self.first_name) or self.last_name != obj.get(
                "last_name", self.last_name
            ):
                self._name_updated = True

        # `or ""` treats None and "" as the same value, so re-posting an unchanged
        # empty field doesn't count as a change.
        if any(k in obj and (obj[k] or "") != (getattr(self, k, None) or "") for k in self.public_data_fields):
            self._public_data_updated = True

        if "reading_history" in self.settings and self.settings["reading_history"] is True:
            if (
                "settings" in obj
                and "reading_history" in obj["settings"]
                and obj["settings"]["reading_history"] is False
            ):
                self._process_remove_history = True

    @staticmethod
    def transformOldRecents(uid, recents):
        import pytz
        from dateutil import parser

        from sefaria.system.exceptions import InputError

        default_epoch_time = epoch_time(
            datetime(2017, 12, 1)
        )  # the Sefaria epoch. approx time since we added time stamps to recent items

        def xformer(recent):
            try:
                return {
                    "uid": uid,
                    "ref": recent[0],
                    "he_ref": recent[1],
                    "book": Ref(recent[0]).index.title,
                    "last_place": True,
                    "time_stamp": epoch_time(parser.parse(recent[2]).replace(tzinfo=None))
                    if recent[2] is not None
                    else default_epoch_time,
                    "server_time_stamp": epoch_time(parser.parse(recent[2]).replace(tzinfo=None))
                    if recent[2] is not None
                    else default_epoch_time,
                    "num_times_read": (
                        recent[3] if recent[3] and isinstance(recent[3], int) else 1
                    ),  # we dont really know how long they've read this book. it's probably correlated with the number of times they opened the book
                    "versions": {"en": recent[4], "he": recent[5]},
                }
            except InputError:
                return None
            except ValueError:
                return None
            except IndexError:
                return None
            except AttributeError:
                return None

        return [_f for _f in [xformer(r) for r in recents] if _f]

    def update(self, obj, ignore_flags_on_init=False):
        """
        Update this object with the fields in dictionary 'obj'
        """
        if not ignore_flags_on_init:
            self._set_flags_on_update(obj)
        for dict_key in ("settings", "version_preferences_by_corpus"):
            # merge these keys separately since they are themselves dicts.
            # want to allow partial updates to be passed to update.
            from sefaria.utils.util import deep_update

            if dict_key in obj and dict_key in self.__dict__:
                obj[dict_key] = deep_update(self.__dict__[dict_key], obj[dict_key])
        self.__dict__.update(obj)

        return self

    def update_empty(self, obj):
        to_apply = {
            k: v
            for k, v in obj.items()
            if v and (k not in self.__dict__ or self.__dict__[k] == "" or self.__dict__[k] == [])
        }
        # Flag only the fields that will actually be written.
        self._set_flags_on_update(to_apply)
        self.__dict__.update(to_apply)

    def update_version_preference(self, corpus, vtitle, lang):
        """
        Convenience method to keep update logic in one place
        """

        self.update({"version_preferences_by_corpus": {corpus: {lang: vtitle}}})

    def save(self):
        """
        Save profile to DB, updated Django User object if needed
        """
        # Sanitize & Linkify fields that allow HTML
        self.bio = sanitize_bio(self.bio)

        d = self.to_mongo_dict()
        if self._id:
            # $set of the listed fields, not replace_one of the whole document. A replace would
            # write back every field as this object loaded it, undoing anything another writer
            # changed in between (the donor webhook, or the spam dashboard's "reviewed" flag).
            # $setOnInsert covers a document deleted since it was loaded: upsert recreates it,
            # and only then are the donor fields written.
            fields_written_on_creation_only = {
                name: d.pop(name) for name in DONOR_FIELDS_SAVE_WRITES_ONLY_ON_PROFILE_CREATION
            }
            db.profiles.update_one(
                {"_id": self._id},
                {"$set": d, "$setOnInsert": fields_written_on_creation_only},
                upsert=True,
            )
        else:
            inserted = db.profiles.insert_one(d)
            self._id = inserted.inserted_id

        # store name changes on Django User object
        if self._name_updated:
            user = User.objects.get(id=self.id)
            user.first_name = self.first_name
            user.last_name = self.last_name
            user.save()
            self._name_updated = False

        if self._process_remove_history:
            self.delete_user_history()
            self._process_remove_history = False

        # Clear this process's cached public data for the user. Done on every save,
        # so it also covers fields that were set directly rather than via update().
        invalidate_public_user_data_cache(self.id)

        # Ask the other server processes to clear their copies too.
        if self._public_data_updated:
            self._publish_public_data_invalidation()
            self._public_data_updated = False

        return self

    def _publish_public_data_invalidation(self):
        """
        Tell the other server processes to drop their cached public user data.

        Only called when a public field changed (_public_data_updated), because
        profile_sync_api saves profiles on every reading-history sync and every
        invalidation makes each process refresh.

        Best-effort: GenCache fails open if Redis is unreachable, and other processes only
        re-check the generation every few seconds. PUBLIC_USER_DATA_CACHE_TTL bounds how
        long any process can serve stale data if a bump is missed.
        """
        gen_cache.invalidate(PUBLIC_USER_DATA_GEN_KEY)

    def errors(self):
        """
        Returns a string with any validation errors,
        or None if the profile is valid.
        """
        # Slug
        if re.search(r"[^a-z0-9\-]", self.slug):
            return "Profile URLs may only contain lowercase letters, numbers and hyphens."

        existing = db.profiles.find_one({"slug": self.slug, "_id": {"$ne": self._id}})
        if existing:
            return "The Profile URL you have requested is already in use."
        # URL Fields: website, facebook, linkedin
        url_val = URLValidator()
        try:
            if self.facebook:
                url_val(self.facebook)
        except ValidationError:
            return "The Facebook URL you entered is not valid."
        try:
            if self.linkedin:
                url_val(self.linkedin)
        except ValidationError:
            return "The LinkedIn URL you entered is not valid."
        try:
            if self.website:
                url_val(self.website)
        except ValidationError:
            return "The Website URL you entered is not valid."
        email_val = EmailValidator()
        try:
            if self.email:
                email_val(self.email)
        except ValidationError:
            return "The email address you entered is not valid."

        return None

    def exists(self):
        """
        Returns True if this is a real existing user, not simply a mock profile.
        """
        return bool(self.user)

    def assign_slug(self):
        """
        Set the slug according to the profile name,
        using the first available number at the end if duplicated exist
        """
        base = f"{self.first_name}-{self.last_name}"
        base = base.lower()
        base = base.replace(" ", "-")
        base = re.sub(r"[^a-z0-9\-]", "", base)
        taken = {
            doc["slug"]
            for doc in db.profiles.find(
                {"slug": {"$regex": f"^{re.escape(base)}[0-9]*$"}, "_id": {"$ne": self._id}}, {"slug": 1, "_id": 0}
            )
        }
        slug = base
        dupe_count = 0
        while slug in taken:
            dupe_count += 1
            slug = f"{base}{dupe_count}"
        self.slug = slug

        return self

    def join_invited_collections(self):
        """
        Add this user as a editor of any collections for which there is an outstanding invitation.
        """
        from sefaria.model import CollectionSet

        collections = CollectionSet({"invitations.email": self.email})
        for collection in collections:
            collection.add_member(self.id)
            collection.remove_invitation(self.email)

    def follows(self, uid):
        """Returns true if this user follows uid"""
        return uid in self.followees.uids

    def followed_by(self, uid):
        """Returns true if this user is followed by uid"""
        return uid in self.followers.uids

    def recent_notifications(self, scope=VOICES_MODULE):
        from sefaria.model.notification import NotificationSet

        return NotificationSet().recent_for_user(self.id, scope=scope)

    def unread_notification_count(self, scope=VOICES_MODULE):
        # TODO: Why do we not need to scope the notifications to the module here?
        from sefaria.model.notification import NotificationSet

        return NotificationSet().unread_for_user(self.id, scope=scope).count()

    def process_history_item(self, hist, time_stamp):
        action = hist.pop("action", None)
        if (
            self.settings.get("reading_history", True) or action == "add_saved"
        ):  # regular case where history enabled, save/unsave saved item etc. or save history in either case
            uh = UserHistory.save_history_item(self.id, hist, action, time_stamp)
            if action is None and UserLastPlace.tracks(uh):  # a plain read, not a save/unsave
                UserLastPlace.update_for_read(uh)
            return uh
        if action == "delete_saved":  # user has disabled history and is "unsaving", therefore deleting this item.
            UserHistory.remove_history_item(self.id, hist)
            return None
        # history disabled do nothing.
        return None

    def get_history(
        self,
        oref=None,
        saved=None,
        secondary=None,
        sheets_only=False,
        last_place=None,
        serialized=False,
        annotate=False,
        limit=0,
        skip=0,
        book=None,
    ):
        """
        personal user history
        :param oref:
        :param book: index title, to only get items of this book
        :param saved: True if you only want saved. False if not. None if you dont care
        :param secondary: ditto
        :param last_place: ditto
        :param sheets_only: ditto
        :param serialized: for return from API call
        :param limit: Passed on to Mongo to limit # of results
        :return:
        """
        if not self.settings.get("reading_history", True) and not saved:
            return [] if serialized else None
        return UserHistory.get_user_history(
            uid=self.id,
            oref=oref,
            saved=saved,
            secondary=secondary,
            sheets_only=sheets_only,
            last_place=last_place,
            serialized=serialized,
            annotate=annotate,
            limit=limit,
            skip=skip,
            book=book,
        )

    def get_last_places(self, book=None):
        """The user's last place in each book (or in `book`), newest first, as UserHistory records."""
        if not self.settings.get("reading_history", True):
            return []
        book_query = {} if book is None else {"book": book}
        return UserLastPlace.as_history_items(
            UserLastPlaceSet({"uid": self.id, **book_query}, sort=[("time_stamp", -1)])
        )

    def get_sync_history(self, last_sync, limit=MAX_SYNC_RESPONSE_HISTORY):
        """History items for a syncing client (UserHistory.get_sync_items) plus the last places changed since `last_sync`."""
        items = UserHistory.get_sync_items(self.id, last_sync, limit=limit)
        if last_sync:
            changed = UserLastPlaceSet({"uid": self.id, "server_time_stamp": {"$gt": last_sync}})
            last_places = UserLastPlace.as_history_items(changed)
        else:
            last_places = self.get_last_places()
        return UserHistory.dedupe_and_sort_for_sync([*items, *last_places])

    def get_recent_books(self, limit):
        """The user's `limit` most recently read books, each at its last place, for the "currently learning" lists."""
        if not self.settings.get("reading_history", True):
            return []
        books = []
        batch_size = limit * 3  # some books may be excluded, so read a little ahead
        skip = 0
        while len(books) < limit:
            batch = UserLastPlaceSet({"uid": self.id}, sort=[("time_stamp", -1)], skip=skip, limit=batch_size)
            books += [book for book in (lp.as_recent_book() for lp in batch) if book]
            if len(batch) < batch_size:
                break
            skip += batch_size
        return books[:limit]

    def get_daily_places(self, before, utc_offset=0):
        """UserHistory.get_daily_places for this user, or nothing when they've turned reading history off."""
        if not self.settings.get("reading_history", True):
            return {"places": [], "older": None}
        return UserHistory.get_daily_places(self.id, before, utc_offset)

    def delete_user_history(self, exclude_saved=True, exclude_last_place=False):
        UserHistory.delete_user_history(uid=self.id, exclude_saved=exclude_saved, exclude_last_place=exclude_last_place)
        if not exclude_last_place:
            UserLastPlaceSet({"uid": self.id}).delete(bulk_delete=True)

    def follow_recommendations(self, lang="english", n=4):
        """
        Returns a list of users recommended for `self` to follow.
        """
        from random import choices

        options = general_follow_recommendations(lang=lang, n=100)
        if not len(options):
            return []
        filtered_options = [u for u in options if not self.follows(u["uid"])]

        return choices(filtered_options, k=n)

    def to_mongo_dict(self):
        """
        Return a json serializable dictionary which includes all data to be saved in mongo (as opposed to postgres)
        """
        return {
            "id": self.id,
            "slug": self.slug,
            "position": self.position,
            "organization": self.organization,
            "jewish_education": self.jewish_education,
            "bio": self.bio,
            "website": self.website,
            "location": self.location,
            "public_email": self.public_email,
            "facebook": self.facebook,
            "twitter": self.twitter,
            "linkedin": self.linkedin,
            "youtube": self.youtube,
            "pinned_sheets": self.pinned_sheets,
            "settings": self.settings,
            "version_preferences_by_corpus": self.version_preferences_by_corpus,
            "attr_time_stamps": self.attr_time_stamps,
            "is_sustainer": self.is_sustainer,
            "donor_status": self.donor_status,
            "became_donor_at": self.became_donor_at,
            "experiments": self.experiments,
            "tag_order": getattr(self, "tag_order", None),
            "last_sync_web": self.last_sync_web,
            "profile_pic_url": self.profile_pic_url,
            "profile_pic_url_small": self.profile_pic_url_small,
            "gauth_token": self.gauth_token,
            "nationbuilder_id": self.nationbuilder_id,
            "sf_app_user_id": self.sf_app_user_id,
            "gauth_email": self.gauth_email,
            "learning_level": self.learning_level,
            "wants_marketing_emails": self.wants_marketing_emails,
        }

    def to_api_dict(self, basic=False):
        """
        Return a json serializble dictionary this profile which includes fields used in profile API methods
        If basic is True, only return enough data to display a profile listing
        """
        dictionary = {
            "id": self.id,
            "slug": self.slug,
            "profile_pic_url": self.profile_pic_url,
            "full_name": self.full_name,
            "followers": self.followers.uids,
            "followees": self.followees.uids,
            "jewish_education": self.jewish_education,
            "bio": self.bio,
            "website": self.website,
            "location": self.location,
            "public_email": self.public_email,
            "facebook": self.facebook,
            "twitter": self.twitter,
            "linkedin": self.linkedin,
            "youtube": self.youtube,
            "position": self.position,
            "organization": self.organization,
        }
        if basic:
            return dictionary
        other_info = {
            "pinned_sheets": self.pinned_sheets,
            "is_sustainer": self.is_sustainer,
            "learning_level": self.learning_level,
            "donor_status": DonorStatus.from_stored_value(self.donor_status).value,
            "experiments": self.experiments,
        }
        dictionary.update(other_info)
        return dictionary

    def to_mongo_json(self):
        """
        Return a json serializable dictionary which includes all data to be saved in mongo (as opposed to postgres)
        """
        return json.dumps(self.to_mongo_dict())


def detect_potential_spam_message_notifications():
    # Get "message" type notifications where one user has sent many messages to multiple users.
    spammers = db.notifications.aggregate(
        [
            {"$match": {"read": False, "is_global": False, "type": "message"}},
            {"$group": {"_id": "$content.sender", "countmessages": {"$sum": 1}, "uids": {"$addToSet": "$uid"}}},
            {"$match": {"countmessages": {"$gt": 20}}},
        ]
    )
    suspect_results = []
    for spammer in spammers:
        spammer_id = spammer["_id"]
        if len(spammer["uids"]) >= 5:
            suspect_results.append(spammer_id)
            try:
                spammer_account = User.objects.get(id=spammer_id)
                spammer_account.is_active = False
                spammer_account.save()
            except:
                continue

        print(spammer["_id"])
    # Mark all of these Notifications with these sender ids as suspicious so they dont get sent to the users
    db.notifications.update_many({"content.sender": {"$in": suspect_results}}, {"$set": {"suspected_spam": True}})
    return suspect_results


def email_unread_notifications(timeframe):
    """
    Looks for all unread notifications and sends each user one email with a summary.
    Marks any sent notifications as "read".

    timeframe may be:
    * 'daily'  - only send to users who have the daily email setting
    * 'weekly' - only send to users who have the weekly email setting
    * 'all'    - send all notifications
    """
    from sefaria.model.notification import NotificationSet

    detect_potential_spam_message_notifications()

    users = db.notifications.find({"read": False, "is_global": False}).distinct("uid")

    for uid in users:
        profile = UserProfile(id=uid)
        if profile.settings["email_notifications"] != timeframe and timeframe != "all":
            continue
        notifications = NotificationSet().unread_personal_for_user(uid)
        if len(notifications) == 0:
            continue
        try:
            user = User.objects.get(id=uid)
        except User.DoesNotExist:
            continue

        if "interface_language" in profile.settings:
            translation.activate(profile.settings["interface_language"][0:2])

        message_html = render_to_string(
            "email/notifications_email.html", {"notifications": notifications, "recipient": user.first_name}
        )
        actors_string = notifications.actors_string()
        # TODO Hebrew subjects
        if actors_string:
            verb = "have" if " and " in actors_string else "has"
            subject = "%s %s new activity on Sefaria" % (actors_string, verb)
        elif notifications.like_count() > 0:
            noun = "likes" if notifications.like_count() > 1 else "like"
            subject = "%d new %s on your Source Sheet" % (notifications.like_count(), noun)
        from_email = "Sefaria Notifications <notifications@sefaria.org>"
        to = user.email

        msg = EmailMultiAlternatives(subject, message_html, from_email, [to])
        msg.content_subtype = "html"
        try:
            msg.send()
            notifications.mark_read(via="email")
        except AnymailRecipientsRefused:
            print(f"bad email address: {to}")

        if "interface_language" in profile.settings:
            translation.deactivate()


# Each process keeps its own copy of public user data, keyed by uid, with values
# of the form (expires_at, data). Entries expire after PUBLIC_USER_DATA_CACHE_TTL
# seconds so that changes made outside UserProfile.save() (e.g. a rename in Django
# admin) are eventually picked up.
PUBLIC_USER_DATA_CACHE_TTL = 10 * 60
public_user_data_cache = {}

# GenCache key bumped when any user's public data changes. The generation is shared by all
# users, so a bump makes every process drop all of its cached public user data.
PUBLIC_USER_DATA_GEN_KEY = "public_user_data"
gen_cache.register(PUBLIC_USER_DATA_GEN_KEY, public_user_data_cache.clear)


def _get_cached_public_user_data(uid):
    """Returns the cached data for `uid`, or None if it is missing or expired."""
    entry = public_user_data_cache.get(uid)
    if entry is None:
        return None
    expires_at, data = entry
    if time.monotonic() >= expires_at:
        public_user_data_cache.pop(uid, None)
        return None
    return data


def public_user_data(uid, ignore_cache=False):
    """Returns a dictionary with common public data for `uid`"""
    if not ignore_cache:
        gen_cache.get(PUBLIC_USER_DATA_GEN_KEY)  # clears the local cache if another process bumped the generation
        cached = _get_cached_public_user_data(uid)
        if cached is not None:
            return cached

    profile = UserProfile(id=uid)
    try:
        user = User.objects.get(id=uid)
        is_staff = user.is_staff()
    except:
        is_staff = False

    data = {
        "name": profile.full_name,
        "profileUrl": "/profile/" + profile.slug,
        "imageUrl": profile.profile_pic_url_small,
        "position": profile.position,
        "organization": profile.organization,
        "isStaff": is_staff,
        "uid": uid,
    }
    public_user_data_cache[uid] = (time.monotonic() + PUBLIC_USER_DATA_CACHE_TTL, data)
    return data


def invalidate_public_user_data_cache(uid):
    """
    Drop `uid`'s cached public data so the next read rebuilds it from the DBs.

    Called by UserProfile.save(). Other servers drop their copies through the
    PUBLIC_USER_DATA_GEN_KEY GenCache generation. A uid that isn't cached is ignored.
    """
    public_user_data_cache.pop(uid, None)


def user_name(uid):
    """Returns a string of a user's full name"""
    data = public_user_data(uid)
    return data["name"]


def profile_url(uid):
    """Returns url to user's profile"""
    data = public_user_data(uid)
    return data["profileUrl"]


def user_link(uid):
    """Returns a string with an <a> tag linking to a users profile"""
    data = public_user_data(uid)
    link = "<a href='" + data["profileUrl"] + "' class='userLink'>" + data["name"] + "</a>"
    return link


def is_user_staff(uid):
    """
    Returns True if the user with uid is staff.
    """
    public_user_data(uid)  # needed?
    try:
        uid = int(uid)
        user = User.objects.get(id=uid)
        return user.is_staff
    except:
        return False


def annotate_user_list(uids):
    """
    Returns a list of dictionaries giving details (names, profile links)
    for the user ids list in uids.
    """
    annotated_list = []
    for uid in uids:
        data = public_user_data(uid)
        annotated = {"userLink": user_link(uid), "imageUrl": data["imageUrl"]}
        annotated_list.append(annotated)

    return annotated_list


def process_index_title_change_in_user_history(indx, **kwargs):
    report_progress("Cascading User History from {} to {}".format(kwargs["old"], kwargs["new"]))

    # ensure that the regex library we're using here is the same regex library being used in `Ref.regex`
    from .text import re as reg_reg

    patterns = [
        pattern.replace(reg_reg.escape(indx.title), reg_reg.escape(kwargs["old"]))
        for pattern in Ref(indx.title).regex(as_list=True)
    ]
    queries = [{"ref": {"$regex": pattern}} for pattern in patterns]
    objs = UserHistorySet({"$or": queries})
    for o in objs:
        o.ref = o.ref.replace(kwargs["old"], kwargs["new"], 1)
        try:
            o.save()
        except InputError:
            logger.warning("Failed to convert user history from: {} to {}".format(kwargs["old"], kwargs["new"]))
    for lp in UserLastPlaceSet({"$or": queries}):
        lp.ref = lp.ref.replace(kwargs["old"], kwargs["new"], 1)
        if lp.book == kwargs["old"]:
            lp.book = kwargs["new"]
        lp.save()
