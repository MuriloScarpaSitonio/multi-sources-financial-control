"""Optional preview suggestions. Never send files, amounts, dates or Pix recipients."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from itertools import batched
from time import monotonic
from typing import TYPE_CHECKING, Literal

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

import httpx2
from dateutil.relativedelta import relativedelta
from typesafe_sdk import Choice, Content, RetryPolicy, TypeSafeClient, TypeSafeError

from expenses.choices import CREDIT_CARD_SOURCE, PIX_SOURCE

from .parser import DEBIT_SOURCE, Entry, normalize

if TYPE_CHECKING:
    from expenses.models import BankAccount

type SuggestionKey = tuple[str, str]
type SuggestionField = Literal["description", "category"]
type Suggestions = dict[SuggestionKey, dict[SuggestionField, tuple[str, float]]]


# Keep likely numbers, payment references, dates, addresses and free-form notes local.
LABEL = re.compile(r"[^\W\d_][^\W\d_ '’&-]*(?:[ '’&-][^\W\d_]+)*")


def _label(text: str) -> bool:
    return bool(text and len(text) <= 60 and LABEL.fullmatch(text))


def _vocabulary(
    account: BankAccount, categories: Sequence[str]
) -> tuple[list[str], dict[str, list[str]]]:
    today = timezone.localdate()
    history = (
        account.expenses.filter(
            Q(installment_number__isnull=True) | Q(installment_number=1),
            Q(source__iexact=PIX_SOURCE) | Q(source__in=[CREDIT_CARD_SOURCE, DEBIT_SOURCE]),
            user_id=account.user_id,
            is_fixed=False,
            category__in=categories,
            created_at__range=(today - relativedelta(months=24), today),
        )
        .order_by("-created_at", "-pk")
        .values_list("description", "category", "source")
    )
    # Newest first: Counter preserves insertion order when frequencies tie.
    counts: Counter[str] = Counter()
    names: dict[str, str] = {}
    pairs: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for name, category, source in history:
        if not _label(name):
            continue
        key = normalize(name)
        counts[key] += 1
        if normalize(source) != "pix":
            names.setdefault(key, name)
            pairs[category][key] += 1
    # Pix can increase the rank of an existing card label, never introduce a recipient.
    labels = [names[key] for key, _ in counts.most_common() if key in names]
    examples = {
        category: [names[key] for key, _ in pairs[category].most_common(3)]
        for category in categories
        if _label(category)
    }
    return labels, examples


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W\d_]+", normalize(text))) - {
        "a",
        "o",
        "e",
        "de",
        "da",
        "do",
        "das",
        "dos",
    }


def _name_choices(merchant: str, vocabulary: Mapping[str, set[str]]) -> dict[str, str]:
    # Stable sorting keeps frequency and recency as tie-breakers, including
    # for the remaining slots when the merchant matches only a few names.
    words = _words(merchant)
    ranked = sorted(vocabulary, key=lambda label: len(words & vocabulary[label]), reverse=True)
    return {f"n{i}": name for i, name in enumerate(ranked[:100])}


def _choice(field: str, index: int, options: Mapping[str, Content]) -> Choice:
    return Choice(
        instructions=(
            f"Para a compra {index}, escolha {field} conforme os exemplos de despesas. "
            "Use none se não houver uma correspondência clara."
        ),
        criteria={**options, "none": "Sem correspondência"},
    )


def _predict(
    client: TypeSafeClient,
    batch: Sequence[tuple[SuggestionKey, set[str]]],
    vocabulary: Mapping[str, set[str]],
    categories: Mapping[str, str],
    criteria: Mapping[str, Content],
) -> Suggestions:
    state = {}
    questions: dict[str, Choice] = {}
    options: dict[str, tuple[SuggestionKey, SuggestionField, Mapping[str, str]]] = {}
    for index, ((merchant, hint), fields) in enumerate(batch):
        # Remove branch/terminal digits rather than exposing references.
        state[str(index)] = {"loja": re.sub(r"\d+", "", merchant).strip(), "ramo": hint}
        if "description" in fields and (names := _name_choices(merchant, vocabulary)):
            questions[f"name{index}"] = _choice("a descrição", index, names)
            options[f"name{index}"] = ((merchant, hint), "description", names)
        if "category" in fields and criteria:
            questions[f"category{index}"] = _choice("a categoria", index, criteria)
            options[f"category{index}"] = ((merchant, hint), "category", categories)
    if not questions:
        return {}

    answers = client.system_one(state=state, questions=questions).choices
    results: Suggestions = defaultdict(dict)
    for question, (key, field, choices) in options.items():
        answer = answers.get(question)
        if answer is None or not 0 <= answer.confidence <= 1:
            continue
        if value := choices.get(answer.choice):
            results[key][field] = (value, answer.confidence)
    return results


def suggest(
    account: BankAccount, categories: Sequence[str], pending: Mapping[SuggestionKey, set[str]]
) -> Suggestions:
    """Map each distinct (merchant, bank hint) to its choices and confidence."""
    if not pending or not settings.TYPESAFE_API_KEY:
        return {}
    labels, examples = _vocabulary(account, categories)
    vocabulary = {label: _words(label) for label in labels}
    cats = {f"c{i}": name for i, name in enumerate(examples)}
    criteria: dict[str, Content] = (
        {key: {"categoria": name, "exemplos": examples[name]} for key, name in cats.items()}
        if len(cats) <= 254
        else {}
    )
    results: Suggestions = {}
    # Keep preview responsive on large statements or slow connections.
    deadline = monotonic() + 15
    try:
        with TypeSafeClient(
            api_key=settings.TYPESAFE_API_KEY,
            model="jev-1.16.0",
            timeout=httpx2.Timeout(5, connect=2),
            retry=RetryPolicy(max_retries=0),
            compression=False,
        ) as client:
            for batch in batched(pending.items(), 8, strict=False):
                if monotonic() >= deadline:
                    break
                results.update(_predict(client, batch, vocabulary, cats, criteria))
    except (TypeSafeError, ValueError):
        # Keep completed batches and leave the remaining rows for manual review.
        pass
    return results


def suggestion_key(entry: Entry) -> SuggestionKey | None:
    if entry.source not in (CREDIT_CARD_SOURCE, DEBIT_SOURCE):
        return None
    if not _label(re.sub(r"\d+", "", entry.name).strip()):
        return None
    return entry.merchant, entry.hint if _label(entry.hint) else ""
