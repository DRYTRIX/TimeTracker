"""Inventory turnover: average stock weights each stock level by how long it lasted in the period.

Unless a test says otherwise, the period is 2025-01-01 to 2026-01-01. The last day counts in full, so stock is
averaged over 366 days (less the last second) and DURING is exactly the middle. Both reports count 365 days between the two dates, so the
page's scaling to a year (365 / days) is 1.
Expected values are worked out by hand.
"""

import re
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event

from app import db
from app.models import ApiToken, StockItem, StockMovement, StockReservation, Warehouse, WarehouseStock
from app.services.inventory_report_service import InventoryReportService

pytestmark = [pytest.mark.integration, pytest.mark.routes]

START, END = "2025-01-01", "2026-01-01"
BEFORE = datetime(2024, 12, 1, 9)
DURING = datetime(2025, 7, 2, 23, 59, 59, 500000)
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
    """100 for half the time, then 10: average 55, 90 / 55 = 1.64, 365 / 1.6364 = 223.06 days."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -90, DURING)

    assert stock.page() == {"ITEM": ("90.00", "55.00", "1.64", "Slow Moving")}
    assert stock.api() == {"ITEM": (90, 55, 1.64, 223.06)}


def test_sold_out_item(stock):
    """100 for half the time, then 0: average 50, 100 / 50 = 2, 365 / 2 = 182.5 days."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -100, DURING)

    assert stock.page() == {"ITEM": ("100.00", "50.00", "2.00", "Normal")}
    assert stock.api() == {"ITEM": (100, 50, 2, 182.5)}


def test_stock_of_all_warehouses_is_added_up(stock):
    """30 + 30 at the start, 20 sold from one half-way: average 50, 20 / 50 = 0.4, 365 / 0.4 = 912.5 days."""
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
    """100 at the start, 50 bought and 80 sold at the same moment, 70 left: average 85, 80 / 85 = 0.94, 365 / 0.9412 = 387.81 days."""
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
    """10 sold in the first second, 20 in the last: 90 all the time, 30 / 90 = 0.33."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -10, datetime(2025, 1, 1, 0, 0, 0))
    stock.move(item, "sale", -20, datetime(2026, 1, 1, 23, 59, 59))

    assert stock.page() == {"ITEM": ("30.00", "90.00", "0.33", "Very Slow")}
    assert stock.api()["ITEM"][:3] == (30, 90, 0.33)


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


def test_item_sold_quarter_by_quarter(stock):
    """2025: 100 for 89 days, 75 for 91, 50 for 92, 25 for 92, 0 for 1: 22625 / 365 = 61.99.

    100 / 61.986 = 1.6133. The page counts 364 days: 1.6133 x 365 / 364 = 1.62. API: 364 / 1.6133 = 225.63 days.
    """
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    for month, day in ((3, 31), (6, 30), (9, 30), (12, 31)):
        stock.move(item, "sale", -25, datetime(2025, month, day))

    assert stock.page(START, "2025-12-31") == {"ITEM": ("100.00", "61.99", "1.62", "Slow Moving")}
    assert stock.api(START, "2025-12-31") == {"ITEM": (100, 61.99, 1.61, 225.63)}


def test_item_first_stocked_and_sold_out_within_the_period(stock):
    """2025: 0 for 59 days, 100 from 1 March for 122, 50 from 1 July for 153, 0 for 31: 19850 / 365 = 54.38.

    100 / 54.384 = 1.8388. Page: 1.8388 x 365 / 364 = 1.84. API: 364 / 1.8388 = 197.96 days.
    """
    item = stock.item()
    stock.move(item, "purchase", 100, datetime(2025, 3, 1))
    stock.move(item, "sale", -50, datetime(2025, 7, 1))
    stock.move(item, "sale", -50, datetime(2025, 12, 1))

    assert stock.page(START, "2025-12-31") == {"ITEM": ("100.00", "54.38", "1.84", "Slow Moving")}
    assert stock.api(START, "2025-12-31") == {"ITEM": (100, 54.38, 1.84, 197.96)}


def test_restocked_item(stock):
    """In sixths of 366 days: 100 for one, 40 for two, 140 for two, 60 for one: 520 / 6 = 86.67.

    140 / 86.667 = 1.615, 365 / 1.6154 = 225.95 days.
    """
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -60, datetime(2025, 3, 3))
    stock.move(item, "purchase", 100, datetime(2025, 7, 3))
    stock.move(item, "sale", -80, datetime(2025, 11, 2))

    assert stock.page() == {"ITEM": ("140.00", "86.67", "1.62", "Slow Moving")}
    assert stock.api() == {"ITEM": (140, 86.67, 1.62, 225.95)}


def test_item_sold_a_day_after_it_came_in(stock):
    """100 for one day of 366: average 0.27, 100 / 0.2732 = 366, 365 / 366 = 1 day on hand."""
    item = stock.item()
    stock.move(item, "purchase", 100, DURING)
    stock.move(item, "sale", -100, DURING + timedelta(days=1))

    assert stock.page() == {"ITEM": ("100.00", "0.27", "366.00", "Fast Moving")}
    assert stock.api() == {"ITEM": (100, 0.27, 366, 1)}


def test_item_booked_in_and_out_at_the_same_moment(stock):
    """It was never in stock for any time, so there is no rate. With 40 left, 0 and 40: average 20."""
    left, gone = stock.item("LEFT"), stock.item("GONE")
    for item, sold in ((left, -60), (gone, -100)):
        stock.move(item, "purchase", 100, DURING)
        stock.move(item, "sale", sold, DURING)

    assert stock.page() == {
        "LEFT": ("60.00", "20.00", "3.00", "Normal"),
        "GONE": ("100.00", "0.00", "0.00", "Very Slow"),
    }
    assert stock.api() == {"LEFT": (60, 20, 3, 121.67), "GONE": (100, 0, 0, 0)}


def test_period_of_no_length_gives_the_stock_at_that_time(stock):
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -30, DURING)

    assert InventoryReportService().get_average_stock([item], DURING, DURING) == {item: 70}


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
    """10 on hand now, but 49 net came in: the start would be -39. It counts as 0, then 10: average 5."""
    item = stock.item()
    db.session.add(WarehouseStock(stock.main, item, 10))
    for kind, quantity in (("purchase", 50), ("sale", -1)):
        movement = StockMovement(kind, item, stock.main, quantity, stock.admin_id)
        movement.moved_at = DURING
        db.session.add(movement)
    db.session.commit()

    assert stock.page() == {"ITEM": ("1.00", "5.00", "0.20", "Very Slow")}
    assert stock.api()["ITEM"][:3] == (1, 5, 0.2)


def test_end_date_in_the_future_counts_only_the_time_until_now(stock):
    """100 for half the time until now, then 10: 55. Only the number of days grows with the period, as before."""
    item = stock.item()
    now = datetime.utcnow()
    start = datetime(now.year, now.month, now.day) - timedelta(days=100)
    stock.move(item, "purchase", 100, start - timedelta(days=100))
    stock.move(item, "sale", -90, start + (now - start) / 2)
    end = now + timedelta(days=100)

    assert stock.page(start.date(), end.date())["ITEM"][:2] == ("90.00", "55.00")
    assert stock.api(start.date(), end.date())["ITEM"][:3] == (90, 55, 1.64)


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
    """73 days, a fifth of a year: 100, then 90 from the middle, average 95, 10 / 95 = 0.105, times 5 = 0.53 on the page."""
    item = stock.item()
    stock.move(item, "purchase", 100, BEFORE)
    stock.move(item, "sale", -10, datetime(2025, 2, 7))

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
