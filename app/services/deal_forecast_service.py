"""
Deal pipeline forecast totals, kept per currency.

Deals carry their own ``currency_code``, and the app does not convert between
currencies for reports, so amounts in different currencies are never added
together. A single total is given only when every deal with an amount uses the
same currency.
"""

from decimal import Decimal
from typing import Any, Dict, Iterable, List

DEFAULT_CURRENCY = "EUR"


def _currency_of(deal) -> str:
    return (deal.currency_code or DEFAULT_CURRENCY).strip().upper() or DEFAULT_CURRENCY


def _add_to_bucket(buckets: Dict[str, Dict[str, Any]], code: str, value: Decimal, weighted: Decimal) -> None:
    bucket = buckets.setdefault(code, {"count": 0, "value": Decimal("0"), "weighted_value": Decimal("0")})
    bucket["count"] += 1
    bucket["value"] += value
    bucket["weighted_value"] += weighted


def _as_floats(buckets: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    return {
        code: {
            "count": bucket["count"],
            "value": float(bucket["value"]),
            "weighted_value": float(bucket["weighted_value"]),
        }
        for code, bucket in sorted(buckets.items())
    }


def summarize_open_deals(deals: Iterable, stages: List[str]) -> Dict[str, Any]:
    """Group open deals by stage and by currency.

    Returns a dict with:
    - ``by_stage``: for each stage, ``deals``, ``count``, ``value``, ``weighted_value``
      and ``by_currency``.
    - ``by_currency``: ``{code: {count, value, weighted_value}}`` over all stages.
    - ``currency``: the one currency in use, or ``None`` if there is none or several.
    - ``total_value`` / ``total_weighted_value``: totals in ``currency``; ``0.0`` when no
      deal has an amount, ``None`` when amounts are in several currencies.

    Stage ``value`` and ``weighted_value`` follow the same rule as the totals. Deals
    without an amount count towards ``count`` but not towards any currency.
    """
    deals = list(deals)
    totals: Dict[str, Dict[str, Any]] = {}
    stage_buckets: Dict[str, Dict[str, Dict[str, Any]]] = {stage: {} for stage in stages}
    stage_deals: Dict[str, list] = {stage: [] for stage in stages}

    for deal in deals:
        if deal.stage not in stage_deals:
            continue
        stage_deals[deal.stage].append(deal)
        if not deal.value:
            continue
        code = _currency_of(deal)
        value = Decimal(str(deal.value))
        weighted = Decimal(str(deal.weighted_value))
        _add_to_bucket(totals, code, value, weighted)
        _add_to_bucket(stage_buckets[deal.stage], code, value, weighted)

    single = next(iter(totals)) if len(totals) == 1 else None
    mixed = len(totals) > 1

    def _scalar(buckets: Dict[str, Dict[str, Any]], key: str):
        if mixed:
            return None
        return float(buckets[single][key]) if single in buckets else 0.0

    by_stage = {}
    for stage in stages:
        buckets = stage_buckets[stage]
        by_stage[stage] = {
            "deals": stage_deals[stage],
            "count": len(stage_deals[stage]),
            "value": _scalar(buckets, "value"),
            "weighted_value": _scalar(buckets, "weighted_value"),
            "by_currency": _as_floats(buckets),
        }

    return {
        "by_stage": by_stage,
        "by_currency": _as_floats(totals),
        "currency": single,
        "total_value": _scalar(totals, "value"),
        "total_weighted_value": _scalar(totals, "weighted_value"),
    }
