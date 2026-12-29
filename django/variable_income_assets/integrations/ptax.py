from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from http.client import HTTPException
from typing import Annotated

from pydantic import BaseModel, Field, OnErrorOmit, ValidationError, field_validator
from pydantic.dataclasses import dataclass

from ..fire_returns.sources import PTAX_URL, fetch_json


@dataclass(frozen=True)
class DailyPtax:
    buy: Decimal | None
    sell: Decimal | None


type Quote = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]


class _BcbQuote(BaseModel):
    timestamp: datetime = Field(alias="dataHoraCotacao")
    buy: Quote | None = Field(alias="cotacaoCompra", default=None)
    sell: Quote | None = Field(alias="cotacaoVenda", default=None)

    @field_validator("buy", "sell", mode="wrap")
    @classmethod
    def available_quote(cls, value, handler) -> Decimal | None:
        # A bad price on one side must not discard the other side.
        try:
            return handler(value)
        except ValidationError:
            return None


class _BcbResponse(BaseModel):
    value: list[OnErrorOmit[_BcbQuote]]


def fetch_daily_ptax(days: set[date]) -> dict[date, DailyPtax]:
    """Fetch the BCB daily close. Missing dates stay missing, including on partial outages."""
    by_year = defaultdict(list)
    for day in days:
        by_year[day.year].append(day)
    result = {}
    for requested in by_year.values():
        try:
            payload = fetch_json(
                f"{PTAX_URL}/CotacaoDolarPeriodo(dataInicial=@dataInicial,"
                "dataFinalCotacao=@dataFinalCotacao)",
                params={
                    "@dataInicial": min(requested).strftime("'%m-%d-%Y'"),
                    "@dataFinalCotacao": max(requested).strftime("'%m-%d-%Y'"),
                    "$select": "dataHoraCotacao,cotacaoCompra,cotacaoVenda",
                    "$format": "json",
                },
            )
            response = _BcbResponse.model_validate(payload)
        except (OSError, HTTPException, ValueError):
            continue
        for quote in response.value:
            day = quote.timestamp.date()
            if day in days:
                result[day] = DailyPtax(quote.buy, quote.sell)
    return result
