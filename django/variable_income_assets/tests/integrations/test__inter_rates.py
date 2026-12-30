from datetime import date
from decimal import Decimal

import pytest

from ...choices import AssetTypes, Currencies
from ...integrations import ptax
from ...integrations.inter.parser import parse_confirmation
from ...integrations.inter.rates import daily_portfolio_rates
from ...integrations.trades.handlers import trade_assets
from ...integrations.trades.schemas import Trade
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
    return Trade(code=symbol, action=action, price=100, quantity=qty, operation_date=day)


def single_day_rates(*, user_id, fills):
    assets = trade_assets(user_id, {row.code for row in fills}, currency=Currencies.dollar)
    [(_, rates)] = daily_portfolio_rates(assets=assets, fills=fills)
    return rates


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
        return single_day_rates(user_id=user.id, fills=rows)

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
    result = single_day_rates(user_id=user.id, fills=rows)
    assert result == single_day_rates(user_id=user.id, fills=rows[::-1])
    assert result["BUYER", DAY, "BUY"].value == Decimal("5.36")
    assert result["ONE", DAY, "SELL"].value == Decimal("5.20")
    assert result["TWO", DAY, "SELL"].value == Decimal("5.60")
