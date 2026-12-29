from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from ...choices import TransactionActions
from ...models import Transaction
from .. import ptax
from ..b3.handlers import trade_assets
from ..b3.schemas import B3FixedIncomeAction as Action
from ..b3.schemas import B3StockNegotiation, TradeRate, TradeRates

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


def portfolio_rates(*, user_id: int, fills: list[B3StockNegotiation]) -> TradeRates:
    """Use the opening cost of each seller, independently of whether its fill is new."""
    assets = trade_assets(user_id, {f.code for f in fills}, usd_only=True)
    if not assets:
        return {}
    positions = {code: _Position() for code in assets}
    by_day = defaultdict(list)
    for fill in fills:
        if fill.code in assets:
            by_day[fill.operation_date].append(fill)
    history = defaultdict(list)
    codes = {a.pk: a.code for a in assets.values()}
    for tx in Transaction.objects.filter(
        asset_id__in=codes, operation_date__lte=max(by_day)
    ).order_by("operation_date", "pk"):
        history[tx.operation_date].append(tx)

    rates: TradeRates = {}
    quotes: dict[date, ptax.DailyPtax] | None = None
    for day in sorted(history.keys() | by_day.keys()):
        rows = by_day.get(day, [])
        sellers = {}
        proceeds = converted = Decimal()
        for row in rows:
            if row.action != Action.SELL:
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
            rates[row.code, day, Action.SELL] = quote

        buyers = {row.code for row in rows if row.action == Action.BUY}
        if buyers:
            if proceeds:
                buy = TradeRate(
                    (converted / proceeds).quantize(_CENT, ROUND_HALF_UP),
                    " + ".join(sorted(sellers)),
                )
            else:
                if quotes is None:
                    quotes = ptax.fetch_daily_ptax(
                        {
                            d
                            for d, group in by_day.items()
                            if any(f.action == Action.BUY for f in group)
                        }
                    )
                daily = quotes.get(day)
                buy = (
                    TradeRate(daily.buy.quantize(_CENT, ROUND_HALF_UP), f"PTAX {day:%d/%m/%Y}")
                    if daily and daily.buy
                    else TradeRate(None, f"PTAX de compra indisponível em {day:%d/%m/%Y}")
                )
            for code in buyers:
                rates[code, day, Action.BUY] = buy

        # Existing fills contribute to the day's exchange rate but enter history only once.
        saved = set()
        for tx in history.get(day, []):
            code = codes[tx.asset_id]
            saved.add((code, tx.action, tx.quantity, tx.price))
            positions[code].record(
                tx.action, tx.quantity, tx.price, tx.current_currency_conversion_rate
            )
        for row in rows:
            if (row.code, row.action, row.quantity, row.price) in saved:
                continue
            value = rates[row.code, day, row.action].value
            if value is not None:
                positions[row.code].record(row.action, row.quantity, row.price, value)
    return rates
