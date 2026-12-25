"""Deal results page: win rate, days to close and loss reasons.

Hand-computed deals used below, closed in March 2026:

    won   EUR 1,000   created 1 March,     closed 11 March  -> 10 days
    won   EUR 3,000   created 1 March,     closed 31 March  -> 30 days
    won   USD   500   created 19 February, closed 1 March   -> 10 days
    lost  7 deals: "Price" EUR 2,000, "price " EUR 1,000, "PRICE" USD 1,500,
          "Timing" EUR 4,000, and no reason: EUR 1,000, "   " EUR 500, no value
    open  5 deals of EUR 10,000

Win rate 3 / (3 + 7) = 30%; counting the open deals would give 3 / 15 = 20%.
Median of 10, 10 and 30 days is 10; the mean would be 16.7.
By value: EUR 4,000 won and 8,500 lost, 4,000 / 12,500 = 32%.
          USD   500 won and 1,500 lost,   500 /  2,000 = 25%.
"""

import re
from datetime import date, datetime
from decimal import Decimal

import pytest
from flask import g

from app import db
from app.models import Deal, Settings
from app.services.deal_results_service import summarize_closed_deals

pytestmark = [pytest.mark.unit, pytest.mark.routes]

URL = "/deals/results"
MARCH = (date(2026, 3, 1), date(2026, 3, 31))
MARCH_URL = f"{URL}?start_date=2026-03-01&end_date=2026-03-31"


@pytest.fixture(autouse=True)
def deals_module_enabled(app):
    settings = Settings.get_settings()
    disabled = list(settings.disabled_module_ids or [])
    if "deals" in disabled:
        settings.disabled_module_ids = [m for m in disabled if m != "deals"]
        db.session.add(settings)
        db.session.commit()


def _deal(status="won", closed=date(2026, 3, 11), created=datetime(2026, 3, 1, 9, 0), owner_id=1, **fields):
    value = fields.pop("value", None)
    deal = Deal(name=fields.pop("name", "Deal"), created_by=owner_id, status=status, value=value, **fields)
    deal.stage = {"won": "closed_won", "lost": "closed_lost"}.get(status, "proposal")
    deal.created_at = created
    deal.actual_close_date = closed
    return deal


def _example(owner_id=1):
    def lost(value, currency="EUR", reason=None):
        return _deal("lost", value=value, currency_code=currency, loss_reason=reason, owner_id=owner_id)

    deals = [
        _deal(value=1000, owner_id=owner_id),
        _deal(value=3000, closed=date(2026, 3, 31), owner_id=owner_id),
        _deal(
            value=500,
            currency_code="USD",
            created=datetime(2026, 2, 19, 9, 0),
            closed=date(2026, 3, 1),
            owner_id=owner_id,
        ),
        lost(2000, reason="Price"),
        lost(1000),
        lost(1500, "USD"),
        lost(4000, reason="Timing"),
        lost(1000),
        lost(500),
        lost(None),
    ]
    # Set after construction: the constructor trims the reason, the API update does not have to.
    deals[4].loss_reason = "price "
    deals[5].loss_reason = "PRICE"
    deals[8].loss_reason = "   "
    return deals + [_deal("open", closed=None, value=10000, owner_id=owner_id) for _ in range(5)]


def _march(*deals):
    return summarize_closed_deals(deals, *MARCH)


# --- Service ---------------------------------------------------------------------------


def test_win_rate_leaves_open_deals_out(app):
    results = _march(*_example())
    assert (results["won_count"], results["lost_count"]) == (3, 7)
    assert results["win_rate"] == 30.0


def test_win_rate_by_value_is_kept_per_currency(app):
    assert _march(*_example())["by_currency"] == {
        "EUR": {"won": Decimal("4000"), "lost": Decimal("8500"), "win_rate": 32.0},
        "USD": {"won": Decimal("500"), "lost": Decimal("1500"), "win_rate": 25.0},
    }


def test_loss_reasons_group_by_trimming_and_case(app):
    assert _march(*_example())["loss_reasons"] == [
        {
            "reason": None,
            "count": 3,
            "by_currency": {"EUR": {"value": Decimal("1500")}},
        },
        {
            "reason": "Price",
            "count": 3,
            "by_currency": {"EUR": {"value": Decimal("3000")}, "USD": {"value": Decimal("1500")}},
        },
        {"reason": "Timing", "count": 1, "by_currency": {"EUR": {"value": Decimal("4000")}}},
    ]


def test_similar_reasons_are_not_merged(app):
    rows = _march(_deal("lost", loss_reason="Price"), _deal("lost", loss_reason="Price too high"))["loss_reasons"]
    assert [(row["reason"], row["count"]) for row in rows] == [("Price", 1), ("Price too high", 1)]


def test_reason_left_on_a_deal_won_later_is_not_a_loss_reason(app):
    results = _march(_deal("won", loss_reason="Budget"))
    assert results["loss_reasons"] == []
    assert results["win_rate"] == 100.0


def test_median_days_with_an_odd_and_an_even_number_of_deals(app):
    odd = _march(*_example())
    assert (odd["median_days"], odd["measured_count"]) == (10, 3)
    # 10 and 15 days -> 12.5. The lost deal took 10 days too and is not measured.
    even = _march(_deal(), _deal(closed=date(2026, 3, 16)), _deal("lost"))
    assert (even["median_days"], even["measured_count"]) == (12.5, 2)


def test_days_count_calendar_days_and_same_day_is_zero(app):
    late = datetime(2026, 3, 10, 23, 50)
    assert _march(_deal(created=late, closed=date(2026, 3, 10)))["median_days"] == 0
    assert _march(_deal(created=late, closed=date(2026, 3, 11)))["median_days"] == 1


def test_won_deal_closed_before_it_was_created_is_won_but_not_measured(app):
    entered_later = _deal(created=datetime(2026, 3, 20, 9, 0), closed=date(2026, 3, 5))
    results = _march(entered_later, _deal())
    assert results["won_count"] == 2
    assert (results["median_days"], results["measured_count"], results["backdated_count"]) == (10, 1, 1)

    alone = _march(entered_later)
    assert (alone["median_days"], alone["measured_count"], alone["backdated_count"]) == (None, 0, 1)


def test_period_includes_both_ends(app):
    days = [date(2026, 2, 28), date(2026, 3, 1), date(2026, 3, 31), date(2026, 4, 1)]
    results = _march(*[_deal("lost", closed=day, loss_reason=day.isoformat()) for day in days])
    assert [row["reason"] for row in results["loss_reasons"]] == ["2026-03-01", "2026-03-31"]


def test_close_date_on_the_deal_goes_before_the_day_it_was_recorded(app):
    """Closed on 31 March, entered on 2 April: a March deal, 30 days after 1 March."""
    deal = _deal(closed=date(2026, 3, 31))
    deal.closed_at = datetime(2026, 4, 2, 10, 0)
    assert _march(deal)["median_days"] == 30

    # Without a close date, the last minute of 31 March still belongs to March.
    deal.actual_close_date = None
    deal.closed_at = datetime(2026, 3, 31, 23, 59)
    assert _march(deal)["median_days"] == 30


def test_decided_deal_without_any_close_date_is_counted_apart(app):
    results = _march(_deal(closed=None), _deal("lost", closed=None), _deal("open", closed=None), _deal())
    assert results["undated_count"] == 2
    assert (results["won_count"], results["lost_count"]) == (1, 0)


def test_status_decides_when_it_disagrees_with_the_stage(app):
    open_in_closed_stage = _deal("open")
    open_in_closed_stage.stage = "closed_won"
    won_in_open_stage = _deal("won")
    won_in_open_stage.stage = "negotiation"
    lost_in_won_stage = _deal("lost")
    lost_in_won_stage.stage = "closed_won"
    cancelled = _deal("cancelled")
    cancelled.stage = "closed_lost"

    results = _march(open_in_closed_stage, won_in_open_stage, lost_in_won_stage, cancelled)
    assert (results["won_count"], results["lost_count"]) == (1, 1)
    assert results["undated_count"] == 0


def test_no_decided_deals_has_no_win_rate_and_only_lost_deals_is_zero(app):
    nothing = _march(_deal("open"))
    assert nothing["win_rate"] is None
    assert nothing["median_days"] is None
    assert nothing["by_currency"] == {}
    assert _march(_deal("lost", value=100))["win_rate"] == 0.0


def test_currency_code_case_is_ignored_and_no_value_opens_no_currency(app):
    results = _march(
        _deal(value=300, currency_code="usd"),
        _deal("lost", value=100, currency_code="USD"),
        _deal("lost", currency_code="GBP"),
    )
    assert results["by_currency"] == {"USD": {"won": Decimal("300"), "lost": Decimal("100"), "win_rate": 75.0}}
    assert results["win_rate"] == pytest.approx(100 / 3)


def test_negative_value_has_no_win_rate_by_value(app):
    results = _march(_deal(value=200), _deal("lost", value=-100))
    assert results["by_currency"]["EUR"]["win_rate"] is None


# --- Page ------------------------------------------------------------------------------


def _save(*deals):
    db.session.add_all(deals)
    db.session.commit()


def _login(client, user):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
    # The app fixture keeps one app context open, so forget the user of an earlier request.
    g.pop("_login_user", None)


def _text(client, url=MARCH_URL):
    """The main text of the page, without tags and with single spaces."""
    response = client.get(url)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    main = html[html.index("Win rate, days to close and loss reasons") :]
    return " ".join(re.sub(r"<[^>]+>", " ", main).split())


def test_page_shows_the_example(client, admin_user):
    _save(*_example(admin_user.id))
    _login(client, admin_user)
    text = _text(client)
    assert "Win rate 30.0% 3 won, 7 lost" in text
    assert "Median days to close, won deals 10 Won deals measured: 3" in text
    assert "EUR 4000.00 8500.00 32.0% USD 500.00 1500.00 25.0%" in text
    assert "No reason given 3 EUR 1500.00 Price 3 EUR 3000.00 USD 1500.00 Timing 1 EUR 4000.00" in text
    assert "without a close date" not in text
    assert "Left out because" not in text


def test_page_without_decided_deals_shows_dashes(client, admin_user):
    _save(_deal("open", closed=None, value=100, owner_id=admin_user.id))
    _login(client, admin_user)
    text = _text(client)
    assert "Win rate — 0 won, 0 lost" in text
    assert "Median days to close, won deals — Won deals measured: 0" in text
    assert "No deals with a value were won or lost in this period." in text
    assert "No deals were lost in this period." in text


def test_page_with_only_lost_deals_shows_zero_percent(client, admin_user):
    _save(*[_deal("lost", owner_id=admin_user.id) for _ in range(3)])
    _login(client, admin_user)
    assert "Win rate 0.0% 0 won, 3 lost" in _text(client)


def test_page_names_the_deals_it_leaves_out(client, admin_user):
    _save(
        _deal(closed=None, owner_id=admin_user.id),
        _deal(closed=date(2026, 3, 5), created=datetime(2026, 3, 20, 9, 0), owner_id=admin_user.id),
    )
    _login(client, admin_user)
    text = _text(client)
    assert "Won or lost deals without a close date, not included in any period: 1." in text
    assert "Left out because they closed before they were created: 1." in text


def test_page_escapes_the_reason(client, admin_user):
    _save(_deal("lost", loss_reason="<b>Price</b>", owner_id=admin_user.id))
    _login(client, admin_user)
    html = client.get(MARCH_URL).get_data(as_text=True)
    assert "&lt;b&gt;Price&lt;/b&gt;" in html
    assert "<b>Price</b>" not in html


def test_user_sees_own_deals_and_admin_sees_all(client, user, admin_user):
    """The user owns 1 won and 1 lost deal (50%), the admin 3 lost ones: 1 of 5 is 20%."""
    assert not user.is_admin
    others = [_deal("lost", loss_reason="Admin only", owner_id=admin_user.id) for _ in range(3)]
    # Created by the user but owned by the admin: ownership decides, as on the forecast.
    others[0].created_by = user.id
    # No owner at all: only an admin sees it, and it has no close date.
    unowned = _deal("lost", closed=None, owner_id=admin_user.id)
    unowned.owner_id = None
    _save(_deal(owner_id=user.id), _deal("lost", owner_id=user.id), unowned, *others)

    _login(client, user)
    text = _text(client)
    assert "Win rate 50.0% 1 won, 1 lost" in text
    assert "Admin only" not in text
    assert "without a close date" not in text

    _login(client, admin_user)
    text = _text(client)
    assert "Win rate 20.0% 1 won, 4 lost" in text
    assert "Admin only 3" in text
    assert "not included in any period: 1." in text


def test_login_is_required(client):
    response = client.get(URL)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_page_is_closed_when_the_deals_module_is_off(client, user):
    settings = Settings.get_settings()
    settings.disabled_module_ids = list(settings.disabled_module_ids or []) + ["deals"]
    db.session.commit()
    _login(client, user)
    blocked = client.get(URL)
    forecast = client.get("/deals/forecast")
    assert blocked.status_code == forecast.status_code != 200


@pytest.mark.parametrize(
    "period, expected",
    [
        ("start_date=2026-03-11&end_date=2026-03-11", "1 won, 0 lost"),
        ("start_date=2026-03-12&end_date=2026-03-31", "0 won, 0 lost"),
        ("start_date=2026-02-01&end_date=2026-03-10", "0 won, 0 lost"),
        # Only an end date: the 30 days before it, so from 11 March.
        ("end_date=2026-04-10", "1 won, 0 lost"),
        ("end_date=2026-04-11", "0 won, 0 lost"),
    ],
)
def test_period_edges_on_the_page(client, admin_user, period, expected):
    _save(_deal(owner_id=admin_user.id))
    _login(client, admin_user)
    assert expected in _text(client, f"{URL}?{period}")


def test_default_period_is_30_days_to_today_in_the_app_timezone(client, admin_user, time_freezer):
    """At 20:00 UTC on 31 March it is already 1 April in Tokyo."""
    settings = Settings.get_settings()
    settings.timezone = "Asia/Tokyo"
    db.session.add(settings)
    _save(
        _deal("won", closed=date(2026, 4, 1), owner_id=admin_user.id),
        _deal("lost", closed=date(2026, 3, 2), owner_id=admin_user.id),
        _deal("lost", closed=date(2026, 3, 1), created=datetime(2026, 2, 1), owner_id=admin_user.id),
    )
    time_freezer("2026-03-31 20:00:00")
    _login(client, admin_user)
    html = client.get(URL).get_data(as_text=True)
    assert 'value="2026-03-02"' in html
    assert 'value="2026-04-01"' in html
    assert "1 won, 1 lost" in html


@pytest.mark.parametrize("period", ["start_date=nonsense", "end_date=2026-02-30", "end_date=0001-01-01"])
def test_invalid_date_is_reported_and_the_default_period_shown(client, admin_user, time_freezer, period):
    time_freezer("2026-03-31 12:00:00")
    _login(client, admin_user)
    response = client.get(f"{URL}?{period}")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Invalid date format" in html
    assert 'value="2026-03-01"' in html
    assert 'value="2026-03-31"' in html


def test_page_is_linked_where_the_forecast_is(client, admin_user):
    _login(client, admin_user)
    for page in ("/deals", "/deals/pipeline"):
        html = client.get(page).get_data(as_text=True)
        # Once in the sidebar and once in the page header.
        assert html.count(f'href="{URL}"') == html.count('href="/deals/forecast"') == 2


def test_deals_closed_through_the_app_show_up(authenticated_client, user):
    """Close one deal on the board and one through the close-lost route, then read today's results."""
    won, lost = (Deal(name=name, created_by=user.id, value=100) for name in ("A", "B"))
    _save(won, lost)
    won_id, lost_id = won.id, lost.id
    board = authenticated_client.post(f"/deals/{won_id}/stage", json={"stage": "closed_won"})
    assert board.status_code == 200
    authenticated_client.post(f"/deals/{lost_id}/close-lost", data={"loss_reason": "Went with a competitor"})

    text = _text(authenticated_client, URL)
    assert "Win rate 50.0% 1 won, 1 lost" in text
    assert "Median days to close, won deals 0 Won deals measured: 1" in text
    assert "Went with a competitor 1 EUR 100.00" in text
