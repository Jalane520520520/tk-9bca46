from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation


class TooLargeToRound(ValueError):
    pass


def rounded(v: float, decimals: int) -> Decimal:
    q = Decimal(1).scaleb(-decimals)
    try:
        got = Decimal(repr(v)).quantize(q, rounding=ROUND_HALF_UP)
    except InvalidOperation as e:
        raise TooLargeToRound(v) from e
    if not got.is_finite():
        raise TooLargeToRound(v)
    return abs(got) if got == 0 else got
