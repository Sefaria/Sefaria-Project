"""Custom model fields for Postgres types Django does not offer directly."""

from decimal import Decimal

from django.db import models


class NumericField(models.Field):
    """Unconstrained Postgres `numeric` (the doc's `numeric`: priorities, ordering values, scores, seconds).

    Django's DecimalField always emits numeric(p, s); the model leaves precision open."""

    description = "Arbitrary-precision numeric"

    def db_type(self, connection):
        return "numeric"

    def to_python(self, value):
        if value is None or isinstance(value, Decimal):
            return value
        return Decimal(str(value))

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        return self.to_python(value)
