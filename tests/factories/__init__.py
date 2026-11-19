"""Factory helpers for building test domain objects without factory_boy.

Re-exports all factory functions from context-specific sub-modules
so that ``from tests.factories import make_user_entity`` continues to work.
"""

from tests.factories.auth import make_user_entity  # noqa: F401
from tests.factories.cattle import (  # noqa: F401
    make_animal_create,
    make_animal_entity,
    make_animal_list_params,
    make_animal_protocol_create,
    make_animal_protocol_entity,
    make_animal_protocol_list_params,
    make_animal_protocol_update,
    make_animal_type_create,
    make_animal_type_entity,
    make_animal_type_list_params,
    make_animal_type_update,
    make_animal_update,
)
from tests.factories.finance import (  # noqa: F401
    make_animal_supply_create,
    make_animal_supply_entity,
    make_animal_supply_list_params,
    make_animal_supply_update,
    make_purchase_create,
    make_purchase_entity,
    make_purchase_list_params,
    make_supply_type_create,
    make_supply_type_entity,
    make_supply_type_list_params,
    make_supply_type_update,
)
from tests.factories.market import (  # noqa: F401
    make_buyer_create,
    make_buyer_entity,
    make_buyer_update,
    make_sale_create,
    make_sale_entity,
    make_sale_list_params,
    make_sale_update,
)
