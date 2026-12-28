"""Reversible preview matches for expenses without a bank identifier."""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Iterator, Mapping, Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, NotRequired, TypedDict

from django.db.models import Count, Q, Sum

from .parser import Entry, normalize

if TYPE_CHECKING:
    from expenses.models import BankAccount, Expense


class PairedCharge(TypedDict):
    date: str
    amount: str


class Match(TypedDict):
    description: str
    source: str
    category: str
    date: str
    total: str
    installments: int
    half: bool
    paired_with: NotRequired[PairedCharge]


type PurchaseKey = tuple[date, str, Decimal]


def _purchases(account: BankAccount, dates: set[date]) -> Iterator[tuple[Expense, Decimal]]:
    manual = account.expenses.filter(user_id=account.user_id, external_id__isnull=True)
    purchases = list(
        manual.filter(
            Q(installments_id__isnull=True) | Q(installment_number=1), created_at__in=dates
        )
        .only(
            "description",
            "source",
            "category",
            "value",
            "created_at",
            "installments_id",
            "installments_qty",
        )
        .order_by("pk")
    )
    # Only the first installment represents the purchase. Include later months
    # in the total even when they fall outside the uploaded date range.
    groups = {p.installments_id for p in purchases if p.installments_id}
    totals = {
        group: (count, total)
        for group, count, total in manual.filter(installments_id__in=groups)
        .order_by()
        .values_list("installments_id")
        .annotate(count=Count("pk"), total=Sum("value"))
    }
    for purchase in purchases:
        if not purchase.installments_id:
            yield purchase, purchase.value
        else:
            count, total = totals[purchase.installments_id]
            if count == purchase.installments_qty:
                yield purchase, total


def _details(purchase: Expense, total: Decimal, *, half: bool = False) -> Match:
    return {
        "description": purchase.description,
        "source": purchase.source,
        "category": purchase.category,
        "date": purchase.created_at.isoformat(),
        "total": str(total),
        "installments": purchase.installments_qty or 1,
        "half": half,
    }


def _match_pairs(
    entries: Sequence[Entry],
    available: Mapping[PurchaseKey, deque[Expense]],
    matches: dict[str, Match],
    *,
    day_offsets: tuple[int, ...],
) -> None:
    by_day: defaultdict[tuple[int, str], list[Entry]] = defaultdict(list)
    by_amount: defaultdict[tuple[int, str, str, Decimal], deque[Entry]] = defaultdict(deque)
    for entry in entries:
        if entry.external_id in matches or entry.count != 1:
            continue
        day = entry.date.toordinal()
        source = normalize(entry.source)
        by_day[day, source].append(entry)
        by_amount[day, source, entry.merchant, entry.amount].append(entry)

    for (purchase_date, source, total), purchases in available.items():
        day = purchase_date.toordinal()
        for entry in by_day.get((day, source), ()):
            if not purchases:
                break
            if entry.external_id in matches or entry.amount >= total:
                continue
            for offset in day_offsets:
                key = (day + offset, source, entry.merchant, total - entry.amount)
                partners = by_amount.get(key)
                while partners and partners[0].external_id in matches:
                    partners.popleft()
                if not partners:
                    continue
                # Two equal charges need distinct rows, even at the same merchant.
                partner = next(
                    (
                        p
                        for p in partners
                        if p.external_id != entry.external_id and p.external_id not in matches
                    ),
                    None,
                )
                if partner is None:
                    continue
                details = _details(purchases.popleft(), total)
                for row, other in ((entry, partner), (partner, entry)):
                    matches[row.external_id] = {
                        **details,
                        "paired_with": {
                            "date": other.date.isoformat(),
                            "amount": str(other.amount),
                        },
                    }
                break


def possible_matches(account: BankAccount, entries: Sequence[Entry]) -> dict[str, Match]:
    """Reserve individual matches first, then check the remaining charges in pairs."""
    available: defaultdict[PurchaseKey, deque[Expense]] = defaultdict(deque)
    for purchase, total in _purchases(account, {e.date for e in entries}):
        available[purchase.created_at, normalize(purchase.source), total].append(purchase)

    matches: dict[str, Match] = {}
    for half in (False, True):
        for entry in entries:
            if entry.external_id in matches:
                continue
            amount = entry.amount
            if half:
                amount = (amount / 2).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            total = amount * entry.installments
            candidates = available.get((entry.date, normalize(entry.source), total))
            if not candidates:
                continue
            matches[entry.external_id] = _details(candidates.popleft(), total, half=half)
    _match_pairs(entries, available, matches, day_offsets=(0,))
    _match_pairs(entries, available, matches, day_offsets=(-1, 1))
    return matches
