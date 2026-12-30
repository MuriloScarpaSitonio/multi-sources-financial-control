from datetime import date
from decimal import Decimal
from urllib.error import URLError

from variable_income_assets.integrations import ptax


def test_daily_quotes_preserve_both_sides(monkeypatch):
    calls = []
    day = date(2025, 1, 7)
    other = date(2025, 1, 9)

    def fetch(url, params):
        calls.append(params)
        if "2024" in params["@dataInicial"]:
            raise URLError("offline")
        return {
            "value": [
                {
                    "dataHoraCotacao": "2025-01-07 13:01",
                    "cotacaoCompra": 5.1234,
                    "cotacaoVenda": "5.1240",
                },
                {"dataHoraCotacao": "2025-01-08", "cotacaoCompra": 5},
                {"dataHoraCotacao": "2025-01-09", "cotacaoVenda": 5.01},
            ]
        }

    monkeypatch.setattr(ptax, "fetch_json", fetch)
    assert ptax.fetch_daily_ptax(set()) == {}
    assert not calls
    quotes = ptax.fetch_daily_ptax({day, other, date(2024, 1, 8)})
    assert len(calls) == 2
    assert set(quotes) == {day, other}
    assert quotes[day].buy == Decimal("5.1234")
    assert quotes[day].sell == Decimal("5.1240")
    assert quotes[other] == ptax.DailyPtax(None, Decimal("5.01"))


def test_wrong_date_and_bad_quotes_do_not_discard_valid_rows(monkeypatch):
    malformed = [
        None,
        {"dataHoraCotacao": "2025-01-07-garbage", "cotacaoCompra": 5},
        {"dataHoraCotacao": "2025-01-08", "cotacaoCompra": "NaN", "cotacaoVenda": "5.1234"},
        {"dataHoraCotacao": "2025-01-09", "cotacaoCompra": 5, "cotacaoVenda": -3},
    ]
    monkeypatch.setattr(ptax, "fetch_json", lambda *args, **kwargs: {"value": malformed})
    quotes = ptax.fetch_daily_ptax({date(2025, 1, d) for d in (7, 8, 9)})
    assert quotes == {
        date(2025, 1, 8): ptax.DailyPtax(None, Decimal("5.1234")),
        date(2025, 1, 9): ptax.DailyPtax(Decimal("5"), None),
    }
