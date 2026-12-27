"""
user.py - helper functions related to users

Uses MongoDB collections: apikeys, sheets, notes, profiles, notifications
"""

import structlog
from django.contrib.auth.models import User
from pymongo.errors import DuplicateKeyError

import sefaria.model as model
from sefaria.helper.crm.crm_mediator import CrmMediator
from sefaria.system.database import db

logger = structlog.get_logger(__name__)


def delete_user_account(uid, confirm=True):
    """Deletes the account of `uid` as well as all owned data
    Returns True if user is successfully deleted from Mongo & User DB
    """
    user = model.UserProfile(id=uid)
    if confirm:
        print("Are you sure you want to delete the account of '%s' (%s)?" % (user.full_name, user.email))
        if input("Type 'DELETE' to confirm: ") != "DELETE":
            print("Canceled.")
            return None

    # Before anything is deleted, so a failure here leaves the whole account in place.
    django_user = User.objects.filter(id=uid).first()
    if django_user is not None:
        from powered_by import developer

        developer.release_account_projects(django_user)

    try:
        crm_mediator = CrmMediator()
        if not crm_mediator.mark_for_review_in_crm(profile=user):
            logger.error("Failed to mark user for review in CRM")
    except Exception:
        logger.error("Failed to mark user for review in CRM")

    # Delete user's reading history
    user.delete_user_history(exclude_saved=False, exclude_last_place=False)
    # Delete Sheets, and queue their removal from search (web pods cannot write to ES)
    owned_sheet_ids = db.sheets.find({"owner": uid}, {"id": 1}).distinct("id")
    db.sheets.delete_many({"owner": uid})
    from sefaria.settings import SEARCH_INDEX_ON_SAVE

    if SEARCH_INDEX_ON_SAVE:
        from sefaria.search import queue_sheets_sync

        try:
            queue_sheets_sync(owned_sheet_ids)
        except Exception as e:
            logger.error("Failed to queue purged sheets for search removal", uid=uid, error=f"{type(e).__name__}: {e}")
    # Delete Notes
    db.notes.delete_many({"owner": uid})
    # Delete Notifcations
    db.notifications.delete_many({"uid": uid})
    # Delete Following Relationships
    db.following.delete_many({"follower": uid})
    db.following.delete_many({"followee": uid})
    # Delete Profile
    db.profiles.delete_one({"id": uid})
    # The developer settings' email-confirmation throttle
    db.developer_confirmation_throttle.delete_many({"uid": uid})
    # Reader Experiments: enrolments, votes, feedback and saved data. Mongo, like the steps above: a failure stops the deletion
    # before the account goes (run it again, or ./manage.py purge_experiment_user <uid>).
    from experiments import store as experiments_store

    try:
        experiments_store.delete_user(uid)
    except Exception:
        logger.exception("Failed to delete experiment rows", uid=uid)
        raise
    # Delete User Object
    user = User.objects.get(id=uid)
    user.delete()
    # The Library Assistant's personalization data. After the account is gone, so a failed deletion
    # above leaves nothing half done there; this call never raises (it logs a failure for a retry).
    from sefaria.utils.chatbot import delete_chatbot_personalization

    delete_chatbot_personalization(uid)

    # History is left for posterity, but will no longer be tied to a user profile

    # Tell other services (Sefaria Social) through USER_DELETED_WEBHOOK_URLS. Queued only after the
    # deletion succeeded; never raises, so it can't fail or slow the delete beyond the enqueue.
    from social.user_deleted import queue_user_deleted_webhooks

    queue_user_deleted_webhooks(uid)

    print("User %d deleted." % uid)
    return True


def merge_user_accounts(from_uid, into_uid, fill_in_profile_data=True, override_profile_data=False):
    """Moves all content of `from_uid` into `into_uid` then deletes `from_uid`"""
    from_user = model.UserProfile(id=from_uid)
    if not from_user._id:
        print("Source user %d does not have a profile." % from_uid)
        return

    into_user = model.UserProfile(id=into_uid)
    if not into_user._id:
        print("Destination user %d does not have a profile." % into_uid)
        return

    print(
        "Are you sure you want to merge the account of '%s' (%s) into the account of of '%s' (%s)"
        % (from_user.full_name, from_user.email, into_user.full_name, into_user.email)
    )
    if input("Type 'MERGE' to confirm: ") != "MERGE":
        print("Canceled.")
        return

    # Move user reading history
    db.user_history.update_many({"uid": from_uid}, {"$set": {"uid": into_uid}})
    # Move last places, keeping the newer one in a book both users read
    for place in db.user_last_place.find({"uid": from_uid}, {"_id": 0}):
        try:
            db.user_last_place.update_one(
                {"uid": into_uid, "book": place["book"], "time_stamp": {"$lt": place["time_stamp"]}},
                {"$set": {**place, "uid": into_uid}},
                upsert=True,
            )
        except DuplicateKeyError:
            pass  # `into_uid` read this book more recently
    db.user_last_place.delete_many({"uid": from_uid})
    # Move group admins
    db.groups.update({"admins": from_uid}, {"$set": {"admins.$": into_uid}})
    # Move group members
    db.groups.update({"members": from_uid}, {"$set": {"members.$": into_uid}})
    # Move Sheets
    db.sheets.update_many({"owner": from_uid}, {"$set": {"owner": into_uid}})
    # Move Notes
    db.notes.update_many({"owner": from_uid}, {"$set": {"owner": into_uid}})
    # Move Notifcations
    db.notifications.update_many({"uid": from_uid}, {"$set": {"uid": into_uid}})
    # Move Following Relationships
    db.following.update_many({"follower": from_uid}, {"$set": {"follower": into_uid}})
    db.following.update_many({"followee": from_uid}, {"$set": {"followee": into_uid}})
    # Delete Sheet Likes
    db.sheets.update_many({"likes": from_uid}, {"$addToSet": {"likes": into_uid}})
    db.sheets.update_many({"likes": from_uid}, {"$pull": {"likes": from_uid}})
    # Move History
    db.history.update_many({"user": from_uid}, {"$set": {"user": into_uid}})

    print("Content from %s moved into %s's account." % (from_user.email, into_user.email))
    if override_profile_data:
        into_user.update(from_user.to_mongo_dict())
        into_user.save()
    elif fill_in_profile_data:
        into_user.update_empty(from_user.to_mongo_dict())
        into_user.save()

    delete_user_account(from_uid, confirm=False)


def generate_api_key(uid):
    """Save a new random API key for `uid`"""
    user = model.UserProfile(id=uid)
    if not user._id:
        print("User %d does not exist." % uid)
        return

    import base64
    import hashlib
    import random

    key = (
        base64.b64encode(
            hashlib.sha256(bytes(str(random.getrandbits(256)), encoding="utf-8")).digest(),
            random.choice([b"rA", b"aZ", b"gQ", b"hH", b"hG", b"aR", b"DD"]),
        )
        .rstrip(b"==")
        .decode("utf-8")
    )
    db.apikeys.delete_many({"uid": uid})
    db.apikeys.insert_one({"uid": uid, "key": key})

    print("API Key for %s (uid: %d, email: %s): %s" % (user.full_name, uid, user.email, key))


def reset_all_api_keys():
    """Updates all existing API keys with new random values"""
    keys = db.apikeys.find()
    for key in keys:
        generate_api_key(key["uid"])
