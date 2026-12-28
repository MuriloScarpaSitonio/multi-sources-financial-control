from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Literal, NotRequired, TypedDict

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.core.validators import FileExtensionValidator
from django.db import transaction

from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request

from expenses.models import BankAccount, ExpenseCategory, ExpenseMerchantPreference, ExpenseSource
from expenses.serializers import ExpenseSerializer

from . import jev
from .matching import Match, possible_matches
from .parser import Entry, normalize, parse_card, parse_checking

if TYPE_CHECKING:
    from authentication.models import CustomUser


class UploadData(TypedDict):
    account_id: int
    dry_run: bool
    checking: NotRequired[UploadedFile]
    card: NotRequired[UploadedFile]
    rows: NotRequired[object]


class ReviewedData(TypedDict):
    key: str
    description: str
    source: str
    category: str
    date: date
    value: Decimal


class PreviewRow(TypedDict):
    key: str
    file: str
    original: str
    original_date: str
    date: str
    amount: str
    number: int
    count: int
    source: str
    merchant: str
    description: str
    category: str
    confidence: dict[jev.SuggestionField, float]
    review: list[jev.SuggestionField]
    match: Match | None
    reason: str
    editable: bool
    included: bool


class PreviewResult(TypedDict):
    dry_run: Literal[True]
    rows: list[PreviewRow]


class ApplyResult(TypedDict):
    dry_run: Literal[False]
    purchases: int
    additional_installments: int
    skipped: int
    already_imported: int


type CreatedPurchase = tuple[Entry, ReviewedData, ExpenseCategory]


class InterUpload(serializers.Serializer):
    account_id = serializers.IntegerField(min_value=1)
    dry_run = serializers.BooleanField()
    checking = serializers.FileField(required=False, validators=[FileExtensionValidator(["ofx"])])
    card = serializers.FileField(required=False, validators=[FileExtensionValidator(["csv"])])
    rows = serializers.JSONField(required=False)

    def validate(self, attrs: UploadData) -> UploadData:
        uploads = [f for f in (attrs.get("card"), attrs.get("checking")) if f is not None]
        if not uploads:
            raise ValidationError("Envie a fatura CSV ou o extrato OFX.")
        if any(f.size > 10 * 1024 * 1024 for f in uploads):
            raise ValidationError("Arquivo muito grande (máx. 10 MB).")
        return attrs


class ReviewedRow(serializers.Serializer):
    key = serializers.CharField(max_length=255)
    description = serializers.CharField(max_length=300)
    source = serializers.CharField(max_length=100)
    category = serializers.CharField(max_length=100)
    date = serializers.DateField(input_formats=["iso-8601"])
    value = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.01"))


def _account(request: Request, account_id: int, *, lock: bool = False) -> BankAccount:
    accounts = request.user.bank_accounts.filter(is_active=True)
    if lock:
        accounts = accounts.select_for_update()
    account = accounts.filter(pk=account_id).first()
    if not account:
        raise ValidationError({"account_id": "Selecione uma conta ativa."})
    return account


def _existing(account: BankAccount, entries: Sequence[Entry]) -> set[str]:
    return set(
        account.expenses.filter(external_id__in=[e.external_id for e in entries]).values_list(
            "external_id", flat=True
        )
    )


def _source(entry: Entry, sources: Collection[str]) -> str:
    if entry.source in sources:
        return entry.source
    matches = [s for s in sources if normalize(s) == normalize(entry.source)]
    return matches[0] if len(matches) == 1 else ""


def _preview(
    account: BankAccount,
    entries: Sequence[Entry],
    categories: Sequence[str],
    sources: Collection[str],
) -> PreviewResult:
    existing = _existing(account, entries)
    matches = possible_matches(
        account,
        [
            e
            for e in entries
            if not e.reason
            and e.number == 1
            and e.external_id not in existing
            and _source(e, sources)
        ],
    )
    learned = {
        p.merchant: p
        for p in ExpenseMerchantPreference.objects.filter(
            user_id=account.user_id, merchant__in={e.merchant for e in entries if not e.reason}
        ).select_related("category")
    }
    rows: list[PreviewRow] = []
    pending: defaultdict[jev.SuggestionKey, set[str]] = defaultdict(set)
    lookups: list[tuple[PreviewRow, jev.SuggestionKey, set[str]]] = []
    for entry in entries:
        later = entry.number > 1
        reason = entry.reason or ("Já cadastrado" if entry.external_id in existing else "")
        editable = not reason
        match = matches.get(entry.external_id)
        if match:
            reason = "Possível duplicata"
        elif later and editable:
            reason = "Parcela posterior"
        row: PreviewRow = {
            "key": entry.external_id,
            "file": entry.file,
            "original": entry.original,
            "original_date": entry.date.isoformat(),
            "date": entry.expense_date.isoformat(),
            "amount": str(entry.amount),
            "number": entry.number,
            "count": entry.count,
            "source": _source(entry, sources),
            "merchant": entry.merchant,
            "description": entry.name,
            "category": "",
            "confidence": {},
            "review": [],
            "match": match,
            "reason": reason,
            "editable": editable,
            "included": not reason,
        }
        rows.append(row)
        if not editable:
            continue
        preference = learned.get(entry.merchant)
        missing = {"description", "category"}
        if preference:
            if preference.description and preference.description_streak >= 2:
                row["description"] = preference.description
                missing.remove("description")
            if (
                preference.category_id
                and preference.category_streak >= 2
                and preference.category.user_id == account.user_id
                and not preference.category.deleted
                and preference.category.name in categories
            ):
                row["category"] = preference.category.name
                missing.remove("category")
        key = jev.suggestion_key(entry)
        if missing and key and row["included"]:
            pending[key].update(missing)
            lookups.append((row, key, missing))

    choices = jev.suggest(account, categories, pending)
    for row, key, missing in lookups:
        for field, (value, score) in choices.get(key, {}).items():
            if field in missing:
                row[field] = value
                row["confidence"][field] = score
                if score < settings.INTER_JEV_CONFIDENCE:
                    row["review"].append(field)
    return {"dry_run": True, "rows": rows}


def _learn(user: CustomUser, items: Sequence[CreatedPurchase]) -> None:
    # One observation per purchase. Stable sort preserves file order on the same date.
    by_merchant: defaultdict[str, list[tuple[str, int]]] = defaultdict(list)
    for entry, row, category in sorted(items, key=lambda item: item[0].date):
        by_merchant[entry.merchant].append((row["description"], category.pk))
    for merchant, values in sorted(by_merchant.items()):
        pref, _ = ExpenseMerchantPreference.objects.select_for_update().get_or_create(
            user=user, merchant=merchant
        )
        for description, category_id in values:
            pref.description_streak = (
                pref.description_streak + 1
                if (pref.description and normalize(pref.description) == normalize(description))
                else 1
            )
            pref.category_streak = (
                pref.category_streak + 1 if (pref.category_id == category_id) else 1
            )
            pref.description = description
            pref.category_id = category_id
        pref.save()


def _row_error(key: str, detail: object) -> ValidationError:
    return ValidationError({"row": key, "errors": detail})


def _selected_rows(entries: Sequence[Entry], rows: object) -> dict[str, ReviewedData]:
    selection = serializers.ListField(
        child=serializers.DictField(), allow_empty=False, max_length=len(entries)
    )
    by_key = {e.external_id: e for e in entries}
    selected: dict[str, ReviewedData] = {}
    for raw in selection.run_validation(rows):
        serializer = ReviewedRow(data=raw)
        if not serializer.is_valid():
            raise _row_error(raw.get("key", ""), serializer.errors)
        row: ReviewedData = serializer.validated_data
        key = row["key"]
        if key not in by_key or key in selected or by_key[key].reason:
            raise _row_error(key, "Lançamento inválido, excluído ou repetido.")
        selected[key] = row
    return selected


@transaction.atomic
def _apply(
    request: Request,
    account_id: int,
    entries: Sequence[Entry],
    selected: dict[str, ReviewedData],
) -> ApplyResult:
    # Serialize simultaneous applies for this account before checking for existing keys.
    account = _account(request, account_id, lock=True)
    existing = _existing(account, entries)
    categories = {c.name: c for c in request.user.expense_categories.filter(deleted=False)}
    sources = set(request.user.expense_sources.filter(deleted=False).values_list("name", flat=True))
    created: list[CreatedPurchase] = []
    future = 0
    for entry in entries:
        key = entry.external_id
        if key not in selected or key in existing:
            continue
        row = selected[key]
        category = categories.get(row["category"])
        if not category:
            raise _row_error(key, {"category": "Selecione uma categoria ativa."})
        source = _source(entry, sources)
        if row["source"] not in sources or (source and source != row["source"]):
            raise _row_error(key, {"source": "Selecione uma fonte válida."})
        if entry.number == 1 and entry.date != row["date"]:
            raise _row_error(key, {"date": "A data diverge do lançamento original."})
        expense = ExpenseSerializer(
            data={
                "description": row["description"],
                "source": row["source"],
                "category": category.name,
                "bank_account_description": account.description,
                "created_at": row["date"].strftime("%d/%m/%Y"),
                "value": row["value"] * entry.installments,
                "installments": entry.installments,
                "is_fixed": False,
            },
            context={"request": request, "inter_external_id": key},
        )
        try:
            expense.is_valid(raise_exception=True)
            expense.save()
        except ValidationError as exc:
            raise _row_error(key, exc.detail) from exc
        created.append((entry, row, category))
        future += entry.installments - 1
    _learn(request.user, created)
    return {
        "dry_run": False,
        "purchases": len(created),
        "additional_installments": future,
        "skipped": len(entries) - len(created),
        "already_imported": len(selected) - len(created),
    }


def import_inter(request: Request) -> PreviewResult | ApplyResult:
    serializer = InterUpload(data=request.data)
    serializer.is_valid(raise_exception=True)
    data: UploadData = serializer.validated_data
    entries: list[Entry] = []
    if "card" in data:
        entries.extend(parse_card(data["card"].read()))
    if "checking" in data:
        entries.extend(parse_checking(data["checking"].read()))
    if not data["dry_run"]:
        selected = _selected_rows(entries, data.get("rows"))
        return _apply(request, data["account_id"], entries, selected)
    account = _account(request, data["account_id"])
    categories = list(
        ExpenseCategory.objects.filter(user=request.user, deleted=False)
        .order_by("name")
        .values_list("name", flat=True)
    )
    sources = set(
        ExpenseSource.objects.filter(user=request.user, deleted=False).values_list(
            "name", flat=True
        )
    )
    return _preview(account, entries, categories, sources)
