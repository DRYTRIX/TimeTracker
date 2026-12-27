"""The deal form closes and reopens a deal like the pipeline board does."""

from datetime import date, datetime

import pytest

from app import db
from app.models import Deal, Settings
from app.models.deal import local_now

pytestmark = [pytest.mark.unit, pytest.mark.routes]

PAST_CLOSE = datetime(2026, 1, 15, 10, 30)
PAST_DATE = date(2026, 1, 15)


@pytest.fixture(autouse=True)
def deals_module_enabled(app):
    settings = Settings.get_settings()
    disabled = list(settings.disabled_module_ids or [])
    if "deals" in disabled:
        settings.disabled_module_ids = [m for m in disabled if m != "deals"]
        db.session.add(settings)
        db.session.commit()


def _deal(owner, stage="negotiation", status="open", name="Form Deal"):
    deal = Deal(name=name, created_by=owner.id, value=1000, stage=stage, status=status)
    if status != "open":
        deal.closed_at = PAST_CLOSE
        deal.actual_close_date = PAST_DATE
    if status == "lost":
        deal.loss_reason = "Budget"
    db.session.add(deal)
    db.session.commit()
    return deal.id


def _form(stage, **changes):
    """The fields deals/form.html sends."""
    data = {
        "name": "Form Deal",
        "client_id": "",
        "contact_id": "",
        "stage": stage,
        "value": "1000.00",
        "currency_code": "EUR",
        "probability": "50",
        "expected_close_date": "",
        "description": "",
        "notes": "",
    }
    data.update(changes)
    return data


def _submit(client, url, stage, **changes):
    """Open the form, check that it offers the stage, then save it."""
    page = client.get(url)
    assert page.status_code == 200
    assert f'<option value="{stage}"' in page.get_data(as_text=True)
    response = client.post(url, data=_form(stage, **changes))
    assert response.status_code == 302


def _edit(client, deal_id, stage, **changes):
    _submit(client, f"/deals/{deal_id}/edit", stage, **changes)
    db.session.expire_all()
    return db.session.get(Deal, deal_id)


def _assert_closed_since(deal, before):
    assert deal.closed_at is not None
    assert before <= deal.closed_at <= local_now()
    assert deal.actual_close_date == deal.closed_at.date()


@pytest.mark.parametrize("stage, status", [("closed_won", "won"), ("closed_lost", "lost")])
def test_edit_to_closed_stage_closes_deal(authenticated_client, user, stage, status):
    assert not user.is_admin
    deal_id = _deal(user)
    before = local_now()

    deal = _edit(authenticated_client, deal_id, stage)

    assert (deal.stage, deal.status) == (stage, status)
    _assert_closed_since(deal, before)


@pytest.mark.parametrize("stage, status", [("closed_won", "won"), ("closed_lost", "lost")])
def test_edit_to_open_stage_reopens_deal(authenticated_client, user, stage, status):
    deal_id = _deal(user, stage=stage, status=status)

    deal = _edit(authenticated_client, deal_id, "proposal")

    assert (deal.stage, deal.status) == ("proposal", "open")
    assert deal.closed_at is None
    assert deal.actual_close_date is None


@pytest.mark.parametrize("stage, status", [("closed_won", "won"), ("closed_lost", "lost")])
def test_edit_without_stage_change_keeps_close_date(authenticated_client, user, stage, status):
    deal_id = _deal(user, stage=stage, status=status)

    deal = _edit(authenticated_client, deal_id, stage, notes="Signed copy filed", value="1200.00")

    assert deal.notes == "Signed copy filed"
    assert deal.value == 1200
    assert (deal.stage, deal.status) == (stage, status)
    assert deal.closed_at == PAST_CLOSE
    assert deal.actual_close_date == PAST_DATE


def test_edit_won_to_lost(authenticated_client, user):
    deal_id = _deal(user, stage="closed_won", status="won")
    before = local_now()

    deal = _edit(authenticated_client, deal_id, "closed_lost")

    assert (deal.stage, deal.status) == ("closed_lost", "lost")
    _assert_closed_since(deal, before)


def test_edit_between_open_stages_stays_open(authenticated_client, user):
    deal_id = _deal(user, stage="prospecting")

    deal = _edit(authenticated_client, deal_id, "proposal")

    assert (deal.stage, deal.status) == ("proposal", "open")
    assert deal.closed_at is None
    assert deal.actual_close_date is None


@pytest.mark.parametrize("stage, status", [("closed_won", "won"), ("closed_lost", "lost"), ("qualification", "open")])
def test_create_in_stage(authenticated_client, user, stage, status):
    before = local_now()

    _submit(authenticated_client, "/deals/create", stage, name=f"Created {stage}")

    deal = Deal.query.filter_by(name=f"Created {stage}").one()
    assert deal.owner_id == user.id
    assert (deal.stage, deal.status) == (stage, status)
    if status == "open":
        assert deal.closed_at is None
        assert deal.actual_close_date is None
    else:
        _assert_closed_since(deal, before)


def test_won_deal_leaves_open_list_and_forecast(authenticated_client, user):
    """Four open deals of EUR 1,000, one edited to Closed Won: three stay open, worth EUR 3,000."""
    for number in range(1, 4):
        _deal(user, name=f"Still Open {number}")
    deal_id = _deal(user, name="Signed Deal")

    _edit(authenticated_client, deal_id, "closed_won", name="Signed Deal")

    won = authenticated_client.get("/deals?status=won").get_data(as_text=True)
    assert "Signed Deal" in won
    assert "Still Open 1" not in won
    assert "Signed Deal" not in authenticated_client.get("/deals?status=open").get_data(as_text=True)

    forecast = authenticated_client.get("/deals/forecast").get_data(as_text=True)
    assert '<p class="text-2xl font-semibold">3</p>' in forecast
    assert "EUR 3000.00" in forecast
    assert "4000.00" not in forecast


def test_board_still_closes_and_reopens(authenticated_client, user):
    """Control: the pipeline board shares the rule with the form."""
    deal_id = _deal(user)
    url = f"/deals/{deal_id}/stage"

    for stage, status in [("closed_won", "won"), ("closed_lost", "lost"), ("proposal", "open")]:
        response = authenticated_client.post(url, json={"stage": stage})
        assert response.status_code == 200
        body = response.get_json()["deal"]
        assert (body["stage"], body["status"]) == (stage, status)
        assert (body["closed_at"] is not None) == (status != "open")
        assert (body["actual_close_date"] is not None) == (status != "open")
