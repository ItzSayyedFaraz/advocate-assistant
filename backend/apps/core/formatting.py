"""India formatting on the server: DD-MM-YYYY dates and ₹ with Indian digit grouping."""

import datetime as dt
from decimal import ROUND_HALF_UP, Decimal


def format_date(value: dt.date | None) -> str:
    return value.strftime("%d-%m-%Y") if value else ""


def _group_indian(integer: str) -> str:
    if len(integer) <= 3:
        return integer
    head, tail = integer[:-3], integer[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


def format_inr(amount: Decimal | int | float) -> str:
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if value < 0 else ""
    integer, _, paise = f"{abs(value):.2f}".partition(".")
    text = f"{sign}₹{_group_indian(integer)}"
    return text if paise == "00" else f"{text}.{paise}"
