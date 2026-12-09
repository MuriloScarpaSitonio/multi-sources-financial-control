from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
)

from authentication import serializers as serializer_module
from authentication.serializers import FirePreferencesSerializer, PlanningPreferencesSerializer
from config.settings.base import BASE_API_URL

from ..choices import SubscriptionStatus
from ..models import IntegrationSecret
from .conftest import default_stripe_subscription_updated_at

UserModel = get_user_model()
pytestmark = pytest.mark.django_db


URL = f"/{BASE_API_URL}" + "users"


def test__create(api_client, mocker):
    # GIVEN
    m = mocker.patch("authentication.views.mailing.dispatch_activation_email")
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_201_CREATED
    assert response.json()["email"] == data["email"]

    user = UserModel.objects.get(email="murilo2@gmail.com")
    assert not user.is_active
    assert not user.is_personal_finances_module_enabled
    assert not user.is_investments_module_enabled
    assert not user.is_investments_integrations_module_enabled
    assert not user.credit_card_bill_day
    assert user.check_password(data["password"])
    assert m.call_args.kwargs == {"user": user}


def test__create__do_not_set_readonly_fields(api_client, mocker):
    # GIVEN
    mocker.patch("authentication.views.mailing.dispatch_activation_email")
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "is_personal_finances_module_enabled": True,
        "is_investments_module_enabled": True,
        "is_investments_integrations_module_enabled": True,
        "subscription_ends_at": "2999-12-31",
        "subscription_status": SubscriptionStatus.ACTIVE,
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_201_CREATED

    user = UserModel.objects.get(email=data["email"])
    assert not user.is_active
    assert not user.is_personal_finances_module_enabled
    assert not user.is_investments_module_enabled
    assert not user.is_investments_integrations_module_enabled
    assert user.subscription_ends_at is None
    assert user.subscription_status == SubscriptionStatus.INACTIVE


def test__create__same_email(api_client, user):
    # GIVEN
    data = {"username": "murilo2", "email": user.email, "password": "1234", "password2": "1234"}

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {"email": ["Um usuário com esse email já existe"]}


def test__create__same_username(api_client, user):
    # GIVEN
    data = {
        "username": user.username,
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_201_CREATED


@pytest.mark.parametrize("password_data", ({}, {"password": "5555"}, {"password2": "5555"}))
def test__create__wo_passwords(api_client, user, password_data):
    # GIVEN
    data = {"username": user.username, "email": "murilo2@gmail.com", **password_data}

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {"password": ["A senha é obrigatória"]}


def test__create__diff_passwords(api_client):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "5678",
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {"password": ["As senhas não são iguais"]}


def test__create__validate_classes_in_config(api_client):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "murilo",
        "password2": "murilo",
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {"password": ["The password is too similar to the username."]}


def test__create__with_cei_secrets(api_client):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "secrets": {"cpf": "75524399047"},
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_201_CREATED
    assert response.json()["email"] == data["email"]

    secrets = IntegrationSecret.objects.get(user__email=data["email"])
    assert secrets.cpf == data["secrets"]["cpf"]


def test__create__with_kucoin_secrets(api_client):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "secrets": {
            "kucoin_api_key": "test",
            "kucoin_api_secret": "test",
            "kucoin_api_passphrase": "test",
        },
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_201_CREATED
    assert response.json()["email"] == data["email"]

    secrets = IntegrationSecret.objects.get(user__email=data["email"])
    assert secrets.kucoin_api_key == data["secrets"]["kucoin_api_key"]
    assert secrets.kucoin_api_secret == data["secrets"]["kucoin_api_secret"]
    assert secrets.kucoin_api_passphrase == data["secrets"]["kucoin_api_passphrase"]


@pytest.mark.parametrize(
    "secrets_data",
    (
        {"kucoin_api_key": "test"},
        {"kucoin_api_key": "test", "kucoin_api_secret": "test"},
        {"kucoin_api_key": "test", "kucoin_api_passphrase": "str"},
        {"kucoin_api_secret": "test"},
        {"kucoin_api_secret": "test", "kucoin_api_passphrase": "test"},
        {"kucoin_api_passphrase": "test"},
    ),
)
def test__not_create__by_enforcing_kucoin_constraint(api_client, secrets_data):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "secrets": secrets_data,
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {
        "secrets": {
            "kucoin": ["Todos os segredos da KuCoin devem ser nulos ou ter um valor válido."]
        }
    }


def test__create__with_binance_secrets(api_client):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "secrets": {"binance_api_key": "test", "binance_api_secret": "test"},
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_201_CREATED
    assert response.json()["email"] == data["email"]

    secrets = IntegrationSecret.objects.get(user__email=data["email"])
    assert secrets.binance_api_secret == data["secrets"]["binance_api_secret"]
    assert secrets.binance_api_key == data["secrets"]["binance_api_key"]


@pytest.mark.parametrize(
    "secrets_data", ({"binance_api_key": "test"}, {"binance_api_secret": "test"})
)
def test__not_create__by_enforcing_binance_constraint(api_client, secrets_data):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "secrets": secrets_data,
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {
        "secrets": {
            "binance": ["Todos os segredos da Binance devem ser nulos ou ter um valor válido."]
        }
    }


@pytest.mark.parametrize("cpf", ("1", "11111111111"))
def test__create__invalid_cpf(api_client, cpf):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "secrets": {"cpf": cpf},
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {"secrets": {"cpf": ["CPF inválido"]}}


def test__create__validate_cpf_uniqueness(api_client, user):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "secrets": {"cpf": user.secrets.cpf},
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {"secrets": {"cpf": ["Um usuário com esse CPF já existe"]}}


def test__create__credit_card_bill_day(api_client):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "credit_card_bill_day": 5,
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_201_CREATED

    user = UserModel.objects.get(email=data["email"])
    assert user.credit_card_bill_day == 5


@pytest.mark.parametrize("day", (-1, 0, 32))
def test__create__credit_card_bill_day__invalid(api_client, day):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "password": "1234",
        "password2": "1234",
        "credit_card_bill_day": day,
    }

    # WHEN
    response = api_client.post(URL, data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST


def test__retrieve(client, user):
    # GIVEN
    user.subscription_ends_at = timezone.localtime() + timedelta(days=1)
    user.save()

    # WHEN
    response = client.get(f"{URL}/{user.pk}")

    # THEN
    assert response.json() == {
        "id": user.pk,
        "username": user.username,
        "email": user.email,
        "subscription_status": SubscriptionStatus.TRIALING,
        "has_binance_integration": False,
        "has_cei_integration": True,
        "has_kucoin_integration": False,
        "is_personal_finances_module_enabled": True,
        "is_investments_module_enabled": True,
        "is_investments_integrations_module_enabled": True,
        "trial_will_end_message": "O período de testes termina em 23 hora(s)",
        "stripe_subscription_updated_at": timezone.localtime(
            default_stripe_subscription_updated_at
        ).isoformat(),
        "credit_card_bill_day": 5,
        "planning_preferences": {"show_galeno": False},
        "date_of_birth": None,
    }


def test__retrieve__unauthorized(api_client, user):
    # GIVEN

    # WHEN
    response = api_client.get(f"{URL}/{user.pk}")

    # THEN
    assert response.status_code == HTTP_401_UNAUTHORIZED


def test__not_found__other_user(client, user_with_binance_integration):
    # GIVEN

    # WHEN
    response = client.put(f"{URL}/{user_with_binance_integration.pk}", data={"name": "test"})

    # THEN
    assert response.status_code == HTTP_404_NOT_FOUND


def test__update(client, user):
    # GIVEN
    data = {
        "username": "murilo2",
        "email": "murilo2@gmail.com",
        "secrets": {"cpf": "75524399047"},
        "credit_card_bill_day": 10,
    }

    # WHEN
    response = client.put(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK

    user.refresh_from_db()
    assert response.json()["email"] == user.email
    assert data["secrets"]["cpf"] == user.secrets.cpf
    assert data["credit_card_bill_day"] == user.credit_card_bill_day


@pytest.mark.parametrize(
    "password_data", ({"password": "5555"}, {"password": "5555", "password2": "5555"})
)
def test__update__do_not_set_password(client, user, password_data):
    # GIVEN
    old_password = user.password
    data = {"username": "murilo2", "email": "murilo2@gmail.com", **password_data}

    # WHEN
    response = client.put(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK

    user.refresh_from_db()
    assert user.password == old_password


def test__partial_update(client, user):
    # GIVEN
    old_cpf = user.secrets.cpf
    data = {
        "email": "murilo2@gmail.com",
        "is_personal_finances_module_enabled": False,
        "is_investments_module_enabled": False,
        "is_investments_integrations_module_enabled": False,
        "subscription_ends_at": None,
        "subscription_status": SubscriptionStatus.ACTIVE,
        "credit_card_bill_day": 4,
    }

    # WHEN
    response = client.patch(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK

    user.refresh_from_db()
    assert response.json()["email"] == user.email == "murilo2@gmail.com"
    assert old_cpf == user.secrets.cpf
    assert user.is_personal_finances_module_enabled
    assert user.is_investments_module_enabled
    assert user.is_investments_integrations_module_enabled
    assert user.subscription_ends_at is not None
    assert user.subscription_status == SubscriptionStatus.TRIALING
    assert data["credit_card_bill_day"] == user.credit_card_bill_day


@pytest.mark.parametrize(
    "password_data", ({"password": "5555"}, {"password": "5555", "password2": "5555"})
)
def test__partial_update__do_not_set_password(client, user, password_data):
    # GIVEN
    old_password = user.password

    # WHEN
    response = client.patch(f"{URL}/{user.pk}", data=password_data)

    # THEN
    assert response.status_code == HTTP_200_OK

    user.refresh_from_db()
    assert user.password == old_password


def test__change_password(client, user):
    # GIVEN
    old_password = user.password
    data = {"old_password": "1X<ISRUkw+tuK", "password": "abcd", "password2": "abcd"}

    # WHEN
    response = client.patch(f"{URL}/{user.pk}/change_password", data=data)

    # THEN
    user.refresh_from_db()
    assert response.status_code == HTTP_204_NO_CONTENT
    assert old_password != user.password


def test__change_password__diff__new(client, user):
    # GIVEN
    data = {"old_password": "1X<ISRUkw+tuK", "password": "abcd", "password2": "abcde"}

    # WHEN
    response = client.patch(f"{URL}/{user.pk}/change_password", data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {"password": ["As senhas não são iguais"]}


def test__change_password__diff__old(client, user):
    # GIVEN
    data = {"old_password": "abcd", "password": "abcd", "password2": "abcd"}

    # WHEN
    response = client.patch(f"{URL}/{user.pk}/change_password", data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {"old_password": ["A senha antiga está incorreta"]}


def test__change_password__validate_classes_in_config(client, user):
    # GIVEN
    data = {"old_password": "1X<ISRUkw+tuK", "password": "murilo", "password2": "murilo"}

    # WHEN
    response = client.patch(f"{URL}/{user.pk}/change_password", data=data)

    # THEN
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json() == {"password": ["The password is too similar to the username."]}


def test__change_password__not_found(client, user_with_binance_integration):
    # GIVEN

    # WHEN
    response = client.patch(f"{URL}/{user_with_binance_integration.pk}/change_password", data={})

    # THEN
    assert response.status_code == HTTP_404_NOT_FOUND


def test__unauthorized__inactive(client, user):
    # GIVEN
    user.is_active = False
    user.save()

    # WHEN
    response = client.get(f"{URL}/{user.pk}")

    # THEN
    assert response.status_code == HTTP_401_UNAUTHORIZED


def test__partial_update__planning_preferences__one_over_n(client, user):
    # GIVEN
    data = {"planning_preferences": {"selected_method": "one_over_n"}}

    # WHEN
    response = client.patch(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences["selected_method"] == "one_over_n"


def test__partial_update__planning_preferences__one_over_n_with_galeno(client, user):
    # GIVEN
    user.planning_preferences = {"selected_method": "one_over_n"}
    user.save()
    data = {"planning_preferences": {"show_galeno": True}}

    # WHEN
    response = client.patch(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences["show_galeno"] is True


def test__partial_update__planning_preferences__fire_inputs(client, user):
    # GIVEN
    data = {
        "planning_preferences": {
            "selected_method": "fire",
            "fire": {
                "withdrawal_rate": 3.5,
                "target_years": 45,
                "monthly_expenses_override": 12500,
                "exclude_ifix_from_sim": True,
            },
        }
    }

    # WHEN
    response = client.patch(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences["selected_method"] == "fire"
    assert user.planning_preferences["fire"] == {
        "withdrawal_rate": 3.5,
        "target_years": 45,
        "monthly_expenses_override": 12500.0,
        "excluded_return_categories": ["FII"],
    }


def test__partial_update__planning_preferences__merges_fire_inputs(client, user):
    # GIVEN
    user.planning_preferences = {
        "selected_method": "fire",
        "fire": {
            "withdrawal_rate": 3.5,
            "target_years": 45,
            "monthly_expenses_override": 12500,
            "exclude_ifix_from_sim": False,
        },
    }
    user.save()
    data = {
        "planning_preferences": {
            "fire": {
                "monthly_expenses_override": None,
                "exclude_ifix_from_sim": True,
            }
        }
    }

    # WHEN
    response = client.patch(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences == {
        "selected_method": "fire",
        "fire": {
            "withdrawal_rate": 3.5,
            "target_years": 45,
            "monthly_expenses_override": None,
            "excluded_return_categories": ["FII"],
        },
    }


def test__partial_update__planning_preferences__fire_proxy_fields(client, user):
    response = client.patch(
        f"{URL}/{user.pk}",
        data={
            "planning_preferences": {
                "selected_method": "fire",
                "fire": {
                    "sampling_method": "contiguous_12_month_blocks",
                    "us_equity_proxy": "VTI",
                    "global_equity_proxy": "VWRL",
                    "crypto_proxy": "CMBI10",
                    "excluded_return_categories": ["FII", "FIXED_IPCA"],
                    "historical_series_overrides": {"FIXED_SELIC:IMA_S": "CDI"},
                    "historical_series_fallbacks": {"FIXED_IPCA:IMA_B_5_PLUS": "IBOV"},
                },
            }
        },
        content_type="application/json",
    )

    assert response.status_code == HTTP_200_OK
    assert response.json()["planning_preferences"]["fire"] == {
        "sampling_method": "contiguous_12_month_blocks",
        "us_equity_proxy": "VTI",
        "global_equity_proxy": "VWRL",
        "crypto_proxy": "CMBI10",
        "excluded_return_categories": ["FII", "FIXED_IPCA"],
        "historical_series_overrides": {"FIXED_SELIC:IMA_S": "CDI"},
        "historical_series_fallbacks": {"FIXED_IPCA:IMA_B_5_PLUS": "IBOV"},
    }
    response = client.patch(
        f"{URL}/{user.pk}",
        data={"planning_preferences": {"fire": {"historical_series_fallbacks": {}}}},
        content_type="application/json",
    )
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences["fire"]["historical_series_fallbacks"] == {}
    assert user.planning_preferences["fire"]["historical_series_overrides"] == {
        "FIXED_SELIC:IMA_S": "CDI"
    }


def test__retrieve__translates_and_persists_legacy_ifix_preference(client, user):
    user.planning_preferences = {
        "selected_method": "fire",
        "fire": {"exclude_ifix_from_sim": True},
    }
    user.save(update_fields=("planning_preferences",))

    response = client.get(f"{URL}/{user.pk}")

    assert response.status_code == HTTP_200_OK
    fire = response.json()["planning_preferences"]["fire"]
    assert fire["excluded_return_categories"] == ["FII"]
    assert "exclude_ifix_from_sim" not in fire
    user.refresh_from_db()
    assert user.planning_preferences["fire"] == fire


@pytest.mark.parametrize(
    ("selected_method", "preferences", "expected"),
    (
        (
            "dividends_only",
            {
                "yield_override": 7.5,
                "monthly_savings_override": 12_000,
                "monthly_expenses_override": 18_000,
            },
            {
                "yield_override": 7.5,
                "monthly_savings_override": 12_000.0,
                "monthly_expenses_override": 18_000.0,
            },
        ),
        (
            "one_over_n",
            {
                "target_depletion_age": 92,
                "monthly_savings_override": 10_000,
                "monthly_expenses_override": 17_000,
            },
            {
                "target_depletion_age": 92,
                "monthly_savings_override": 10_000.0,
                "monthly_expenses_override": 17_000.0,
            },
        ),
        (
            "vpw",
            {
                "target_age": 98,
                "stock_return": 6.5,
                "bond_return": 3.5,
                "stock_allocation_override": 65,
                "monthly_savings_override": 9_000,
                "monthly_expenses_override": 16_000,
            },
            {
                "target_age": 98,
                "stock_return": 6.5,
                "bond_return": 3.5,
                "stock_allocation_override": 65.0,
                "monthly_savings_override": 9_000.0,
                "monthly_expenses_override": 16_000.0,
            },
        ),
    ),
)
def test__partial_update__planning_preferences__remaining_strategy_inputs(
    client, user, selected_method, preferences, expected
):
    # GIVEN
    data = {
        "planning_preferences": {
            "selected_method": selected_method,
            selected_method: preferences,
        }
    }

    # WHEN
    response = client.patch(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences["selected_method"] == selected_method
    assert user.planning_preferences[selected_method] == expected


@pytest.mark.parametrize(
    ("selected_method", "current", "patch", "expected"),
    (
        (
            "dividends_only",
            {
                "yield_override": 7.5,
                "monthly_savings_override": 12_000,
                "monthly_expenses_override": 18_000,
            },
            {
                "yield_override": None,
                "monthly_expenses_override": 20_000,
            },
            {
                "yield_override": None,
                "monthly_savings_override": 12_000,
                "monthly_expenses_override": 20_000.0,
            },
        ),
        (
            "one_over_n",
            {
                "target_depletion_age": 92,
                "real_return": 4.5,
                "monthly_savings_override": 10_000,
                "monthly_expenses_override": 17_000,
            },
            {
                "target_depletion_age": 95,
            },
            {
                "target_depletion_age": 95,
                "real_return": 4.5,
                "monthly_savings_override": 10_000,
                "monthly_expenses_override": 17_000,
            },
        ),
        (
            "vpw",
            {
                "target_age": 98,
                "stock_return": 6.5,
                "bond_return": 3.5,
                "stock_allocation_override": 65,
                "monthly_savings_override": 9_000,
                "monthly_expenses_override": 16_000,
            },
            {
                "stock_allocation_override": None,
                "bond_return": 4,
            },
            {
                "target_age": 98,
                "stock_return": 6.5,
                "bond_return": 4.0,
                "stock_allocation_override": None,
                "monthly_savings_override": 9_000,
                "monthly_expenses_override": 16_000,
            },
        ),
    ),
)
def test__partial_update__planning_preferences__merges_remaining_strategy_inputs(
    client, user, selected_method, current, patch, expected
):
    # GIVEN
    user.planning_preferences = {
        "selected_method": selected_method,
        selected_method: current,
    }
    user.save()
    data = {
        "planning_preferences": {
            selected_method: patch,
        }
    }

    # WHEN
    response = client.patch(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences == {
        "selected_method": selected_method,
        selected_method: expected,
    }


@pytest.mark.parametrize(
    ("strategy", "active", "original", "patch", "expected"),
    [
        (
            "fire",
            "vpw",
            {"target_years": 40, "excluded_return_categories": []},
            {"withdrawal_rate": 3.5},
            {"target_years": 40, "withdrawal_rate": 3.5, "excluded_return_categories": []},
        ),
        (
            "vpw",
            "fire",
            {"target_age": 99},
            {"target_age": 98, "simulated_patrimony": 1500000.5},
            {"target_age": 98, "simulated_patrimony": 1500000.5},
        ),
        (
            "one_over_n",
            "fire",
            {"target_depletion_age": 95},
            {"extra_accumulation_years": 3, "simulated_patrimony": None},
            {
                "target_depletion_age": 95,
                "extra_accumulation_years": 3,
                "simulated_patrimony": None,
            },
        ),
        (
            "dividends_only",
            "fire",
            {"monthly_savings_override": 1000},
            {"yield_override": 6, "history_window_years": 5, "simulated_patrimony": 0},
            {
                "monthly_savings_override": 1000,
                "yield_override": 6,
                "history_window_years": 5,
                "simulated_patrimony": 0,
            },
        ),
    ],
)
def test__partial_update__planning_preferences__saves_inactive_strategy(
    client, user, strategy, active, original, patch, expected
):
    active_settings = (
        {"target_age": 100}
        if active == "vpw"
        else {"withdrawal_rate": 4, "excluded_return_categories": []}
    )
    user.planning_preferences = {
        "selected_method": active,
        active: active_settings,
        strategy: original,
    }
    user.save()

    response = client.patch(f"{URL}/{user.pk}", data={"planning_preferences": {strategy: patch}})

    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences == {
        "selected_method": active,
        active: active_settings,
        strategy: expected,
    }
    fetched = client.get(f"{URL}/{user.pk}").json()["planning_preferences"]
    assert fetched["selected_method"] == active
    for key, value in expected.items():
        assert fetched[strategy][key] == value
    for key, value in active_settings.items():
        assert fetched[active][key] == value


def test__partial_update__planning_preferences__saves_inputs_while_selecting_another_strategy(
    client, user
):
    user.planning_preferences = {"selected_method": "fire"}
    user.save()
    data = {
        "planning_preferences": {
            "selected_method": "vpw",
            "fire": {"withdrawal_rate": 3.5},
        }
    }

    response = client.patch(f"{URL}/{user.pk}", data=data)

    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences == {
        "selected_method": "vpw",
        "fire": {"withdrawal_rate": 3.5, "excluded_return_categories": []},
    }


def test__partial_update__date_of_birth(client, user):
    # GIVEN
    data = {"date_of_birth": "15/06/1990"}

    # WHEN
    response = client.patch(f"{URL}/{user.pk}", data=data)

    # THEN
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert str(user.date_of_birth) == "1990-06-15"


def test__retrieve__includes_date_of_birth(client, user):
    # GIVEN
    user.subscription_ends_at = timezone.localtime() + timedelta(days=1)
    user.save()

    # WHEN
    response = client.get(f"{URL}/{user.pk}")

    # THEN
    assert response.status_code == HTTP_200_OK
    assert "date_of_birth" in response.json()
    assert response.json()["date_of_birth"] is None


@pytest.mark.parametrize("value", [2100000.26, 0, None])
def test__partial_update__planning_preferences__fire_patrimony(client, user, value):
    response = client.patch(
        f"{URL}/{user.pk}",
        data={
            "planning_preferences": {
                "selected_method": "fire",
                "fire": {"simulated_patrimony": value},
            }
        },
        content_type="application/json",
    )
    assert response.status_code == HTTP_200_OK, response.data
    user.refresh_from_db()
    assert user.planning_preferences["fire"]["simulated_patrimony"] == value


def test__partial_update__planning_preferences__rejects_negative_fire_patrimony(client, user):
    response = client.patch(
        f"{URL}/{user.pk}",
        data={
            "planning_preferences": {"selected_method": "fire", "fire": {"simulated_patrimony": -1}}
        },
        content_type="application/json",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert "simulated_patrimony" in response.data["planning_preferences"]["fire"]


@pytest.mark.parametrize("years", [0, 1, 3, 60])
def test_extra_accumulation_years_round_trip(years):
    serializer = FirePreferencesSerializer(data={"extra_accumulation_years": years})
    assert serializer.is_valid(), serializer.errors
    assert serializer.data["extra_accumulation_years"] == years


@pytest.mark.parametrize("years", [-1, 61, 1.5, None, "invalid"])
def test_extra_accumulation_years_reject_invalid_values(years):
    serializer = FirePreferencesSerializer(data={"extra_accumulation_years": years})
    assert not serializer.is_valid()


def test_old_preferences_remain_valid():
    serializer = FirePreferencesSerializer(data={"withdrawal_rate": 4})
    assert serializer.is_valid(), serializer.errors
    assert "extra_accumulation_years" not in serializer.data


def test__historical_dataset_override_round_trips():
    value = {"historical_series_overrides": {"FIXED_SELIC:IMA_S": "CDI"}}
    serializer = FirePreferencesSerializer(data=value)
    assert serializer.is_valid(), serializer.errors
    assert serializer.data == value


@pytest.mark.parametrize(
    "overrides",
    [
        {"FIXED_SELIC:IMA_S": "UNKNOWN"},
        {"not-a-bucket": "CDI"},
        {"CASH:CASH": "CDI"},
    ],
)
def test__invalid_historical_dataset_override_is_rejected(overrides):
    serializer = FirePreferencesSerializer(data={"historical_series_overrides": overrides})
    assert not serializer.is_valid()


def test__historical_fallback_round_trips_and_can_be_removed():
    for fallbacks in ({"FIXED_IPCA:IMA_B_5_PLUS": "IBOV"}, {}):
        value = {"historical_series_fallbacks": fallbacks}
        serializer = FirePreferencesSerializer(data=value)
        assert serializer.is_valid(), serializer.errors
        assert serializer.data == value


@pytest.mark.parametrize("fallbacks", [{"not-a-bucket": "IBOV"}, {"FIXED_SELIC:IMA_S": "UNKNOWN"}])
def test__invalid_historical_fallback_is_rejected(fallbacks):
    serializer = FirePreferencesSerializer(data={"historical_series_fallbacks": fallbacks})
    assert not serializer.is_valid()


@pytest.mark.parametrize(
    "serializer_name",
    (
        "FirePreferencesSerializer",
        "DividendsOnlyPreferencesSerializer",
        "OneOverNPreferencesSerializer",
        "VPWPreferencesSerializer",
    ),
)
def test__planning_preference_serializers_live_at_module_scope(serializer_name):
    assert hasattr(serializer_module, serializer_name)
    assert not hasattr(PlanningPreferencesSerializer, serializer_name)


def test__partial_update__vpw_history_preserves_fire_preferences(client, user):
    fire = {
        "sampling_method": "independent_months",
        "us_equity_proxy": "SPY",
        "excluded_return_categories": [],
    }
    user.planning_preferences = {"selected_method": "vpw", "fire": fire}
    user.save(update_fields=("planning_preferences",))
    history = {
        "sampling_method": "contiguous_12_month_blocks",
        "us_equity_proxy": "VTI",
        "global_equity_proxy": "VWRL",
        "crypto_proxy": "CMBI10",
        "excluded_return_categories": ["FII"],
        "historical_series_overrides": {"FIXED_SELIC:IMA_S": "CDI"},
        "historical_series_fallbacks": {"FIXED_IPCA:IMA_B_5_PLUS": "IBOV"},
    }
    response = client.patch(
        f"{URL}/{user.pk}",
        data={"planning_preferences": {"vpw": history}},
        content_type="application/json",
    )
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences["vpw"] == history
    assert user.planning_preferences["fire"] == fire
    fetched = client.get(f"{URL}/{user.pk}").json()["planning_preferences"]
    for key, value in history.items():
        assert fetched["vpw"][key] == value
    response = client.patch(
        f"{URL}/{user.pk}",
        data={"planning_preferences": {"vpw": {"historical_series_fallbacks": {}}}},
        content_type="application/json",
    )
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences["vpw"]["historical_series_fallbacks"] == {}
    assert (
        user.planning_preferences["vpw"]["historical_series_overrides"]
        == history["historical_series_overrides"]
    )
    assert user.planning_preferences["fire"] == fire


@pytest.mark.parametrize(
    "history",
    [
        {"sampling_method": "random_years"},
        {"us_equity_proxy": "IBOV"},
        {"global_equity_proxy": "SPY"},
        {"crypto_proxy": "CDI"},
        {"excluded_return_categories": ["UNKNOWN"]},
        {"historical_series_overrides": {"CASH:CASH": "IBOV"}},
        {"historical_series_overrides": {"FIXED_SELIC:IMA_S": "UNKNOWN"}},
        {"historical_series_fallbacks": {"not-a-bucket": "IBOV"}},
    ],
)
def test__vpw_history_rejects_invalid_values(history):
    serializer = serializer_module.VPWPreferencesSerializer(data=history)
    assert not serializer.is_valid()


def test__inactive_vpw_history_can_be_saved(client, user):
    user.planning_preferences = {"selected_method": "fire"}
    user.save(update_fields=("planning_preferences",))
    response = client.patch(
        f"{URL}/{user.pk}",
        data={"planning_preferences": {"vpw": {"sampling_method": "contiguous_12_month_blocks"}}},
        content_type="application/json",
    )
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences == {
        "selected_method": "fire",
        "vpw": {"sampling_method": "contiguous_12_month_blocks"},
    }


@pytest.mark.parametrize("years", [0, 3, 60])
def test__vpw_extra_accumulation_years_round_trip(client, user, years):
    user.planning_preferences = {"selected_method": "vpw"}
    user.save(update_fields=["planning_preferences"])
    response = client.patch(
        f"{URL}/{user.pk}",
        data={"planning_preferences": {"vpw": {"extra_accumulation_years": years}}},
        format="json",
    )
    assert response.status_code == 200, response.data
    user.refresh_from_db()
    assert user.planning_preferences["vpw"]["extra_accumulation_years"] == years
    assert (
        client.get(f"{URL}/{user.pk}").data["planning_preferences"]["vpw"][
            "extra_accumulation_years"
        ]
        == years
    )


@pytest.mark.parametrize("years", [-1, 61, 1.5])
def test__vpw_extra_accumulation_years_rejects_invalid_values(years):
    serializer = serializer_module.VPWPreferencesSerializer(
        data={"extra_accumulation_years": years}
    )
    assert not serializer.is_valid()


@pytest.mark.parametrize("active", ["vpw", "dividends_only", "one_over_n"])
def test__inactive_fire_saves_age_in_bonds_without_activating_it(client, user, active):
    user.planning_preferences = {"selected_method": active}
    user.save()
    response = client.patch(
        f"{URL}/{user.pk}",
        data={
            "planning_preferences": {
                "fire": {"withdrawal_rate": 3.5},
                "show_age_in_bonds": True,
            }
        },
    )
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences == {
        "selected_method": active,
        "show_age_in_bonds": True,
        "fire": {"withdrawal_rate": 3.5, "excluded_return_categories": []},
    }
    response = client.patch(
        f"{URL}/{user.pk}",
        data={
            "planning_preferences": {
                "selected_method": "fire",
            }
        },
    )
    assert response.status_code == HTTP_200_OK
    response = client.patch(
        f"{URL}/{user.pk}",
        data={
            "planning_preferences": {
                "selected_method": active,
            }
        },
    )
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences["selected_method"] == active
    assert user.planning_preferences["show_age_in_bonds"] is True


def test__inactive_fire_age_in_bonds_does_not_conflict_with_active_galeno(client, user):
    user.planning_preferences = {"selected_method": "vpw", "show_galeno": True}
    user.save()
    response = client.patch(
        f"{URL}/{user.pk}",
        data={
            "planning_preferences": {
                "show_age_in_bonds": True,
            }
        },
    )
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences == {
        "selected_method": "vpw",
        "show_galeno": True,
        "show_age_in_bonds": True,
    }
    response = client.patch(
        f"{URL}/{user.pk}",
        data={
            "planning_preferences": {
                "selected_method": "fire",
            }
        },
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert "show_age_in_bonds" in response.data["planning_preferences"]
    user.refresh_from_db()
    assert user.planning_preferences["selected_method"] == "vpw"


@pytest.mark.parametrize("years", [0, 3, 60])
def test__planning_one_over_n_history_round_trip(client, user, years):
    user.planning_preferences = {
        "selected_method": "fire",
        "fire": {"withdrawal_rate": 4, "excluded_return_categories": []},
    }
    user.save(update_fields=["planning_preferences"])
    settings = {
        "target_depletion_age": 90,
        "extra_accumulation_years": years,
        "sampling_method": "contiguous_12_month_blocks",
        "monthly_savings_override": -500,
        "historical_series_fallbacks": {"FIXED_IPCA:IMA_B_5_PLUS": "IBOV"},
    }
    response = client.patch(
        f"{URL}/{user.pk}",
        data={"planning_preferences": {"one_over_n": settings}},
        content_type="application/json",
    )
    assert response.status_code == HTTP_200_OK
    user.refresh_from_db()
    assert user.planning_preferences["one_over_n"] == settings
    assert user.planning_preferences["selected_method"] == "fire"
    assert user.planning_preferences["fire"] == {
        "withdrawal_rate": 4,
        "excluded_return_categories": [],
    }


@pytest.mark.parametrize(
    "settings",
    [
        {"extra_accumulation_years": -1},
        {"extra_accumulation_years": 61},
        {"extra_accumulation_years": 1.5},
        {"target_depletion_age": 69},
        {"target_depletion_age": 106},
        {"monthly_expenses_override": -1},
        {"monthly_savings_override": float("inf")},
        {"monthly_savings_override": float("nan")},
        {"sampling_method": "random_years"},
        {"historical_series_overrides": {"CASH:CASH": "IBOV"}},
    ],
)
def test__planning_one_over_n_rejects_invalid_settings(settings):
    serializer = serializer_module.OneOverNPreferencesSerializer(data=settings)
    assert not serializer.is_valid()
