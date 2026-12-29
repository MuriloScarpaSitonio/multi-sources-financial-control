from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from variable_income_assets.integrations.inter import parser

PDF = Path(__file__).parent / "fixtures/inter_trades.pdf"


def test_seven_fills_cross_pages():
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


def test_repeated_header_before_fractional_sell():
    pages = parser.extract_pages(PDF.read_bytes())
    header, body = pages[0].split("Capacity", 1)
    cut = body.rindex("CHTR")
    fills = parser.parse_pages(
        [header + "Capacity" + body[:cut], header + "Capacity\n" + body[cut:], *pages[1:]]
    )
    assert fills == parser.parse_pages(pages)
    assert fills[1].quantity == Decimal("0.35123642")


def test_reject_incomplete_or_unrelated_confirmation():
    pages = parser.extract_pages(PDF.read_bytes())
    for bad in (
        [],
        ["unrelated"],
        [pages[0].replace("30.5886", "bad", 1)],
        [pages[0].split("0.6919179")[0]],
        [pages[0].replace("Sell", "?", 1)],
    ):
        with pytest.raises(parser.InterParserError):
            parser.parse_pages(bad)
    with pytest.raises(parser.InterParserError):
        parser.parse_confirmation(b"not pdf")


def test_pdf_with_whole_rows_on_one_line():
    pages = parser.extract_pages(PDF.read_bytes())
    assert parser.parse_pages([" ".join(page.split()) for page in pages]) == parser.parse_pages(
        pages
    )
