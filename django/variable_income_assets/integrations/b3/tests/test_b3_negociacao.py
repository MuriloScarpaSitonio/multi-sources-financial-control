from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook

from ..negociacao import parse_negotiations
from ..parser import B3ParserError
from ..schemas import B3FixedIncomeAction

NEGOCIACAO_HEADER = [
    "Data do Negócio",
    "Tipo de Movimentação",
    "Mercado",
    "Prazo/Vencimento",
    "Instituição",
    "Código de Negociação",
    "Quantidade",
    "Preço",
    "Valor",
]

INSTITUICAO = "INTER DTVM"

BBAS3_BUY = [
    "02/04/2026", "Compra", "Mercado à Vista", "-", INSTITUICAO,
    "BBAS3", 100, 23.39, 2339,
]

ITSA4_SELL = [
    "06/04/2026", "Venda", "Mercado à Vista", "-", INSTITUICAO,
    "ITSA4", 1400, 13.9, 19460,
]

BTLG11_BUY = [
    "02/04/2026", "Compra", "Mercado à Vista", "-", INSTITUICAO,
    "BTLG11", 6, 103.89, 623.34,
]


def _build(tmp_path: Path, rows: list[list], *, header=NEGOCIACAO_HEADER) -> str:
    path = tmp_path / "negociacao.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Negociação"
    ws.append(header)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return str(path)


def test_happy_path(tmp_path):
    path = _build(tmp_path, [BBAS3_BUY, ITSA4_SELL, BTLG11_BUY])

    negotiations = parse_negotiations(path)

    assert len(negotiations) == 3
    assert negotiations[0].code == "BBAS3"
    assert negotiations[0].action == B3FixedIncomeAction.BUY
    assert negotiations[0].operation_date == date(2026, 4, 2)
    assert negotiations[0].quantity == Decimal("100")
    assert negotiations[0].price == Decimal("23.39")
    assert negotiations[1].action == B3FixedIncomeAction.SELL
    assert negotiations[2].code == "BTLG11"


def test_strips_fractional_market_suffix(tmp_path):
    # "UNIP6F" (fractional market) is the same asset as "UNIP6"
    frac = [
        "02/04/2026", "Compra", "Fracionário", "-", INSTITUICAO,
        "UNIP6F", 7, 80.5, 563.5,
    ]
    path = _build(tmp_path, [frac])

    negotiations = parse_negotiations(path)

    assert negotiations[0].code == "UNIP6"


def test_keeps_code_when_f_not_fractional_suffix(tmp_path):
    # a real ticker never ends in a digit+"F"; leave non-matching codes untouched
    path = _build(tmp_path, [BBAS3_BUY])

    negotiations = parse_negotiations(path)

    assert negotiations[0].code == "BBAS3"


def test_skips_unknown_movement_label(tmp_path):
    weird = list(BBAS3_BUY)
    weird[1] = "Bonificação"
    path = _build(tmp_path, [weird, BBAS3_BUY])

    negotiations = parse_negotiations(path)

    assert len(negotiations) == 1


def test_missing_required_header_raises(tmp_path):
    bad_header = [h for h in NEGOCIACAO_HEADER if h != "Quantidade"]
    bad_row = [c for h, c in zip(NEGOCIACAO_HEADER, BBAS3_BUY, strict=True) if h != "Quantidade"]
    path = _build(tmp_path, [bad_row], header=bad_header)

    with pytest.raises(B3ParserError, match="Quantidade"):
        parse_negotiations(path)


def test_missing_sheet_raises(tmp_path):
    path = tmp_path / "x.xlsx"
    wb = Workbook()
    wb.active.title = "Other"
    wb.save(path)

    with pytest.raises(B3ParserError):
        parse_negotiations(str(path))


@pytest.mark.parametrize(
    ("column", "bad"),
    [("Quantidade", "NaN"), ("Preço", "invalid"), ("Data do Negócio", "31/02/2025")],
)
def test_bad_trade_cell_identifies_row_and_column(tmp_path, column, bad):
    row = list(BBAS3_BUY)
    row[NEGOCIACAO_HEADER.index(column)] = bad
    path = _build(tmp_path, [ITSA4_SELL, row])
    with pytest.raises(B3ParserError, match=f"row 3: .*{column}"):
        parse_negotiations(path)


def test_excel_date_and_decimal_strings(tmp_path):
    row = list(BBAS3_BUY)
    row[0] = date(2026, 4, 2)
    row[6:8] = ["100", "23.3900"]
    [trade] = parse_negotiations(_build(tmp_path, [row]))
    assert trade.operation_date == row[0]
    assert trade.quantity == Decimal("100")
    assert trade.price == Decimal("23.39")
