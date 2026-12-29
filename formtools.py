"""Small helpers that turn form text into Python values (None when it is not valid)."""
from datetime import date
from decimal import Decimal, InvalidOperation


def parse_date(text):
    try:
        return date.fromisoformat((text or "").strip())
    except ValueError:
        return None


def parse_int(text):
    try:
        return int((text or "").strip())
    except ValueError:
        return None


def parse_money(text):
    try:
        value = Decimal((text or "").strip())
    except InvalidOperation:
        return None
    return value if value.is_finite() else None
