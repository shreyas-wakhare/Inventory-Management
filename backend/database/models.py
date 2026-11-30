"""Central SQLAlchemy 2.0 ORM model registry for Alembic metadata discovery."""

from app.modules.accessory_stock.models import AccessoryStock
from app.modules.asset_units.models import AssetUnit
from app.modules.orders.models import (
    CollectionOrder,
    CollectionOrderItem,
    DeliveryOrder,
    DeliveryOrderItem,
)
from app.modules.products.models import Product

__all__ = [
    "Product",
    "AssetUnit",
    "AccessoryStock",
    "DeliveryOrder",
    "DeliveryOrderItem",
    "CollectionOrder",
    "CollectionOrderItem",
]
