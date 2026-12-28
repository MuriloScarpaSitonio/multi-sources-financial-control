from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from functools import partial
from typing import TYPE_CHECKING, TypedDict
from unittest.mock import Mock
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

import httpx2
import pytest
from dateutil.relativedelta import relativedelta

from authentication.tests.conftest import another_secrets, another_user  # noqa: F401
from config.settings.base import BASE_API_URL
from expenses.choices import CREDIT_CARD_SOURCE
from expenses.integrations.inter import jev
from expenses.models import Expense, ExpenseMerchantPreference

from ..conftest import ExpenseFactory

if TYPE_CHECKING:
    from pytest_django.fixtures import SettingsWrapper
    from rest_framework.response import Response
    from rest_framework.test import APIClient

    from authentication.models import CustomUser
    from expenses.integrations.inter.service import PreviewRow
    from expenses.models import BankAccount, ExpenseCategory


class UploadFiles(TypedDict):
    card: str
    checking: str


pytestmark = pytest.mark.django_db
URL = f"/{BASE_API_URL}expenses/inter_import"
HEADER = '\ufeff"Data","Lançamento","Categoria","Tipo","Valor"\n'
FOOD = '18/12/2026,IFOOD,RESTAURANTES,Compra à vista,"R$\xa054,90"\n'
FIRST = '31/10/2026,FARMACIA,SAUDE,Parcela 1/3,"R$ 40,00"\n'
LATER = FIRST.replace("1/3", "2/3")
PAYMENT = '07/12/2026,PAGTO DEBITO AUTOMATICO,OUTROS,Compra à vista,"-R$ 1.234,56"\n'


@pytest.fixture(autouse=True)
def jev_transport(settings: SettingsWrapper, monkeypatch: pytest.MonkeyPatch) -> Mock:
    settings.TYPESAFE_API_KEY = ""
    handler = Mock(side_effect=AssertionError("Unexpected Jev request"))
    monkeypatch.setattr(
        jev, "TypeSafeClient", partial(jev.TypeSafeClient, transport=httpx2.MockTransport(handler))
    )
    return handler


def jev_response(**answers: tuple[str, float]) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "model": "jev-1.16.0",
            "usage": {},
            "answers": {
                key: {
                    "type": "choice",
                    "choice": choice,
                    "confidence": score,
                    "probabilities": {choice: score, "none": 1 - score},
                }
                for key, (choice, score) in answers.items()
            },
        },
    )


def ofx(*items: tuple[str, str]) -> str:
    body = "".join(
        f"<STMTTRN><TRNTYPE>PAYMENT</TRNTYPE><DTPOSTED>20261210</DTPOSTED>"
        f"<TRNAMT>{amount}</TRNAMT><FITID>{i}</FITID><MEMO>{memo}</MEMO></STMTTRN>"
        for i, (amount, memo) in enumerate(items, 1)
    )
    return (
        "OFXHEADER:100\n<OFX><BANKID>077</BANKID><CURDEF>BRL</CURDEF>"
        f"<BANKTRANLIST>{body}</BANKTRANLIST></OFX>"
    )


def send(
    client: APIClient,
    account: BankAccount,
    card: str = "",
    checking: str = "",
    rows: list[dict[str, object]] | None = None,
) -> Response:
    data: dict[str, object] = {
        "account_id": account.pk,
        "dry_run": "true" if rows is None else "false",
    }
    if rows is not None:
        data["rows"] = json.dumps(rows)
    if card:
        data["card"] = SimpleUploadedFile("fatura.csv", (HEADER + card).encode())
    if checking:
        data["checking"] = SimpleUploadedFile("extrato.ofx", checking.encode())
    return client.post(URL, data, format="multipart")


def review(row: PreviewRow, **edits: str) -> dict[str, object]:
    return dict({**row, "category": "Alimentação", "value": row["amount"]}, **edits)


@pytest.mark.parametrize("payment", [PAYMENT, PAYMENT.replace("-R$", "R$")])
def test_card_bill_is_excluded_regardless_of_sign(
    client: APIClient, bank_account: BankAccount, payment: str
) -> None:
    card = payment + FOOD
    bill, purchase = send(client, bank_account, card=card).data["rows"]
    assert bill["reason"] == "Pagamento da fatura"
    assert not bill["included"] and not bill["editable"]
    assert purchase["included"]
    result = send(client, bank_account, card=card, rows=[review(bill, value="1234.56")])
    assert result.status_code == 400 and result.data["row"] == bill["key"]
    assert not bank_account.expenses.exists()


@pytest.mark.freeze_time("2026-12-20")
def test_preview_apply_retry(client: APIClient, bank_account: BankAccount) -> None:
    files: UploadFiles = {
        "card": FOOD * 2 + FIRST + LATER + PAYMENT,
        "checking": ofx(
            ("-12.10", 'Pix enviado: "Cp :12345678-Loja"'),
            ("-12.00", "Compra no debito: No estabelecimento Mercado"),
            ("-1100", "Pagamento efetuado: Debito Automatico Fatura Cartao Inter"),
            ("-300", "Debito B3: Nota"),
            ("10", "Pix enviado devolvido: Loja"),
            ("1234", "Pix recebido: Alguém"),
        ),
    }
    preview = send(client, bank_account, **files)
    assert preview.status_code == 200, preview.data
    rows = preview.data["rows"]
    assert [r["included"] for r in rows] == [True] * 3 + [False] * 2 + [True] * 2 + [False] * 4
    assert rows[0]["key"] != rows[1]["key"]
    assert rows[3]["date"] == "2026-11-30" and rows[3]["editable"]
    assert rows[5]["description"] == "Loja"
    assert rows[6]["source"] == "Cartão de débito"
    assert rows[4]["reason"] == rows[7]["reason"] == "Pagamento da fatura"
    assert not Expense.objects.exists() and not ExpenseMerchantPreference.objects.exists()

    final = [
        review(rows[0], description="Pizza"),
        review(rows[1], description="Sushi"),
        review(rows[2], value="20.00", category="Saúde"),
        review(rows[5]),
    ]
    response = send(client, bank_account, **files, rows=final)
    assert response.status_code == 200, response.data
    assert response.data["purchases"] == 4 and response.data["additional_installments"] == 2
    assert Expense.objects.count() == 6
    group = Expense.objects.filter(installments_qty=3).order_by("installment_number")
    assert [e.value for e in group] == [20, 20, 20]
    assert [e.external_id for e in group] == [rows[2]["key"], None, None]
    assert [e.created_at.day for e in group] == [31, 30, 31]
    bank_account.refresh_from_db()
    assert bank_account.amount == Decimal("9878.10")
    pref = ExpenseMerchantPreference.objects.get(merchant="ifood")
    assert (pref.description, pref.description_streak, pref.category_streak) == ("Sushi", 1, 2)
    assert ExpenseMerchantPreference.objects.get(merchant="farmacia").category_streak == 1
    assert send(client, bank_account, **files, rows=final).data["already_imported"] == 4
    assert Expense.objects.count() == 6
    bank_account.refresh_from_db()
    assert bank_account.amount == Decimal("9878.10")
    pref.refresh_from_db()
    assert pref.category_streak == 2
    fresh = send(client, bank_account, card=FOOD * 3).data["rows"]
    assert [r["editable"] for r in fresh] == [False, False, True]
    assert fresh[2]["category"] == "Alimentação" and fresh[2]["description"] == "IFOOD"


def test_later_only_and_account_scope(
    client: APIClient, bank_account: BankAccount, second_bank_account: BankAccount
) -> None:
    row = send(client, bank_account, card=LATER).data["rows"][0]
    assert not row["included"]
    for account in (bank_account, second_bank_account):
        response = send(client, account, card=LATER, rows=[review(row, date="2026-11-29")])
        assert response.status_code == 200, response.data
        item = account.expenses.get()
        assert item.installments_id is None and item.created_at.day == 29 and item.value == 40


@pytest.mark.parametrize("rows", ["{}", "[]", "[null]", '["invalid"]', "[{}, {}]"])
def test_apply_rejects_malformed_selection(
    client: APIClient, bank_account: BankAccount, rows: str
) -> None:
    result = client.post(
        URL,
        {
            "account_id": bank_account.pk,
            "dry_run": "false",
            "card": SimpleUploadedFile("fatura.csv", (HEADER + FOOD).encode()),
            "rows": rows,
        },
        format="multipart",
    )
    assert result.status_code == 400
    assert not bank_account.expenses.exists()


@pytest.mark.freeze_time("2026-12-20")
def test_invalid_review_rolls_back_all_rows(
    client: APIClient,
    user: CustomUser,
    bank_account: BankAccount,
    default_categories: list[ExpenseCategory],
) -> None:
    rows = send(client, bank_account, card=FOOD + FIRST + PAYMENT).data["rows"]
    first = review(rows[0])
    category = default_categories[0]
    category.deleted = True
    category.save()
    for bad in [
        review(rows[1], category=category.name),
        review(rows[1], value="0"),
        review(rows[1], source="Pix"),
        review(rows[1], date="2026-12-09"),
        review(rows[1], key="unknown"),
        review(rows[2], value="10"),
        first,
    ]:
        result = send(client, bank_account, card=FOOD + FIRST + PAYMENT, rows=[first, bad])
        assert result.status_code == 400, result.data
        assert result.data["row"] == bad["key"]
    bank_account.refresh_from_db()
    assert bank_account.amount == 10000
    assert not Expense.objects.exists() and not ExpenseMerchantPreference.objects.exists()


def test_invalid_files_account_and_missing_source(
    client: APIClient, bank_account: BankAccount, another_user: CustomUser
) -> None:
    assert send(client, bank_account).status_code == 400
    assert send(client, bank_account, card="bad row").status_code == 400
    assert send(client, bank_account, checking="fake").status_code == 400
    assert send(client, bank_account, card=FIRST.replace("1/3", "4/3")).status_code == 400
    assert send(client, bank_account, checking=ofx(("bad", "x"))).status_code == 400
    data = ofx(("-35.50", "Pagamento efetuado: Outra conta"))
    row = send(client, bank_account, checking=data).data["rows"][0]
    assert not row["source"] and row["included"]
    assert (
        send(client, bank_account, checking=data, rows=[review(row, source="Boleto")]).status_code
        == 200
    )
    bank_account.user = another_user
    bank_account.save()
    assert send(client, bank_account, card=FOOD).status_code == 400
    assert send(client, bank_account, checking=data, rows=[review(row)]).status_code == 400


def test_jev_is_optional_and_preview_only(
    client: APIClient,
    bank_account: BankAccount,
    user: CustomUser,
    settings: SettingsWrapper,
    jev_transport: Mock,
) -> None:
    settings.INTER_JEV_CONFIDENCE = 0.8
    for name, source, fixed, age in [
        ("Pizza", CREDIT_CARD_SOURCE, False, 1),
        ("Secret Recipient", "Pix", False, 1),
        ("Old", CREDIT_CARD_SOURCE, False, 26),
        ("Fixed", CREDIT_CARD_SOURCE, True, 1),
    ]:
        ExpenseFactory(
            user=user,
            bank_account=bank_account,
            description=name,
            source=source,
            created_at=timezone.localdate() - relativedelta(months=age),
            category="Alimentação",
            is_fixed=fixed,
            value=99,
        )
    send(client, bank_account, card=FOOD)
    assert not jev_transport.called
    settings.TYPESAFE_API_KEY = "test"

    def reply(request: httpx2.Request) -> httpx2.Response:
        assert request.headers["Authorization"] == "Bearer test"
        assert request.extensions["timeout"]["connect"] == 2
        assert request.extensions["timeout"]["read"] == 5
        body = json.loads(request.content)
        assert body["model"] == "jev-1.16.0"
        assert set(body["questions"]) == {"name0", "category0"}
        assert body["questions"]["name0"]["criteria"]["n0"] == "Pizza"
        for private in ("Secret", "Old", "Fixed", "54.90", "2026", "Recipient", "112233"):
            assert private not in request.content.decode()
        return jev_response(name0=("n0", 0.7), category0=("c0", 0.9))

    jev_transport.side_effect = reply
    files: UploadFiles = {
        "card": FOOD * 2,
        "checking": ofx(("-35.50", "Pix enviado: Cp :112233-Recipient")),
    }
    rows = send(client, bank_account, **files).data["rows"]
    assert rows[0]["description"] == rows[1]["description"] == "Pizza"
    assert rows[0]["review"] == ["description"]
    assert rows[0]["category"] == "Alimentação"
    assert not rows[2]["category"]
    assert send(client, bank_account, **files, rows=[review(rows[0])]).status_code == 200
    assert jev_transport.call_count == 1
    jev_transport.side_effect = [httpx2.Response(503)]
    row = send(client, bank_account, card=FOOD * 2).data["rows"][1]
    assert not row["category"] and row["description"] == "IFOOD"
    assert jev_transport.call_count == 2


@pytest.mark.parametrize(
    "failure", [httpx2.Response(200, json={"answers": {}}), httpx2.ReadTimeout("offline")]
)
def test_jev_keeps_completed_batches_on_failure(
    client: APIClient,
    bank_account: BankAccount,
    settings: SettingsWrapper,
    jev_transport: Mock,
    failure: httpx2.Response | httpx2.ReadTimeout,
) -> None:
    settings.TYPESAFE_API_KEY = "test"
    jev_transport.side_effect = [jev_response(category0=("c0", 0.9)), failure]
    card = "".join(FOOD.replace("IFOOD", f"LOJA {suffix}") for suffix in "ABCDEFGHI")
    rows = send(client, bank_account, card=card).data["rows"]
    assert jev_transport.call_count == 2
    assert rows[0]["category"] == "Alimentação"
    assert rows[-1]["included"] and not rows[-1]["category"]


@pytest.mark.freeze_time("2026-12-24")
def test_jev_includes_rare_word_matches_only_for_relevant_merchants(
    client: APIClient, bank_account: BankAccount, settings: SettingsWrapper, jev_transport: Mock
) -> None:
    settings.TYPESAFE_API_KEY = "test"
    manual(bank_account, "12", description="Café artesanal", created_at=date(2025, 10, 25))
    manual(bank_account, "13", description="Café privado", source="Pix")
    for i in range(100):
        name = f"Loja {chr(65 + i // 26)}{chr(65 + i % 26)}"
        manual(bank_account, "10", description=name)
        manual(bank_account, "11", description=name)

    def reply(request: httpx2.Request) -> httpx2.Response:
        questions = json.loads(request.content)["questions"]
        cafe = questions["name0"]["criteria"]
        other = questions["name1"]["criteria"]
        assert len(cafe) == len(other) == 101  # 100 names and the no-match option
        assert "Café artesanal" in cafe.values()
        assert "Café artesanal" not in other.values()
        assert "Café privado" not in cafe.values()
        assert questions["category0"]["criteria"] == questions["category1"]["criteria"]
        choice = next(key for key, label in cafe.items() if label == "Café artesanal")
        return jev_response(name0=(choice, 0.9), name1=(choice, 0.9))

    jev_transport.side_effect = reply
    card = FOOD.replace("IFOOD", "VILA CAFE-ARTESANAL") + FOOD.replace("IFOOD", "CAFETERIA")
    rows = send(client, bank_account, card=card).data["rows"]
    assert rows[0]["description"] == "Café artesanal"
    assert rows[1]["description"] != "Café artesanal"


def test_overlap_after_rename_and_split(client: APIClient, bank_account: BankAccount) -> None:
    first = ofx(("-100.00", "Compra no debito: No estabelecimento POSTO"))
    row = send(client, bank_account, checking=first).data["rows"][0]
    renamed = review(row, description="Gasolina", value="50.00")
    assert send(client, bank_account, checking=first, rows=[renamed]).data["purchases"] == 1
    second = ofx(
        ("-100.00", "Compra no debito: No estabelecimento POSTO"),
        ("-160.00", "Compra no debito: No estabelecimento POSTO"),
        ("25.00", "Credito Evento B3: Dividendos"),
    )
    old, new, credit = send(client, bank_account, checking=second).data["rows"]
    assert old["reason"] == "Já cadastrado" and not old["editable"]
    assert credit["reason"] == "Investimento" and not credit["editable"]
    assert new["included"] and new["description"] == "POSTO"
    result = send(
        client,
        bank_account,
        checking=second,
        rows=[
            renamed,
            review(new, description="Gasolina"),
        ],
    ).data
    assert result["purchases"] == result["already_imported"] == 1
    assert sorted(bank_account.expenses.values_list("value", flat=True)) == [50, 160]
    third = second.replace("<FITID>2", "<FITID>4")
    learned = send(client, bank_account, checking=third).data["rows"][1]
    assert learned["description"] == "Gasolina" and learned["category"] == "Alimentação"
    assert learned["amount"] == "160.00"
    assert ExpenseMerchantPreference.objects.get().description_streak == 2


@pytest.mark.freeze_time("2026-12-20")
def test_full_batch_with_synthetic_statement_and_invoice(
    client: APIClient, bank_account: BankAccount
) -> None:
    files: UploadFiles = {
        "card": FOOD * 27 + FIRST + FIRST.replace("1/3", "1/10") + LATER * 9 + PAYMENT,
        "checking": ofx(
            *([("-10.00", "Pix enviado: Loja")] * 23),
            *([("-12.50", "Compra no debito: Mercado")] * 2),
            *([("1.00", "Credito B3 Btb: Rendimentos")] * 53),
            *([("-50.00", "Debito Renda Fixa: Investimento")] * 31),
            *([("5.00", "Pix recebido: Loja")] * 24),
            *([("-100.00", "Pagamento efetuado: Fatura Cartao Inter")] * 3),
        ),
    }
    rows = send(client, bank_account, **files).data["rows"]
    assert len(rows) == 175
    selected = [review(row) for row in rows if row["included"]]
    assert len(selected) == 54
    result = send(client, bank_account, **files, rows=selected)
    assert result.data == {
        "dry_run": False,
        "purchases": 54,
        "additional_installments": 11,
        "already_imported": 0,
        "skipped": 121,
    }
    assert bank_account.expenses.count() == 65
    assert not bank_account.revenues.exists()
    assert not any(row["included"] for row in send(client, bank_account, **files).data["rows"])


def manual(account: BankAccount, value: str, **fields: object) -> Expense:
    return ExpenseFactory(
        user_id=account.user_id,
        bank_account=account,
        **{
            "created_at": date(2026, 12, 18),
            "description": "Jantar",
            "category": "Alimentação",
            "source": CREDIT_CARD_SOURCE,
            "value": Decimal(value),
            **fields,
        },
    )


def test_possible_duplicate_is_optional_and_local(
    client: APIClient, bank_account: BankAccount, settings: SettingsWrapper, jev_transport: Mock
) -> None:
    settings.TYPESAFE_API_KEY = "test"
    original = manual(bank_account, "54.90")
    row = send(client, bank_account, card=FOOD).data["rows"][0]
    assert not row["included"] and row["editable"]
    assert row["reason"] == "Possível duplicata"
    assert row["match"] == {
        "description": "Jantar",
        "category": "Alimentação",
        "date": "2026-12-18",
        "source": CREDIT_CARD_SOURCE,
        "total": "54.90",
        "installments": 1,
        "half": False,
    }
    assert not jev_transport.called
    assert not ExpenseMerchantPreference.objects.exists()
    # Explicitly including the row creates a distinct purchase, never alters the manual one.
    assert send(client, bank_account, card=FOOD, rows=[review(row)]).data["purchases"] == 1
    original.refresh_from_db()
    assert original.external_id is None and original.description == "Jantar"
    assert bank_account.expenses.count() == 2
    again = send(client, bank_account, card=FOOD).data["rows"][0]
    assert again["reason"] == "Já cadastrado" and not again["editable"]
    assert not again.get("match")


def test_exact_before_half_and_each_record_used_once(
    client: APIClient, bank_account: BankAccount
) -> None:
    manual(bank_account, "54.90")
    double = FOOD.replace("54,90", "109,80")
    rows = send(client, bank_account, card=double + FOOD * 2).data["rows"]
    assert [r["included"] for r in rows] == [True, False, True]
    manual(bank_account, "27.45")
    rows = send(client, bank_account, card=FOOD * 3).data["rows"]
    assert [r["included"] for r in rows] == [False, False, True]
    assert not rows[0]["match"]["half"] and rows[1]["match"]["half"]
    assert rows[1]["amount"] == "54.90"


@pytest.mark.parametrize("saved_day", [17, 18])
def test_consecutive_charges_match_one_saved_purchase(
    client: APIClient,
    bank_account: BankAccount,
    saved_day: int,
    settings: SettingsWrapper,
    jev_transport: Mock,
) -> None:
    settings.TYPESAFE_API_KEY = "test"
    original = manual(bank_account, "68.15", created_at=date(2026, 12, saved_day))
    earlier = FOOD.replace("18/12", "17/12").replace("54,90", "13,25").replace("IFOOD", "ifood")
    card = FOOD + earlier
    later, first = send(client, bank_account, card=card).data["rows"]
    assert not jev_transport.called
    for row, partner in ((later, first), (first, later)):
        assert row["editable"] and not row["included"]
        assert row["match"]["total"] == "68.15"
        assert row["match"]["paired_with"] == {"date": partner["date"], "amount": partner["amount"]}
    assert bank_account.expenses.count() == 1
    result = send(client, bank_account, card=card, rows=[review(first)])
    assert result.data["purchases"] == 1
    assert bank_account.expenses.exclude(pk=original.pk).get().value == Decimal("13.25")


def test_same_day_pairs_match_saved_installment_total_before_adjacent_charges(
    client: APIClient, bank_account: BankAccount
) -> None:
    group = uuid4()
    for i in range(2):
        manual(
            bank_account,
            "34.08",
            created_at=date(2026, 12, 18) + relativedelta(months=i),
            installments_id=group,
            installment_number=i + 1,
            installments_qty=2,
        )
    other = FOOD.replace("54,90", "13,26")
    card = other.replace("18/12", "17/12") + FOOD + other
    earlier, first, second = send(client, bank_account, card=card).data["rows"]
    assert earlier["included"]
    for row, partner in ((first, second), (second, first)):
        assert row["editable"] and not row["included"]
        assert row["match"]["total"] == "68.16"
        assert row["match"]["installments"] == 2
        assert row["match"]["paired_with"] == {"date": "2026-12-18", "amount": partner["amount"]}


def test_same_day_equal_amounts_require_two_distinct_charges(
    client: APIClient, bank_account: BankAccount
) -> None:
    manual(bank_account, "109.80")
    assert send(client, bank_account, card=FOOD).data["rows"][0]["included"]
    rows = send(client, bank_account, card=FOOD * 3).data["rows"]
    assert [row["included"] for row in rows] == [False, False, True]


def test_pair_requires_same_merchant_nearby_dates_and_unused_rows(
    client: APIClient, bank_account: BankAccount
) -> None:
    manual(bank_account, "68.15")
    earlier = FOOD.replace("18/12", "17/12").replace("54,90", "13,25")
    for other in (
        earlier.replace("IFOOD", "Outra loja"),
        earlier.replace("17/12", "16/12"),
        earlier.replace("17/12", "18/12").replace("IFOOD", "Outra loja"),
        earlier.replace("13,25", "13,26"),
    ):
        rows = send(client, bank_account, card=FOOD + other).data["rows"]
        assert all(row["included"] for row in rows)
    rows = send(client, bank_account, card=(earlier + FOOD) * 2).data["rows"]
    assert [row["included"] for row in rows] == [False, False, True, True]
    manual(bank_account, "54.90")
    rows = send(client, bank_account, card=earlier + FOOD).data["rows"]
    assert rows[0]["included"] and rows[1]["match"]["total"] == "54.90"


def test_match_requires_same_account_source_and_day(
    client: APIClient, bank_account: BankAccount, second_bank_account: BankAccount
) -> None:
    manual(second_bank_account, "54.90")
    manual(bank_account, "54.90", created_at=date(2026, 12, 17))
    manual(bank_account, "54.90", source="Pix")
    manual(bank_account, "54.90", external_id="another-import")
    assert send(client, bank_account, card=FOOD).data["rows"][0]["included"]
    manual(bank_account, "27.46", created_at=date(2026, 12, 10), source="PIX")
    checking = ofx(("-54.91", "Pix enviado: Loja"), ("-27.46", "Pagamento efetuado: Outra conta"))
    pix, other = send(client, bank_account, checking=checking).data["rows"]
    assert not pix["included"] and pix["match"]["half"]
    assert other["included"] and not other.get("match")


def test_match_uses_complete_installment_total_and_purchase_date(
    client: APIClient, bank_account: BankAccount
) -> None:
    group = uuid4()
    for i, amount in enumerate(["40.00", "39.99", "40.01"]):
        manual(
            bank_account,
            amount,
            created_at=date(2026, 10, 31) + relativedelta(months=i),
            installments_id=group,
            installment_number=i + 1,
            installments_qty=3,
        )
    full = FIRST.replace("Parcela 1/3", "Compra à vista").replace("40,00", "120,00")
    for card in (FIRST, full):
        row = send(client, bank_account, card=card).data["rows"][0]
        assert not row["included"] and row["match"]["total"] == "120.00"
        assert row["match"]["installments"] == 3
    following = full.replace("31/10", "30/11").replace("120,00", "39,99")
    assert send(client, bank_account, card=following).data["rows"][0]["included"]
    assert send(client, bank_account, card=LATER).data["rows"][0]["reason"] == "Parcela posterior"
