"""Tests for Payment routes"""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from factories import ClientFactory, InvoiceFactory, PaymentFactory, ProjectFactory, UserFactory
from flask import url_for
from sqlalchemy.pool import StaticPool

from app import create_app, db
from app.models import Client, Invoice, Payment, PaymentGateway, PaymentTransaction, Project, User


@pytest.fixture
def app():
    """Isolated app for payment routes tests using in-memory SQLite to avoid file locks on Windows."""
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite://",
            "SQLALCHEMY_ENGINE_OPTIONS": {
                "connect_args": {"check_same_thread": False, "timeout": 30},
                "poolclass": StaticPool,
            },
            "SQLALCHEMY_SESSION_OPTIONS": {"expire_on_commit": False},
        }
    )
    with app.app_context():
        db.create_all()
        try:
            db.session.execute("PRAGMA journal_mode=WAL;")
            db.session.execute("PRAGMA synchronous=NORMAL;")
            db.session.execute("PRAGMA busy_timeout=30000;")
            db.session.commit()
        except Exception:
            db.session.rollback()
        try:
            yield app
        finally:
            db.session.remove()
            db.drop_all()
            try:
                db.engine.dispose()
            except Exception:
                pass


@pytest.fixture
def test_user(app):
    """Create a test user"""
    with app.app_context():
        user = UserFactory(username="testuser")
        user.set_password("password123")
        db.session.commit()
        yield user


@pytest.fixture
def test_admin(app):
    """Create a test admin user"""
    with app.app_context():
        admin = UserFactory(username="testadmin", role="admin")
        admin.set_password("password123")
        db.session.add(admin)
        db.session.commit()
        yield admin


@pytest.fixture
def test_client(app):
    """Create a test client"""
    with app.app_context():
        client = ClientFactory()
        yield client


@pytest.fixture
def test_project(app, test_client, test_user):
    """Create a test project"""
    with app.app_context():
        project = ProjectFactory(client_id=test_client.id, billable=True, hourly_rate=Decimal("100.00"))
        yield project


@pytest.fixture
def test_invoice(app, test_project, test_user, test_client):
    """Create a test invoice"""
    with app.app_context():
        invoice = InvoiceFactory(
            project_id=test_project.id,
            client_id=test_client.id,
            created_by=test_user.id,
            client_name="Test Client",
            due_date=(date.today() + timedelta(days=30)),
        )
        invoice.subtotal = Decimal("1000.00")
        invoice.tax_rate = Decimal("21.00")
        invoice.tax_amount = Decimal("210.00")
        invoice.total_amount = Decimal("1210.00")
        db.session.add(invoice)
        db.session.commit()
        yield invoice


@pytest.fixture
def test_payment(app, test_invoice, test_user):
    """Create a test payment"""
    with app.app_context():
        payment = PaymentFactory(
            invoice_id=test_invoice.id,
            amount=Decimal("500.00"),
            currency="EUR",
            payment_date=date.today(),
            method="bank_transfer",
            reference="REF-12345",
            status="completed",
            received_by=test_user.id,
        )
        db.session.add(payment)
        db.session.commit()
        yield payment


class TestPaymentRoutes:
    """Test payment routes"""

    def test_list_payments_requires_login(self, client):
        """Test that listing payments requires login"""
        response = client.get("/payments")
        assert response.status_code == 302  # Redirect to login

    def test_list_payments_as_user(self, client, test_user, test_payment):
        """Test listing payments as a regular user"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # List payments
            response = client.get("/payments")
            assert response.status_code == 200

    def test_list_payments_as_admin(self, client, test_admin, test_payment):
        """Test listing payments as admin"""
        with client:
            # Login
            client.post("/login", data={"username": "testadmin", "password": "password123"}, follow_redirects=True)

            # List payments
            response = client.get("/payments")
            assert response.status_code == 200

    def test_view_payment_requires_login(self, client, test_payment):
        """Test that viewing a payment requires login"""
        response = client.get(f"/payments/{test_payment.id}")
        assert response.status_code == 302  # Redirect to login

    def test_view_payment(self, client, test_user, test_payment):
        """Test viewing a payment"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # View payment
            response = client.get(f"/payments/{test_payment.id}")
            assert response.status_code == 200

    def test_create_payment_get_requires_login(self, client):
        """Test that creating payment GET requires login"""
        response = client.get("/payments/create")
        assert response.status_code == 302  # Redirect to login

    def test_create_payment_get(self, client, test_user):
        """Test creating payment GET request"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Get create form
            response = client.get("/payments/create")
            assert response.status_code == 200

    def test_create_payment_post(self, client, test_user, test_invoice, app):
        """Test creating a payment via POST"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Get CSRF token
            response = client.get("/payments/create")

            # Create payment
            payment_data = {
                "invoice_id": test_invoice.id,
                "amount": "500.00",
                "currency": "EUR",
                "payment_date": date.today().strftime("%Y-%m-%d"),
                "method": "bank_transfer",
                "reference": "TEST-REF-001",
                "status": "completed",
                "notes": "Test payment",
            }

            response = client.post("/payments/create", data=payment_data, follow_redirects=True)
            assert response.status_code == 200

            # Verify payment was created
            with app.app_context():
                payment = Payment.query.filter_by(reference="TEST-REF-001").first()
                assert payment is not None
                assert payment.amount == Decimal("500.00")

                # Cleanup
                db.session.delete(payment)
                db.session.commit()

    def test_create_payment_nano_method(self, client, test_user, test_invoice, app):
        """A payment received in Nano (XNO) outside checkout can be recorded with its own method."""
        with client:
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            response = client.get("/payments/create")
            assert b'value="nano"' in response.data

            payment_data = {
                "invoice_id": test_invoice.id,
                "amount": "120.00",
                "currency": "EUR",
                "payment_date": date.today().strftime("%Y-%m-%d"),
                "method": "nano",
                "reference": "TEST-NANO-001",
                "status": "completed",
            }
            response = client.post("/payments/create", data=payment_data, follow_redirects=True)
            assert response.status_code == 200

            with app.app_context():
                from app.utils.i18n_helpers import get_payment_method_display

                payment = Payment.query.filter_by(reference="TEST-NANO-001").first()
                assert payment is not None
                assert payment.method == "nano"
                assert get_payment_method_display(payment.method) == "Nano (XNO)"

                db.session.delete(payment)
                db.session.commit()

    def test_create_payment_with_gateway_fee(self, client, test_user, test_invoice, app):
        """Test creating a payment with gateway fee"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Create payment with gateway fee
            payment_data = {
                "invoice_id": test_invoice.id,
                "amount": "500.00",
                "currency": "EUR",
                "payment_date": date.today().strftime("%Y-%m-%d"),
                "method": "stripe",
                "gateway_fee": "15.00",
                "status": "completed",
            }

            response = client.post("/payments/create", data=payment_data, follow_redirects=True)
            assert response.status_code == 200

            # Verify payment was created with fee
            with app.app_context():
                payment = Payment.query.filter_by(invoice_id=test_invoice.id, method="stripe").first()
                if payment:
                    assert payment.gateway_fee == Decimal("15.00")
                    assert payment.net_amount == Decimal("485.00")

                    # Cleanup
                    db.session.delete(payment)
                    db.session.commit()

    def test_edit_payment_get(self, client, test_user, test_payment):
        """Test editing payment GET request"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Get edit form
            response = client.get(f"/payments/{test_payment.id}/edit")
            assert response.status_code == 200

    def test_edit_payment_post(self, client, test_user, test_payment, app):
        """Test editing a payment via POST"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Edit payment
            payment_data = {
                "amount": "600.00",
                "currency": "EUR",
                "payment_date": date.today().strftime("%Y-%m-%d"),
                "method": "cash",
                "reference": "UPDATED-REF",
                "status": "completed",
                "notes": "Updated payment",
            }

            response = client.post(f"/payments/{test_payment.id}/edit", data=payment_data, follow_redirects=True)
            assert response.status_code == 200

            # Verify payment was updated
            with app.app_context():
                payment = Payment.query.get(test_payment.id)
                assert payment.amount == Decimal("600.00")
                assert payment.method == "cash"
                assert payment.reference == "UPDATED-REF"

    def test_delete_payment(self, client, test_user, test_payment, app):
        """Test deleting a payment"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Delete payment
            payment_id = test_payment.id
            response = client.post(f"/payments/{payment_id}/delete", follow_redirects=True)
            assert response.status_code == 200

            # Verify payment was deleted
            with app.app_context():
                payment = Payment.query.get(payment_id)
                assert payment is None

    def test_refund_button_reopens_the_paid_invoice(self, client, test_user, test_invoice, app):
        """Refunding the payment that settled an invoice makes the invoice open again"""
        with client:
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)
            client.post(
                "/payments/create",
                data={
                    "invoice_id": test_invoice.id,
                    "amount": "1210.00",
                    "currency": "EUR",
                    "payment_date": date.today().strftime("%Y-%m-%d"),
                    "method": "bank_transfer",
                    "status": "completed",
                },
            )
            payment = Payment.query.filter_by(invoice_id=test_invoice.id).one()
            assert db.session.get(Invoice, test_invoice.id).status == "paid"

            client.post(f"/payments/{payment.id}/refund")

        db.session.expire_all()
        invoice = db.session.get(Invoice, test_invoice.id)
        assert db.session.get(Payment, payment.id).status == "refunded"
        assert (invoice.status, invoice.payment_status) == ("sent", "unpaid")
        assert invoice.outstanding_amount == Decimal("1210.00")

    def test_payment_stats_api(self, client, test_user, test_payment):
        """Test payment statistics API"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Get payment stats
            response = client.get("/api/payments/stats")
            assert response.status_code == 200

            data = response.get_json()
            assert "total_payments" in data
            assert "total_amount" in data
            assert "by_method" in data
            assert "by_status" in data

    def test_create_payment_invalid_amount(self, client, test_user, test_invoice):
        """Test creating payment with invalid amount"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Try to create payment with invalid amount
            payment_data = {
                "invoice_id": test_invoice.id,
                "amount": "-100.00",  # Negative amount
                "currency": "EUR",
                "payment_date": date.today().strftime("%Y-%m-%d"),
                "status": "completed",
            }

            response = client.post("/payments/create", data=payment_data, follow_redirects=True)
            # Should show error message or stay on form
            assert response.status_code == 200

    def test_create_payment_without_invoice(self, client, test_user):
        """Test creating payment without selecting invoice"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Try to create payment without invoice
            payment_data = {
                "amount": "100.00",
                "currency": "EUR",
                "payment_date": date.today().strftime("%Y-%m-%d"),
                "status": "completed",
            }

            response = client.post("/payments/create", data=payment_data, follow_redirects=True)
            # Should show error or stay on form
            assert response.status_code == 200


class TestPaymentFilteringAndSearch:
    """Test payment filtering and search functionality"""

    def test_filter_payments_by_status(self, client, test_user, test_payment):
        """Test filtering payments by status"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Filter by status
            response = client.get("/payments?status=completed")
            assert response.status_code == 200

    def test_filter_payments_by_method(self, client, test_user, test_payment):
        """Test filtering payments by method"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Filter by method
            response = client.get("/payments?method=bank_transfer")
            assert response.status_code == 200

    def test_filter_payments_by_date_range(self, client, test_user, test_payment):
        """Test filtering payments by date range"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Filter by date range
            date_from = (date.today() - timedelta(days=7)).strftime("%Y-%m-%d")
            date_to = date.today().strftime("%Y-%m-%d")
            response = client.get(f"/payments?date_from={date_from}&date_to={date_to}")
            assert response.status_code == 200

    def test_filter_payments_by_invoice(self, client, test_user, test_invoice, test_payment):
        """Test filtering payments by invoice"""
        with client:
            # Login
            client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)

            # Filter by invoice
            response = client.get(f"/payments?invoice_id={test_invoice.id}")
            assert response.status_code == 200


class TestInvoiceStatusFollowsWhatIsPaid:
    """An invoice of 1,210.00: paid once the completed payments reach the total, also when they exceed it"""

    @pytest.fixture
    def invoice_id(self, client, test_user, test_invoice):
        test_invoice.status = "sent"
        db.session.commit()
        client.post("/login", data={"username": "testuser", "password": "password123"}, follow_redirects=True)
        return test_invoice.id

    @staticmethod
    def _form(amount, status="completed"):
        return {
            "amount": amount,
            "currency": "EUR",
            "payment_date": date.today().strftime("%Y-%m-%d"),
            "method": "bank_transfer",
            "status": status,
        }

    def _pay(self, client, invoice_id, amount, status="completed"):
        response = client.post("/payments/create", data={"invoice_id": invoice_id, **self._form(amount, status)})
        assert response.status_code == 302
        return Payment.query.order_by(Payment.id.desc()).first().id

    def _edit(self, client, payment_id, amount, status="completed"):
        response = client.post(f"/payments/{payment_id}/edit", data=self._form(amount, status))
        assert response.status_code == 302
        db.session.expire_all()
        payment = db.session.get(Payment, payment_id)
        assert (payment.amount, payment.status) == (Decimal(amount), status)

    @staticmethod
    def _state(invoice_id):
        db.session.expire_all()
        invoice = db.session.get(Invoice, invoice_id)
        return invoice.status, invoice.payment_status, invoice.outstanding_amount

    @pytest.mark.parametrize(
        "amount, expected",
        [
            ("1210.00", ("paid", "fully_paid", Decimal("0.00"))),
            ("1500.00", ("paid", "overpaid", Decimal("-290.00"))),
            ("1000.00", ("sent", "partially_paid", Decimal("210.00"))),
        ],
    )
    def test_recorded_payment(self, client, invoice_id, amount, expected):
        self._pay(client, invoice_id, amount)
        assert self._state(invoice_id) == expected

    @pytest.mark.parametrize(
        "before, after, expected",
        [
            # The invoice was paid before the edit
            ("1210.00", "1500.00", ("paid", "overpaid", Decimal("-290.00"))),
            ("1500.00", "1400.00", ("paid", "overpaid", Decimal("-190.00"))),
            ("1500.00", "1210.00", ("paid", "fully_paid", Decimal("0.00"))),
            ("1500.00", "1000.00", ("sent", "partially_paid", Decimal("210.00"))),
            # The invoice was open before the edit
            ("1000.00", "1500.00", ("paid", "overpaid", Decimal("-290.00"))),
            ("1000.00", "1210.00", ("paid", "fully_paid", Decimal("0.00"))),
            ("1000.00", "1209.99", ("sent", "partially_paid", Decimal("0.01"))),
        ],
    )
    def test_edited_amount(self, client, invoice_id, before, after, expected):
        payment_id = self._pay(client, invoice_id, before)
        self._edit(client, payment_id, after)
        assert self._state(invoice_id) == expected

    def test_editing_only_the_method_keeps_an_overpaid_invoice_paid(self, client, invoice_id):
        payment_id = self._pay(client, invoice_id, "1500.00")
        response = client.post(f"/payments/{payment_id}/edit", data={**self._form("1500.00"), "method": "cash"})
        assert response.status_code == 302
        assert self._state(invoice_id) == ("paid", "overpaid", Decimal("-290.00"))
        assert db.session.get(Payment, payment_id).method == "cash"

    @pytest.mark.parametrize("way", ["edit form", "refund button", "bulk status", "delete", "bulk delete"])
    @pytest.mark.parametrize(
        "removed, kept, expected",
        [
            ("600.00", "1500.00", ("paid", "overpaid", Decimal("-290.00"))),
            ("600.00", "1210.00", ("paid", "fully_paid", Decimal("0.00"))),
            ("700.00", "600.00", ("sent", "partially_paid", Decimal("610.00"))),
        ],
    )
    def test_one_of_two_payments_no_longer_counts(self, client, invoice_id, way, removed, kept, expected):
        payment_id = self._pay(client, invoice_id, removed)
        self._pay(client, invoice_id, kept)
        assert self._state(invoice_id)[:2] == ("paid", "overpaid")

        if way == "edit form":
            self._edit(client, payment_id, removed, status="refunded")
        elif way == "refund button":
            client.post(f"/payments/{payment_id}/refund")
        elif way == "bulk status":
            client.post("/payments/bulk-status", data={"payment_ids[]": [payment_id], "status": "refunded"})
        elif way == "delete":
            client.post(f"/payments/{payment_id}/delete")
        else:
            client.post("/payments/bulk-delete", data={"payment_ids[]": [payment_id]})

        assert self._state(invoice_id) == expected
        payment = db.session.get(Payment, payment_id)
        assert payment is None if "delete" in way else payment.status == "refunded"

    @pytest.mark.parametrize(
        "status, amount, expected",
        [
            ("overdue", "1500.00", ("paid", "overpaid", Decimal("-290.00"))),
            ("overdue", "1100.00", ("overdue", "partially_paid", Decimal("110.00"))),
            ("cancelled", "1500.00", ("cancelled", "overpaid", Decimal("-290.00"))),
        ],
    )
    def test_edited_amount_on_an_overdue_or_cancelled_invoice(self, client, invoice_id, status, amount, expected):
        payment_id = self._pay(client, invoice_id, "1000.00")
        db.session.get(Invoice, invoice_id).status = status
        db.session.commit()

        self._edit(client, payment_id, amount)

        assert self._state(invoice_id) == expected

    def _set_in_bulk(self, client, payment_ids, status="completed"):
        response = client.post("/payments/bulk-status", data={"payment_ids[]": payment_ids, "status": status})
        assert response.status_code == 302

    @pytest.mark.parametrize("status", ["draft", "issued", "sent", "overdue"])
    @pytest.mark.parametrize(
        "amount, paid, payment_status, outstanding",
        [
            ("1210.00", True, "fully_paid", Decimal("0.00")),
            ("1500.00", True, "overpaid", Decimal("-290.00")),
            ("1209.99", False, "partially_paid", Decimal("0.01")),
        ],
    )
    def test_pending_payment_completed_in_bulk(
        self, client, invoice_id, status, amount, paid, payment_status, outstanding
    ):
        payment_id = self._pay(client, invoice_id, amount, status="pending")
        invoice = db.session.get(Invoice, invoice_id)
        invoice.status = status
        invoice.due_date = date.today() - timedelta(days=10)
        db.session.commit()

        self._set_in_bulk(client, [payment_id])

        assert self._state(invoice_id) == ("paid" if paid else status, payment_status, outstanding)
        assert db.session.get(Payment, payment_id).status == "completed"
        # Ten days past due: overdue only while something is owed (a draft never is)
        assert db.session.get(Invoice, invoice_id).is_overdue is (not paid and status != "draft")

    @pytest.mark.parametrize(
        "amounts, expected",
        [
            (["600.00", "610.00"], ("paid", "fully_paid", Decimal("0.00"))),
            (["600.00", "600.00"], ("sent", "partially_paid", Decimal("10.00"))),
            (["1210.00", "290.00"], ("paid", "overpaid", Decimal("-290.00"))),
        ],
    )
    def test_two_pending_payments_completed_in_one_go(self, client, invoice_id, amounts, expected):
        payment_ids = [self._pay(client, invoice_id, amount, status="pending") for amount in amounts]
        self._set_in_bulk(client, payment_ids)
        assert self._state(invoice_id) == expected

    def test_bulk_completed_does_not_count_a_completed_payment_again(self, client, invoice_id):
        done = self._pay(client, invoice_id, "1000.00")
        pending = self._pay(client, invoice_id, "200.00", status="pending")
        self._set_in_bulk(client, [done, pending])
        assert self._state(invoice_id) == ("sent", "partially_paid", Decimal("10.00"))

    def test_bulk_completed_keeps_a_cancelled_invoice_cancelled(self, client, invoice_id):
        payment_id = self._pay(client, invoice_id, "1210.00", status="pending")
        db.session.get(Invoice, invoice_id).status = "cancelled"
        db.session.commit()
        self._set_in_bulk(client, [payment_id])
        assert self._state(invoice_id) == ("cancelled", "fully_paid", Decimal("0.00"))

    @pytest.mark.parametrize("status", ["failed", "refunded"])
    def test_pending_payment_set_to_another_status_in_bulk_pays_nothing(self, client, invoice_id, status):
        payment_id = self._pay(client, invoice_id, "1210.00", status="pending")
        self._set_in_bulk(client, [payment_id], status)
        assert self._state(invoice_id) == ("sent", "unpaid", Decimal("1210.00"))


@pytest.mark.integration
class TestPaymentCountsInTheInvoiceCurrency:
    """Amounts are never converted. The invoice is 1,000.00 EUR, sent"""

    @pytest.fixture
    def invoice_id(self, test_invoice, authenticated_client):
        test_invoice.subtotal = test_invoice.total_amount = Decimal("1000.00")
        test_invoice.tax_rate = test_invoice.tax_amount = Decimal("0")
        test_invoice.status = "sent"
        db.session.commit()
        return test_invoice.id

    @staticmethod
    def _form(amount, currency="EUR", status="completed", **fields):
        payment_date = date.today().strftime("%Y-%m-%d")
        return {"amount": amount, "currency": currency, "payment_date": payment_date, "status": status, **fields}

    @staticmethod
    def _stored(invoice_id, amount, currency, status):
        """A payment that is already in the database, counted when it is completed"""
        payment = PaymentFactory(invoice_id=invoice_id, amount=Decimal(amount), currency=currency, status=status)
        if status == "completed":
            invoice = db.session.get(Invoice, invoice_id)
            invoice.amount_paid = Decimal(amount)
            invoice.update_payment_status()
        db.session.commit()
        return payment.id

    @staticmethod
    def _state(invoice_id):
        db.session.expire_all()
        invoice = db.session.get(Invoice, invoice_id)
        return invoice.amount_paid, invoice.payment_status, invoice.status

    @staticmethod
    def _payment(payment_id):
        db.session.expire_all()
        payment = db.session.get(Payment, payment_id)
        return payment.amount, payment.currency, payment.status

    def test_other_currency_is_refused(self, invoice_id, authenticated_client):
        response = authenticated_client.post(
            "/payments/create", data={"invoice_id": invoice_id, **self._form("1000.00", "GEL")}
        )

        assert response.status_code == 409
        assert "The payment is in GEL, but the invoice is in EUR" in response.get_data(as_text=True)
        assert Payment.query.count() == 0
        assert self._state(invoice_id) == (Decimal("0"), "unpaid", "sent")

    @pytest.mark.parametrize("currency", ["", "eur"])
    def test_invoice_currency_is_stored(self, invoice_id, authenticated_client, currency):
        authenticated_client.post(
            "/payments/create", data={"invoice_id": invoice_id, **self._form("1000.00", currency)}
        )
        assert Payment.query.one().currency == "EUR"
        assert self._state(invoice_id) == (Decimal("1000.00"), "fully_paid", "paid")

    def test_payment_cannot_be_changed_into_another_currency(self, invoice_id, authenticated_client):
        payment_id = self._stored(invoice_id, "400.00", "EUR", "completed")
        response = authenticated_client.post(f"/payments/{payment_id}/edit", data=self._form("400.00", "GEL"))
        assert response.status_code == 409
        assert self._payment(payment_id) == (Decimal("400.00"), "EUR", "completed")

    def test_old_payment_in_another_currency(self, invoice_id, authenticated_client):
        """Its notes can change, its money only when entered in EUR"""
        payment_id = self._stored(invoice_id, "1000.00", "GEL", "completed")
        url = f"/payments/{payment_id}/edit"

        # A form that sends no currency must not turn 1,000 GEL into 1,000 EUR
        assert authenticated_client.post(url, data=self._form("1000.00", "", notes="Checked")).status_code == 302
        assert authenticated_client.post(url, data=self._form("900.00", "GEL")).status_code == 409
        assert self._payment(payment_id) == (Decimal("1000.00"), "GEL", "completed")

        authenticated_client.post(url, data=self._form("361.16", "EUR"))
        assert self._payment(payment_id) == (Decimal("361.16"), "EUR", "completed")
        assert self._state(invoice_id) == (Decimal("361.16"), "partially_paid", "sent")

    def test_old_payment_in_another_currency_can_be_refunded_but_not_completed_again(
        self, invoice_id, authenticated_client
    ):
        payment_id = self._stored(invoice_id, "1000.00", "GEL", "completed")
        authenticated_client.post(f"/payments/{payment_id}/refund")
        assert self._payment(payment_id)[2] == "refunded"
        assert self._state(invoice_id) == (Decimal("0"), "unpaid", "sent")

        authenticated_client.post(f"/payments/{payment_id}/edit", data=self._form("1000.00", "GEL"))
        assert self._payment(payment_id)[2] == "refunded"

    def test_bulk_complete_skips_other_currency(self, invoice_id, authenticated_client):
        euro = self._stored(invoice_id, "100.00", "EUR", "pending")
        lari = self._stored(invoice_id, "900.00", "GEL", "pending")

        page = authenticated_client.post(
            "/payments/bulk-status",
            data={"payment_ids[]": [euro, lari], "status": "completed"},
            follow_redirects=True,
        ).get_data(as_text=True)

        assert [self._payment(row)[2] for row in (euro, lari)] == ["completed", "pending"]
        assert self._state(invoice_id) == (Decimal("100.00"), "partially_paid", "sent")
        assert "Skipped 1 payment: not in the currency of the invoice" in page
        assert "no permission" not in page

    @pytest.mark.parametrize("taken_in, sent", [("GEL", False), ("EUR", True)])
    def test_provider_refunds_only_in_the_currency_it_took(
        self, invoice_id, authenticated_client, monkeypatch, taken_in, sent
    ):
        """1,000 GEL taken and entered as 361.16 EUR: a refund of 361.16 would be in GEL"""
        calls = []
        monkeypatch.setattr(
            "app.payments.stripe_provider.StripeProvider.refund",
            lambda self, **call: calls.append((call["amount"], call["currency"])) or {"success": True},
        )
        payment = db.session.get(Payment, self._stored(invoice_id, "361.16", "EUR", "completed"))
        payment.gateway_transaction_id, payment.method = "tx_1", "stripe"
        gateway = PaymentGateway(name="Card", provider="stripe", config="{}", is_active=True, is_test_mode=True)
        db.session.add(gateway)
        db.session.flush()
        db.session.add(
            PaymentTransaction(
                invoice_id=invoice_id,
                gateway_id=gateway.id,
                transaction_id="tx_1",
                amount=Decimal("1000.00"),
                currency=taken_in,
                payment_method="stripe",
                status="completed",
            )
        )
        db.session.commit()

        authenticated_client.post(f"/payments/{payment.id}/refund")

        assert calls == ([(Decimal("361.16"), "EUR")] if sent else [])
        assert self._payment(payment.id)[2] == ("refunded" if sent else "completed")
