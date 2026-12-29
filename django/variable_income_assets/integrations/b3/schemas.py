from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ...choices import TransactionActions
from ..trades.schemas import Trade

# AssetMetaData.current_price is DecimalField(decimal_places=10).
_PRICE_QUANTUM = Decimal("1.0000000000")


class B3FixedIncomeKind(StrEnum):
    CDB = "CDB"
    LCI = "LCI"
    LIG = "LIG"
    DEB = "DEB"
    OTHER = "OTHER"


class B3FixedIncomeAction(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class B3ProventoType(StrEnum):
    DIVIDENDO = "DIVIDENDO"
    JSCP = "JSCP"
    RENDIMENTO = "RENDIMENTO"
    REEMBOLSO = "REEMBOLSO"


class B3Provento(BaseModel):
    code: str
    kind: B3ProventoType
    payment_date: date
    amount: Decimal

    model_config = ConfigDict(frozen=True)


class B3ProventoSkip(BaseModel):
    # A row whose "Tipo de Evento" we don't map (e.g. fixed-income "PAGAMENTO DE
    # JUROS"); surfaced in the report instead of aborting the whole import.
    code: str
    label: str

    model_config = ConfigDict(frozen=True)


class B3FixedIncomePosition(BaseModel):
    kind: B3FixedIncomeKind
    description: str
    issuer: str | None
    code: str | None
    indexer: str | None
    issue_date: date | None
    maturity_date: date | None
    quantity: Decimal
    current_price: Decimal | None

    model_config = ConfigDict(frozen=True)


class B3FixedIncomeMovement(BaseModel):
    kind: B3FixedIncomeKind
    code: str
    action: B3FixedIncomeAction
    operation_date: date
    quantity: Decimal
    unit_price: Decimal
    is_maturity: bool = False

    model_config = ConfigDict(frozen=True)


class B3FixedIncomeInterest(BaseModel):
    kind: B3FixedIncomeKind
    code: str
    operation_date: date
    amount: Decimal

    model_config = ConfigDict(frozen=True)


class B3TesouroPosition(BaseModel):
    name: str
    isin: str
    indexer: str | None
    maturity_date: date | None
    quantity: Decimal
    current_value: Decimal | None

    model_config = ConfigDict(frozen=True)

    @property
    def current_price(self) -> Decimal | None:
        if self.current_value is None or self.quantity == 0:
            return None
        return (self.current_value / self.quantity).quantize(_PRICE_QUANTUM, rounding=ROUND_HALF_UP)


class B3TesouroMovement(BaseModel):
    name: str
    action: B3FixedIncomeAction
    operation_date: date
    quantity: Decimal
    unit_price: Decimal

    model_config = ConfigDict(frozen=True)


class B3StockPosition(BaseModel):
    type: str
    code: str
    description: str
    tipo: str | None
    quantity: Decimal
    closing_price: Decimal | None
    current_value: Decimal | None

    model_config = ConfigDict(frozen=True)


COMPRA_VENDA_LABELS = {"Compra": TransactionActions.buy, "Venda": TransactionActions.sell}


class B3Trade(Trade):
    code: str = Field(alias="Código de Negociação")
    action: TransactionActions = Field(alias="Tipo de Movimentação")
    operation_date: date = Field(alias="Data do Negócio")
    quantity: Decimal = Field(alias="Quantidade")
    price: Decimal = Field(alias="Preço")

    @field_validator("action", mode="before")
    @classmethod
    def side(cls, value: str) -> TransactionActions:
        side = COMPRA_VENDA_LABELS.get(str(value).strip())
        if side is None:
            raise ValueError("Invalid trade action")
        return side

    @field_validator("code")
    @classmethod
    def ticker(cls, code: str) -> str:
        # Fractional trades use the round-lot ticker with a trailing F (UNIP6F).
        code = code.strip()
        if len(code) > 1 and code.endswith("F") and code[-2].isdigit():
            return code[:-1]
        return code

    @field_validator("operation_date", mode="before")
    @classmethod
    def trade_date(cls, value) -> date:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return datetime.strptime(str(value).strip(), "%d/%m/%Y").date()
