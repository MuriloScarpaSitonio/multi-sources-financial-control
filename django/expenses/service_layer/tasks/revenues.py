from functools import partial

from ...models import Revenue
from .shared import create_fixed_entities_from_last_month

create_fixed_revenues_from_last_month = partial(
    create_fixed_entities_from_last_month, model=Revenue
)
