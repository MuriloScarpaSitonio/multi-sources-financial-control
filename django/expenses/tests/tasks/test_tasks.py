from datetime import date
from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4

from django.apps import apps
from django.db import connection
from django.utils import timezone

import pytest
from dateutil.relativedelta import relativedelta

from authentication.choices import SubscriptionStatus

from ...adapters.sql import ExpenseRepository, RevenueRepository
from ...models import Expense, ExpenseTag, Revenue
from ...service_layer.tasks import (
    create_fixed_expenses_from_last_month,
    create_fixed_revenues_from_last_month,
    decrement_credit_card_bill_for_account,
)
from ...tasks import create_fixed_expenses_from_last_month_to_all_users
from ...tasks.bank_account import decrement_credit_card_bill_today

pytestmark = pytest.mark.django_db


@pytest.mark.usefixtures("expenses_w_installments", "fixed_expenses_wo_delta")
def test__create_fixed_expenses_from_last_month(user):
    # GIVEN
    today = timezone.localdate()
    fixed_qs = Expense.objects.filter(is_fixed=True)
    fixed_count = fixed_qs.count()
    non_fixed_qs = Expense.objects.filter(is_fixed=False)
    non_fixed_count = non_fixed_qs.count()

    # WHEN
    create_fixed_expenses_from_last_month(user_id=user.pk)

    # THEN
    latest_created_at = Expense.objects.only("created_at").latest("created_at").created_at
    assert latest_created_at.replace(day=1) == (today + relativedelta(years=1)).replace(day=1)

    assert fixed_qs.count() == fixed_count + 1

    assert non_fixed_count > 0
    assert non_fixed_count == non_fixed_qs.count()


@pytest.mark.freeze_time("2026-04-01 12:00")
def test__renew_schedule_created_after_previous_monthly_run(user, expense):
    expense.created_at = date(2026, 3, 31)
    expense.save()
    dto = expense.to_domain()
    dto.is_fixed = True
    repo = ExpenseRepository(user_id=user.pk)
    tail = repo.add_future_fixed_expenses(dto)[-1]
    assert tail.created_at == date(2027, 2, 28)
    tail.description = "Updated"
    tail.save()
    tag = ExpenseTag.objects.create(user=user, name="Monthly")
    tail.tags.add(tag)

    created = create_fixed_expenses_from_last_month(user_id=user.pk)

    assert [e.created_at for e in created] == [date(2027, 3, 31), date(2027, 4, 30)]
    for row in created:
        assert row.description == "Updated"
        assert row.recurring_id == expense.recurring_id
        assert row.bank_account_id == expense.bank_account_id
        assert list(row.tags.all()) == [tag]
    assert create_fixed_expenses_from_last_month(user_id=user.pk) == []
    assert Expense.objects.get(renew_on_day=31) == created[-1]


@pytest.mark.freeze_time("2026-03-01 12:00")
def test__changed_schedule_day_survives_short_month(user, fixed_expenses_wo_delta):
    first = fixed_expenses_wo_delta[0]
    dto = first.to_domain()
    dto.is_fixed = True
    dto.created_at = date(2026, 3, 31)
    repo = ExpenseRepository(user_id=user.pk)
    repo.update_future_fixed_expenses(dto, created_at_changed=True)

    assert Expense.objects.get(renew_on_day=31).created_at == date(2027, 2, 28)
    created = create_fixed_expenses_from_last_month(user_id=user.pk)
    assert [row.created_at for row in created] == [date(2027, 3, 31)]


@pytest.mark.freeze_time("2026-04-01 12:00")
def test__deleted_future_expenses_stay_deleted(user, fixed_expenses_wo_delta):
    first, second, *_ = fixed_expenses_wo_delta
    repo = ExpenseRepository(user_id=user.pk)
    repo.delete_future_fixed_expenses(second.to_domain())

    assert create_fixed_expenses_from_last_month(user_id=user.pk) == []
    assert set(Expense.objects.all()) == {first, second}


@pytest.mark.freeze_time("2026-04-01 12:00")
def test__create_fixed_revenues_from_last_month(user, revenue, bank_account):
    revenue.created_at = date(2026, 3, 15)
    revenue.save()
    repo = RevenueRepository(user_id=user.pk)
    repo.add_fixed_future_revenues(revenue.to_domain())
    balance = bank_account.amount

    created = create_fixed_revenues_from_last_month(user_id=user.pk)

    assert [r.created_at for r in created] == [date(2027, 3, 15), date(2027, 4, 15)]
    assert Revenue.objects.get(renew_on_day=15) == created[-1]
    bank_account.refresh_from_db()
    assert bank_account.amount == balance


@pytest.mark.freeze_time("2026-12-24 12:00")
def test__renew_existing_schedules_at_next_monthly_run(user, bank_account, freezer):
    user.subscription_status = SubscriptionStatus.ACTIVE
    user.is_personal_finances_module_enabled = True
    user.save()

    def legacy_series(last_date, count=12):
        recurring_id = uuid4()
        Expense.objects.bulk_create(
            Expense(
                user=user,
                bank_account=bank_account,
                value=10,
                description="Monthly",
                created_at=last_date - relativedelta(months=i),
                recurring_id=recurring_id,
                is_fixed=True,
            )
            for i in range(count)
        )
        return Expense.objects.filter(recurring_id=recurring_id)

    current = date(2026, 12, 15)
    active = [legacy_series(current, 23)]
    active.extend(legacy_series(current + relativedelta(months=i)) for i in (1, 2, 4, 11))
    ended = legacy_series(current - relativedelta(years=1))
    single = legacy_series(current + relativedelta(months=12), count=1)
    covered = legacy_series(current + relativedelta(months=13), count=18)
    covered.filter(created_at=date(2027, 6, 15)).delete()
    before = Expense.objects.count()

    migration = import_module("expenses.migrations.0023_recurring_renewal")
    migration.mark_existing_schedules(apps, SimpleNamespace(connection=connection))
    assert Expense.objects.count() == before
    freezer.move_to("2027-01-01 12:00")
    create_fixed_expenses_from_last_month_to_all_users()
    create_fixed_expenses_from_last_month_to_all_users()

    for series in active:
        dates = series.filter(created_at__gte=date(2027, 1, 1)).order_by("created_at")
        assert list(dates.values_list("created_at", flat=True)) == [
            date(2027, 1, 15) + relativedelta(months=i) for i in range(13)
        ]
    assert single.count() == 1
    assert ended.count() == 12
    assert covered.count() == 17
    assert not covered.filter(created_at=date(2027, 6, 15)).exists()


class TestDecrementCreditCardBillForAccount:
    def test__decrements_bank_account(self, user, bank_account, expenses_w_installments):
        # GIVEN
        previous_bank_account_amount = bank_account.amount
        expense1, expense2, expense3, expense4, expense5 = expenses_w_installments
        base_date = date(year=2023, month=3, day=5)

        # Associate expenses with bank account
        for exp in expenses_w_installments:
            exp.bank_account = bank_account
            exp.save()

        expense1.created_at = base_date - relativedelta(days=1)
        expense1.save()

        expense2.created_at = base_date - relativedelta(months=1)
        expense2.save()

        # should not include the current day because it'll be included in the next month
        expense3.created_at = base_date
        expense3.save()

        expense4.created_at = base_date
        expense4.save()

        expense5.created_at = base_date
        expense5.save()

        # WHEN
        decrement_credit_card_bill_for_account(bank_account=bank_account, base_date=base_date)

        # THEN
        bank_account.refresh_from_db()
        assert (
            previous_bank_account_amount - (expense1.value + expense2.value) == bank_account.amount
        )

    def test__end_of_march(self, user, bank_account, expenses_w_installments):
        # GIVEN
        previous_bank_account_amount = bank_account.amount
        expense1, expense2, expense3, expense4, expense5 = expenses_w_installments
        base_date = date(year=2023, month=3, day=30)

        # Associate expenses with bank account
        for exp in expenses_w_installments:
            exp.bank_account = bank_account
            exp.save()

        expense1.created_at = base_date - relativedelta(days=1)
        expense1.save()

        # should include even as 30 > 28
        expense2.created_at = date(year=2023, month=2, day=28)
        expense2.save()

        # should not include the current day because it'll be included in the next month
        expense3.created_at = base_date
        expense3.save()

        expense4.created_at = base_date
        expense4.save()

        expense5.created_at = base_date
        expense5.save()

        # WHEN
        decrement_credit_card_bill_for_account(bank_account=bank_account, base_date=base_date)

        # THEN
        bank_account.refresh_from_db()
        assert (
            previous_bank_account_amount - (expense1.value + expense2.value) == bank_account.amount
        )

    def test__january(self, user, bank_account, expenses_w_installments):
        # GIVEN
        previous_bank_account_amount = bank_account.amount
        expense1, expense2, expense3, expense4, expense5 = expenses_w_installments
        base_date = date(year=2023, month=1, day=2)

        # Associate expenses with bank account
        for exp in expenses_w_installments:
            exp.bank_account = bank_account
            exp.save()

        expense1.created_at = base_date - relativedelta(days=1)
        expense1.save()

        # should include even if another year
        expense2.created_at = date(year=2022, month=12, day=2)
        expense2.save()

        expense3.created_at = date(year=2022, month=12, day=31)
        expense3.save()

        # should not include the current day because it'll be included in the next month
        expense4.created_at = base_date
        expense4.save()

        expense5.created_at = date(year=2022, month=12, day=1)
        expense5.save()

        # WHEN
        decrement_credit_card_bill_for_account(bank_account=bank_account, base_date=base_date)

        # THEN
        bank_account.refresh_from_db()
        assert (
            previous_bank_account_amount - (expense1.value + expense2.value + expense3.value)
            == bank_account.amount
        )

    def test__only_decrements_expenses_for_specific_account(
        self, user, bank_account, second_bank_account, expenses_w_installments
    ):
        # GIVEN
        previous_bank_account_amount = bank_account.amount
        previous_second_account_amount = second_bank_account.amount
        expense1, expense2, expense3, expense4, expense5 = expenses_w_installments
        base_date = date(year=2023, month=3, day=5)

        # Associate some expenses with bank_account, some with second_bank_account
        expense1.bank_account = bank_account
        expense1.created_at = base_date - relativedelta(days=1)
        expense1.save()

        expense2.bank_account = second_bank_account  # Different account
        expense2.created_at = base_date - relativedelta(days=1)
        expense2.save()

        # WHEN
        decrement_credit_card_bill_for_account(bank_account=bank_account, base_date=base_date)

        # THEN
        bank_account.refresh_from_db()
        second_bank_account.refresh_from_db()

        # Only bank_account should be decremented
        assert previous_bank_account_amount - expense1.value == bank_account.amount
        # second_bank_account should be unchanged
        assert previous_second_account_amount == second_bank_account.amount


class TestDecrementCreditCardBillToday:
    @pytest.fixture(autouse=True)
    def set_user_subscription_active(self, user):
        """Task requires user to have ACTIVE subscription status."""
        user.subscription_status = SubscriptionStatus.ACTIVE
        user.save(update_fields=["subscription_status"])

    def test__processes_accounts_with_matching_billing_day(
        self, user, bank_account, expenses_w_installments
    ):
        # GIVEN
        today = timezone.localdate()
        bank_account.credit_card_bill_day = today.day
        bank_account.save()
        previous_amount = bank_account.amount

        expense = expenses_w_installments[0]
        expense.bank_account = bank_account
        expense.created_at = today - relativedelta(days=1)
        expense.save()

        # WHEN
        decrement_credit_card_bill_today()

        # THEN
        bank_account.refresh_from_db()
        assert previous_amount - expense.value == bank_account.amount

    def test__does_not_process_accounts_without_billing_day(
        self, user, bank_account, expenses_w_installments
    ):
        # GIVEN
        today = timezone.localdate()
        bank_account.credit_card_bill_day = None
        bank_account.save()
        previous_amount = bank_account.amount

        expense = expenses_w_installments[0]
        expense.bank_account = bank_account
        expense.created_at = today - relativedelta(days=1)
        expense.save()

        # WHEN
        decrement_credit_card_bill_today()

        # THEN
        bank_account.refresh_from_db()
        assert previous_amount == bank_account.amount

    def test__does_not_process_accounts_with_different_billing_day(
        self, user, bank_account, expenses_w_installments
    ):
        # GIVEN
        today = timezone.localdate()
        different_day = (today.day % 28) + 1  # A different day than today
        bank_account.credit_card_bill_day = different_day
        bank_account.save()
        previous_amount = bank_account.amount

        expense = expenses_w_installments[0]
        expense.bank_account = bank_account
        expense.created_at = today - relativedelta(days=1)
        expense.save()

        # WHEN
        decrement_credit_card_bill_today()

        # THEN
        bank_account.refresh_from_db()
        assert previous_amount == bank_account.amount

    def test__does_not_process_inactive_accounts(self, user, bank_account, expenses_w_installments):
        # GIVEN
        today = timezone.localdate()
        bank_account.credit_card_bill_day = today.day
        bank_account.is_active = False
        bank_account.save()
        previous_amount = bank_account.amount

        expense = expenses_w_installments[0]
        expense.bank_account = bank_account
        expense.created_at = today - relativedelta(days=1)
        expense.save()

        # WHEN
        decrement_credit_card_bill_today()

        # THEN
        bank_account.refresh_from_db()
        assert previous_amount == bank_account.amount

    def test__handles_end_of_month_billing_days(
        self, user, bank_account, expenses_w_installments, mocker
    ):
        # GIVEN
        # Mock today as Feb 28 (last day of Feb in non-leap year)
        mock_date = date(year=2023, month=2, day=28)
        mocker.patch("expenses.tasks.bank_account.timezone.localdate", return_value=mock_date)

        # Account with billing day 31 should be processed on Feb 28
        bank_account.credit_card_bill_day = 31
        bank_account.save()
        previous_amount = bank_account.amount

        expense = expenses_w_installments[0]
        expense.bank_account = bank_account
        expense.created_at = mock_date - relativedelta(days=1)
        expense.save()

        # WHEN
        decrement_credit_card_bill_today()

        # THEN
        bank_account.refresh_from_db()
        assert previous_amount - expense.value == bank_account.amount

    def test__processes_multiple_accounts(
        self, user, bank_account, second_bank_account, expenses_w_installments
    ):
        # GIVEN
        today = timezone.localdate()
        bank_account.credit_card_bill_day = today.day
        bank_account.save()
        second_bank_account.credit_card_bill_day = today.day
        second_bank_account.save()

        previous_amount1 = bank_account.amount
        previous_amount2 = second_bank_account.amount

        expense1 = expenses_w_installments[0]
        expense1.bank_account = bank_account
        expense1.created_at = today - relativedelta(days=1)
        expense1.save()

        expense2 = expenses_w_installments[1]
        expense2.bank_account = second_bank_account
        expense2.created_at = today - relativedelta(days=1)
        expense2.save()

        # WHEN
        decrement_credit_card_bill_today()

        # THEN
        bank_account.refresh_from_db()
        second_bank_account.refresh_from_db()
        assert previous_amount1 - expense1.value == bank_account.amount
        assert previous_amount2 - expense2.value == second_bank_account.amount
