"""API v1 inventory warehouse CRUD and reservation list/cancel."""

import pytest

pytestmark = [pytest.mark.api, pytest.mark.integration]

from decimal import Decimal

from app import db
from app.models import ApiToken, StockItem, StockReservation, Warehouse, WarehouseStock
from tests.conftest import grant_permissions


@pytest.fixture
def api_token(db_session, test_user):
    grant_permissions(
        test_user,
        "view_inventory",
        "view_stock_levels",
        "manage_warehouses",
        "manage_stock_reservations",
    )
    token, plain_token = ApiToken.create_token(
        user_id=test_user.id,
        name="Inventory Warehouse Reservation Token",
        description="API tests",
        scopes="read:inventory,write:inventory",
    )
    db.session.add(token)
    db.session.commit()
    return plain_token


def _auth_headers(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


class TestWarehouseAPI:
    def test_create_get_update_deactivate_warehouse(self, client, api_token):
        create = client.post(
            "/api/v1/inventory/warehouses",
            headers=_auth_headers(api_token),
            json={"code": "WH-API-1", "name": "API Warehouse"},
        )
        assert create.status_code == 201
        warehouse = create.get_json()["warehouse"]
        wid = warehouse["id"]
        assert warehouse["code"] == "WH-API-1"

        get_resp = client.get(f"/api/v1/inventory/warehouses/{wid}", headers=_auth_headers(api_token))
        assert get_resp.status_code == 200
        assert get_resp.get_json()["warehouse"]["name"] == "API Warehouse"

        update = client.patch(
            f"/api/v1/inventory/warehouses/{wid}",
            headers=_auth_headers(api_token),
            json={"name": "API Warehouse Updated"},
        )
        assert update.status_code == 200
        assert update.get_json()["warehouse"]["name"] == "API Warehouse Updated"

        delete = client.delete(f"/api/v1/inventory/warehouses/{wid}", headers=_auth_headers(api_token))
        assert delete.status_code == 200
        assert delete.get_json()["warehouse"]["is_active"] is False


class TestReservationsAPI:
    def test_list_and_cancel_reservation(self, client, api_token, test_user):
        wh = Warehouse(name="Res WH", code="WH-RES", created_by=test_user.id)
        item = StockItem(
            sku="RES-001",
            name="Reserved Item",
            created_by=test_user.id,
            is_trackable=True,
            default_cost=Decimal("1.00"),
        )
        db.session.add_all([wh, item])
        db.session.flush()
        stock = WarehouseStock(warehouse_id=wh.id, stock_item_id=item.id, quantity_on_hand=Decimal("10"))
        db.session.add(stock)
        db.session.flush()
        reservation, _ = StockReservation.create_reservation(
            stock_item_id=item.id,
            warehouse_id=wh.id,
            quantity=Decimal("2"),
            reservation_type="quote",
            reservation_id=999001,
            reserved_by=test_user.id,
            expires_in_days=7,
        )
        db.session.commit()

        listed = client.get("/api/v1/inventory/reservations?status=reserved", headers=_auth_headers(api_token))
        assert listed.status_code == 200
        items = listed.get_json()["items"]
        assert any(r["id"] == reservation.id for r in items)

        cancelled = client.post(
            f"/api/v1/inventory/reservations/{reservation.id}/cancel",
            headers=_auth_headers(api_token),
        )
        assert cancelled.status_code == 200
        assert cancelled.get_json()["reservation"]["status"] == "cancelled"
