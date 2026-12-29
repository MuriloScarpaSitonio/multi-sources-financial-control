from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from ...choices import TransactionActions
from ...models import Asset, Transaction
from .. import ptax
from ..trades.schemas import Trade, TradeRate, TradeRates

_CENT = Decimal("0.01")


@dataclass
class _Position:
    units: Decimal = Decimal()
    usd: Decimal = Decimal()
    brl: Decimal = Decimal()

    def record(self, action: str, quantity: Decimal, price: Decimal, rate: Decimal):
        if action == TransactionActions.sell:
            if not self.units or quantity > self.units:
                return
            remaining = (self.units - quantity) / self.units
            self.units -= quantity
            self.usd *= remaining
            self.brl *= remaining
        else:
            self.units += quantity
            self.usd += quantity * price
            self.brl += quantity * price * rate

    @property
    def rate(self) -> Decimal | None:
        return self.brl / self.usd if self.usd else None


def daily_portfolio_rates(
    *, assets: dict[str, Asset], fills: list[Trade], rate_overrides: TradeRates | None = None
) -> Iterator[tuple[list[Trade], TradeRates]]:
    """Apply each group before requesting the next so only successful writes carry forward."""
    positions = {code: _Position() for code in assets}
    codes = {a.pk: a.code for a in assets.values()}
    by_day = defaultdict(list)
    overrides = rate_overrides or {}
    automatic_buyers = defaultdict(set)
    manual_rates: dict[date, TradeRates] = defaultdict(dict)
    missing = set()
    for fill in sorted(fills, key=lambda f: f.operation_date):
        key = fill.code, fill.operation_date, fill.action
        # Report a missing symbol once, even if it appears on several dates.
        if fill.code not in assets:
            if fill.code in missing:
                continue
            missing.add(fill.code)
        elif key in overrides:
            manual_rates[fill.operation_date][key] = overrides[key]
        elif fill.action == TransactionActions.buy:
            automatic_buyers[fill.operation_date].add(fill.code)
        by_day[fill.operation_date].append(fill)

    previous = None
    quotes: dict[date, ptax.DailyPtax] | None = None
    for day, group in by_day.items():
        history = Transaction.objects.filter(asset_id__in=codes, operation_date__lt=day)
        if previous is not None:
            history = history.filter(operation_date__gte=previous)
        for tx in history.order_by("operation_date", "pk"):
            if tx.quantity is not None:
                positions[codes[tx.asset_id]].record(
                    tx.action, tx.quantity, tx.price, tx.current_currency_conversion_rate
                )
        previous = day
        rows = [row for row in group if row.code in assets]
        rates: TradeRates = {}
        sellers = {}
        proceeds = converted = Decimal()
        for row in rows:
            if row.action != TransactionActions.sell:
                continue
            rate = positions[row.code].rate
            if rate:
                sellers[row.code] = rate
                amount = row.quantity * row.price
                proceeds += amount
                converted += amount * rate
                quote = TradeRate(rate.quantize(_CENT, ROUND_HALF_UP), row.code)
            else:
                quote = TradeRate(None, f"{row.code}: sem custo de aquisição em dólar")
            rates[row.code, day, row.action] = quote

        buyers = automatic_buyers.get(day)
        if buyers:
            if proceeds:
                buy = TradeRate(
                    (converted / proceeds).quantize(_CENT, ROUND_HALF_UP),
                    " + ".join(sorted(sellers)),
                )
            else:
                if quotes is None:
                    quotes = ptax.fetch_daily_ptax(set(automatic_buyers))
                daily = quotes.get(day)
                buy = (
                    TradeRate(daily.buy.quantize(_CENT, ROUND_HALF_UP), f"PTAX {day:%d/%m/%Y}")
                    if daily and daily.buy
                    else TradeRate(None, f"PTAX de compra indisponível em {day:%d/%m/%Y}")
                )
            for code in buyers:
                rates[code, day, TransactionActions.buy] = buy

        # Apply manual sale rates after pricing purchases from the opening basis.
        rates.update(manual_rates[day])
        yield group, rates
