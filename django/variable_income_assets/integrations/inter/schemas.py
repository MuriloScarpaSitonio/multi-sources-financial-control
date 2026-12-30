import re
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field, ValidationInfo, field_validator
from pydantic_core import PydanticCustomError

from ...choices import TransactionActions
from ..trades.schemas import Trade


class InterTrade(Trade):
    code: str = Field(alias="Symbol", pattern=r"^[A-Z0-9./-]+$")
    action: TransactionActions = Field(alias="Action")
    quantity: Decimal = Field(alias="Quantity")
    price: Decimal = Field(alias="Price", gt=0)
    operation_date: date = Field(alias="Trade Date")

    @field_validator("action", mode="before")
    @classmethod
    def side(cls, value: str) -> str:
        if value not in ("Buy", "Sell"):
            raise ValueError("Invalid trade action")
        return value.upper()

    @field_validator("quantity", "price", mode="before")
    @classmethod
    def us_number(cls, value: str) -> str:
        # Only remove commas that separate groups of three digits.
        if not isinstance(value, str) or not re.fullmatch(
            r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", value
        ):
            raise ValueError("Invalid US number")
        return value.replace(",", "")

    @field_validator("quantity")
    @classmethod
    def shares(cls, value: Decimal, info: ValidationInfo) -> Decimal:
        if not value or (value < 0 and info.data.get("action") != TransactionActions.sell):
            raise ValueError("Invalid trade quantity")
        return value.copy_abs()

    @field_validator("operation_date", mode="before")
    @classmethod
    def trade_date(cls, value: str) -> date:
        return datetime.strptime(str(value), "%m/%d/%Y").date()


class InterPage(BaseModel):
    text: str = Field(repr=False, exclude=True)
    trades: list[InterTrade]


class InterConfirmation(BaseModel):
    pages: list[InterPage]

    @field_validator("pages")
    @classmethod
    def complete_document(cls, pages: list[InterPage]) -> list[InterPage]:
        document = " ".join(page.text for page in pages)
        labels = ("Inter Securities", "DriveWealth", "Transaction Confirmation")
        if not all(label in document for label in labels):
            raise PydanticCustomError(
                "inter_document", "O PDF não é uma confirmação de negociação do Inter."
            )
        footer = re.compile(r"\bPage (\d+) of (\d+)\b")
        numbered = footer.search(document)
        for number, page in enumerate(pages, 1):
            expected = [(str(number), str(len(pages)))]
            if not page.text or (numbered and footer.findall(page.text) != expected):
                raise PydanticCustomError(
                    "inter_page", f"Página {number} ausente, ilegível ou fora de sequência."
                )
        if not any(page.trades for page in pages):
            raise PydanticCustomError(
                "inter_empty", "Nenhuma negociação encontrada no PDF do Inter."
            )
        return pages
