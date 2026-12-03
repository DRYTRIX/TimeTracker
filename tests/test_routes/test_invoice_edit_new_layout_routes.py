"""Editing an invoice in the new layout only.

/invoices/<id>/edit opens the draft page of a draft and a short page for an invoice that is no longer
a draft; goods, a line's stock item and old costs are edited on the draft page; the old edit form,
the old create form and Generate from Time are gone.
"""

import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from factories import InvoiceFactory, ProjectFactory

from app import db
from app.models import (
    ApiToken,
    ExtraGood,
    Invoice,
    InvoiceItem,
    Payment,
    ProjectCost,
    Settings,
    StockItem,
    StockMovement,
    StockReservation,
    Warehouse,
    WarehouseStock,
)
from app.services.invoice_correction_service import InvoiceCorrectionService
from app.services.invoice_time_service import InvoiceTimeService

pytestmark = [pytest.mark.routes, pytest.mark.invoices]

JSON = {"Accept": "application/json", "X-Requested-With": "XMLHttpRequest"}


def _login(client, user):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
        sess["_fresh"] = True


def _flashes(client):
    with client.session_transaction() as sess:
        return sess.get("_flashes", [])


def _reload(model, obj_id):
    db.session.expire_all()
    return db.session.get(model, obj_id)


@pytest.fixture
def draft(app, user, project, test_client):
    inv = InvoiceFactory(
        invoice_number="INV-EDIT-1",
        project_id=project.id,
        client_id=test_client.id,
        client_name=test_client.name,
        due_date=date.today() + timedelta(days=30),
        created_by=user.id,
        tax_rate=Decimal("0"),
        notes="Old notes",
        terms="Old terms",
    )
    inv.status = "draft"
    inv.currency_code = "EUR"
    db.session.commit()
    InvoiceTimeService().add_manual_line(inv, "Support retainer", "1", "150")
    db.session.commit()
    return inv


def _good(project, user, name, currency="EUR", price="75", **kw):
    good = ExtraGood(
        name=name,
        unit_price=Decimal(price),
        quantity=1,
        created_by=user.id,
        project_id=project.id if project is not None else None,
        currency_code=currency,
        **kw,
    )
    db.session.add(good)
    db.session.commit()
    return good


def _issue(client, inv, status="issued"):
    resp = client.post(f"/invoices/{inv.id}/status", data={"new_status": status})
    assert resp.status_code == 200, resp.get_data(as_text=True)
    assert resp.get_json()["success"] is True, resp.get_json()
    return _reload(Invoice, inv.id)


# --- /edit: the draft page, or what an issued invoice can still change -------------------------------


def test_edit_of_a_draft_is_its_draft_page(client, user, draft):
    _login(client, user)
    edit = client.get(f"/invoices/{draft.id}/edit")
    page = client.get(f"/invoices/{draft.id}")
    assert edit.status_code == page.status_code == 200
    edit_html, page_html = edit.get_data(as_text=True), page.get_data(as_text=True)
    for marker in ('id="invoiceDraft"', 'id="draftHeader"', "Support retainer", 'id="draftMoreActions"'):
        assert marker in edit_html and marker in page_html
    assert "Edit all fields" not in edit_html


@pytest.mark.parametrize("status", ["issued", "sent", "overdue"])
def test_issued_invoice_edit_changes_only_due_date_notes_and_terms(client, user, draft, status):
    _login(client, user)
    inv = _issue(client, draft)
    if status != "issued":
        inv.status = status
        db.session.commit()
    before = [(i.description, i.quantity, i.unit_price) for i in inv.items]
    total = inv.total_amount

    html = client.get(f"/invoices/{inv.id}/edit").get_data(as_text=True)
    assert 'id="stillEditable"' in html and "Support retainer" in html
    assert 'id="cancelAndReissue"' in html and 'id="creditNoteLink"' in html
    assert f"/invoices/{inv.id}/duplicate" in html and f"/invoices/{inv.id}/export/csv" in html

    new_due = (date.today() + timedelta(days=45)).isoformat()
    resp = client.post(
        f"/invoices/{inv.id}/edit",
        data={
            "due_date": new_due,
            "notes": "Paid by transfer",
            "terms": "Net 14",
            "tax_rate": "99",
            "description[]": ["Changed"],
            "quantity[]": ["9"],
            "unit_price[]": ["1"],
        },
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith(f"/invoices/{inv.id}")
    inv = _reload(Invoice, inv.id)
    assert (inv.due_date.isoformat(), inv.notes, inv.terms) == (new_due, "Paid by transfer", "Net 14")
    assert [(i.description, i.quantity, i.unit_price) for i in inv.items] == before
    assert inv.total_amount == total


def test_issued_invoice_with_a_payment_has_no_cancel_and_reissue(client, user, draft):
    _login(client, user)
    inv = _issue(client, draft)
    db.session.add(Payment(invoice_id=inv.id, amount=Decimal("10"), payment_date=date.today(), received_by=user.id))
    db.session.commit()
    html = client.get(f"/invoices/{inv.id}/edit").get_data(as_text=True)
    assert 'id="stillEditable"' in html
    assert 'id="cancelAndReissue"' not in html
    assert 'id="creditNoteLink"' in html


@pytest.mark.parametrize("status", ["paid", "cancelled"])
def test_paid_and_cancelled_invoices_open_without_cancel_and_reissue(client, user, draft, status):
    _login(client, user)
    inv = _issue(client, draft)
    if status == "paid":
        inv = _issue(client, _issue(client, inv, "sent"), "paid")
    else:
        InvoiceCorrectionService().cancel(inv, "Not needed", user.id)
        db.session.commit()
    resp = client.get(f"/invoices/{inv.id}/edit")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'id="stillEditable"' in html
    assert 'id="cancelAndReissue"' not in html and 'id="reissueLink"' not in html
    # A credit note, as the invoice page offers it
    full = client.get(f"/invoices/{inv.id}").get_data(as_text=True)
    assert ('id="creditNoteModal"' in full) is ('id="creditNoteLink"' in html)


def test_duplicate_and_export_csv_work_from_the_issued_page(client, user, draft):
    _login(client, user)
    inv = _issue(client, draft)
    resp = client.get(f"/invoices/{inv.id}/export/csv")
    assert resp.status_code == 200
    assert "Support retainer" in resp.get_data(as_text=True)
    resp = client.get(f"/invoices/{inv.id}/duplicate")
    assert resp.status_code == 302
    copy = Invoice.query.order_by(Invoice.id.desc()).first()
    assert copy.id != inv.id and copy.status == "draft"
    assert resp.headers["Location"].endswith(f"/invoices/{copy.id}")


def test_correct_parameter_opens_the_window_on_the_invoice_page(client, user, draft):
    _login(client, user)
    inv = _issue(client, draft)
    html = client.get(f"/invoices/{inv.id}?correct=reissue").get_data(as_text=True)
    assert 'id="cancelReissueModal"' in html and 'id="creditNoteModal"' in html
    assert "get('correct')" in html
    assert "reissue: 'cancelReissueModal', credit: 'creditNoteModal'" in html
    edit = client.get(f"/invoices/{inv.id}/edit").get_data(as_text=True)
    assert f"/invoices/{inv.id}?correct=reissue" in edit and f"/invoices/{inv.id}?correct=credit" in edit


def test_full_page_offers_duplicate_and_export_csv(client, user, draft):
    _login(client, user)
    for inv in (draft, _issue(client, draft)):
        html = client.get(f"/invoices/{inv.id}?view=full").get_data(as_text=True)
        assert 'id="duplicate-link"' in html and 'id="export-csv-link"' in html


def test_draft_more_actions_is_a_menu(client, user, draft):
    _login(client, user)
    html = client.get(f"/invoices/{draft.id}").get_data(as_text=True)
    menu = html.split('id="draftMoreActions"', 1)[1].split("</details>", 1)[0]
    assert f"/invoices/{draft.id}?view=full" in menu
    assert 'data-show-panel="addGoods"' in menu
    assert f"/invoices/{draft.id}/duplicate" in menu


# --- Goods on the draft page ---------------------------------------------------------------------


def test_no_goods_section_without_goods(client, user, draft):
    _login(client, user)
    html = client.get(f"/invoices/{draft.id}").get_data(as_text=True)
    assert 'id="draftGoods"' not in html
    assert 'id="addGoods"' in html  # More actions -> Add goods is always there


def test_add_selected_moves_the_projects_good_onto_the_draft(client, user, project, draft):
    _login(client, user)
    kit = _good(project, user, "Edge camera kit", price="450")
    html = client.get(f"/invoices/{draft.id}").get_data(as_text=True)
    assert 'id="draftGoods"' in html and f'data-available-good="{kit.id}"' in html

    resp = client.post(f"/invoices/{draft.id}/goods/add-selected", data={"good_ids[]": [kit.id]}, headers=JSON)
    assert resp.status_code == 200 and resp.get_json()["success"]
    assert _reload(ExtraGood, kit.id).invoice_id == draft.id
    assert _reload(Invoice, draft.id).subtotal == Decimal("600.00")

    # Again: nothing changes
    resp = client.post(f"/invoices/{draft.id}/goods/add-selected", data={"good_ids[]": [kit.id]}, headers=JSON)
    assert resp.get_json()["warnings"]
    assert _reload(Invoice, draft.id).subtotal == Decimal("600.00")
    assert ExtraGood.query.filter_by(invoice_id=draft.id).count() == 1


def test_add_selected_skips_goods_the_draft_may_not_take(client, user, project, test_client, draft):
    _login(client, user)
    other_project = ProjectFactory(name="Not on this invoice", client_id=test_client.id)
    db.session.commit()
    foreign = _good(other_project, user, "Foreign good")
    elsewhere = _good(project, user, "On another invoice")
    other = InvoiceFactory(
        project_id=project.id, client_id=test_client.id, client_name=test_client.name, created_by=user.id
    )
    db.session.commit()
    elsewhere.invoice_id = other.id
    not_billable = _good(project, user, "Not billable", billable=False)
    dollars = _good(project, user, "In dollars", currency="USD")
    db.session.commit()

    html = client.get(f"/invoices/{draft.id}").get_data(as_text=True)
    assert "Foreign good" not in html and "Not billable" not in html
    assert "Other currency: USD" in html

    ids = [foreign.id, elsewhere.id, not_billable.id, dollars.id]
    resp = client.post(f"/invoices/{draft.id}/goods/add-selected", data={"good_ids[]": ids}, headers=JSON)
    assert resp.status_code == 200
    assert resp.get_json()["message"] == "0 goods added."
    db.session.expire_all()
    assert ExtraGood.query.filter_by(invoice_id=draft.id).count() == 0
    assert _reload(ExtraGood, elsewhere.id).invoice_id == other.id


def test_x_on_a_good(client, user, project, draft):
    _login(client, user)
    kit = _good(project, user, "Edge camera kit")
    client.post(f"/invoices/{draft.id}/goods/add-selected", data={"good_ids[]": [kit.id]}, headers=JSON)
    own_id = client.post(
        f"/invoices/{draft.id}/goods", data={"name": "Own", "quantity": "1", "unit_price": "5"}, headers=JSON
    ).get_json()["good_id"]

    resp = client.post(f"/invoices/{draft.id}/goods/{kit.id}/remove", headers=JSON)
    assert resp.get_json()["message"] == "Good taken off the invoice: it is back on its project."
    kit = _reload(ExtraGood, kit.id)
    assert kit is not None and kit.invoice_id is None and kit.project_id == project.id

    resp = client.post(f"/invoices/{draft.id}/goods/{own_id}/remove", headers=JSON)
    assert resp.get_json()["success"]
    assert _reload(ExtraGood, own_id) is None
    assert _reload(Invoice, draft.id).subtotal == Decimal("150.00")


def test_add_goods_makes_a_good_of_the_invoice_in_its_currency(client, user, draft):
    _login(client, user)
    draft.currency_code = "GEL"
    db.session.commit()
    resp = client.post(
        f"/invoices/{draft.id}/goods",
        data={
            "name": "Mounting brackets",
            "quantity": "4",
            "unit_price": "30",
            "category": "material",
            "sku": "BRK-02",
            "description": "Wall brackets",
        },
        headers=JSON,
    )
    assert resp.status_code == 200, resp.get_json()
    good = _reload(ExtraGood, resp.get_json()["good_id"])
    assert (good.invoice_id, good.project_id, good.currency_code) == (draft.id, None, "GEL")
    assert (good.category, good.sku, good.description, good.total_amount) == (
        "material",
        "BRK-02",
        "Wall brackets",
        Decimal("120.00"),
    )
    resp = client.post(f"/invoices/{draft.id}/goods", data={"name": "", "unit_price": "1"}, headers=JSON)
    assert resp.status_code == 400 and resp.get_json()["message"] == "Name is required."


def test_a_goods_field_saves_and_the_total_follows(client, user, project, draft):
    _login(client, user)
    kit = _good(project, user, "Edge camera kit")
    client.post(f"/invoices/{draft.id}/goods/add-selected", data={"good_ids[]": [kit.id]}, headers=JSON)
    resp = client.post(f"/invoices/{draft.id}/goods/{kit.id}", data={"quantity": "2.00", "sku": "CAM-1"}, headers=JSON)
    assert resp.status_code == 200
    assert resp.get_json()["line"]["amount"] == "150.00"
    assert resp.get_json()["totals"]["subtotal"] == "300.00"
    assert _reload(ExtraGood, kit.id).sku == "CAM-1"
    resp = client.post(f"/invoices/{draft.id}/goods/{kit.id}", data={"category": "food"}, headers=JSON)
    assert resp.status_code == 400


def test_goods_routes_refuse_an_invoice_that_is_not_a_draft(client, user, project, draft):
    _login(client, user)
    kit = _good(project, user, "Edge camera kit")
    client.post(f"/invoices/{draft.id}/goods/add-selected", data={"good_ids[]": [kit.id]}, headers=JSON)
    inv = _issue(client, draft)
    other = _good(project, user, "Spare kit")
    for url, data in (
        (f"/invoices/{inv.id}/goods", {"name": "X", "unit_price": "1"}),
        (f"/invoices/{inv.id}/goods/add-selected", {"good_ids[]": [other.id]}),
        (f"/invoices/{inv.id}/goods/{kit.id}", {"quantity": "9"}),
        (f"/invoices/{inv.id}/goods/{kit.id}/remove", {}),
    ):
        resp = client.post(url, data=data, headers=JSON)
        assert resp.status_code == 400 and resp.get_json()["error"] == "invalid_status", url
    assert _reload(ExtraGood, kit.id).invoice_id == inv.id
    assert _reload(ExtraGood, kit.id).quantity == Decimal("1.00")
    assert _reload(ExtraGood, other.id).invoice_id is None


def test_step_one_currency_rewrites_the_invoices_own_goods_only(client, user, project, draft):
    _login(client, user)
    kit = _good(project, user, "Edge camera kit")
    client.post(f"/invoices/{draft.id}/goods/add-selected", data={"good_ids[]": [kit.id]}, headers=JSON)
    own_id = client.post(
        f"/invoices/{draft.id}/goods", data={"name": "Own", "unit_price": "5"}, headers=JSON
    ).get_json()["good_id"]
    resp = client.post(
        f"/invoices/{draft.id}/step-1",
        data={
            "period": "this_month",
            "project_ids": [project.id],
            "hours_layout": "none",
            "due_date": draft.due_date.isoformat(),
            "tax_rate": "0",
            "currency_code": "USD",
        },
    )
    assert resp.status_code == 302, resp.get_data(as_text=True)[:2000]
    assert _reload(ExtraGood, own_id).currency_code == "USD"
    assert _reload(ExtraGood, kit.id).currency_code == "EUR"


# --- A project's good when the invoice lets go of it --------------------------------------------


def _draft_with_goods(client, user, project, draft):
    kit = _good(project, user, "Edge camera kit")
    client.post(f"/invoices/{draft.id}/goods/add-selected", data={"good_ids[]": [kit.id]}, headers=JSON)
    own_id = client.post(
        f"/invoices/{draft.id}/goods", data={"name": "Own", "unit_price": "5"}, headers=JSON
    ).get_json()["good_id"]
    assert _reload(ExtraGood, kit.id).invoice_id == draft.id
    return kit.id, own_id


@pytest.mark.parametrize("path", ["single", "bulk", "service"])
def test_deleting_a_draft_gives_the_projects_good_back(client, user, project, draft, path):
    _login(client, user)
    kit_id, own_id = _draft_with_goods(client, user, project, draft)
    if path == "single":
        resp = client.post(f"/invoices/{draft.id}/delete")
        assert resp.status_code == 302
    elif path == "bulk":
        resp = client.post("/invoices/bulk-delete", data={"invoice_ids[]": [str(draft.id)]})
        assert resp.status_code == 302
    else:
        from app.services import InvoiceService

        result = InvoiceService().delete_invoice(draft.id, user.id)
        assert result["success"], result
    assert _reload(Invoice, draft.id) is None
    kit = _reload(ExtraGood, kit_id)
    assert kit is not None and kit.invoice_id is None and kit.project_id == project.id
    assert _reload(ExtraGood, own_id) is None


def _pdf_rows(invoice_id):
    from app.utils import invoice_pdf_html

    context = invoice_pdf_html.build_context(_reload(Invoice, invoice_id))
    return [(row.description, row.quantity, row.total) for row in context["rows"]], context["total"]


def _project_goods(project, name):
    db.session.expire_all()
    return ExtraGood.query.filter_by(project_id=project.id, name=name).all()


@pytest.mark.parametrize("path", ["cancel", "api_delete"])
def test_cancel_gives_the_good_back_and_the_invoice_keeps_its_rows(client, user, project, draft, path):
    _login(client, user)
    kit_id, own_id = _draft_with_goods(client, user, project, draft)
    inv = _issue(client, draft)
    pdf_before = _pdf_rows(inv.id)

    if path == "cancel":
        InvoiceCorrectionService().cancel(inv, "Client cancelled", user.id)
        db.session.commit()
    else:
        # The API's DELETE cancels the invoice
        token, plain = ApiToken.create_token(user_id=user.id, name="Goods", scopes="read:invoices,write:invoices")
        db.session.add(token)
        db.session.commit()
        resp = client.delete(f"/api/v1/invoices/{inv.id}", headers={"Authorization": f"Bearer {plain}"})
        assert resp.status_code == 200, resp.get_json()
    assert _reload(Invoice, inv.id).status == "cancelled"

    # The cancelled invoice keeps its rows, now without a project, and prints as before
    rows = {(g.id, g.name, g.project_id) for g in ExtraGood.query.filter_by(invoice_id=inv.id)}
    assert rows == {(kit_id, "Edge camera kit", None), (own_id, "Own", None)}
    assert _pdf_rows(inv.id) == pdf_before
    # The project has the good again, on no invoice, for another invoice
    (back,) = _project_goods(project, "Edge camera kit")
    assert back.invoice_id is None and back.id != kit_id
    assert (back.quantity, back.unit_price, back.currency_code) == (Decimal("1.00"), Decimal("75.00"), "EUR")
    html = client.get(f"/projects/{project.id}/goods").get_data(as_text=True)
    assert "Edge camera kit" in html


def test_cancel_and_reissue_moves_the_good_to_the_new_draft(client, user, project, draft):
    _login(client, user)
    kit_id, own_id = _draft_with_goods(client, user, project, draft)
    inv = _issue(client, draft)
    pdf_before = _pdf_rows(inv.id)

    resp = client.post(f"/invoices/{inv.id}/correct", data={"action": "reissue", "reason": "Wrong rate"})
    assert resp.status_code == 302
    db.session.expire_all()
    new = Invoice.query.filter(Invoice.id != inv.id, Invoice.status == "draft").one()

    # The project's good is on the new draft (billed once); the invoice's own good is copied, in order
    (moved,) = _project_goods(project, "Edge camera kit")
    assert moved.invoice_id == new.id
    on_new = [(g.name, g.project_id) for g in ExtraGood.query.filter_by(invoice_id=new.id).order_by(ExtraGood.id)]
    assert on_new == [("Edge camera kit", project.id), ("Own", None)]
    # The cancelled invoice keeps its rows and prints as before
    on_old = {(g.id, g.project_id) for g in ExtraGood.query.filter_by(invoice_id=inv.id)}
    assert on_old == {(kit_id, None), (own_id, None)}
    assert _pdf_rows(inv.id) == pdf_before
    assert _reload(Invoice, new.id).subtotal == _reload(Invoice, inv.id).subtotal


def test_a_good_on_an_issued_invoice_is_not_edited_from_its_project(client, user, project, draft):
    _login(client, user)
    kit_id, _own_id = _draft_with_goods(client, user, project, draft)
    form = {"name": "Renamed", "quantity": "3", "unit_price": "1", "category": "product", "currency_code": "EUR"}
    # On a draft it still changes from the project's page
    client.post(f"/projects/{project.id}/goods/{kit_id}/edit", data=dict(form, name="Renamed on the draft"))
    assert _reload(ExtraGood, kit_id).name == "Renamed on the draft"

    _issue(client, draft)
    resp = client.post(f"/projects/{project.id}/goods/{kit_id}/edit", data=form)
    assert resp.status_code == 302
    assert ("error", "This good is on an issued invoice") in _flashes(client)
    assert _reload(ExtraGood, kit_id).name == "Renamed on the draft"


# --- Stock item and warehouse of a line ----------------------------------------------------------


@pytest.fixture
def stock(app, user):
    item = StockItem(sku="CAM-EDGE-01", name="Edge camera kit", created_by=user.id, default_price=Decimal("450"))
    warehouse = Warehouse(name="Main warehouse", code="WH-1", created_by=user.id)
    db.session.add_all([item, warehouse])
    db.session.commit()
    db.session.add(WarehouseStock(warehouse_id=warehouse.id, stock_item_id=item.id, quantity_on_hand=Decimal("3")))
    db.session.commit()
    return {"item": item, "warehouse": warehouse}


def _stock_line(client, draft, **values):
    line = draft.items.first()
    resp = client.post(f"/invoices/{draft.id}/lines/{line.id}", data=values, headers=JSON)
    assert resp.status_code == 200, resp.get_data(as_text=True)
    return resp.get_json(), _reload(InvoiceItem, line.id)


def test_without_the_inventory_module_a_line_has_no_stock_fields(client, user, draft, stock):
    settings = Settings.get_settings()
    settings.disabled_module_ids = ["inventory"]
    db.session.commit()
    _login(client, user)
    html = client.get(f"/invoices/{draft.id}").get_data(as_text=True)
    assert 'name="stock_item_id"' not in html and 'name="warehouse_id"' not in html


def test_a_stock_item_on_a_line_sets_the_mark_and_price_without_a_reservation(client, user, draft, stock):
    _login(client, user)
    line = draft.items.first()
    line.unit_price = Decimal("0")
    db.session.commit()
    html = client.get(f"/invoices/{draft.id}").get_data(as_text=True)
    assert 'name="stock_item_id"' in html and "CAM-EDGE-01" in html and "WH-1" in html

    data, line = _stock_line(
        client, draft, stock_item_id=str(stock["item"].id), warehouse_id=str(stock["warehouse"].id), unit_price="0.00"
    )
    assert (line.stock_item_id, line.warehouse_id, line.is_stock_item) == (
        stock["item"].id,
        stock["warehouse"].id,
        True,
    )
    assert line.unit_price == Decimal("450.00")
    assert data["line"]["stock_left"] == "3.00 in stock"
    assert data["warnings"] == []
    assert StockReservation.query.count() == 0

    # A price typed in stays when the stock item is picked again
    data, line = _stock_line(client, draft, unit_price="400.00", stock_item_id=str(stock["item"].id))
    assert line.unit_price == Decimal("400.00")


def test_not_enough_in_stock_saves_the_line_and_warns(client, user, draft, stock):
    _login(client, user)
    data, line = _stock_line(
        client, draft, quantity="5", stock_item_id=str(stock["item"].id), warehouse_id=str(stock["warehouse"].id)
    )
    assert line.quantity == Decimal("5.00") and line.is_stock_item
    assert data["warnings"] == ["Only 3.00 left in WH-1"]


def test_clearing_the_stock_item_clears_the_mark(client, user, draft, stock):
    _login(client, user)
    _stock_line(client, draft, stock_item_id=str(stock["item"].id), warehouse_id=str(stock["warehouse"].id))
    data, line = _stock_line(client, draft, stock_item_id="")
    assert (line.stock_item_id, line.warehouse_id, line.is_stock_item) == (None, None, False)
    resp = client.post(f"/invoices/{draft.id}/lines/{line.id}", data={"stock_item_id": "999999"}, headers=JSON)
    assert resp.status_code == 400 and resp.get_json()["message"] == "Stock item is not one of the allowed values."


def test_a_stock_line_goes_down_when_sent_not_when_issued(client, user, draft, stock, monkeypatch):
    monkeypatch.setenv("INVENTORY_REDUCE_ON_INVOICE_SENT", "true")
    _login(client, user)
    _stock_line(
        client, draft, quantity="2", stock_item_id=str(stock["item"].id), warehouse_id=str(stock["warehouse"].id)
    )

    def on_hand():
        db.session.expire_all()
        return WarehouseStock.query.filter_by(stock_item_id=stock["item"].id).one().quantity_on_hand

    inv = _issue(client, draft)
    assert on_hand() == Decimal("3")
    _issue(client, inv, "sent")
    assert on_hand() == Decimal("1")
    assert StockMovement.query.filter_by(reference_type="invoice", reference_id=inv.id).count() == 1


# --- Old costs without a line --------------------------------------------------------------------


@pytest.fixture
def old_costs(app, user, project, draft):
    """Two costs on the draft that a line typed in bills, without a link (made before cost lines)."""
    hosting = InvoiceTimeService().add_manual_line(draft, "Cloud hosting, November", "1", "84")
    db.session.commit()

    def cost(description, amount):
        made = ProjectCost(
            project_id=project.id,
            user_id=user.id,
            description=description,
            category="services",
            amount=Decimal(amount),
            cost_date=date.today(),
            billable=True,
        )
        db.session.add(made)
        db.session.flush()
        made.mark_as_invoiced(draft.id)
        db.session.commit()
        return made

    return {"line": hosting, "hetzner": cost("Hetzner", "62"), "backups": cost("Backups", "22")}


def test_link_makes_the_line_a_cost_line_with_its_amount_and_text(client, user, draft, old_costs):
    _login(client, user)
    line, hetzner, backups = old_costs["line"], old_costs["hetzner"], old_costs["backups"]
    html = client.get(f"/invoices/{draft.id}").get_data(as_text=True)
    assert 'id="oldCosts"' in html and f'name="line_for_{hetzner.id}"' in html
    # Hours lines never bill a cost
    hours = InvoiceTimeService().add_manual_line(draft, "Hours", "1", "40", hours=True)
    db.session.commit()
    html = client.get(f"/invoices/{draft.id}").get_data(as_text=True)
    select = html.split(f'name="line_for_{hetzner.id}"', 1)[1].split("</select>", 1)[0]
    assert f'value="{line.id}"' in select and f'value="{hours.id}"' not in select

    resp = client.post(
        f"/invoices/{draft.id}/costs/link",
        data={f"line_for_{hetzner.id}": line.id, f"line_for_{backups.id}": line.id},
        headers=JSON,
    )
    assert resp.status_code == 200, resp.get_json()
    line = _reload(InvoiceItem, line.id)
    assert (line.kind, line.price_edited, line.description_edited) == ("cost", True, True)
    assert (line.description, line.total_amount) == ("Cloud hosting, November", Decimal("84.00"))
    assert _reload(ProjectCost, hetzner.id).invoice_item_id == line.id

    html = client.get(f"/invoices/{draft.id}").get_data(as_text=True)
    assert 'id="oldCosts"' not in html
    assert f"/invoices/{draft.id}/costs/{hetzner.id}/remove" in html.split('id="costs"', 1)[1]

    # Taking a linked cost off lowers the line by its amount
    resp = client.post(f"/invoices/{draft.id}/costs/{backups.id}/remove", headers=JSON)
    assert resp.status_code == 200
    assert _reload(InvoiceItem, line.id).total_amount == Decimal("62.00")


def test_remove_from_invoice_leaves_the_lines_as_they_are(client, user, draft, old_costs):
    _login(client, user)
    before = _reload(Invoice, draft.id).subtotal
    resp = client.post(f"/invoices/{draft.id}/costs/{old_costs['hetzner'].id}/remove", headers=JSON)
    assert resp.status_code == 200
    cost = _reload(ProjectCost, old_costs["hetzner"].id)
    assert (cost.invoice_id, cost.invoiced) == (None, False)
    assert _reload(InvoiceItem, old_costs["line"].id).total_amount == Decimal("84.00")
    assert _reload(Invoice, draft.id).subtotal == before


def test_link_refuses_an_hours_line_and_a_cost_of_another_invoice(client, user, project, draft, old_costs):
    _login(client, user)
    hours = InvoiceTimeService().add_manual_line(draft, "Hours", "1", "40", hours=True)
    db.session.commit()
    resp = client.post(
        f"/invoices/{draft.id}/costs/link", data={f"line_for_{old_costs['hetzner'].id}": hours.id}, headers=JSON
    )
    assert resp.status_code == 400 and resp.get_json()["message"] == "Billed by is not one of the allowed values."
    stray = ProjectCost(
        project_id=project.id,
        user_id=user.id,
        description="Unbilled",
        category="services",
        amount=Decimal("5"),
        cost_date=date.today(),
    )
    db.session.add(stray)
    db.session.commit()
    resp = client.post(
        f"/invoices/{draft.id}/costs/link", data={f"line_for_{stray.id}": old_costs["line"].id}, headers=JSON
    )
    assert resp.status_code == 400
    assert _reload(ProjectCost, stray.id).invoice_item_id is None


# --- Redirects of the old pages ------------------------------------------------------------------


def test_old_create_form_post_goes_to_step_one(client, user, project, test_client):
    _login(client, user)
    before = Invoice.query.count()
    resp = client.post(
        "/invoices/create",
        data={"client_id": test_client.id, "project_id": project.id, "client_name": "X", "due_date": "2030-01-01"},
    )
    assert resp.status_code == 302
    location = resp.headers["Location"]
    assert "/invoices/new?" in location
    assert f"client_id={test_client.id}" in location and f"project_id={project.id}" in location
    assert ("info", "Invoices are created in two steps") in _flashes(client)
    assert Invoice.query.count() == before


@pytest.mark.parametrize("method", ["get", "post"])
def test_generate_from_time_goes_to_the_draft_page(client, user, draft, method):
    _login(client, user)
    resp = getattr(client, method)(f"/invoices/{draft.id}/generate-from-time")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith(f"/invoices/{draft.id}")
    assert ("info", "Add hours, costs and goods on the draft page") in _flashes(client)
    resp = client.post(f"/invoices/{draft.id}/hours-layout-preview", json={"time_entry_ids": []})
    assert resp.status_code == 302 and resp.headers["Location"].endswith(f"/invoices/{draft.id}")


def test_duplicate_opens_the_copys_draft_page(client, user, draft):
    _login(client, user)
    resp = client.get(f"/invoices/{draft.id}/duplicate")
    copy = Invoice.query.order_by(Invoice.id.desc()).first()
    assert copy.id != draft.id
    assert resp.headers["Location"].endswith(f"/invoices/{copy.id}")
    assert 'id="invoiceDraft"' in client.get(resp.headers["Location"]).get_data(as_text=True)


def test_deleting_an_issued_invoice_is_refused_on_its_page(client, user, draft):
    _login(client, user)
    inv = _issue(client, draft)
    resp = client.post(f"/invoices/{inv.id}/delete")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith(f"/invoices/{inv.id}")
    assert ("error", "Only draft invoices can be deleted.") in _flashes(client)
    assert _reload(Invoice, inv.id) is not None


@pytest.mark.parametrize("status", ["draft", "sent"])
def test_an_invoice_made_by_a_recurring_invoice_opens_by_edit(client, user, recurring_invoice, status):
    from app.services.recurring_invoice_service import RecurringInvoiceService

    _login(client, user)
    recurring_invoice.next_run_date = date.today()
    db.session.commit()
    inv = RecurringInvoiceService().generate_invoice(recurring_invoice)
    assert inv is not None
    inv.status = status
    db.session.commit()
    resp = client.get(f"/invoices/{inv.id}/edit")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert ('id="invoiceDraft"' in html) is (status == "draft")
    assert ('id="stillEditable"' in html) is (status != "draft")


def test_nothing_of_the_old_pages_is_left_in_the_app():
    root = Path(__file__).resolve().parents[2] / "app"
    # The old templates by name (not recurring_invoices/edit.html), the old buttons and the preview route
    needles = re.compile(
        r"generate_from_time\.html|(?<![a-z_])invoices/create\.html|(?<![a-z_])invoices/edit\.html"
        r"|editAllFields|in all fields|hours_layout_preview"
    )
    found = []
    for path in root.rglob("*"):
        if path.suffix not in (".py", ".html", ".js") or "dist" in path.parts or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        found += [f"{path.relative_to(root)}: {match}" for match in needles.findall(text)]
    assert found == []
