from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import transaction
from django.utils import timezone

from dateutil.relativedelta import relativedelta

if TYPE_CHECKING:
    from ...models import Expense, Revenue


@transaction.atomic
def create_fixed_entities_from_last_month(
    user_id: int, model: type[Expense] | type[Revenue]
) -> list[Expense | Revenue]:
    today = timezone.localdate()
    month = today.replace(day=1)
    horizon = month + relativedelta(years=1)
    # Lock the last scheduled occurrence. A retry sees the marker on the new last row.
    tails = (
        model.objects.select_for_update(of=("self",))
        .filter(
            user_id=user_id,
            is_fixed=True,
            recurring_id__isnull=False,
            renew_on_day__isnull=False,
            bank_account__is_active=True,
            created_at__lt=horizon,
        )
        .prefetch_related("tags")
    )

    created = []
    for tail in tails:
        values = {
            field.attname: getattr(tail, field.attname)
            for field in model._meta.concrete_fields
            if not field.primary_key and field.name not in ("created_at", "renew_on_day")
        }
        tags = list(tail.tags.all())
        # Only append. Never recreate a skipped month or write into a past month.
        start = max(month, tail.created_at.replace(day=1) + relativedelta(months=1))
        pending = []
        while start <= horizon:
            date = start + relativedelta(day=tail.renew_on_day)
            if date >= today:
                pending.append(model(created_at=date, **values))
            start += relativedelta(months=1)

        pending[-1].renew_on_day = tail.renew_on_day
        tail.renew_on_day = None
        tail.save(update_fields=["renew_on_day"])
        rows = model.objects.bulk_create(pending)
        if tags:
            for row in rows:
                row.tags.set(tags)
        created.extend(rows)

    return created
