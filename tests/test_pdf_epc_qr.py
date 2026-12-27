"""PDF QR / EPC payload tests."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.utils.pdf_generator_reportlab import build_epc_sepa_qr_payload


def test_build_epc_sepa_qr_payload():
    payload = build_epc_sepa_qr_payload(
        name="Acme GmbH",
        iban="DE89 3704 0044 0532 0130 00",
        amount=Decimal("119.00"),
        remittance="INV-1",
        bic="COBADEFFXXX",
    )
    lines = payload.split("\n")
    assert lines[0] == "BCD"
    assert lines[1] == "002"
    assert lines[4] == "COBADEFFXXX"
    assert lines[5] == "Acme GmbH"
    assert lines[6] == "DE89370400440532013000"
    assert lines[7] == "EUR119.00"
    assert lines[10] == "INV-1"


def test_qr_rendering_smoke():
    pytest.importorskip("reportlab")
    from io import BytesIO

    from reportlab.pdfgen import canvas

    from app.utils.pdf_generator_reportlab import ReportLabTemplateRenderer

    invoice = SimpleNamespace(invoice_number="INV-99", total_amount=Decimal("50.00"))
    settings = SimpleNamespace(company_name="Co", company_iban="DE89370400440532013000", company_bic="")
    data_context = {"invoice": invoice, "settings": settings}
    template = {
        "page": {"size": "A4", "margin": {"top": 20, "right": 20, "bottom": 20, "left": 20}},
        "elements": [
            {
                "type": "qr_code",
                "x": 50,
                "y": 50,
                "width": 80,
                "height": 80,
                "mode": "epc",
            }
        ],
    }
    renderer = ReportLabTemplateRenderer(template, data_context)
    buf = BytesIO()
    canv = canvas.Canvas(buf)
    renderer._draw_qr_code_on_canvas(canv, template["elements"][0], 50, 700, 842)
    canv.save()
    assert buf.getvalue().startswith(b"%PDF")


NANO_ADDRESS = "nano_3i1aq1cchnmbn9x5rsbap8b15akfh7wj7pwskuzi7ahz8oq6cobd99d4r3b7"


def test_build_nano_payment_uri_with_xno_amount():
    from app.utils.pdf_generator_reportlab import build_nano_payment_uri

    uri = build_nano_payment_uri(address=NANO_ADDRESS, amount=Decimal("12.5"), currency="XNO")
    # 1 XNO = 10^30 raw
    assert uri == f"nano:{NANO_ADDRESS}?amount=125" + "0" * 29


def test_build_nano_payment_uri_other_currency_has_no_amount():
    from app.utils.pdf_generator_reportlab import build_nano_payment_uri

    assert (
        build_nano_payment_uri(address=NANO_ADDRESS, amount=Decimal("50.00"), currency="EUR") == f"nano:{NANO_ADDRESS}"
    )
    assert build_nano_payment_uri(address=NANO_ADDRESS, amount=0, currency="XNO") == f"nano:{NANO_ADDRESS}"


def test_build_nano_payment_uri_rejects_invalid_address():
    from app.utils.pdf_generator_reportlab import build_nano_payment_uri

    assert build_nano_payment_uri(address="", amount=1, currency="XNO") == ""
    assert build_nano_payment_uri(address="nano_123", amount=1, currency="XNO") == ""
    assert build_nano_payment_uri(address=NANO_ADDRESS[:-1] + "0", amount=1, currency="XNO") == ""
    # upper case and surrounding spaces are normalised
    assert build_nano_payment_uri(address=f" {NANO_ADDRESS.upper()} ", currency="") == f"nano:{NANO_ADDRESS}"


def test_nano_qr_element_payload():
    from app.utils.pdf_generator_reportlab import ReportLabTemplateRenderer

    invoice = SimpleNamespace(invoice_number="INV-7", total_amount=Decimal("2"), currency_code="XNO")
    settings = SimpleNamespace(company_name="Co", company_iban="", company_bic="", company_nano_address=NANO_ADDRESS)
    element = {"type": "qr_code", "x": 50, "y": 50, "width": 80, "height": 80, "mode": "nano"}
    renderer = ReportLabTemplateRenderer(
        {"page": {"size": "A4"}, "elements": [element]}, {"invoice": invoice, "settings": settings}
    )
    assert renderer._resolve_qr_barcode_payload(element) == f"nano:{NANO_ADDRESS}?amount=2" + "0" * 30
    # an EPC element on the same renderer is unaffected
    assert renderer._resolve_qr_barcode_payload({"type": "qr_code", "mode": "epc"}).startswith("BCD\n")


def test_nano_qr_rendering_smoke():
    pytest.importorskip("reportlab")
    from io import BytesIO

    from reportlab.pdfgen import canvas

    from app.utils.pdf_generator_reportlab import ReportLabTemplateRenderer

    invoice = SimpleNamespace(invoice_number="INV-8", total_amount=Decimal("5"), currency_code="XNO")
    settings = SimpleNamespace(company_name="Co", company_iban="", company_bic="", company_nano_address=NANO_ADDRESS)
    element = {"type": "qr_code", "x": 50, "y": 50, "width": 80, "height": 80, "mode": "nano"}
    renderer = ReportLabTemplateRenderer(
        {"page": {"size": "A4"}, "elements": [element]}, {"invoice": invoice, "settings": settings}
    )
    buf = BytesIO()
    canv = canvas.Canvas(buf)
    renderer._draw_qr_code_on_canvas(canv, element, 50, 700, 842)
    canv.save()
    assert buf.getvalue().startswith(b"%PDF")
