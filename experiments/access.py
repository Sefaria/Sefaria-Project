"""
Who may enter an experiment, in one place (READER_EXPERIMENTS_ARCHITECTURE.md, "Who may enter"). The catalogue endpoint returns
the answer (can_enter, reason) and the client shows it; it never repeats this logic.

There is no audience check: an experiment is open to everyone its status allows, and does not consult reader_choice.in_audience.
"""

from __future__ import annotations

from experiments import live
from experiments.models import Status
from sefaria.helper import reader_choice

READER_OFF = "reader_off"
EXPERIMENTS_OFF = "experiments_off"
NOT_LIVE = "not_live"
SIGNIN = "signin"


def _is_staff(user) -> bool:
    return bool(getattr(user, "is_authenticated", False) and getattr(user, "is_staff", False))


def may_enter(user, experiment) -> tuple[bool, str | None]:
    """(True, None), or (False, reason): reader_off, experiments_off, not_live or signin, checked in that order."""
    if reader_choice.next_disabled():
        return False, READER_OFF
    if live.experiments_disabled():
        return False, EXPERIMENTS_OFF
    if experiment.status != Status.LIVE and not (experiment.status == Status.DRAFT and _is_staff(user)):
        return False, NOT_LIVE
    if experiment.requires_signin and not getattr(user, "is_authenticated", False):
        return False, SIGNIN
    return True, None


def visible(user, experiment) -> bool:
    """Listed in the catalogue for this viewer: live for everyone, draft for staff. Paused, graduated and retired for nobody."""
    if experiment.status == Status.LIVE:
        return True
    return experiment.status == Status.DRAFT and _is_staff(user)


def page_linked() -> bool:
    """
    Whether the classic reader links to /experiments (account menu, account settings): this deployment runs the new reader
    (``READER_OPTIN``) and its kill switch is off. No audience check, as for entry: the page is open to everyone the new reader
    can serve. With the experiments switch on the page still exists and says experiments are unavailable, so it stays linked.
    """
    return reader_choice.available() and not reader_choice.next_disabled()
