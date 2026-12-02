"""Currency helpers. Amounts stay in cents as Decimal, not binary floats."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: object) -> Decimal:
    """Convert an EDI amount or a parser float to a two-decimal Decimal.

    Floats come from edi-835-parser. ``str(value)`` plus half-up rounding
    turns those back into the cents that were in the file for normal
    two-decimal amounts.
    """
    if isinstance(value, Decimal):
        return value.quantize(CENT, rounding=ROUND_HALF_UP)
    if isinstance(value, bool) or value is None:
        raise InvalidOperation(f"Cannot read {value!r} as money")
    text = str(value).strip().replace(",", "")
    if text == "":
        raise InvalidOperation("Empty amount")
    return Decimal(text).quantize(CENT, rounding=ROUND_HALF_UP)


def optional_money(value: object) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip()
    if text == "":
        return None
    return money(text)


def add(amounts: list[Decimal]) -> Decimal:
    total = ZERO
    for amount in amounts:
        total += amount
    return total.quantize(CENT, rounding=ROUND_HALF_UP)


def format_money(amount: Decimal) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,.2f}"
