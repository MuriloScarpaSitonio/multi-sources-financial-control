import json
from datetime import date
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

import pytest
from rest_framework.test import APIClient

from config.settings.base import BASE_API_URL

from ...integrations import ptax
from ...integrations.inter import import_service
from ...integrations.trades import handlers
from ...irpf_usd import build_usd_report
from ...models import AssetClosedOperation, AssetReadModel, Transaction
from ...service_layer.tasks import upsert_asset_read_model
from ..conftest import AssetMetaDataFactory, TransactionFactory
from .test__inter_parser import PDF
from .test__inter_rates import DAY, fill, holding

pytestmark = pytest.mark.django_db
URL = f"/{BASE_API_URL}assets/inter_import"


@pytest.fixture
def portfolio(user, monkeypatch):
    monkeypatch.setattr(timezone, "localdate", lambda: date(2026, 12, 29))
    assets = {}
    for code, rate in (("CHTR", "5.59"), ("URA", "5.37"), ("NXE", "5.11")):
        asset = holding(user, code, rate)
        if code == "CHTR":
            Transaction.objects.filter(asset=asset).update(quantity=Decimal("7.35123642"))
        AssetMetaDataFactory(
            code=code,
            type=asset.type,
            currency=asset.currency,
            current_price=21,
            current_price_updated_at=timezone.now(),
        )
        upsert_asset_read_model(asset_id=asset.pk)
        assets[code] = asset
    return assets


URA_BUY = {"fill_id": 4, "rate": "5.40"}


def upload(client, preview=False, overrides=None):
    data = {"dry_run": preview, "file": SimpleUploadedFile("trades.pdf", PDF.read_bytes())}
    if overrides is not None:
        data["rate_overrides"] = json.dumps(overrides)
    response = client.post(URL, data, format="multipart")
    assert response.status_code == 200, response.content[:200]
    assert response.data["dry_run"] is preview
    return response.data["reports"]["negociacoes"]["actions"]


def snapshot():
    return [
        list(model.objects.order_by("pk").values())
        for model in (Transaction, AssetClosedOperation, AssetReadModel)
    ]


def test_preview_apply_and_retry(client, portfolio, monkeypatch):
    monkeypatch.setattr(ptax, "fetch_daily_ptax", lambda days: pytest.fail("unexpected PTAX"))
    before = snapshot()
    preview = upload(client, True)
    assert [r["action"] for r in preview] == ["transaction_created"] * 7
    assert before == snapshot()
    result = upload(client)
    assert result == preview
    assert (
        Transaction.objects.filter(
            operation_date=DAY, current_currency_conversion_rate=Decimal("5.59")
        ).count()
        == 7
    )
    assert AssetClosedOperation.objects.filter(asset=portfolio["CHTR"]).count() == 1
    assert AssetReadModel.objects.get(
        write_model_pk=portfolio["URA"].pk
    ).quantity_balance == Decimal("42.6919179")
    assert upload(client) == []


def test_override_applies_only_to_one_execution(client, portfolio):
    before = snapshot()
    preview = upload(client, True, [URA_BUY])
    assert snapshot() == before
    assert preview == upload(client, overrides=[URA_BUY])
    assert len(preview) == 7
    for row in preview:
        tx = row["transaction"]
        manual = tx["fill_id"] == URA_BUY["fill_id"]
        if manual:
            assert row["code"] == "URA" and tx["quantity"] == "12"
        assert tx["current_currency_conversion_rate"] == ("5.40" if manual else "5.59")
        assert tx["rate_source"] == ("Manual" if manual else "CHTR")
    assert (
        Transaction.objects.filter(
            asset=portfolio["URA"],
            operation_date=DAY,
            current_currency_conversion_rate=Decimal("5.40"),
        ).count()
        == 1
    )
    assert upload(client, overrides=[dict(URA_BUY, rate="6.00")]) == []


def test_distinct_overrides_on_identical_executions(client, portfolio, monkeypatch):
    rows = [fill("URA", "BUY", 1), fill("URA", "SELL", 1), fill("URA", "BUY", 1)]
    monkeypatch.setattr(import_service, "parse_confirmation", lambda pdf: rows)
    edits = [{"fill_id": 2, "rate": "5.10"}, {"fill_id": 3, "rate": "5.40"}]
    preview = upload(client, True, edits)
    assert [r["transaction"]["current_currency_conversion_rate"] for r in preview] == [
        "5.37",
        "5.10",
        "5.40",
    ]
    assert preview == upload(client, overrides=edits)
    assert list(
        Transaction.objects.filter(asset=portfolio["URA"], operation_date=DAY)
        .order_by("pk")
        .values_list("current_currency_conversion_rate", flat=True)
    ) == [Decimal("5.37"), Decimal("5.10"), Decimal("5.40")]


def test_manual_rate_resolves_missing_ptax(client, portfolio, monkeypatch):
    monkeypatch.setattr(import_service, "parse_confirmation", lambda pdf: [fill("URA", "BUY", 1)])
    monkeypatch.setattr(ptax, "fetch_daily_ptax", lambda days: {})
    assert upload(client, True)[0]["action"] == "error"
    monkeypatch.setattr(ptax, "fetch_daily_ptax", lambda days: pytest.fail("unexpected PTAX"))
    edits = [{"fill_id": 1, "rate": "5.40"}]
    preview = upload(client, True, edits)
    assert preview[0]["action"] == "transaction_created"
    assert preview == upload(client, overrides=edits)


@pytest.mark.parametrize(
    "overrides",
    [
        [dict(URA_BUY, rate="1")],
        [dict(URA_BUY, rate="5.401")],
        [URA_BUY, URA_BUY],
        [dict(URA_BUY, fill_id=8)],
    ],
)
def test_bad_override_cannot_write(client, portfolio, overrides):
    before = snapshot()
    response = client.post(
        URL,
        {
            "dry_run": False,
            "file": SimpleUploadedFile("a.pdf", PDF.read_bytes()),
            "rate_overrides": json.dumps(overrides),
        },
        format="multipart",
    )
    assert response.status_code == 400
    assert snapshot() == before


def test_missing_symbol_and_oversell(client, portfolio):
    portfolio["NXE"].delete()
    Transaction.objects.filter(asset=portfolio["CHTR"]).update(quantity=Decimal("0.1"))
    actions = upload(client)
    assert [r["action"] for r in actions] == [
        "error",
        "error",
        "transaction_created",
        "transaction_created",
        "transaction_created",
        "skipped",
    ]


def test_apply_rechecks_saved_keys(client, portfolio):
    assert len(upload(client, True, [URA_BUY])) == 7
    TransactionFactory(
        asset=portfolio["CHTR"],
        action="SELL",
        price=Decimal("176.841"),
        quantity=7,
        operation_date=DAY,
        current_currency_conversion_rate=Decimal("5.59"),
    )
    result = upload(client, overrides=[URA_BUY])
    assert len(result) == 6
    assert [
        row["transaction"]["quantity"]
        for row in result
        if row["transaction"]["rate_source"] == "Manual"
    ] == ["12"]
    assert Transaction.objects.filter(operation_date=DAY).count() == 7


def test_unexpected_failure_rolls_back(client, portfolio, monkeypatch):
    before = snapshot()
    create = handlers._create_transaction

    def fail(**kwargs):
        create(**kwargs)
        raise RuntimeError("stop")

    monkeypatch.setattr(handlers, "_create_transaction", fail)
    with pytest.raises(RuntimeError, match="stop"):
        upload(client)
    assert before == snapshot()


def test_invalid_upload(client):
    for files in ([b"bad"], [PDF.read_bytes()] * 2):
        response = client.post(
            URL,
            {"file": [SimpleUploadedFile("a.pdf", b) for b in files], "dry_run": False},
            format="multipart",
        )
        assert response.status_code == 400
    assert APIClient().post(URL, {}).status_code in (401, 403)


def test_inter_report_uses_ptax_without_changing_portfolio(user, client, portfolio, monkeypatch):
    upload(client, overrides=[URA_BUY])
    before = snapshot()

    def fetch(days):
        assert DAY in days and date(2026, 12, 24) not in days
        return {d: ptax.DailyPtax(Decimal("5.1234"), Decimal("5.3333")) for d in days}

    monkeypatch.setattr(ptax, "fetch_daily_ptax", fetch)
    for _ in range(2):
        report = build_usd_report(user_pk=user.pk, year=2026)
        assert report.sales[portfolio["CHTR"].pk, 12].proceeds == Decimal("7.35123642") * Decimal(
            "176.841"
        ) * Decimal("5.3333")
        ura = report.positions[portfolio["URA"].pk]
        assert ura.brl == ura.usd * Decimal("5.1234")
    assert snapshot() == before


def test_missing_dry_run_cannot_write(client, portfolio):
    before = snapshot()
    response = client.post(
        URL, {"file": SimpleUploadedFile("a.pdf", PDF.read_bytes())}, format="multipart"
    )
    assert response.status_code == 400
    assert snapshot() == before


def test_failed_purchase_cannot_fund_later_sales(client, portfolio, monkeypatch):
    prior = date(2026, 12, 22)
    rows = [
        fill("URA", "SELL", 1),
        fill("NXE", "BUY", 1),
        fill("URA", "BUY", Decimal("10.000000001"), prior),
    ]
    monkeypatch.setattr(import_service, "parse_confirmation", lambda pdf: rows)
    monkeypatch.setattr(
        ptax, "fetch_daily_ptax", lambda days: {prior: ptax.DailyPtax(Decimal("6"), None)}
    )
    preview = upload(client, True)
    assert preview == upload(client)
    assert [r["action"] for r in preview] == ["error", "transaction_created", "transaction_created"]
    assert set(
        Transaction.objects.filter(operation_date=DAY).values_list(
            "current_currency_conversion_rate", flat=True
        )
    ) == {Decimal("5.37")}


def test_partial_close_reopen_and_missing_quote(client, portfolio, monkeypatch):
    asset = portfolio["URA"]
    Transaction.objects.filter(asset=asset).update(current_currency_conversion_rate=4)
    TransactionFactory(
        asset=asset, action="SELL", price=20, quantity=5, operation_date=date(2026, 1, 5)
    )
    TransactionFactory(
        asset=asset,
        action="BUY",
        price=100,
        quantity=5,
        current_currency_conversion_rate=6,
        operation_date=date(2026, 2, 2),
    )
    before, after, missing = date(2026, 12, 18), date(2026, 12, 21), date(2026, 12, 22)
    monkeypatch.setattr(
        ptax, "fetch_daily_ptax", lambda days: {after: ptax.DailyPtax(Decimal("5.78"), None)}
    )
    rows = [
        fill("URA", "SELL", 10, before),
        fill("UNKNOWN", "BUY", 1, before),
        fill("URA", "BUY", 5, after),
        fill("URA", "BUY", 5, missing),
        fill("UNKNOWN", "BUY", 2, missing),
        fill("URA", "SELL", 2),
        fill("URA", "BUY", 1),
    ]
    monkeypatch.setattr(import_service, "parse_confirmation", lambda pdf: rows)
    preview = upload(client, True)
    assert preview == upload(client)
    assert [r["code"] for r in preview if r["action"] == "skipped"] == ["UNKNOWN"]
    assert [r["transaction"]["operation_date"] for r in preview if r["action"] == "error"] == [
        missing.isoformat()
    ]
    assert list(
        Transaction.objects.filter(asset=asset, operation_date__gte=before)
        .order_by("operation_date", "pk")
        .values_list("current_currency_conversion_rate", flat=True)
    ) == [Decimal("5.00"), Decimal("5.78"), Decimal("5.78"), Decimal("5.78")]


def test_ambiguous_upload_cannot_write(client, portfolio):
    before = snapshot()
    for extra in (
        {"another": SimpleUploadedFile("b.pdf", PDF.read_bytes())},
        {"dry_run": ["true", "false"]},
    ):
        response = client.post(
            URL,
            {"file": SimpleUploadedFile("a.pdf", PDF.read_bytes()), "dry_run": False, **extra},
            format="multipart",
        )
        assert response.status_code == 400
        assert snapshot() == before
