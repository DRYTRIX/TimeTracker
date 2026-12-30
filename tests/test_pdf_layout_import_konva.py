"""Unit tests for ReportLab template_json -> Konva design_json conversion on JSON import."""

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
