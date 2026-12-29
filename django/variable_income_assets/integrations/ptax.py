from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from http.client import HTTPException

from ..fire_returns.sources import PTAX_URL, fetch_json


@dataclass(frozen=True)
class DailyPtax:
    buy: Decimal | None
    sell: Decimal | None


def _quote(value: object) -> Decimal | None:
    try:
        rate = Decimal(str(value))
    except InvalidOperation:
        return None
    return rate if rate.is_finite() and rate > 0 else None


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
        except (OSError, HTTPException, ValueError):
            continue
        if not isinstance(payload, dict) or not isinstance(payload.get("value"), list):
            continue
        for row in payload["value"]:
            if not isinstance(row, dict):
                continue
            try:
                day = date.fromisoformat(str(row.get("dataHoraCotacao"))[:10])
            except ValueError:
                continue
            if day in days:
                result[day] = DailyPtax(
                    _quote(row.get("cotacaoCompra")), _quote(row.get("cotacaoVenda"))
                )
    return result
