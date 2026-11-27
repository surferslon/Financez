from datetime import datetime
from decimal import Context, Decimal, InvalidOperation

from infra.errors import ValidationError


class EntryRules:
    """What the values of an entry have to look like, wherever they come from."""

    COMMENT_LENGTH = 1024

    @staticmethod
    def date(value):
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except (TypeError, ValueError) as error:
            raise ValidationError(f"Invalid date: {value!r}") from error

    @staticmethod
    def total(value):
        """Up to 12 digits before and 3 after the point. Inexact floats are rejected."""
        try:
            total = Context(prec=15).create_decimal_from_float(value) if isinstance(value, float) else Decimal(value)
            if not total.is_finite() or abs(total) >= Decimal(10) ** 12 or -total.as_tuple().exponent > 3:
                raise ValidationError(f"Invalid total: {value!r}")
        except (TypeError, ValueError, InvalidOperation) as error:
            raise ValidationError(f"Invalid total: {value!r}") from error
        return total

    @classmethod
    def comment(cls, value):
        if not isinstance(value, str) or len(value) > cls.COMMENT_LENGTH:
            raise ValidationError(f"The comment has to be a text of up to {cls.COMMENT_LENGTH} characters")
        return value
