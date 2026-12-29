"""Read-only BRL valuations for the IRPF report.

Lei 14.754/2023, art. 3º, § 1º II and § 2º: “variação cambial da moeda estrangeira”
and “inclusive de variação cambial sobre o principal [...] na alienação”.
https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14754.htm
"""

from dataclasses import dataclass, field
from decimal import Decimal

from .choices import Currencies, TransactionActions
from .integrations import ptax
from .models import Asset, Transaction


@dataclass
class Position:
    asset: Asset
    quantity: Decimal = Decimal()
    usd: Decimal = Decimal()
    brl: Decimal = Decimal()
    # Legacy comparison uses all acquisitions since opening, even after partial sales.
    bought: Decimal = Decimal()
    gross_usd: Decimal = Decimal()
    gross_brl: Decimal = Decimal()
    incomplete: bool = False
    missing_quotes: set[str] = field(default_factory=set)

    def cost(self, *, legacy: bool) -> dict[str, Decimal]:
        ratio = self.quantity / self.bought if legacy else Decimal(1)
        usd = self.gross_usd * ratio if legacy else self.usd
        brl = self.gross_brl * ratio if legacy else self.brl
        return {
            "avg_price": usd / self.quantity,
            "total_invested": usd,
            "normalized_total_invested": brl,
            "avg_current_currency_conversion_rate": brl / usd if usd else Decimal(),
        }

    def buy(self, quantity: Decimal, amount: Decimal, rate: Decimal | None):
        self.quantity += quantity
        self.bought += quantity
        self.usd += amount
        self.gross_usd += amount
        if rate is None:
            self.incomplete = True
        else:
            self.brl += amount * rate
            self.gross_brl += amount * rate

    def sell(self, quantity: Decimal) -> Decimal | None:
        if quantity > self.quantity or self.quantity <= 0:
            self.incomplete = True
            return None
        fraction = quantity / self.quantity
        cost = self.brl * fraction
        self.brl -= cost
        self.usd -= self.usd * fraction
        self.quantity -= quantity
        return None if self.incomplete else cost


@dataclass
class MonthlySale:
    asset: Asset
    proceeds: Decimal = Decimal()
    gain: Decimal = Decimal()
    incomplete: bool = False


@dataclass
class UsdReport:
    positions: dict[int, Position] = field(default_factory=dict)
    sales: dict[tuple[int, int], MonthlySale] = field(default_factory=dict)
    warnings: set[str] = field(default_factory=set)


def build_usd_report(*, user_pk: int, year: int) -> UsdReport:
    trades = list(
        Transaction.objects.filter(
            asset__user_id=user_pk,
            asset__currency=Currencies.dollar,
            operation_date__year__lte=year,
        )
        .select_related("asset")
        .order_by("asset_id", "operation_date", "pk")
    )
    quotes = ptax.fetch_daily_ptax({t.operation_date for t in trades})
    report = UsdReport()
    for trade in trades:
        key, day, qty = trade.asset_id, trade.operation_date, trade.quantity
        pos = report.positions.setdefault(key, Position(trade.asset))
        if qty is None:
            pos.incomplete = True
            report.warnings.add(f"{trade.asset.code} — {day:%d/%m/%Y}: quantidade ausente")
            continue
        # Receita Federal, question 21, pp. 15–16: “cotação de compra [...] na data da compra”
        # and “cotação de venda [...] na data da liquidação da operação”.
        # https://www.gov.br/fazenda/pt-br/acesso-a-informacao/perguntas-frequentes/tributacao-offshore/perguntas-e-respostas-offshores-in-rfb-2-180-22-05-24.pdf#page=15
        # We approximate settlement with the trade date. Portfolio FX may be carried over.
        selling = trade.action == TransactionActions.sell
        quote = quotes.get(day, ptax.DailyPtax(None, None))
        rate = quote.sell if selling else quote.buy
        if not selling:
            if rate is None:
                pos.missing_quotes.add(
                    f"{trade.asset.code} — {day:%d/%m/%Y}: PTAX cotacaoCompra indisponível"
                )
            pos.buy(qty, trade.irpf_price * qty, rate)
            continue
        if pos.quantity < qty:
            report.warnings.add(f"{trade.asset.code} — {day:%d/%m/%Y}: saldo insuficiente")
        cost = pos.sell(qty)
        if day.year == year:
            report.warnings.update(pos.missing_quotes)
            if rate is None:
                report.warnings.add(
                    f"{trade.asset.code} — {day:%d/%m/%Y}: PTAX cotacaoVenda indisponível"
                )
            sale = report.sales.setdefault((key, day.month), MonthlySale(trade.asset))
            if cost is None or rate is None:
                sale.incomplete = True
            else:
                proceeds = trade.price * qty * rate
                sale.proceeds += proceeds
                sale.gain += proceeds - cost
        if pos.quantity == 0:
            report.positions.pop(key)
    # Earlier closed positions affect neither this year's sales nor its ending balance.
    for pos in report.positions.values():
        report.warnings.update(pos.missing_quotes)
    return report
