from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction

from ..b3.handlers import apply_negotiations
from .parser import parse_confirmation
from .rates import daily_portfolio_rates


def run_inter_import(*, user_id: int, file: UploadedFile, dry_run: bool) -> dict:
    fills = parse_confirmation(file.read())
    user = get_user_model().objects.get(pk=user_id)
    actions = []
    with transaction.atomic():
        for rows, rates in daily_portfolio_rates(user_id=user_id, fills=fills):
            actions.extend(
                apply_negotiations(
                    user=user,
                    negotiations=rows,
                    position_by_code={},
                    has_position_file=False,
                    usd_rates=rates,
                )
            )
        if dry_run:
            transaction.set_rollback(True)
    return {
        "dry_run": dry_run,
        "reports": {"negociacoes": {"dry_run": dry_run, "actions": actions}},
    }
