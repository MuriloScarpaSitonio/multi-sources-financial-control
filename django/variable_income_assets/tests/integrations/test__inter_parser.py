from datetime import date
from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from variable_income_assets.integrations.inter import parser

PDF = Path(__file__).parent / "fixtures/inter_trades.pdf"


def test_seven_fills_cross_pages():
    # Each page repeats its own headers. The fractional sale is on page 2,
    # with no amounts block. Page 3 reverses the quantity and price columns.
    fills = parser.parse_confirmation(PDF.read_bytes())
    assert [(t.code, t.action.value, str(t.quantity), str(t.price)) for t in fills] == [
        ("CHTR", "SELL", "7", "176.841"),
        ("CHTR", "SELL", "0.35123642", "176.841"),
        ("URA", "BUY", "20", "30.5886"),
        ("URA", "BUY", "12", "30.5886"),
        ("URA", "BUY", "0.6919179", "30.5886"),
        ("NXE", "BUY", "59", "7.4386"),
        ("NXE", "BUY", "0.13881644", "7.4386"),
    ]
    assert {t.operation_date for t in fills} == {date(2026, 12, 23)}


@pytest.mark.parametrize("order", [[0], [0, None, 2, 3], [0, 0, 2, 3], [1, 0, 2, 3]])
def test_reject_incomplete_or_repeated_pages(order):
    source = PdfReader(PDF)
    writer = PdfWriter()
    for index in order:
        if index is None:
            writer.add_blank_page(width=760, height=790)
        else:
            writer.add_page(source.pages[index])
    output = BytesIO()
    writer.write(output)
    with pytest.raises(parser.InterParserError):
        parser.parse_confirmation(output.getvalue())


@pytest.mark.parametrize(
    ("cell", "replacement"),
    [
        ("30.5886", "30,5886"),
        ("30.5886", "NaN"),
        ("-7", "0"),
        ("20", "-1"),
        ("Buy", "???"),
        ("12/23/2026", "12/99/2026"),
        ("Quantity", "Unknown"),
        ("Price", "Value"),
        ("NXE", ""),
        ("Inter Securities", "Other Securities"),
        ("Page 2 of 4", "Page 2 of 5"),
    ],
)
def test_reject_bad_cell_before_returning_any_trades(cell, replacement):
    writer = PdfWriter(clone_from=PDF)
    original = f"({cell})" if cell != "Inter Securities" else cell
    changed = original.replace(cell, replacement)
    for page in writer.pages:
        content = page.get_contents()
        content.set_data(content.get_data().replace(original.encode(), changed.encode()))
        page.replace_contents(content)
    output = BytesIO()
    writer.write(output)
    with pytest.raises(parser.InterParserError):
        parser.parse_confirmation(output.getvalue())


def test_reject_non_pdf():
    with pytest.raises(parser.InterParserError):
        parser.parse_confirmation(b"not pdf")
