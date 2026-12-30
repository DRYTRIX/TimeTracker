"""Nano (XNO) helpers: account checksum, raw amounts and payment URIs.

1 XNO = 10^30 raw. Amounts are kept as integers in raw; Decimal is only used to turn a
fiat quote into whole micro-XNO, which stays well inside Decimal's default precision.
"""

import hashlib
import re
from decimal import ROUND_CEILING, Decimal
from typing import Optional

RAW_PER_XNO = 10**30
RAW_PER_MICRO_XNO = 10**24

_ALPHABET = "13456789abcdefghijkmnopqrstuwxyz"
_ACCOUNT_RE = re.compile(
    r"^(nano|xrb)_([13][13456789abcdefghijkmnopqrstuwxyz]{51})([13456789abcdefghijkmnopqrstuwxyz]{8})$"
)


def _decode(chars: str) -> int:
    value = 0
    for ch in chars:
        value = (value << 5) | _ALPHABET.index(ch)
    return value


def _encode(value: int, length: int) -> str:
    out = []
    for _ in range(length):
        out.append(_ALPHABET[value & 31])
        value >>= 5
    return "".join(reversed(out))


def normalize_account(address: Optional[str]) -> Optional[str]:
    """Return the account as ``nano_...`` when its checksum is valid, otherwise None."""
    addr = (address or "").strip().lower()
    match = _ACCOUNT_RE.match(addr)
    if not match:
        return None
    key_int = _decode(match.group(2))  # 52 characters = 4 zero bits + 256-bit public key
    if key_int >> 256:
        return None
    public_key = key_int.to_bytes(32, "big")
    checksum = hashlib.blake2b(public_key, digest_size=5).digest()[::-1]
    if _encode(int.from_bytes(checksum, "big"), 8) != match.group(3):
        return None
    return "nano_" + match.group(2) + match.group(3)


def is_valid_account(address: Optional[str]) -> bool:
    return normalize_account(address) is not None


def micro_xno_ceil(xno: Decimal) -> int:
    """Whole micro-XNO (10^-6 XNO), rounded up so a quote never asks for less than owed."""
    return int((Decimal(xno) * Decimal(1_000_000)).to_integral_value(rounding=ROUND_CEILING))


def raw_to_xno_str(raw: int) -> str:
    """Exact decimal string of a raw amount, without trailing zeros (``12.5``, ``0.000001``)."""
    whole, frac = divmod(int(raw), RAW_PER_XNO)
    if not frac:
        return str(whole)
    return f"{whole}.{str(frac).rjust(30, '0').rstrip('0')}"


def payment_uri(address: str, raw: Optional[int] = None) -> str:
    """``nano:<account>?amount=<raw>`` per the Nano URI standard."""
    uri = f"nano:{address}"
    if raw:
        uri += f"?amount={int(raw)}"
    return uri
