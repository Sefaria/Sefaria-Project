from enum import StrEnum


class CommunityBookStatus(StrEnum):
    """Moderation status stored in Index.communityBook["status"].

    A StrEnum, so members compare equal to the plain strings stored in Mongo."""

    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"


ALL_STATUSES = tuple(status.value for status in CommunityBookStatus)
