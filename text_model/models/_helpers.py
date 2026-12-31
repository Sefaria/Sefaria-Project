"""Small builders for the CHECK conditions that recur in the text model."""

from functools import reduce
from operator import or_

from django.db.models import Func, Q, TextField


def new_public_id() -> Func:
    """Database default for `public_id` columns: a generated 24-hex ObjectId-shaped value that sorts by creation time
    (complete-model.md, "Public ids"). The SQL function is created by migration 0001."""
    return Func(function="text_model_new_object_id", template="%(function)s()", output_field=TextField())


def exactly_one(*fields: str) -> Q:
    """Exactly one of `fields` is non-null (an "exactly one of ..." rule in complete-model.md)."""
    return reduce(
        or_,
        (
            Q(**{f"{field}__isnull": False}, **{f"{other}__isnull": True for other in fields if other != field})
            for field in fields
        ),
    )


def at_most_one(*fields: str) -> Q:
    """At most one of `fields` is non-null."""
    return exactly_one(*fields) | Q(**{f"{field}__isnull": True for field in fields})


def one_of(field: str, values) -> Q:
    """`field` takes one of `values` (null passes, as for every SQL CHECK)."""
    return Q(**{f"{field}__in": list(values)})
