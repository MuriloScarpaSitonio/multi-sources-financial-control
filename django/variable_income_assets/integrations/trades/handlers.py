from collections import defaultdict
from collections.abc import Callable
from types import SimpleNamespace

from django.db import transaction

from rest_framework.exceptions import ValidationError as DRFValidationError

from ...domain.models import Asset as DomainAsset
from ...models import Asset, Transaction
from ...serializers import ImportedTransactionSerializer
from .schemas import Trade, TradeFill, TradeRate, TradeRates


def _validation_message(exc: DRFValidationError) -> str:
    # Flatten a serializer/domain ValidationError to a single readable message,
    # dropping internal field names (e.g. "action" for a sell-exceeds-holdings).
    detail = exc.detail
    if isinstance(detail, dict):
        messages: list = []
        for value in detail.values():
            messages.extend(value if isinstance(value, list | tuple) else [value])
        return "; ".join(str(m) for m in messages)
    if isinstance(detail, list | tuple):
        return "; ".join(str(m) for m in detail)
    return str(detail)


def existing_transactions(asset_ids) -> dict[int, set]:
    # {asset_id: {(action, operation_date, quantity, price)}} for transaction dedup.
    existing: dict[int, set] = defaultdict(set)
    for asset_id, action, operation_date, quantity, price in Transaction.objects.filter(
        asset_id__in=asset_ids
    ).values_list("asset_id", "action", "operation_date", "quantity", "price"):
        existing[asset_id].add((action, operation_date, quantity, price))
    return existing


def _create_transaction(*, user, asset_pk: int, trade: Trade, quote: TradeRate | None) -> None:
    data = trade.model_dump(exclude={"code", "fill_id"})
    data["asset_pk"] = asset_pk
    if quote is not None and quote.value is not None:
        data["current_currency_conversion_rate"] = quote.value
    tx_serializer = ImportedTransactionSerializer(
        data=data, context={"request": SimpleNamespace(user=user), "quote": quote}
    )
    tx_serializer.is_valid(raise_exception=True)
    tx_serializer.save()


def trade_assets(user_id: int, codes: set[str], *, currency: str | None = None) -> dict[str, Asset]:
    assets = Asset.objects.filter(user_id=user_id, code__in=codes)
    if currency is not None:
        assets = assets.filter(currency=currency)
    by_code = {}
    for asset in assets.order_by("id"):
        by_code.setdefault(asset.code, asset)
    return by_code


def apply_trades(
    *,
    user,
    trades: list[Trade],
    assets: dict[str, Asset],
    missing_reason: str,
    create_asset: Callable[[str], DomainAsset | None] | None = None,
    rates: TradeRates | None = None,
) -> list[dict]:
    by_code: dict[str, list[Trade]] = defaultdict(list)
    for trade in trades:
        by_code[trade.code].append(trade)

    # Match against the snapshot before the import so identical new fills are preserved.
    saved = existing_transactions([assets[code].pk for code in by_code if code in assets])
    actions: list[dict] = []
    for code, rows in by_code.items():
        asset = assets.get(code)
        if asset is None:
            asset = create_asset(code) if create_asset else None
            if asset is None:
                actions.append({"code": code, "action": "skipped", "reason": missing_reason})
                continue
            actions.append(
                {
                    "code": code,
                    "type": asset.type,
                    "action": "asset_created",
                    "asset_pk": asset.id,
                    "description": asset.description,
                }
            )
        asset_pk = asset.id
        description = asset.description
        existing = saved[asset_pk]
        # The domain validates the running balance, so process older trades first.
        for trade in sorted(rows, key=lambda n: n.operation_date):
            key = (
                trade.action.value,
                trade.operation_date,
                trade.quantity,
                trade.price,
            )
            if key in existing:
                continue

            tx_payload = trade.model_dump(mode="json", exclude={"code"})
            quote = trade.rate_override if isinstance(trade, TradeFill) else None
            if quote is None and rates is not None:
                quote = rates[code, trade.operation_date, trade.action]
            if quote is not None and quote.value is not None:
                tx_payload.update(
                    current_currency_conversion_rate=str(quote.value), rate_source=quote.source
                )
            try:
                with transaction.atomic():
                    _create_transaction(user=user, asset_pk=asset_pk, trade=trade, quote=quote)
            except DRFValidationError as exc:
                # e.g. a sell that exceeds holdings (partial history). Skip it and
                # report it instead of aborting the whole import.
                actions.append(
                    {
                        "code": code,
                        "description": description,
                        "action": "error",
                        "reason": _validation_message(exc),
                        "transaction": tx_payload,
                    }
                )
                continue

            actions.append(
                {
                    "code": code,
                    "description": description,
                    "action": "transaction_created",
                    "asset_pk": asset_pk,
                    "transaction": tx_payload,
                }
            )

    return actions
