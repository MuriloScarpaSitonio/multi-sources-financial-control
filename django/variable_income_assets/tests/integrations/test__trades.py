from datetime import date
from decimal import Decimal

import pytest

from ...choices import AssetObjectives, AssetTypes, Currencies, TransactionActions
from ...integrations.trades.handlers import apply_trades, trade_assets
from ...integrations.trades.schemas import Trade, TradeRate
from ...models import Transaction
from ..conftest import AssetFactory


@pytest.mark.django_db
def test_shared_usd_rows(
    user, another_user, stock_usa_asset, stock_usa_asset_metadata, sync_assets_read_model
):
    for owner, currency, kind in [
        (user, Currencies.real, AssetTypes.stock),
        (another_user, Currencies.dollar, AssetTypes.stock_usa),
    ]:
        AssetFactory(
            user=owner, code="OTHER", currency=currency, type=kind, objective=AssetObjectives.growth
        )
    day = date(2025, 1, 8)
    buy = Trade(code="URA", action="BUY", operation_date=day, quantity=1, price=10)
    sell = buy.model_copy(update={"action": TransactionActions.sell, "quantity": Decimal(3)})
    missing = buy.model_copy(update={"code": "OTHER"})

    def run():
        return apply_trades(
            user=user,
            trades=[missing, missing, sell, buy, buy],
            assets=trade_assets(user.pk, {"URA", "OTHER"}, currency=Currencies.dollar),
            missing_reason="ativo não cadastrado em USD",
            rates={
                ("URA", day, action): TradeRate(Decimal("5.59"), "CHTR")
                for action in [buy.action, sell.action]
            },
        )

    actions = run()
    assert [r["action"] for r in actions] == [
        "skipped",
        "error",
        "transaction_created",
        "transaction_created",
    ]
    assert actions[-1]["transaction"]["rate_source"] == "CHTR"
    assert [r["action"] for r in run()] == ["skipped", "error"]
    assert (
        Transaction.objects.filter(
            asset=stock_usa_asset, current_currency_conversion_rate=Decimal("5.59")
        ).count()
        == 2
    )
    assert not Transaction.objects.filter(asset__code="OTHER").exists()
