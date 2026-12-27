"""The loss reason: asked for in the deal form, linked from the board and the deal page, counted on Deal Results."""

import re
from datetime import date, datetime
from html.parser import HTMLParser

import pytest
from flask import g

from app import db
from app.models import Deal, Settings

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


def _deal(owner, name="Shop", value=1000, lost=False, reason=None, **fields):
    deal = Deal(name=name, created_by=owner.id, value=value, stage="negotiation", loss_reason=reason)
    if lost:
        deal.close_lost()
    for field, content in fields.items():
        setattr(deal, field, content)
    db.session.add(deal)
    db.session.commit()
    return deal.id


def _get(deal_id):
    db.session.expire_all()
    return db.session.get(Deal, deal_id)


def _login(client, user):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
    # The app fixture keeps one app context open, so forget the user of an earlier request.
    g.pop("_login_user", None)


class _Form(HTMLParser):
    """The deal form as a browser reads it: what it shows, and what it sends when saved."""

    def __init__(self, client, url):
        super().__init__()
        self.tags, self.sent, self._forms, self._select = [], {}, [{}], None
        response = client.get(url)
        assert response.status_code == 200
        self.html = response.get_data(as_text=True)
        self.feed(self.html)
        # The layout has forms of its own.
        (self.sent,) = [fields for fields in self._forms if "probability" in fields]

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        fields = self._forms[-1]
        if tag == "form":
            self._forms.append({})
        elif tag == "select":
            self._select = attrs.get("name")
        elif tag == "option" and self._select and ("selected" in attrs or self._select not in fields):
            fields[self._select] = attrs.get("value", "")
        elif tag == "input" and attrs.get("name"):
            fields[attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "select":
            self._select = None

    def one(self, tag, **attrs):
        (found,) = [a for t, a in self.tags if t == tag and all(a.get(k) == v for k, v in attrs.items())]
        return found

    @property
    def asks_for_reason(self):
        return "hidden" not in self.one("div", id="loss_reason_field")["class"].split()

    @property
    def suggestions(self):
        start = self.tags.index(("datalist", self.one("datalist", id="loss_reason_suggestions")))
        options = []
        for tag, attrs in self.tags[start + 1 :]:
            if tag != "option":
                break
            options.append(attrs["value"])
        return options


def _save(client, url, **changes):
    """Open the form, change some fields, save it with everything else as the page had it."""
    data = {**_Form(client, url).sent, **changes}
    response = client.post(url, data=data)
    assert response.status_code == 302
    assert "/edit" not in response.headers["Location"]


def _text(client, url="/deals/results"):
    html = client.get(url).get_data(as_text=True)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_from_losing_a_deal_in_the_form_to_its_row_on_the_results_page(authenticated_client, user):
    """Two deals lost on "Price", EUR 1,000 and 500, and a third of EUR 2,000 lost now: 3 deals, EUR 3,500."""
    assert not user.is_admin
    _deal(user, value=1000, lost=True, reason="Price")
    _deal(user, value=500, lost=True, reason="price")
    deal_id = _deal(user, value=2000)
    url = f"/deals/{deal_id}/edit"
    assert "Price 2 EUR 1500.00" in _text(authenticated_client)

    form = _Form(authenticated_client, url)
    field = form.one("input", name="loss_reason")
    assert form.one("label", **{"for": field["id"]})
    assert form.one("datalist", id=field["list"])
    assert form.one("p", id=field["aria-describedby"])
    assert "required" not in field
    assert form.suggestions == ["Price"]
    _save(authenticated_client, url, stage="closed_lost", loss_reason="price ")

    assert _get(deal_id).status == "lost"
    text = _text(authenticated_client)
    assert "Price 3 EUR 3500.00" in text
    assert "No reason given" not in text


def test_reason_given_while_creating_a_lost_deal(authenticated_client):
    _save(authenticated_client, "/deals/create", name="Lost at once", stage="closed_lost", loss_reason=" Timing ")
    deal = Deal.query.filter_by(name="Lost at once").one()
    assert (deal.status, deal.loss_reason) == ("lost", "Timing")


@pytest.mark.parametrize("reason", ["", "   "])
def test_reason_is_optional(authenticated_client, user, reason):
    deal_id = _deal(user)
    _save(authenticated_client, f"/deals/{deal_id}/edit", stage="closed_lost", loss_reason=reason)
    _save(authenticated_client, "/deals/create", name="Lost at once", stage="closed_lost", loss_reason=reason)

    assert (_get(deal_id).status, _get(deal_id).loss_reason) == ("lost", None)
    assert Deal.query.filter_by(name="Lost at once").one().loss_reason is None
    assert "No reason given 2" in _text(authenticated_client)


@pytest.mark.parametrize("typed, stored", [("Timing", "Timing"), ("", None), ("  ", None)])
def test_stored_reason_can_be_corrected_and_removed(authenticated_client, user, typed, stored):
    deal_id = _deal(user, lost=True, reason="Budget", closed_at=PAST_CLOSE, actual_close_date=PAST_DATE)
    url = f"/deals/{deal_id}/edit"
    form = _Form(authenticated_client, url)
    assert form.asks_for_reason
    assert form.sent["loss_reason"] == "Budget"

    _save(authenticated_client, url, loss_reason=typed)

    deal = _get(deal_id)
    assert (deal.status, deal.loss_reason) == ("lost", stored)
    assert (deal.closed_at, deal.actual_close_date) == (PAST_CLOSE, PAST_DATE)


@pytest.mark.parametrize(
    "stored, kept",
    [
        (None, None),
        ("Price", "Price"),
        ('Said "too <b>expensive</b>" & left', 'Said "too <b>expensive</b>" & left'),
        # A one-line field drops line breaks, which would join the words.
        ("Price\r\nToo high", "Price Too high"),
    ],
)
def test_saving_a_lost_deal_unchanged_keeps_the_reason(authenticated_client, user, stored, kept):
    deal_id = _deal(user, lost=True, reason=stored, closed_at=PAST_CLOSE, actual_close_date=PAST_DATE)
    _save(authenticated_client, f"/deals/{deal_id}/edit")
    deal = _get(deal_id)
    assert (deal.status, deal.loss_reason) == ("lost", kept)
    assert (deal.closed_at, deal.actual_close_date) == (PAST_CLOSE, PAST_DATE)


def test_form_sent_without_the_field_keeps_the_reason(authenticated_client, user):
    deal_id = _deal(user, lost=True, reason="Budget")
    url = f"/deals/{deal_id}/edit"
    data = _Form(authenticated_client, url).sent
    del data["loss_reason"]
    assert authenticated_client.post(url, data=data).status_code == 302
    assert _get(deal_id).loss_reason == "Budget"


def test_reason_longer_than_the_column_is_cut_and_the_deal_is_lost(authenticated_client, user):
    """The column holds 500 characters; the field stops there, so only other clients can send more."""
    edited, closed = _deal(user), _deal(user)
    url = f"/deals/{edited}/edit"
    assert _Form(authenticated_client, url).one("input", name="loss_reason")["maxlength"] == "500"

    _save(authenticated_client, url, stage="closed_lost", loss_reason="x" * 501)
    _save(authenticated_client, "/deals/create", name="Lost at once", stage="closed_lost", loss_reason="x" * 501)
    authenticated_client.post(f"/deals/{closed}/close-lost", data={"loss_reason": "x" * 501})

    for deal in (_get(edited), _get(closed), Deal.query.filter_by(name="Lost at once").one()):
        assert (deal.status, deal.loss_reason) == ("lost", "x" * 500)


@pytest.mark.parametrize("stage, status", [("proposal", "open"), ("closed_won", "won")])
def test_reopened_or_won_deal_keeps_the_old_reason_out_of_sight(authenticated_client, user, stage, status):
    deal_id = _deal(user, lost=True, reason="Went quiet")
    url = f"/deals/{deal_id}/edit"
    # The hidden field is still sent, with whatever was typed before the stage was changed.
    _save(authenticated_client, url, stage=stage, loss_reason="Typed, then changed my mind")

    assert (_get(deal_id).status, _get(deal_id).loss_reason) == (status, "Went quiet")
    assert "Loss Reason" not in _text(authenticated_client, f"/deals/{deal_id}")
    assert "Went quiet" not in _text(authenticated_client)
    form = _Form(authenticated_client, url)
    assert not form.asks_for_reason
    assert form.suggestions == []

    # Lost again: the earlier reason is there to keep or correct.
    _save(authenticated_client, url, stage="closed_lost")
    assert "Went quiet 1" in _text(authenticated_client)


def test_form_asks_for_a_reason_only_when_the_deal_is_lost(authenticated_client, user):
    assert not _Form(authenticated_client, "/deals/create").asks_for_reason
    for deal_id, asks, stages in [
        (_deal(user), False, "closed_lost"),
        (_deal(user, stage="closed_won", status="won"), False, "closed_lost"),
        (_deal(user, lost=True), True, "closed_lost"),
        # Closed in an earlier version: the stage is lost, the status still open.
        (_deal(user, stage="closed_lost"), True, "closed_lost"),
        # Lost by status alone, as the API allows. Deal Results counts it.
        (_deal(user, status="lost"), True, "closed_lost negotiation"),
    ]:
        form = _Form(authenticated_client, f"/deals/{deal_id}/edit")
        assert form.asks_for_reason is asks
        assert form.one("div", id="loss_reason_field")["data-lost-stages"].split() == stages.split()


@pytest.mark.parametrize("state", [{"stage": "closed_lost"}, {"status": "lost"}])
def test_reason_is_saved_wherever_the_form_asks_for_it(authenticated_client, user, state):
    deal_id = _deal(user, **state)
    before = (_get(deal_id).stage, _get(deal_id).status)
    _save(authenticated_client, f"/deals/{deal_id}/edit", loss_reason="Timing")
    deal = _get(deal_id)
    assert (deal.stage, deal.status) == before
    assert deal.loss_reason == "Timing"


def test_suggestions_follow_the_access_rule_of_the_results_page(client, user, admin_user):
    """The user's own lost deals: Timing once, Price twice in two spellings. The admin's: Board veto."""
    _deal(user, lost=True, reason="Timing")
    _deal(user, lost=True, reason="Price")
    _deal(user, lost=True, reason="price")
    _deal(user, lost=True)
    _deal(user, lost=True, reason="  ")
    _deal(user, reason="Still open")
    _deal(user, reason="Won later", stage="closed_won", status="won")
    # Created by the user but owned by the admin: ownership decides.
    _deal(user, lost=True, reason="Board veto", owner_id=admin_user.id)
    own = _deal(user)

    _login(client, user)
    for url in ("/deals/create", f"/deals/{own}/edit"):
        form = _Form(client, url)
        assert form.suggestions == ["Price", "Timing"]
        assert "Board veto" not in form.html

    _login(client, admin_user)
    assert _Form(client, "/deals/create").suggestions == ["Price", "Board veto", "Timing"]


def test_html_in_a_reason_is_shown_as_text(authenticated_client, user):
    reason = '"><script>alert(1)</script>'
    deal_id = _deal(user, lost=True, reason=reason)
    form = _Form(authenticated_client, f"/deals/{deal_id}/edit")
    assert form.sent["loss_reason"] == reason
    assert form.suggestions == [reason]
    for url in (f"/deals/{deal_id}/edit", f"/deals/{deal_id}", "/deals/results"):
        assert "<script>alert(1)" not in authenticated_client.get(url).get_data(as_text=True)


def test_user_cannot_change_the_reason_of_a_deal_of_someone_else(authenticated_client, admin_user):
    deal_id = _deal(admin_user, lost=True, reason="Board veto")
    data = {"name": "Mine", "stage": "closed_lost", "probability": "50", "loss_reason": "Changed"}
    for path in ("edit", "close-lost"):
        response = authenticated_client.post(f"/deals/{deal_id}/{path}", data=data)
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/deals")
    page = authenticated_client.get(f"/deals/{deal_id}/edit")
    assert page.status_code == 302
    assert "Board veto" not in page.get_data(as_text=True)
    assert (_get(deal_id).name, _get(deal_id).loss_reason) == ("Shop", "Board veto")


def test_lost_deal_page_links_to_the_field(authenticated_client, user):
    without, with_reason, still_open = _deal(user, lost=True), _deal(user, lost=True, reason="Price"), _deal(user)
    assert "Loss Reason No reason given Add loss reason" in _text(authenticated_client, f"/deals/{without}")
    assert "Loss Reason Price Change loss reason" in _text(authenticated_client, f"/deals/{with_reason}")
    assert "oss reason" not in _text(authenticated_client, f"/deals/{still_open}")
    html = authenticated_client.get(f"/deals/{without}").get_data(as_text=True)
    assert f'href="/deals/{without}/edit#loss_reason"' in html


def test_board_loses_a_deal_without_asking_and_links_to_the_field(authenticated_client, user):
    """The browser builds the notification from this link and the reason in the reply."""
    deal_id = _deal(user, reason="Budget")
    board = authenticated_client.get("/deals/pipeline").get_data(as_text=True)
    assert f'data-loss-reason-url="/deals/{deal_id}/edit#loss_reason"' in board

    reply = authenticated_client.post(f"/deals/{deal_id}/stage", json={"stage": "closed_lost"}).get_json()
    assert (reply["deal"]["status"], reply["deal"]["loss_reason"]) == ("lost", "Budget")
