"""Inventory turnover: average stock is the mean of the stock at the start and at the end of the period.

The period is 2025-01-01 to 2026-01-01. That is 365 days, so the page's scaling to a year (365 / days) is 1.
Expected values are worked out by hand.
"""

import re
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event

from app import db
from app.models import ApiToken, StockItem, StockMovement, StockReservation, Warehouse, WarehouseStock

pytestmark = [pytest.mark.integration, pytest.mark.routes]

START, END = "2025-01-01", "2026-01-01"
BEFORE = datetime(2024, 12, 1, 9)
DURING = datetime(2025, 7, 1, 9)
AFTER = datetime(2026, 2, 1, 9)


class Stock:
    """Books stock through the model, as the app does, and reads both reports."""

    def __init__(self, client, admin):
        self.client = client
        self.admin_id = admin.id
        self.main = self.warehouse("MAIN")
        self.second = self.warehouse("SECOND")
        token, self.token = ApiToken.create_token(user_id=admin.id, name="Turnover", scopes="read:inventory")
        db.session.add(token)
        db.session.commit()
        with client.session_transaction() as sess:
            sess["_user_id"] = str(admin.id)

    def warehouse(self, code):
        row = Warehouse(name=code.title(), code=code, created_by=self.admin_id)
        db.session.add(row)
        db.session.commit()
        return row.id

    def item(self, sku="ITEM"):
        row = StockItem(sku=sku, name=f"Name of {sku}", created_by=self.admin_id)
        db.session.add(row)
        db.session.commit()
        return row.id

    def move(self, item, kind, quantity, when, warehouse=None):
        movement, _ = StockMovement.record_movement(kind, item, warehouse or self.main, quantity, self.admin_id)
        movement.moved_at = when
        db.session.commit()

    def page(self, start=START, end=END):
        """{sku: (sold, average stock, rate, status)} as shown on the page."""
        response = self.client.get(f"/inventory/reports/turnover?date_from={start}&date_to={end}")
        assert response.status_code == 200
        rows = {}
        for row in re.findall(r"<tr>(.*?)</tr>", response.get_data(as_text=True), re.S):
            cells = [re.sub(r"<[^>]+>", "", cell).strip() for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            if len(cells) == 6:
                rows[cells[1]] = tuple(cells[2:])
        return rows

    def api(self, start=START, end=END, **params):
        """{sku: (sold, average stock, rate, days on hand)}, rounded to two places."""
        response = self.client.get(
            "/api/v1/inventory/reports/turnover",
            query_string={"start_date": start, "end_date": end, **params},
            headers={"Authorization": f"Bearer {self.token}"},
        )
        assert response.status_code == 200
        keys = ("quantity_sold", "avg_stock", "turnover_rate", "days_on_hand")
        return {row["sku"]: tuple(round(row[key], 2) for key in keys) for row in response.get_json()["items"]}


@pytest.fixture
def stock(client, admin_user):
    return Stock(client, admin_user)


def test_nearly_sold_out_item(stock):
    """100 at the start, 90 sold, 10 left: average 55, 90 / 55 = 1.64, 365 / 1.6364 = 223.06 days."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -90, DURING)

    assert stock.page() == {"ITEM": ("90.00", "55.00", "1.64", "Slow Moving")}
    assert stock.api() == {"ITEM": (90, 55, 1.64, 223.06)}


def test_sold_out_item(stock):
    """100 at the start, all sold: average 50, 100 / 50 = 2, 365 / 2 = 182.5 days."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -100, DURING)

    assert stock.page() == {"ITEM": ("100.00", "50.00", "2.00", "Normal")}
    assert stock.api() == {"ITEM": (100, 50, 2, 182.5)}


def test_stock_of_all_warehouses_is_added_up(stock):
    """30 + 30 at the start, 20 sold from one: 60 and 40, average 50, 20 / 50 = 0.4, 365 / 0.4 = 912.5 days."""
    item = stock.item()
    stock.move(item, "purchase", 30, BEFORE)
    stock.move(item, "purchase", 30, BEFORE, stock.second)
    stock.move(item, "sale", -20, DURING)

    assert stock.page() == {"ITEM": ("20.00", "50.00", "0.40", "Very Slow")}
    assert stock.api() == {"ITEM": (20, 50, 0.4, 912.5)}


@pytest.mark.parametrize("kind, quantity", [("sale", -10), ("purchase", 500)])
def test_movements_after_the_period_change_nothing(stock, kind, quantity):
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -90, DURING)
    stock.move(item, kind, quantity, AFTER)

    assert stock.page() == {"ITEM": ("90.00", "55.00", "1.64", "Slow Moving")}
    assert stock.api() == {"ITEM": (90, 55, 1.64, 223.06)}


def test_purchase_within_the_period(stock):
    """100 at the start, 50 bought, 80 sold, 70 left: average 85, 80 / 85 = 0.94, 365 / 0.9412 = 387.81 days."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "purchase", 50, DURING)
    stock.move(item, "sale", -80, DURING)

    assert stock.page() == {"ITEM": ("80.00", "85.00", "0.94", "Very Slow")}
    assert stock.api() == {"ITEM": (80, 85, 0.94, 387.81)}


@pytest.mark.parametrize("when", [DURING, AFTER])
def test_transfer_between_warehouses_changes_nothing(stock, when):
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -50, DURING)
    stock.move(item, "transfer", -40, when)
    stock.move(item, "transfer", 40, when, stock.second)

    # 100 and 50: average 75, 50 / 75 = 0.67
    assert stock.page() == {"ITEM": ("50.00", "75.00", "0.67", "Very Slow")}
    assert stock.api()["ITEM"][:3] == (50, 75, 0.67)


def test_devaluation_and_reservation_change_nothing(stock):
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -50, DURING)
    movement, _ = StockMovement.record_devaluation(item, stock.main, 20, stock.admin_id, new_unit_cost=1)
    movement.moved_at = DURING
    StockReservation.create_reservation(item, stock.main, 30, "quote", 1, stock.admin_id)
    db.session.commit()

    assert stock.page() == {"ITEM": ("50.00", "75.00", "0.67", "Very Slow")}
    assert stock.api()["ITEM"][:3] == (50, 75, 0.67)


def test_sales_at_both_ends_belong_to_the_period(stock):
    """10 sold in the first second, 20 in the last: 100 and 70, average 85, 30 / 85 = 0.35."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -10, datetime(2025, 1, 1, 0, 0, 0))
    stock.move(item, "sale", -20, datetime(2026, 1, 1, 23, 59, 59))

    assert stock.page() == {"ITEM": ("30.00", "85.00", "0.35", "Very Slow")}
    assert stock.api()["ITEM"][:3] == (30, 85, 0.35)


def test_api_counts_usage_and_the_page_only_sales(stock):
    """As before. Both see the same stock: 100 at the start, 40 at the end, average 70."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -35, DURING)
    stock.move(item, "usage", -25, DURING)

    assert stock.page() == {"ITEM": ("35.00", "70.00", "0.50", "Very Slow")}
    assert stock.api()["ITEM"][:3] == (60, 70, 0.86)


def test_stock_without_a_first_movement_counts_as_always_there(stock):
    """40 on hand with no movement behind it, 10 sold: 40 and 30, average 35, 10 / 35 = 0.29."""
    item = stock.item()
    db.session.add(WarehouseStock(stock.main, item, 40))
    stock.move(item, "sale", -10, DURING)

    assert stock.page() == {"ITEM": ("10.00", "35.00", "0.29", "Very Slow")}
    assert stock.api()["ITEM"][:3] == (10, 35, 0.29)


def test_item_first_stocked_within_the_period(stock):
    """Nothing at the start. With 40 left the average is 20; sold out again, it is 0 and there is no rate."""
    left, gone = stock.item("LEFT"), stock.item("GONE")
    for item, sold in ((left, -60), (gone, -100)):
        stock.move(item, "purchase", 100, DURING)
        stock.move(item, "sale", sold, DURING)

    assert stock.page() == {
        "LEFT": ("60.00", "20.00", "3.00", "Normal"),
        "GONE": ("100.00", "0.00", "0.00", "Very Slow"),
    }
    assert stock.api() == {"LEFT": (60, 20, 3, 121.67), "GONE": (100, 0, 0, 0)}


def test_oversold_item(stock):
    """5 on hand, 8 sold: on-hand stock stops at 0 but the sale stays 8, so the start reads 8 and the average 4."""
    item = stock.item()
    stock.move(item, "purchase", 5, BEFORE)
    with pytest.raises(ValueError):
        StockMovement.record_movement("sale", item, stock.main, -8, stock.admin_id)
    # Invoices catch this error and are saved, so the movement stays.
    StockMovement.query.filter_by(movement_type="sale").one().moved_at = DURING
    db.session.commit()

    assert stock.page() == {"ITEM": ("8.00", "4.00", "2.00", "Normal")}
    assert stock.api() == {"ITEM": (8, 4, 2, 182.5)}


@pytest.mark.parametrize("trackable", [True, False])
def test_item_sold_without_ever_being_booked_in(stock, trackable):
    """8 sold from an empty shelf: on hand stays 0, so the start reads 8, the average 4 and the rate 2."""
    item = stock.item()
    db.session.get(StockItem, item).is_trackable = trackable
    stock.move(item, "sale", -8, DURING)

    assert stock.page() == {"ITEM": ("8.00", "4.00", "2.00", "Normal")}
    assert stock.api() == {"ITEM": (8, 4, 2, 182.5)}


def test_stock_is_never_below_zero(stock):
    """10 on hand now, but 49 net came in: the start would be -39. It counts as 0, so the average is 5."""
    item = stock.item()
    db.session.add(WarehouseStock(stock.main, item, 10))
    for kind, quantity in (("purchase", 50), ("sale", -1)):
        movement = StockMovement(kind, item, stock.main, quantity, stock.admin_id)
        movement.moved_at = DURING
        db.session.add(movement)
    db.session.commit()

    assert stock.page() == {"ITEM": ("1.00", "5.00", "0.20", "Very Slow")}
    assert stock.api()["ITEM"][:3] == (1, 5, 0.2)


def test_end_date_in_the_future_uses_the_stock_of_today(stock):
    """The average stays 55. Only the number of days grows with the period, as before."""
    item = stock.item()
    now = datetime.utcnow()
    stock.move(item, "purchase", 100, now - timedelta(days=200))
    stock.move(item, "sale", -90, now - timedelta(days=50))
    start, end = (now - timedelta(days=100)).date(), (now + timedelta(days=100)).date()

    assert stock.page(start, end)["ITEM"][:2] == ("90.00", "55.00")
    assert stock.api(start, end)["ITEM"][:3] == (90, 55, 1.64)


def test_inactive_item_stays_in_the_report(stock):
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -100, DURING)
    db.session.get(StockItem, item).is_active = False
    db.session.commit()

    assert stock.page()["ITEM"] == ("100.00", "50.00", "2.00", "Normal")
    assert stock.api()["ITEM"] == (100, 50, 2, 182.5)


def test_items_are_kept_apart(stock):
    first, second = stock.item("FIRST"), stock.item("SECOND")
    stock.move(first, "purchase", 100, BEFORE)
    stock.move(first, "sale", -100, DURING)
    stock.move(second, "purchase", 10, BEFORE)
    stock.move(second, "sale", -5, DURING)

    # SECOND: 10 and 5, average 7.5, 5 / 7.5 = 0.67, 365 / 0.6667 = 547.5
    assert stock.page() == {
        "FIRST": ("100.00", "50.00", "2.00", "Normal"),
        "SECOND": ("5.00", "7.50", "0.67", "Very Slow"),
    }
    assert stock.api() == {"FIRST": (100, 50, 2, 182.5), "SECOND": (5, 7.5, 0.67, 547.5)}
    assert stock.api(item_id=second) == {"SECOND": (5, 7.5, 0.67, 547.5)}


def test_page_scales_a_shorter_period_to_a_year_and_the_api_does_not(stock):
    """73 days, a fifth of a year: 100 and 90, average 95, 10 / 95 = 0.105, times 5 = 0.53 on the page."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -10, datetime(2025, 2, 1, 9))

    assert stock.page(START, "2025-03-15") == {"ITEM": ("10.00", "95.00", "0.53", "Very Slow")}
    assert stock.api(START, "2025-03-15") == {"ITEM": (10, 95, 0.11, 693.5)}


def test_no_sales_in_the_period(stock):
    stock.move(stock.item(), "purchase", 100, BEFORE)

    assert stock.page() == {}
    assert stock.api() == {}


@pytest.mark.parametrize("report", ["page", "api"])
def test_number_of_queries_does_not_grow_with_the_items(stock, report):
    def count():
        db.session.expire_all()
        statements = []

        def record(conn, cursor, statement, *args):
            if "stock_" in statement or "warehouse" in statement:
                statements.append(statement)

        event.listen(db.engine, "before_cursor_execute", record)
        try:
            rows = getattr(stock, report)()
        finally:
            event.remove(db.engine, "before_cursor_execute", record)
        return len(rows), len(statements)

    def add(number):
        item = stock.item(f"ITEM-{number}")
        stock.move(item, "purchase", 100, BEFORE)
        stock.move(item, "sale", -10, DURING)

    add(0)
    count()  # the first request also loads what later ones find in memory
    one = count()
    for number in range(1, 8):
        add(number)
    eight = count()

    assert (one[0], eight[0]) == (1, 8)
    assert one[1] == eight[1]
