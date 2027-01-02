"""Opening a deal's edit form and saving it changes only what the user changed."""

import re
from datetime import date, datetime
from html.parser import HTMLParser

import pytest
from flask import g

from app import db
from app.models import Client, Contact, Deal, Lead, Project, Quote, Settings
from app.utils.invoice_currency import save_organization_currencies

pytestmark = [pytest.mark.unit, pytest.mark.routes]


@pytest.fixture(autouse=True)
def deals_module_enabled(app):
    settings = Settings.get_settings()
    disabled = list(settings.disabled_module_ids or [])
    if "deals" in disabled:
        settings.disabled_module_ids = [m for m in disabled if m != "deals"]
        db.session.add(settings)
        db.session.commit()


def _add(record, **fields):
    for field, content in fields.items():
        setattr(record, field, content)
    db.session.add(record)
    db.session.commit()
    return record.id


def _client(name="Shop Ltd", **fields):
    return _add(Client(name=name), **fields)


def _contact(client_id, user, name="Ann", **fields):
    return _add(Contact(client_id=client_id, first_name=name, last_name="Lee", created_by=user.id), **fields)


def _quote(client_id, user, number="Q-1", status="sent"):
    return _add(Quote(quote_number=number, client_id=client_id, title="Website", created_by=user.id, status=status))


def _deal(owner, **fields):
    """A plain deal, with ``fields`` exactly as the database should hold them."""
    return _add(Deal(name="Shop", created_by=owner.id, description="Text", notes="Text"), **fields)


def _stored(deal_id):
    """Every column of the deal except the time of the last save."""
    db.session.expire_all()
    deal = db.session.get(Deal, deal_id)
    return {c.name: getattr(deal, c.name) for c in Deal.__table__.columns if c.name != "updated_at"}


def _changes(before, deal_id):
    after = _stored(deal_id)
    return {name: (before.get(name), after[name]) for name in after if after[name] != before.get(name)}


def _login(client, user):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
    # The app fixture keeps one app context open, so forget the user of an earlier request.
    g.pop("_login_user", None)


class _Form(HTMLParser):
    """The deal form as a browser reads it: what it offers, and what it sends when saved."""

    def __init__(self, client, url):
        super().__init__()
        self.sent, self.options, self._labels, self._forms = {}, {}, {}, [{}]
        self._select = self._textarea = self._option = None
        response = client.get(url)
        assert response.status_code == 200
        self.feed(response.get_data(as_text=True))
        # The layout has forms of its own.
        (self.sent,) = [fields for fields in self._forms if "probability" in fields]

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        fields, name = self._forms[-1], attrs.get("name")
        if tag == "form":
            self._forms.append({})
        elif tag == "select" and name:
            self._select = name
            self.options[name] = []
        elif tag == "option" and self._select:
            self._option = attrs.get("value", "")
            self.options[self._select].append(self._option)
            self._labels[self._select, self._option] = ""
            # Without a selected option a browser sends the first one.
            if "selected" in attrs or self._select not in fields:
                fields[self._select] = self._option
        elif tag == "textarea" and name:
            self._textarea = name
            fields[name] = ""
        elif tag == "input" and name:
            value = attrs.get("value", "")
            if attrs.get("type") == "number" and not re.fullmatch(r"-?\d+(\.\d+)?", value):
                value = ""
            fields[name] = value

    def handle_data(self, data):
        if self._textarea:
            self._forms[-1][self._textarea] += data
        elif self._select and self._option is not None:
            self._labels[self._select, self._option] += data.strip()

    def handle_endtag(self, tag):
        if tag == "textarea" and self._textarea:
            # A browser drops a line break right after the tag and sends the others as CR LF.
            fields = self._forms[-1]
            text = fields[self._textarea].replace("\r\n", "\n").removeprefix("\n")
            fields[self._textarea] = text.replace("\n", "\r\n")
            self._textarea = None
        elif tag == "form":
            self._forms.append({})
        elif tag == "option":
            self._option = None
        elif tag == "select":
            self._select = None

    def label(self, name, value=None):
        """The text of an option, by default of the one that is selected."""
        return self._labels[name, value or self.sent[name]]


def _save(client, url, **changes):
    """Open the form, change some fields, save it with everything else as the page had it."""
    data = {**_Form(client, url).sent, **changes}
    response = client.post(url, data=data)
    assert response.status_code == 302
    assert "/edit" not in response.headers["Location"]


@pytest.fixture(params=["owner", "admin"])
def editor(request, client, user, admin_user):
    """The deal's owner, and an admin who edits the owner's deal."""
    assert not user.is_admin and admin_user.is_admin
    _login(client, user if request.param == "owner" else admin_user)
    return client


def test_deal_with_every_field_filled_in(editor, user, admin_user):
    client_id = _client()
    before = dict(
        name='Shop "2.0" & <more>',
        client_id=client_id,
        contact_id=_contact(client_id, user),
        lead_id=_add(Lead("Ann", "Lee", user.id)),
        description="First line\r\n\r\n</textarea> & <b>last</b>",
        stage="closed_lost",
        value=1234.5,
        currency_code="GBP",
        probability=35,
        expected_close_date=date(2026, 2, 1),
        actual_close_date=date(2026, 1, 15),
        status="lost",
        loss_reason="Price",
        related_quote_id=_quote(client_id, user),
        related_project_id=_add(Project(name="Website", client_id=client_id)),
        notes="Call\r\n  again",
        created_by=admin_user.id,
        owner_id=user.id,
        created_at=datetime(2025, 12, 1, 9, 0),
        closed_at=datetime(2026, 1, 15, 10, 30),
    )
    deal_id = _deal(user, **before)
    before["id"] = deal_id
    assert _stored(deal_id) == before

    _save(editor, f"/deals/{deal_id}/edit")

    assert _changes(before, deal_id) == {}


def _expired_quote_next_to_a_sent_one(user):
    client_id = _client()
    _quote(client_id, user, "Q-2")
    return dict(related_quote_id=_quote(client_id, user, status="expired"))


def _inactive_contact(user):
    client_id = _client()
    return dict(client_id=client_id, contact_id=_contact(client_id, user, is_active=False))


CASES = {
    "only required fields": lambda user: dict(client_id=None, value=None, description=None, notes=None),
    "the word None as text": lambda user: dict(description="None", notes="None"),
    "currency not in the list": lambda user: dict(value=5000, currency_code="CHF"),
    "stage not in the list": lambda user: dict(stage="demo_booked"),
    "won in a stage not in the list": lambda user: dict(
        stage="signed", status="won", closed_at=datetime(2026, 1, 15, 10, 30), actual_close_date=date(2026, 1, 15)
    ),
    "value 0": lambda user: dict(value=0),
    "probability 0": lambda user: dict(probability=0),
    "accepted quote, no quote sent": lambda user: dict(related_quote_id=_quote(_client(), user, status="accepted")),
    "expired quote, another one sent": _expired_quote_next_to_a_sent_one,
    "project": lambda user: dict(related_project_id=_add(Project(name="Website", client_id=_client()))),
    "inactive client": lambda user: dict(client_id=_client(status="inactive")),
    "inactive contact": _inactive_contact,
    "contact of another client": lambda user: dict(
        client_id=_client(), contact_id=_contact(_client("Other"), user, name="Bo")
    ),
    "contact without a client": lambda user: dict(client_id=None, contact_id=_contact(_client(), user)),
}


@pytest.mark.parametrize("case", CASES)
def test_saving_unchanged_keeps(editor, user, case):
    fields = CASES[case](user)
    deal_id = _deal(user, **fields)
    before = _stored(deal_id)
    assert {name: before[name] for name in fields} == fields
    assert before["owner_id"] == user.id

    _save(editor, f"/deals/{deal_id}/edit")

    assert _changes(before, deal_id) == {}


def test_deal_stays_with_its_owner_when_an_admin_corrects_it(client, user, admin_user):
    """One deal lost on "Price", EUR 500: after the admin's correction it is still in the owner's list and results."""
    deal_id = _deal(user, value=500)
    db.session.get(Deal, deal_id).close_lost("Price")
    db.session.commit()

    _login(client, admin_user)
    _save(client, f"/deals/{deal_id}/edit", name="Shop, corrected")

    assert _stored(deal_id)["owner_id"] == user.id
    _login(client, user)
    assert "Shop, corrected" in client.get("/deals?status=lost").get_data(as_text=True)
    results = re.sub(r"<[^>]+>", " ", client.get("/deals/results").get_data(as_text=True))
    assert "Price 1 EUR 500.00" in re.sub(r"\s+", " ", results)


def test_values_missing_from_the_lists_are_marked_and_offered_for_this_deal_only(authenticated_client, user):
    save_organization_currencies(["USD", "GBP"], default="EUR")
    db.session.commit()
    client_id = _client("Old Shop", status="inactive")
    contact_id = _contact(client_id, user, is_active=False)
    quote_id = _quote(client_id, user, status="accepted")
    fields = dict(client_id=client_id, contact_id=contact_id, related_quote_id=quote_id)
    deal_id = _deal(user, value=0, currency_code="CHF", stage="demo_booked", **fields)
    active_id = _client("Active Shop", created_by=user.id)
    sent_id = _quote(active_id, user, "Q-2")
    other_id = _deal(user, client_id=active_id, contact_id=_contact(active_id, user, "Bo"), related_quote_id=sent_id)

    form = _Form(authenticated_client, f"/deals/{deal_id}/edit")
    assert form.label("client_id") == "Old Shop (inactive)"
    assert form.label("contact_id") == "Ann Lee (inactive)"
    assert form.label("related_quote_id") == "Q-1 - Website (accepted)"
    assert form.label("currency_code") == "CHF"
    assert form.label("stage") == "Demo Booked"
    assert form.sent["value"] == "0.00"
    assert form.options["currency_code"] == ["CHF", "EUR", "GBP", "USD"]
    assert form.label("client_id", str(active_id)) == "Active Shop"

    other = _Form(authenticated_client, f"/deals/{other_id}/edit")
    assert other.label("client_id") == "Active Shop"
    assert other.label("contact_id") == "Bo Lee"
    assert other.label("related_quote_id") == "Q-2 - Website"
    new = _Form(authenticated_client, "/deals/create")
    for form in (other, new):
        assert form.options["client_id"] == ["", str(active_id)]
        assert str(contact_id) not in form.options["contact_id"]
        assert form.options["related_quote_id"] == ["", str(sent_id)]
        assert form.options["currency_code"] == ["EUR", "GBP", "USD"]
        assert len(form.options["stage"]) == 6


def _deal_with_old_values(user):
    client_id = _client(status="inactive")
    return _deal(
        user,
        client_id=client_id,
        contact_id=_contact(client_id, user, is_active=False),
        related_quote_id=_quote(client_id, user, status="accepted"),
        value=5000,
        currency_code="CHF",
        stage="demo_booked",
        expected_close_date=date(2026, 2, 1),
    )


def test_fields_can_be_cleared_on_purpose(editor, user):
    deal_id = _deal_with_old_values(user)
    cleared = ["client_id", "contact_id", "related_quote_id", "value", "expected_close_date", "description", "notes"]
    before = _stored(deal_id)

    _save(editor, f"/deals/{deal_id}/edit", **{name: "" for name in cleared})

    assert _stored(deal_id) == {**before, **{name: None for name in cleared}}
    form = _Form(editor, f"/deals/{deal_id}/edit")
    assert form.options["client_id"] == form.options["contact_id"] == [""]
    assert "related_quote_id" not in form.sent


def test_fields_can_be_changed_on_purpose(editor, user):
    deal_id = _deal_with_old_values(user)
    client_id = _client("New Shop", created_by=user.id)
    quote_id = _quote(client_id, user, "Q-2")
    before = _stored(deal_id)

    changes = dict(client_id=client_id, related_quote_id=quote_id, value=0, currency_code="USD", stage="proposal")
    _save(editor, f"/deals/{deal_id}/edit", **changes)

    assert _stored(deal_id) == {**before, **changes}


def test_quote_project_and_owner_change_only_when_sent(client, user, admin_user):
    """The form has no project or owner field, but the route still takes them from other clients."""
    client_id = _client()
    project_id = _add(Project(name="Website", client_id=client_id))
    deal_id = _deal(user, related_quote_id=_quote(client_id, user), related_project_id=project_id)
    url = f"/deals/{deal_id}/edit"
    before = _stored(deal_id)
    _login(client, user)
    data = _Form(client, url).sent
    del data["related_quote_id"]
    assert not {"related_project_id", "owner_id"} & set(data)

    client.post(url, data=data)
    assert _stored(deal_id) == before

    # Only an admin may give the deal to someone else.
    client.post(url, data={**data, "owner_id": admin_user.id})
    assert _stored(deal_id) == before
    client.post(url, data={**data, "related_project_id": ""})
    assert _stored(deal_id) == {**before, "related_project_id": None}
    _login(client, admin_user)
    client.post(url, data={**data, "related_project_id": project_id, "owner_id": admin_user.id})
    assert _stored(deal_id) == {**before, "owner_id": admin_user.id}


def test_new_deal_starts_as_before(authenticated_client, user):
    _save(authenticated_client, "/deals/create", name="New")

    deal = _stored(Deal.query.filter_by(name="New").one().id)
    filled = {name: content for name, content in deal.items() if content is not None}
    del filled["id"], filled["created_at"]
    assert filled == dict(
        name="New",
        stage="prospecting",
        status="open",
        currency_code="EUR",
        probability=50,
        created_by=user.id,
        owner_id=user.id,
    )


def test_owner_cannot_move_a_deal_to_a_client_they_may_not_see(client, user):
    deal_id = _deal(user)
    before = _stored(deal_id)
    foreign_id = _client("Foreign Secret")
    _login(client, user)
    assert b"Foreign Secret" not in client.get(f"/deals/{deal_id}/edit").data
    assert b"Foreign Secret" not in client.get("/deals/create").data

    response = client.post(f"/deals/{deal_id}/edit", data={"name": "Shop", "client_id": foreign_id})

    assert response.headers["Location"].endswith(f"/deals/{deal_id}/edit")
    assert _stored(deal_id) == before
