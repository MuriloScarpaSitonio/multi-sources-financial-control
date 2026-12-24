from functools import partial

from ...models import Expense
from .shared import create_fixed_entities_from_last_month

create_fixed_expenses_from_last_month = partial(
    create_fixed_entities_from_last_month, model=Expense
)
