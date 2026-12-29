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
        [
            header + "Capacity" + body[:cut] + "Page 1 of 4",
            header + "Capacity\n" + body[cut:].replace("Page 1 of 3", "Page 2 of 4"),
            pages[1].replace("Page 2 of 3", "Page 3 of 4"),
            pages[2].replace("Page 3 of 3", "Page 4 of 4"),
        ]
    )
    assert fills == parser.parse_pages(pages)
    assert fills[1].quantity == Decimal("0.35123642")


def test_reject_incomplete_or_unrelated_confirmation():
    pages = parser.extract_pages(PDF.read_bytes())
    for bad in (
        [],
        ["unrelated"],
        [pages[0].replace("30.5886", "bad", 1), *pages[1:]],
        [pages[0].split("0.6919179")[0] + "Page 1 of 3", *pages[1:]],
        [pages[0].replace("Sell", "?", 1), *pages[1:]],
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


@pytest.mark.parametrize("problem", ["truncated", "blank", "repeated", "wrong_count"])
def test_no_partial_import_of_damaged_pdf(problem):
    pages = parser.extract_pages(PDF.read_bytes())
    damaged = {
        "truncated": pages[:1],
        "blank": [pages[0], "", pages[2]],
        "repeated": [pages[0], pages[0], pages[2]],
        "wrong_count": [pages[0], pages[1].replace("2 of 3", "2 of 4"), pages[2]],
    }
    with pytest.raises(parser.InterParserError):
        parser.parse_pages(damaged[problem])


def test_reject_executions_merged_by_missing_amount_block():
    pages = parser.extract_pages(PDF.read_bytes())
    first = pages[0]
    start = first.index("Principal Amount", first.index("0.35123642"))
    pages[0] = first[:start] + first[first.index("URA") :]
    with pytest.raises(parser.InterParserError):
        parser.parse_pages(pages)
