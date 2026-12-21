"""Exact monetary arithmetic using integer paise and Decimal.

Prevents IEEE-754 floating-point drift in account balances, ledger sums,
transfers, loan amortization, and investment calculators.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

TWO_PLACES = Decimal("0.01")
PAISE_MULTIPLIER = Decimal("100")


class MoneyError(ValueError):
    """Raised when a monetary value cannot be parsed or is invalid."""


def to_decimal(value: Decimal | int | float | str) -> Decimal:
    """Safely convert numeric or string inputs into a finite Decimal."""
    if isinstance(value, bool):
        raise MoneyError("Boolean is not a valid monetary value.")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise MoneyError(f"Invalid numeric value: {value!r}") from exc
    if not dec.is_finite():
        raise MoneyError(f"Monetary value must be finite: {value!r}")
    return dec


def rupees_to_paise(amount: Decimal | int | float | str) -> int:
    """Convert INR rupees to integer paise using ROUND_HALF_UP."""
    dec = to_decimal(amount)
    return int((dec * PAISE_MULTIPLIER).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def paise_to_rupees(paise: int) -> Decimal:
    """Convert integer paise to Decimal INR rounded to 2 decimal places."""
    if isinstance(paise, bool) or not isinstance(paise, int):
        raise MoneyError(f"Paise must be an integer, got {type(paise).__name__}")
    return (Decimal(paise) / PAISE_MULTIPLIER).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def paise_to_float(paise: int) -> float:
    """Convert integer paise to float ONLY for JSON/chart display boundaries."""
    return float(paise_to_rupees(paise))


def round_inr(value: Decimal | int | float | str) -> Decimal:
    """Round any finite amount to 2 decimal places (INR paise precision)."""
    return to_decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def parse_indian_amount(raw: str) -> Decimal:
    """Parse Indian formatted currency strings like '₹1,23,456.78', '(500.00)', '1,000 Dr'."""
    if raw is None:
        raise MoneyError("Amount string is None")
    text = str(raw).strip()
    if not text or text in {"-", "--", "NA", "N/A", "nil", "NIL"}:
        raise MoneyError("Empty amount string")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()
    for token in ("₹", "Rs.", "Rs", "INR", "rs.", "rs", "inr", " ", ","):
        text = text.replace(token, "")
    upper = text.upper()
    if upper.endswith("DR"):
        text = text[:-2]
    elif upper.endswith("CR"):
        text = text[:-2]
    if text.startswith("-"):
        negative = True
        text = text[1:]
    elif text.startswith("+"):
        text = text[1:]
    dec = to_decimal(text)
    if negative:
        dec = -abs(dec)
    return dec.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def format_inr(amount: Decimal | int | float | str, symbol: str = "₹") -> str:
    """Format a monetary amount using the Indian numbering system (lakhs/crores)."""
    dec = round_inr(amount)
    sign = "-" if dec < 0 else ""
    abs_val = abs(dec)
    int_part, frac_part = f"{abs_val:.2f}".split(".")
    if len(int_part) <= 3:
        grouped = int_part
    else:
        last_three = int_part[-3:]
        rest = int_part[:-3]
        chunks: list[str] = []
        while len(rest) > 2:
            chunks.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            chunks.append(rest)
        chunks.reverse()
        grouped = ",".join(chunks) + "," + last_three
    return f"{sign}{symbol}{grouped}.{frac_part}"
