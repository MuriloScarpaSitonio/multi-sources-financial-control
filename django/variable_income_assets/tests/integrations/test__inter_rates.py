from datetime import date
from decimal import Decimal

import pytest

from ...choices import AssetTypes, Currencies
from ...integrations import ptax
from ...integrations.b3.schemas import B3StockNegotiation
from ...integrations.inter.parser import parse_confirmation
from ...integrations.inter.rates import portfolio_rates
from ..conftest import AssetFactory, TransactionFactory
from .test__inter_parser import PDF

DAY = date(2026, 12, 23)
OPEN = date(2025, 12, 1)


def holding(user, code, rate):
    asset = AssetFactory(
        code=code,
        user=user,
        type=AssetTypes.stock_usa,
        currency=Currencies.dollar,
        objective="GROWTH",
    )
    TransactionFactory(
        asset=asset,
        action="BUY",
        price=100,
        quantity=10,
        operation_date=OPEN,
        current_currency_conversion_rate=Decimal(rate),
    )
    return asset


def fill(symbol, action, qty, day=DAY):
    return B3StockNegotiation(
        code=symbol, action=action, price=100, quantity=qty, operation_date=day
    )


def test_only_pdf_sales_fund_purchases(user, monkeypatch):
    seller = holding(user, "CHTR", "5.59")
    for code, rate in [("URA", "5.37"), ("NXE", "5.11")]:
        holding(user, code, rate)
    fills = parse_confirmation(PDF.read_bytes())
    calls = []

    def fetch(days):
        calls.append(days)
        return {DAY: ptax.DailyPtax(Decimal("4.8835"), Decimal("4.8841"))}

    monkeypatch.setattr(ptax, "fetch_daily_ptax", fetch)

    def rates(rows):
        return portfolio_rates(user_id=user.id, fills=rows)

    for subset in (fills, fills[:2]):
        assert {v.value for v in rates(subset).values()} == {Decimal("5.59")}
    for row in fills[:2]:
        TransactionFactory(
            asset=seller,
            action="SELL",
            operation_date=DAY,
            quantity=row.quantity,
            price=row.price,
            current_currency_conversion_rate=Decimal("5.59"),
        )
    assert rates(fills)["URA", DAY, "BUY"].value == Decimal("5.59")
    assert calls == []
    assert rates(fills[2:])["URA", DAY, "BUY"].value == Decimal("4.88")
    assert calls == [{DAY}]


def test_sales_weighted_by_gross_usd(user):
    seller = holding(user, "ONE", "5.20")
    holding(user, "TWO", "5.60")
    holding(user, "BUYER", "4")
    TransactionFactory(
        asset=seller,
        operation_date=date(2026, 12, 24),
        action="BUY",
        quantity=40,
        price=100,
        current_currency_conversion_rate=7,
    )
    rows = [fill("ONE", "SELL", 6), fill("TWO", "SELL", 4), fill("BUYER", "BUY", 12)]
    result = portfolio_rates(user_id=user.id, fills=rows)
    assert result == portfolio_rates(user_id=user.id, fills=rows[::-1])
    assert result["BUYER", DAY, "BUY"].value == Decimal("5.36")
    assert result["ONE", DAY, "SELL"].value == Decimal("5.20")
    assert result["TWO", DAY, "SELL"].value == Decimal("5.60")


def test_partial_close_reopen_and_missing_quote(user, monkeypatch):
    a = holding(user, "ABC", "4")
    TransactionFactory(
        asset=a, action="SELL", price=20, quantity=5, operation_date=date(2026, 1, 5)
    )
    TransactionFactory(
        asset=a,
        action="BUY",
        price=100,
        quantity=5,
        current_currency_conversion_rate=6,
        operation_date=date(2026, 2, 2),
    )
    before, after, missing = date(2026, 12, 18), date(2026, 12, 21), date(2026, 12, 22)
    monkeypatch.setattr(
        ptax, "fetch_daily_ptax", lambda days: {after: ptax.DailyPtax(Decimal("5.78"), None)}
    )
    rows = [
        fill("ABC", "SELL", 10, before),
        fill("ABC", "BUY", 5, after),
        fill("ABC", "BUY", 5, missing),
        fill("ABC", "SELL", 2),
        fill("ABC", "BUY", 1),
    ]
    rates = portfolio_rates(user_id=user.id, fills=rows)
    assert rates["ABC", before, "SELL"].value == Decimal("5.00")
    assert rates["ABC", missing, "BUY"].value is None
    assert rates["ABC", DAY, "SELL"].value == rates["ABC", DAY, "BUY"].value == Decimal("5.78")
