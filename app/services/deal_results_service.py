"""
Results of closed deals: win rate, days to close and loss reasons.

``Deal.status`` decides what a deal is, as in the deal list and the forecast: ``won``
and ``lost`` deals are decided; open and cancelled deals are never counted, whatever
their stage says. Amounts are kept per currency and never added together.
"""

from datetime import date
from statistics import median
from typing import Any, Dict, Iterable, List, Optional

from app.utils.invoice_currency import sum_by_currency


def close_date_of(deal) -> Optional[date]:
    """The close date shown on the deal, or else the day the closing was recorded."""
    if deal.actual_close_date:
        return deal.actual_close_date
    return deal.closed_at.date() if deal.closed_at else None


def _win_rate(won, lost) -> Optional[float]:
    """Won as a percentage of won plus lost, or None when there is nothing to divide."""
    if won < 0 or lost < 0 or won + lost == 0:
        return None
    return float(100 * won / (won + lost))


def _value_by_currency(decided: list) -> Dict[str, Dict[str, Any]]:
    totals = sum_by_currency(
        [deal for deal in decided if deal.value],
        {
            "won": lambda deal: deal.value if deal.status == "won" else 0,
            "lost": lambda deal: deal.value if deal.status == "lost" else 0,
        },
    )
    return {code: {**row, "win_rate": _win_rate(row["won"], row["lost"])} for code, row in totals.items()}


def _loss_reasons(lost: list) -> List[Dict[str, Any]]:
    """Lost deals per reason, most frequent first. The reason is free text, so only
    surrounding spaces and upper/lower case are ignored; the first spelling is shown.
    Deals without a reason form one row whose ``reason`` is None."""
    groups: Dict[str, Dict[str, Any]] = {}
    for deal in lost:
        reason = (deal.loss_reason or "").strip()
        group = groups.setdefault(reason.casefold(), {"reason": reason or None, "deals": []})
        group["deals"].append(deal)
    rows = [
        {
            "reason": group["reason"],
            "count": len(group["deals"]),
            "by_currency": sum_by_currency(
                [deal for deal in group["deals"] if deal.value], {"value": lambda deal: deal.value}
            ),
        }
        for group in groups.values()
    ]
    return sorted(rows, key=lambda row: (-row["count"], (row["reason"] or "").casefold()))


def known_loss_reasons(lost: list) -> List[str]:
    """The reasons already given for these lost deals, one per row of the results page."""
    return [" ".join(row["reason"].split()) for row in _loss_reasons(lost) if row["reason"]]


def summarize_closed_deals(deals: Iterable, start: date, end: date) -> Dict[str, Any]:
    """Summarize the deals won or lost from ``start`` to ``end``, both days included.

    Returns a dict with:
    - ``won_count``, ``lost_count`` and ``win_rate`` (percent, None without decided deals).
    - ``by_currency``: ``{code: {won, lost, win_rate}}`` by value. Deals without an amount
      count towards ``win_rate`` but not here.
    - ``median_days``: calendar days from creation to close over the ``measured_count`` won
      deals. Won deals closed before they were created, for example entered afterwards, have
      no usable duration: they are left out and counted in ``backdated_count``.
    - ``loss_reasons``: rows with ``reason``, ``count`` and ``by_currency``.
    - ``undated_count``: won or lost deals without any close date, which fit in no period.
    """
    won: list = []
    lost: list = []
    undated_count = 0
    for deal in deals:
        if deal.status not in ("won", "lost"):
            continue
        closed_on = close_date_of(deal)
        if closed_on is None:
            undated_count += 1
        elif start <= closed_on <= end:
            (won if deal.status == "won" else lost).append(deal)

    # Both dates are stored in the app timezone, so no conversion is needed.
    days = [(close_date_of(deal) - deal.created_at.date()).days for deal in won]
    measured = [d for d in days if d >= 0]

    return {
        "won_count": len(won),
        "lost_count": len(lost),
        "win_rate": _win_rate(len(won), len(lost)),
        "by_currency": _value_by_currency(won + lost),
        "median_days": median(measured) if measured else None,
        "measured_count": len(measured),
        "backdated_count": len(days) - len(measured),
        "loss_reasons": _loss_reasons(lost),
        "undated_count": undated_count,
    }
