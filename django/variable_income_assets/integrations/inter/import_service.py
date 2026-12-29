from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction

from ...choices import Currencies
from ..trades.handlers import apply_trades, trade_assets
from ..trades.schemas import TradeRates
from .parser import parse_confirmation
from .rates import daily_portfolio_rates


def run_inter_import(
    *, user_id: int, file: UploadedFile, dry_run: bool, rate_overrides: TradeRates | None = None
) -> dict:
    fills = parse_confirmation(file.read())
    user = get_user_model().objects.get(pk=user_id)
    actions = []
    with transaction.atomic():
        assets = trade_assets(user_id, {row.code for row in fills}, currency=Currencies.dollar)
        for rows, rates in daily_portfolio_rates(
            assets=assets, fills=fills, rate_overrides=rate_overrides
        ):
            actions.extend(
                apply_trades(
                    user=user,
                    trades=rows,
                    assets=assets,
                    missing_reason="ativo não cadastrado em USD",
                    rates=rates,
                )
            )
        if dry_run:
            transaction.set_rollback(True)
    return {
        "dry_run": dry_run,
        "reports": {"negociacoes": {"dry_run": dry_run, "actions": actions}},
    }
