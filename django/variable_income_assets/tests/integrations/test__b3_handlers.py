from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from django.utils import timezone

import pytest
from openpyxl import Workbook

from ...choices import (
    AssetObjectives,
    AssetTypes,
    Currencies,
    FixedIncomeIndexers,
    LiquidityTypes,
    PassiveIncomeEventTypes,
    PassiveIncomeTypes,
)
from ...integrations.b3.handlers import (
    B3ImportError,
    import_b3_fixed_income_positions,
    import_b3_negociacoes,
    import_b3_proventos,
    import_b3_renda_fixa_positions,
    normalize_fixed_income_indexer,
)
from ...models import (
    Asset,
    AssetClosedOperation,
    AssetMetaData,
    AssetReadModel,
    PassiveIncome,
    Transaction,
)
from ...service_layer.tasks import upsert_asset_read_model
from ..conftest import AssetFactory, AssetMetaDataFactory

pytestmark = pytest.mark.django_db

POSICAO_HEADER = [
    "Produto",
    "Instituição",
    "Emissor",
    "Código",
    "Indexador",
    "Tipo de regime",
    "Data de Emissão",
    "Vencimento",
    "Quantidade",
    "Quantidade Disponível",
    "Quantidade Indisponível",
    "Motivo",
    "Contraparte",
    "Preço Atualizado MTM",
    "Valor Atualizado MTM",
    "Preço Atualizado CURVA",
    "Valor Atualizado CURVA",
    "Preço Atualizado FECHAMENTO",
    "Valor Atualizado FECHAMENTO",
]

TD_POSICAO_HEADER = [
    "Produto",
    "Instituição",
    "Código ISIN",
    "Indexador",
    "Vencimento",
    "Quantidade",
    "Quantidade Disponível",
    "Quantidade Indisponível",
    "Motivo",
    "Valor Aplicado",
    "Valor bruto",
    "Valor líquido",
    "Valor Atualizado",
]

ACOES_HEADER = [
    "Produto",
    "Instituição",
    "Conta",
    "Código de Negociação",
    "CNPJ da Empresa",
    "Código ISIN / Distribuição",
    "Tipo",
    "Escriturador",
    "Quantidade",
    "Quantidade Disponível",
    "Quantidade Indisponível",
    "Motivo",
    "Preço de Fechamento",
    "Valor Atualizado",
]

FII_HEADER = [
    "Produto",
    "Instituição",
    "Conta",
    "Código de Negociação",
    "CNPJ do Fundo",
    "Código ISIN / Distribuição",
    "Tipo",
    "Administrador",
    "Quantidade",
    "Quantidade Disponível",
    "Quantidade Indisponível",
    "Motivo",
    "Preço de Fechamento",
    "Valor Atualizado",
]

ETF_HEADER = [column for column in FII_HEADER if column != "Administrador"]

NEGOCIACAO_HEADER = [
    "Data do Negócio",
    "Tipo de Movimentação",
    "Mercado",
    "Prazo/Vencimento",
    "Instituição",
    "Código de Negociação",
    "Quantidade",
    "Preço",
    "Valor",
]

MOV_HEADER = [
    "Entrada/Saída",
    "Data",
    "Movimentação",
    "Produto",
    "Instituição",
    "Quantidade",
    "Preço unitário",
    "Valor da Operação",
]

POSICAO_FILENAME = "posicao-2026-04-29-12-00-00.xlsx"
WORKBOOK_DT = datetime(2026, 4, 29, 12, 0, 0)


@pytest.mark.parametrize(
    ("raw", "expected"),
    (
        ("DI", FixedIncomeIndexers.cdi),
        ("CDI", FixedIncomeIndexers.cdi),
        ("SELIC", FixedIncomeIndexers.selic),
        ("IPCA", FixedIncomeIndexers.ipca),
        ("PREFIXADO", FixedIncomeIndexers.prefixed),
        ("PREFIXED", FixedIncomeIndexers.prefixed),
        (" desconhecido ", None),
        (None, None),
    ),
)
def test__normalizes_b3_indexer(raw, expected):
    assert normalize_fixed_income_indexer(raw) == expected


def _cdb_position_row(*, code: str = "CDB426DGCVL", issuer: str = "BANCO BMG S/A"):
    return [
        f"CDB - {issuer}",
        "INTER DTVM",
        issuer,
        code,
        "PREFIXADO",
        "DEPOSITADO",
        "29/04/2026",
        "30/04/2029",
        "10",
        "10",
        "-",
        "-",
        "-",
        "-",
        "-",
        "1100",
        "11000",
        "-",
        "-",
    ]


def _cdb_movimentacao_row(*, code: str = "CDB426DGCVL"):
    return [
        "Credito",
        "29/04/2026",
        "COMPRA / VENDA",
        f"CDB - {code}",
        "INTER DTVM",
        10,
        1000,
        10000,
    ]


def _fixed_income_maturity_row(
    *,
    code: str = "25L03967955",
    operation_date: str = "29/06/2026",
    movement_label: str = "VENCIMENTO",
):
    return [
        "Debito",
        operation_date,
        movement_label,
        f"LCI - {code} - BANCO INTER S/A",
        "INTER DTVM",
        1000000,
        "0.01",
        10000,
    ]


def _fixed_income_interest_row(*, code: str = "25L03967955"):
    return [
        "Credito",
        "29/06/2026",
        "PAGAMENTO DE JUROS",
        f"LCI - {code} - BANCO INTER S/A",
        "INTER DTVM",
        1000000,
        "0.00062816",
        "628.16",
    ]


def _build_posicao(
    tmp_path: Path,
    rows: list[list],
    td_rows: list[list] | None = None,
    acoes_rows: list[list] | None = None,
    fii_rows: list[list] | None = None,
    etf_rows: list[list] | None = None,
) -> str:
    path = tmp_path / POSICAO_FILENAME
    wb = Workbook()
    ws = wb.active
    ws.title = "Renda Fixa"
    ws.append(POSICAO_HEADER)
    for row in rows:
        ws.append(row)
    td_sheet = wb.create_sheet("Tesouro Direto")
    td_sheet.append(TD_POSICAO_HEADER)
    for row in td_rows or []:
        td_sheet.append(row)
    acoes_sheet = wb.create_sheet("Acoes")
    acoes_sheet.append(ACOES_HEADER)
    for row in acoes_rows or []:
        acoes_sheet.append(row)
    fii_sheet = wb.create_sheet("Fundo de Investimento")
    fii_sheet.append(FII_HEADER)
    for row in fii_rows or []:
        fii_sheet.append(row)
    if etf_rows is not None:
        etf_sheet = wb.create_sheet("ETF")
        etf_sheet.append(ETF_HEADER)
        for row in etf_rows:
            etf_sheet.append(row)
    wb.save(path)
    return str(path)


def _build_negociacao(tmp_path: Path, rows: list[list]) -> str:
    path = tmp_path / "negociacao.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Negociação"
    ws.append(NEGOCIACAO_HEADER)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return str(path)


def _build_movimentacao(tmp_path: Path, rows: list[list]) -> str:
    path = tmp_path / "movimentacao-2026-04-29-12-00-00.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Movimentação"
    ws.append(MOV_HEADER)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return str(path)


@pytest.fixture
def fixed_br_asset(user):
    asset = AssetFactory(
        code="CDB426DGCVL",
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
        liquidity_type=LiquidityTypes.at_maturity,
    )
    AssetMetaDataFactory(
        code="CDB426DGCVL",
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        current_price=Decimal("1000"),
        current_price_updated_at=timezone.make_aware(WORKBOOK_DT - timedelta(days=1)),
    )
    return asset


def test_existing_asset_stale_price_is_updated(
    tmp_path, user, fixed_br_asset, sync_assets_read_model
):
    posicao_path = _build_posicao(tmp_path, [_cdb_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert len(report["actions"]) == 1
    assert report["actions"][0]["action"] == "price_updated"
    assert report["actions"][0]["new_price"] == "1100"
    metadata = AssetMetaData.objects.get(code="CDB426DGCVL")
    assert metadata.current_price == Decimal("1100")
    fixed_br_asset.refresh_from_db()
    assert fixed_br_asset.indexer == FixedIncomeIndexers.cdi
    assert fixed_br_asset.maturity_date is None
    read_model = AssetReadModel.objects.get(write_model_pk=fixed_br_asset.pk)
    assert read_model.indexer == FixedIncomeIndexers.cdi
    assert read_model.maturity_date is None


def test_existing_asset_fresh_price_is_skipped(tmp_path, user, fixed_br_asset):
    metadata = AssetMetaData.objects.get(code="CDB426DGCVL")
    metadata.current_price_updated_at = timezone.make_aware(WORKBOOK_DT + timedelta(hours=1))
    metadata.save()
    posicao_path = _build_posicao(tmp_path, [_cdb_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert report["actions"][0]["action"] == "price_skipped"
    metadata.refresh_from_db()
    assert metadata.current_price == Decimal("1000")


def test_missing_asset_with_movimentacao_creates_asset_and_transaction(
    tmp_path, user, sync_assets_read_model
):
    posicao_path = _build_posicao(tmp_path, [_cdb_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [_cdb_movimentacao_row()])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        create_missing_assets=True,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert report["actions"][0]["action"] == "created"
    asset = Asset.objects.get(user=user, code="CDB426DGCVL")
    assert asset.type == AssetTypes.fixed_br
    assert asset.description == "CDB - BANCO BMG - venc 30/04/2029"
    assert asset.liquidity_type == LiquidityTypes.at_maturity
    assert asset.indexer == FixedIncomeIndexers.prefixed
    assert asset.maturity_date == date(2029, 4, 30)
    transaction = Transaction.objects.get(asset=asset)
    assert transaction.price == Decimal("1000")
    assert transaction.quantity == Decimal("10")
    # the created asset's price is seeded from the posição (not left at 0)
    metadata = AssetMetaData.objects.get(code="CDB426DGCVL", asset__isnull=True)
    assert metadata.current_price == Decimal("1100")


@pytest.mark.parametrize("movement_label", ["VENCIMENTO", "VENCIMENTO/RESGATE SALDO EM CONTA"])
def test_existing_matured_asset_absent_from_position_imports_redemption_and_interest(
    tmp_path, user, movement_label
):
    from ..conftest import TransactionFactory

    asset = AssetFactory(
        code="25L03967955",
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
        liquidity_type=LiquidityTypes.at_maturity,
        maturity_date=date(2026, 6, 29),
        indexer=FixedIncomeIndexers.prefixed,
    )
    AssetMetaDataFactory(
        code=asset.code,
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        current_price=Decimal("0.01"),
        current_price_updated_at=timezone.now(),
    )
    TransactionFactory(
        asset=asset,
        action="BUY",
        operation_date=date(2025, 12, 26),
        quantity=Decimal("1000000"),
        price=Decimal("0.01"),
    )
    upsert_asset_read_model(asset_id=asset.id)
    posicao_path = _build_posicao(tmp_path, [])
    movimentacao_path = _build_movimentacao(
        tmp_path,
        [
            _fixed_income_interest_row(),
            _fixed_income_maturity_row(movement_label=movement_label),
        ],
    )

    first_report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )
    second_report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    redemption = Transaction.objects.get(asset=asset, action="SELL")
    assert redemption.operation_date == date(2026, 6, 29)
    assert redemption.quantity == Decimal("1000000")
    assert redemption.price == Decimal("0.01")
    interest = PassiveIncome.objects.get(asset=asset)
    assert interest.type == PassiveIncomeTypes.interest
    assert interest.event_type == PassiveIncomeEventTypes.credited
    assert interest.operation_date == date(2026, 6, 29)
    assert interest.amount == Decimal("628.16")
    assert any(a["action"] == "transaction_created" for a in first_report["actions"])
    assert any(a["action"] == "income_created" for a in first_report["actions"])
    assert Transaction.objects.filter(asset=asset, action="SELL").count() == 1
    assert PassiveIncome.objects.filter(asset=asset).count() == 1
    assert AssetClosedOperation.objects.get(asset=asset).credited_incomes == Decimal("628.16")
    assert not any(a["action"].endswith("_created") for a in second_report["actions"])


@pytest.mark.parametrize("movement_label", ["VENCIMENTO", "VENCIMENTO/RESGATE SALDO EM CONTA"])
def test_existing_maturity_sell_with_different_price_is_not_duplicated(
    tmp_path, user, movement_label
):
    from ..conftest import TransactionFactory

    asset = AssetFactory(
        code="25H03552378",
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
        liquidity_type=LiquidityTypes.at_maturity,
        maturity_date=date(2026, 2, 19),
        indexer=FixedIncomeIndexers.prefixed,
    )
    AssetMetaDataFactory(
        code=asset.code,
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        current_price=Decimal("0.01"),
        current_price_updated_at=timezone.now(),
    )
    TransactionFactory(
        asset=asset,
        action="BUY",
        operation_date=date(2025, 8, 18),
        quantity=Decimal("1000000"),
        price=Decimal("0.01"),
    )
    TransactionFactory(
        asset=asset,
        action="SELL",
        operation_date=date(2026, 2, 19),
        quantity=Decimal("1000000"),
        price=Decimal("0.01064189"),
    )
    upsert_asset_read_model(asset_id=asset.id)
    posicao_path = _build_posicao(tmp_path, [])
    movimentacao_path = _build_movimentacao(
        tmp_path,
        [
            _fixed_income_maturity_row(
                code=asset.code, operation_date="19/02/2026", movement_label=movement_label
            )
        ],
    )

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert Transaction.objects.filter(asset=asset, action="SELL").count() == 1
    assert not any(a["action"] == "transaction_created" for a in report["actions"])


def test_missing_asset_is_skipped_when_create_missing_off(tmp_path, user, sync_assets_read_model):
    posicao_path = _build_posicao(tmp_path, [_cdb_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [_cdb_movimentacao_row()])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        create_missing_assets=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert report["actions"][0]["action"] == "skipped"
    assert "Criar ativos ausentes" in report["actions"][0]["reason"]
    assert not Asset.objects.filter(user=user, code="CDB426DGCVL").exists()


def test_missing_asset_without_movimentacao_is_skipped_by_default(tmp_path, user):
    posicao_path = _build_posicao(tmp_path, [_cdb_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        create_missing_assets=True,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert report["actions"][0]["action"] == "skipped"
    assert "sem linha de movimentação" in report["actions"][0]["reason"]
    assert not Asset.objects.filter(user=user, code="CDB426DGCVL").exists()


def test_missing_asset_without_movimentacao_with_fallback_uses_posicao_price(
    tmp_path, user, sync_assets_read_model
):
    posicao_path = _build_posicao(tmp_path, [_cdb_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        create_missing_assets=True,
        use_posicao_price_when_missing_movement=True,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert report["actions"][0]["action"] == "created"
    transaction = Transaction.objects.get(asset__user=user, asset__code="CDB426DGCVL")
    assert transaction.price == Decimal("1100")
    assert transaction.quantity == Decimal("10")


def test_dry_run_rolls_back(tmp_path, user, sync_assets_read_model):
    posicao_path = _build_posicao(tmp_path, [_cdb_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [_cdb_movimentacao_row()])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=True,
        create_missing_assets=True,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert report["dry_run"] is True
    assert report["actions"][0]["action"] == "created"
    assert not Asset.objects.filter(user=user, code="CDB426DGCVL").exists()


def _td_position_row(*, name: str = "Tesouro IPCA+ 2032", isin: str = "BRSTNCNTB7T1"):
    return [
        name,
        "INTER DTVM",
        isin,
        "IPCA",
        "15/08/2032",
        15.48,
        15.48,
        0,
        "-",
        44942.46,
        45390.59,
        45263.94,
        45390.59,
    ]


def _td_movimentacao_row(*, name: str = "Tesouro IPCA+ 2032"):
    return [
        "Credito",
        "30/04/2026",
        "Compra",
        name,
        "INTER DTVM",
        2.02,
        2959.59,
        5978.37,
    ]


@pytest.fixture
def td_asset(user):
    asset = AssetFactory(
        code="BRSTNCNTB7T1",
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
        liquidity_type=LiquidityTypes.at_maturity,
    )
    AssetMetaDataFactory(
        code="BRSTNCNTB7T1",
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        current_price=Decimal("2900"),
        current_price_updated_at=timezone.make_aware(WORKBOOK_DT - timedelta(days=1)),
    )
    return asset


def test_existing_td_asset_with_new_movement_creates_transaction(
    tmp_path, user, td_asset, sync_assets_read_model
):
    posicao_path = _build_posicao(tmp_path, [], td_rows=[_td_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [_td_movimentacao_row()])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    actions_by_kind = {a["action"] for a in report["actions"]}
    assert "price_updated" in actions_by_kind
    assert "transaction_created" in actions_by_kind
    assert Transaction.objects.filter(
        asset=td_asset,
        operation_date=date(2026, 4, 30),
        quantity=Decimal("2.02"),
        price=Decimal("2959.59"),
    ).exists()


def test_existing_td_asset_with_already_imported_movement_is_not_duplicated(
    tmp_path, user, td_asset, sync_assets_read_model
):
    from ..conftest import TransactionFactory

    TransactionFactory(
        asset=td_asset,
        action="BUY",
        operation_date=date(2026, 4, 30),
        quantity=Decimal("2.02"),
        price=Decimal("2959.59"),
    )
    posicao_path = _build_posicao(tmp_path, [], td_rows=[_td_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [_td_movimentacao_row()])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    actions_by_kind = [a["action"] for a in report["actions"]]
    assert actions_by_kind.count("transaction_created") == 0
    assert Transaction.objects.filter(asset=td_asset).count() == 1


def test_existing_td_asset_stale_price_is_updated(tmp_path, user, td_asset):
    posicao_path = _build_posicao(tmp_path, [], td_rows=[_td_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert len(report["actions"]) == 1
    assert report["actions"][0]["action"] == "price_updated"
    assert report["actions"][0]["code"] == "BRSTNCNTB7T1"
    metadata = AssetMetaData.objects.get(code="BRSTNCNTB7T1")
    assert metadata.current_price == Decimal("2932.2086563307")
    td_asset.refresh_from_db()
    assert td_asset.indexer == FixedIncomeIndexers.cdi
    assert td_asset.maturity_date is None


def test_missing_td_asset_with_movimentacao_creates_asset_and_transaction(
    tmp_path, user, sync_assets_read_model
):
    posicao_path = _build_posicao(tmp_path, [], td_rows=[_td_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [_td_movimentacao_row()])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        create_missing_assets=True,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert report["actions"][0]["action"] == "created"
    asset = Asset.objects.get(user=user, code="BRSTNCNTB7T1")
    assert asset.type == AssetTypes.fixed_br
    assert asset.description == "Tesouro IPCA+ 2032 - venc 15/08/2032"
    assert asset.indexer == FixedIncomeIndexers.ipca
    assert asset.maturity_date == date(2032, 8, 15)
    transaction = Transaction.objects.get(asset=asset)
    assert transaction.price == Decimal("2959.59")
    assert transaction.quantity == Decimal("2.02")
    # the created asset's price is seeded from the posição (not left at 0)
    metadata = AssetMetaData.objects.get(code="BRSTNCNTB7T1", asset__isnull=True)
    assert metadata.current_price > Decimal("0")


def test_missing_td_asset_without_movimentacao_is_skipped(tmp_path, user):
    posicao_path = _build_posicao(tmp_path, [], td_rows=[_td_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [])

    report = import_b3_fixed_income_positions(
        user_id=user.id,
        dry_run=False,
        create_missing_assets=True,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    assert report["actions"][0]["action"] == "skipped"
    assert "sem linha de movimentação" in report["actions"][0]["reason"]
    assert not Asset.objects.filter(user=user, code="BRSTNCNTB7T1").exists()


def _negotiation_row(*, code: str = "BBAS3"):
    return [
        "02/04/2026",
        "Compra",
        "Mercado à Vista",
        "-",
        "INTER DTVM",
        code,
        100,
        23.39,
        2339,
    ]


def test_negociacao_creates_transaction_for_existing_asset(tmp_path, user):
    AssetFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
    )
    AssetMetaDataFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        current_price=Decimal("21.71"),
        current_price_updated_at=timezone.now(),
    )
    from ...management.commands.sync_assets_cqrs import Command as Sync

    Sync().handle(user_ids=[user.id])
    negociacao_path = _build_negociacao(tmp_path, [_negotiation_row()])

    report = import_b3_negociacoes(user_id=user.id, dry_run=False, negociacao_path=negociacao_path)

    assert len(report["actions"]) == 1
    assert report["actions"][0]["action"] == "transaction_created"
    transaction = Transaction.objects.get(asset__user=user, asset__code="BBAS3")
    assert transaction.price == Decimal("23.39")
    assert transaction.quantity == Decimal("100")


def test_negociacao_skips_when_asset_not_in_db(tmp_path, user):
    negociacao_path = _build_negociacao(tmp_path, [_negotiation_row()])

    report = import_b3_negociacoes(user_id=user.id, dry_run=False, negociacao_path=negociacao_path)

    assert report["actions"][0]["action"] == "skipped"
    assert "ativo não cadastrado" in report["actions"][0]["reason"]
    assert not Transaction.objects.filter(asset__user=user).exists()


def test_negociacao_dedupes_already_imported_transactions(tmp_path, user):
    from ..conftest import TransactionFactory

    asset = AssetFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
    )
    TransactionFactory(
        asset=asset,
        action="BUY",
        operation_date=date(2026, 4, 2),
        quantity=Decimal("100"),
        price=Decimal("23.39"),
    )
    negociacao_path = _build_negociacao(tmp_path, [_negotiation_row()])

    report = import_b3_negociacoes(user_id=user.id, dry_run=False, negociacao_path=negociacao_path)

    assert all(a["action"] != "transaction_created" for a in report["actions"])
    assert Transaction.objects.filter(asset=asset).count() == 1


def test_negociacao_creates_asset_when_missing_with_posicao(tmp_path, user, sync_assets_read_model):
    acoes_row = [
        "BBAS3 - BCO BRASIL S.A.",
        "INTER DTVM",
        "4038379",
        "BBAS3",
        "00000000000191",
        "BRBBASACNOR3 - 337",
        "ON",
        "BANCO DO BRASIL S/A",
        971,
        971,
        "-",
        "-",
        21.71,
        21080.41,
    ]
    posicao_path = _build_posicao(tmp_path, [], acoes_rows=[acoes_row])
    negociacao_path = _build_negociacao(tmp_path, [_negotiation_row(code="BBAS3")])

    report = import_b3_negociacoes(
        user_id=user.id,
        dry_run=False,
        create_missing_assets=True,
        negociacao_path=negociacao_path,
        posicao_path=posicao_path,
    )

    actions = [a["action"] for a in report["actions"]]
    assert actions == ["asset_created", "transaction_created"]
    asset = Asset.objects.get(user=user, code="BBAS3")
    assert asset.type == AssetTypes.stock
    assert Transaction.objects.filter(asset=asset).count() == 1


def test_negociacao_creates_global_equity_from_international_etf_position(tmp_path, user):
    etf_row = [
        "TEST11 - Fundo de Índice Global",
        "INTER DTVM",
        "123456",
        "TEST11",
        "-",
        "-",
        "Internacional",
        100,
        100,
        "-",
        "-",
        23.50,
        2350,
    ]
    posicao_path = _build_posicao(tmp_path, [], etf_rows=[etf_row])
    negociacao_path = _build_negociacao(tmp_path, [_negotiation_row(code="TEST11")])

    report = import_b3_negociacoes(
        user_id=user.id,
        dry_run=False,
        create_missing_assets=True,
        negociacao_path=negociacao_path,
        posicao_path=posicao_path,
    )

    assert [a["action"] for a in report["actions"]] == ["asset_created", "transaction_created"]
    asset = Asset.objects.get(user=user, code="TEST11")
    assert asset.type == AssetTypes.equity_global
    assert asset.currency == Currencies.real
    transaction = Transaction.objects.get(asset=asset)
    assert transaction.action == "BUY"
    assert transaction.quantity == Decimal("100")
    assert transaction.price == Decimal("23.39")


def test_negociacao_skips_when_missing_and_no_posicao(tmp_path, user):
    negociacao_path = _build_negociacao(tmp_path, [_negotiation_row()])

    report = import_b3_negociacoes(user_id=user.id, dry_run=False, negociacao_path=negociacao_path)

    assert report["actions"][0]["action"] == "skipped"
    assert "Criar ativos ausentes" in report["actions"][0]["reason"]


def test_negociacao_dry_run_rolls_back(tmp_path, user):
    AssetFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
    )
    AssetMetaDataFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        current_price=Decimal("21.71"),
        current_price_updated_at=timezone.now(),
    )
    from ...management.commands.sync_assets_cqrs import Command as Sync

    Sync().handle(user_ids=[user.id])
    negociacao_path = _build_negociacao(tmp_path, [_negotiation_row()])

    report = import_b3_negociacoes(user_id=user.id, dry_run=True, negociacao_path=negociacao_path)

    assert report["dry_run"] is True
    assert report["actions"][0]["action"] == "transaction_created"
    assert not Transaction.objects.filter(asset__user=user).exists()


def test_invalid_posicao_filename_raises(tmp_path, user):
    bad = tmp_path / "not-a-posicao.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Renda Fixa"
    ws.append(POSICAO_HEADER)
    ws.append(_cdb_position_row())
    wb.save(bad)
    movimentacao_path = _build_movimentacao(tmp_path, [])

    with pytest.raises(B3ImportError, match="filename"):
        import_b3_fixed_income_positions(
            user_id=user.id,
            posicao_path=str(bad),
            movimentacao_path=movimentacao_path,
        )


def test_price_update_is_scoped_by_type_and_currency(tmp_path, user, fixed_br_asset):
    # A same-code metadata row of a different type must NOT be touched by the
    # fixed-income price update (AssetMetaData.code is not globally unique).
    decoy = AssetMetaDataFactory(
        code="CDB426DGCVL",
        type=AssetTypes.stock,
        currency=Currencies.real,
        current_price=Decimal("999"),
        current_price_updated_at=timezone.make_aware(WORKBOOK_DT - timedelta(days=1)),
    )
    posicao_path = _build_posicao(tmp_path, [_cdb_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [])

    import_b3_renda_fixa_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    updated = AssetMetaData.objects.get(
        code="CDB426DGCVL", type=AssetTypes.fixed_br, asset__isnull=True
    )
    assert updated.current_price == Decimal("1100")
    decoy.refresh_from_db()
    assert decoy.current_price == Decimal("999")  # untouched


def test_price_update_skips_self_custody_metadata(tmp_path, user, another_user, fixed_br_asset):
    # A same code/type/currency metadata row linked to a user's self-custody asset
    # (asset_id set) must NOT be touched — B3 updates only the global B3 row.
    custody_asset = AssetFactory(
        code="CDB426DGCVL",
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=another_user,
        liquidity_type=LiquidityTypes.at_maturity,
    )
    custody_meta = AssetMetaDataFactory(
        code="CDB426DGCVL",
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        asset=custody_asset,
        current_price=Decimal("888"),
        current_price_updated_at=timezone.make_aware(WORKBOOK_DT - timedelta(days=1)),
    )
    posicao_path = _build_posicao(tmp_path, [_cdb_position_row()])
    movimentacao_path = _build_movimentacao(tmp_path, [])

    import_b3_renda_fixa_positions(
        user_id=user.id,
        dry_run=False,
        posicao_path=posicao_path,
        movimentacao_path=movimentacao_path,
    )

    custody_meta.refresh_from_db()
    assert custody_meta.current_price == Decimal("888")  # untouched
    assert AssetMetaData.objects.get(
        code="CDB426DGCVL", type=AssetTypes.fixed_br, asset__isnull=True
    ).current_price == Decimal("1100")


def _neg_row(*, date: str, action: str, code: str, qty, price):
    return [
        date,
        action,
        "Mercado à Vista",
        "-",
        "INTER DTVM",
        code,
        qty,
        price,
        float(qty) * float(price),
    ]


def test_negociacoes_applied_chronologically_when_file_is_descending(tmp_path, user):
    # Existing asset with no holdings; the file lists the SELL (later date) BEFORE
    # the BUY (earlier date), as B3 reports do (most-recent-first). Without
    # chronological ordering the domain would reject the sell.
    AssetFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
    )
    AssetMetaDataFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        current_price=Decimal("21.71"),
        current_price_updated_at=timezone.now(),
    )
    from ...management.commands.sync_assets_cqrs import Command as Sync

    Sync().handle(user_ids=[user.id])

    negociacao_path = _build_negociacao(
        tmp_path,
        [
            _neg_row(date="05/04/2026", action="Venda", code="BBAS3", qty=50, price=25),
            _neg_row(date="01/04/2026", action="Compra", code="BBAS3", qty=100, price=20),
        ],
    )

    report = import_b3_negociacoes(user_id=user.id, dry_run=False, negociacao_path=negociacao_path)

    created = [a for a in report["actions"] if a["action"] == "transaction_created"]
    assert len(created) == 2
    assert Transaction.objects.filter(asset__user=user, asset__code="BBAS3").count() == 2


def test_negociacoes_oversell_is_reported_not_aborted(tmp_path, user):
    # Existing asset with no holdings; the file has only a SELL (partial history).
    # The domain rejects it, but the import must report it as an error and keep
    # going, not abort the whole run.
    AssetFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
    )
    AssetMetaDataFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        current_price=Decimal("21.71"),
        current_price_updated_at=timezone.now(),
    )
    from ...management.commands.sync_assets_cqrs import Command as Sync

    Sync().handle(user_ids=[user.id])

    negociacao_path = _build_negociacao(
        tmp_path,
        [_neg_row(date="01/04/2026", action="Venda", code="BBAS3", qty=10, price=20)],
    )

    report = import_b3_negociacoes(user_id=user.id, dry_run=False, negociacao_path=negociacao_path)

    errors = [a for a in report["actions"] if a["action"] == "error"]
    assert len(errors) == 1
    assert "vender" in errors[0]["reason"].lower()
    assert not Transaction.objects.filter(asset__user=user, asset__code="BBAS3").exists()


PROVENTOS_HEADER = [
    "Produto",
    "Pagamento",
    "Tipo de Evento",
    "Instituição",
    "Quantidade",
    "Preço unitário",
    "Valor líquido",
]


def _build_proventos(tmp_path: Path, rows: list[list]) -> str:
    path = tmp_path / "proventos-2026-06-12.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Proventos Recebidos"
    ws.append(PROVENTOS_HEADER)
    for row in rows:
        ws.append(row)
    wb.save(path)
    return str(path)


def test_proventos_creates_income_dedupes_and_skips_unknown(tmp_path, user):
    from ...management.commands.sync_assets_cqrs import Command as Sync

    asset = AssetFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
    )
    AssetMetaDataFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        current_price=Decimal("21.71"),
        current_price_updated_at=timezone.now(),
    )
    Sync().handle(user_ids=[user.id])
    yesterday = timezone.localdate() - timedelta(days=1)
    d = yesterday.strftime("%d/%m/%Y")
    rows = [
        [
            "BBAS3 - BANCO DO BRASIL S/A",
            d,
            "Juros Sobre Capital Próprio",
            "INTER",
            "100",
            1,
            "221.58",
        ],
        ["FOO11 - NAO CADASTRADO", d, "Rendimento", "INTER", "10", 1, "5.00"],
        # unmapped event type -> reported as skipped, doesn't abort the import
        ["DEBENTURE - X", d, "PAGAMENTO DE JUROS", "INTER", "1", 1, "3.00"],
    ]
    proventos_path = _build_proventos(tmp_path, rows)

    report = import_b3_proventos(user_id=user.id, dry_run=False, proventos_path=proventos_path)

    created = [a for a in report["actions"] if a["action"] == "income_created"]
    assert len(created) == 1 and created[0]["code"] == "BBAS3"
    assert any(a["action"] == "skipped" and a["code"] == "FOO11" for a in report["actions"])
    assert any(
        a["action"] == "unsupported_event"
        and a["code"] == "DEBENTURE"
        and "PAGAMENTO DE JUROS" in a["reason"]
        for a in report["actions"]
    )

    income = PassiveIncome.objects.get(asset__user=user, asset__code="BBAS3")
    assert income.type == PassiveIncomeTypes.jcp
    assert income.event_type == PassiveIncomeEventTypes.credited
    assert income.amount == Decimal("221.58")
    assert income.operation_date == yesterday

    # bulk_create skips the messagebus, so the read model is upserted explicitly
    read_model = AssetReadModel.objects.get(write_model_pk=asset.id)
    assert read_model.credited_incomes == Decimal("221.58")

    # re-running dedupes: BBAS3 is reported as already_exists, no new income
    report2 = import_b3_proventos(user_id=user.id, dry_run=False, proventos_path=proventos_path)
    assert any(a["action"] == "already_exists" and a["code"] == "BBAS3" for a in report2["actions"])
    assert all(a["action"] != "income_created" for a in report2["actions"] if a["code"] == "BBAS3")
    assert PassiveIncome.objects.filter(asset__user=user, asset__code="BBAS3").count() == 1
    read_model.refresh_from_db()
    assert read_model.credited_incomes == Decimal("221.58")  # unchanged


def test_proventos_does_not_import_fixed_br_income(tmp_path, user, mocker):
    asset = AssetFactory(
        code="CDB-INTER",
        type=AssetTypes.fixed_br,
        currency=Currencies.real,
        objective=AssetObjectives.dividend,
        user=user,
    )
    mocker.patch("variable_income_assets.service_layer.handlers.upsert_asset_read_model")
    payment_date = (timezone.localdate() - timedelta(days=1)).strftime("%d/%m/%Y")
    proventos_path = _build_proventos(
        tmp_path,
        [["CDB-INTER - CDB INTER", payment_date, "Rendimento", "INTER", "1", 1, "10.00"]],
    )

    report = import_b3_proventos(
        user_id=user.id,
        dry_run=False,
        proventos_path=proventos_path,
    )

    assert report["actions"][0]["action"] == "error"
    assert not PassiveIncome.objects.filter(asset=asset).exists()


def test_proventos_dry_run_persists_nothing(tmp_path, user):
    from ...management.commands.sync_assets_cqrs import Command as Sync

    asset = AssetFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        objective=AssetObjectives.growth,
        user=user,
    )
    AssetMetaDataFactory(
        code="BBAS3",
        type=AssetTypes.stock,
        currency=Currencies.real,
        current_price=Decimal("21.71"),
        current_price_updated_at=timezone.now(),
    )
    Sync().handle(user_ids=[user.id])
    d = (timezone.localdate() - timedelta(days=1)).strftime("%d/%m/%Y")
    proventos_path = _build_proventos(
        tmp_path, [["BBAS3 - BANCO DO BRASIL S/A", d, "Dividendo", "INTER", "100", 1, "10.00"]]
    )

    report = import_b3_proventos(user_id=user.id, dry_run=True, proventos_path=proventos_path)

    assert report["actions"][0]["action"] == "income_created"
    assert not PassiveIncome.objects.filter(asset__user=user, asset__code="BBAS3").exists()
    # the read-model upsert is rolled back too
    assert AssetReadModel.objects.get(write_model_pk=asset.id).credited_incomes == Decimal("0")


def test_negociacao_shared_usd_rows(
    user, another_user, stock_usa_asset, stock_usa_asset_metadata, sync_assets_read_model
):
    from ...integrations.b3.handlers import apply_negotiations
    from ...integrations.b3.schemas import B3StockNegotiation, TradeRate

    for owner, currency, kind in [
        (user, Currencies.real, AssetTypes.stock),
        (another_user, Currencies.dollar, AssetTypes.stock_usa),
    ]:
        AssetFactory(
            user=owner, code="OTHER", currency=currency, type=kind, objective=AssetObjectives.growth
        )
    day = date(2025, 1, 8)
    buy = B3StockNegotiation(code="URA", action="BUY", operation_date=day, quantity=1, price=10)
    sell = buy.model_copy(update={"action": type(buy.action).SELL, "quantity": Decimal(3)})
    missing = buy.model_copy(update={"code": "OTHER"})

    def run():
        return apply_negotiations(
            user=user,
            negotiations=[missing, missing, sell, buy, buy],
            position_by_code={},
            has_position_file=False,
            usd_rates={
                ("URA", day, action): TradeRate(Decimal("5.59"), "CHTR")
                for action in [buy.action, sell.action]
            },
        )

    actions = run()
    assert [r["action"] for r in actions] == [
        "skipped",
        "error",
        "transaction_created",
        "transaction_created",
    ]
    assert actions[-1]["transaction"]["rate_source"] == "CHTR"
    assert [r["action"] for r in run()] == ["skipped", "error"]
    assert (
        Transaction.objects.filter(
            asset=stock_usa_asset, current_currency_conversion_rate=Decimal("5.59")
        ).count()
        == 2
    )
    assert not Transaction.objects.filter(asset__code="OTHER").exists()
