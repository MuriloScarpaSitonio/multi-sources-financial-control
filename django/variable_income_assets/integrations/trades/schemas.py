from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.dataclasses import dataclass

from ...choices import TransactionActions


class Trade(BaseModel):
    code: str
    action: TransactionActions
    operation_date: date
    quantity: Decimal
    price: Decimal

    model_config = ConfigDict(frozen=True)


@dataclass(frozen=True)
class TradeRate:
    value: Decimal | None
    source: str


class TradeFill(Trade):
    fill_id: int
    rate_override: TradeRate | None = Field(default=None, exclude=True)


type TradeRates = dict[tuple[str, date, TransactionActions], TradeRate]
