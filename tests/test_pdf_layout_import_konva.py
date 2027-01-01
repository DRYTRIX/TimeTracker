"""Unit tests for ReportLab template_json -> Konva design_json conversion on JSON import."""

import io
import json

import pytest

from app.routes.admin import _reportlab_template_to_konva_design


def test_converts_text_image_table_and_rectangle_elements():
    tpl = {
        "page": {"size": "A4", "margin": {"top": 20, "right": 20, "bottom": 20, "left": 20}},
        "elements": [
            {
                "type": "image",
                "x": 57,
                "y": 42,
                "width": 44,
                "height": 44,
                "source": "data:image/png;base64,abc",
            },
            {
                "type": "text",
                "x": 57,
                "y": 112,
                "text": "INVOICE",
                "width": 200,
                "style": {"font": "Helvetica-Bold", "size": 20, "color": "#111827", "align": "left"},
            },
            {
                "type": "rectangle",
                "x": 57,
                "y": 160,
                "width": 482,
                "height": 1,
                "style": {"fill": "#e5e7eb", "stroke": "#e5e7eb", "strokeWidth": 0},
            },
            {
                "type": "table",
                "x": 57,
                "y": 236,
                "width": 482,
                "columns": [
                    {"header": "Date", "width": 72, "field": "date", "align": "left"},
                    {"header": "Task", "width": 152, "field": "task", "align": "left"},
                    {"header": "Total", "width": 82, "field": "total_amount", "align": "right"},
                ],
                "data": "{{ invoice.all_line_items }}",
                "row_template": {
                    "date": "{{ item.description }}",
                    "task": "{{ item.description }}",
                    "total_amount": "{{ format_money(item.total_amount) }}",
                },
            },
        ],
    }

    design = _reportlab_template_to_konva_design(tpl, "A4")
    assert design["className"] == "Stage"
    layer = design["children"][0]
    assert layer["className"] == "Layer"
    children = layer["children"]

    # Background + page-border + 4 converted elements
    assert len(children) == 6

    img_node = next(c for c in children if c["className"] == "Image")
    assert img_node["attrs"]["name"] == "logo"
    assert img_node["attrs"]["width"] == 44
    assert img_node["attrs"]["height"] == 44

    text_node = next(c for c in children if c["className"] == "Text")
    assert text_node["attrs"]["text"] == "INVOICE"
    assert text_node["attrs"]["fontStyle"] == "bold"
    # ReportLab baseline y=112 with size=20 converts back to Konva top y=96
    assert text_node["attrs"]["y"] == 96

    table_node = next(c for c in children if c["className"] == "Group")
    assert table_node["attrs"]["name"] == "items-table"
    assert len(table_node["attrs"]["pdfTableColumns"]) == 3
    assert "date" in table_node["attrs"]["pdfTableRowTemplate"]
    assert table_node["children"][0]["attrs"]["text"] == "Date | Task | Total"


def _layer(elements, **kwargs):
    design = _reportlab_template_to_konva_design({"page": {"size": "A4"}, "elements": elements}, "A4", **kwargs)
    return design["children"][0]["children"][2:]


def test_shapes_codes_and_decorative_images_are_kept():
    """An element that is missing on the canvas would be lost with the next save."""
    circle, line, qr, barcode, image = _layer(
        [
            {"type": "circle", "x": 100, "y": 120, "width": 40, "height": 40, "style": {"stroke": "#ff0000"}},
            {"type": "line", "x": 50, "y": 200, "width": 300, "style": {"strokeWidth": 2}},
            {"type": "qr_code", "x": 400, "y": 60, "text": "ABC", "width": 90, "height": 90, "style": {"size": 10}},
            {"type": "barcode", "x": 40, "y": 700, "text": "123", "width": 200, "height": 50},
            {
                "type": "image",
                "x": 5,
                "y": 6,
                "width": 70,
                "height": 80,
                "source": "/uploads/a.png",
                "decorative": True,
            },
        ]
    )
    assert (circle["className"], circle["attrs"]["x"], circle["attrs"]["radius"]) == ("Circle", 100, 20)
    assert (line["className"], line["attrs"]["y"], line["attrs"]["points"]) == ("Line", 200, [0, 0, 300, 0])
    assert (qr["attrs"]["name"], qr["attrs"]["y"], qr["attrs"]["height"]) == ("qr-code", 60, 90)
    assert (barcode["attrs"]["name"], barcode["attrs"]["y"]) == ("barcode", 700)
    assert image["attrs"]["name"] == "decorative-image"
    assert image["attrs"]["imageUrl"] == "/uploads/a.png"


def test_justified_text_is_placed_by_its_top():
    (text,) = _layer([{"type": "text", "x": 1, "y": 100, "text": "a", "style": {"size": 20, "align": "justify"}}])
    assert text["attrs"]["y"] == 100


def test_quote_table_uses_the_quote_items():
    table = {"type": "table", "x": 1, "y": 2, "columns": [{"header": "A", "field": "a"}], "row_template": {"a": "x"}}
    (quote,) = _layer([table], kind="quote")
    assert quote["attrs"]["name"] == "quote-items-table"
    assert quote["attrs"]["pdfTableData"] == "{{ quote.items }}"
    assert "{% for item in quote.items %}" in quote["children"][2]["attrs"]["text"]
    (invoice,) = _layer([table])
    assert invoice["attrs"]["pdfTableData"] == "{{ invoice.all_line_items }}"


@pytest.mark.parametrize("page", ["pdf-layout", "quote-pdf-layout"])
def test_first_import_reaches_the_editor(admin_authenticated_client, page):
    """Without a template saved before, the editor fell back to the default layout."""
    element = {"type": "text", "x": 60, "y": 112, "text": "IMPORTED HEADLINE", "style": {"size": 20}}
    upload = io.BytesIO(json.dumps({"page": {"size": "A4"}, "elements": [element]}).encode())
    data = {"page_size": "A4", "json_file": (upload, "template.json")}
    response = admin_authenticated_client.post(f"/admin/{page}/import-json", data=data)
    assert response.status_code == 302
    html = admin_authenticated_client.get(f"/admin/{page}?size=A4").get_data(as_text=True)
    saved_design = html.split("const SAVED_DESIGN_JSON = ", 1)[1].split("\n", 1)[0]
    assert "IMPORTED HEADLINE" in saved_design
