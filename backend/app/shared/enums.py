"""Canonical domain enumerations mirroring PostgreSQL CHECK constraints."""

from enum import StrEnum


class ProductType(StrEnum):
    """Allowed values for products.product_type."""

    ASSET = "Asset"
    ACCESSORIES = "Accessories"


class AssetUnitStatus(StrEnum):
    """Allowed values for asset_units.status."""

    AVAILABLE = "AVAILABLE"
    DELIVERED = "DELIVERED"
    RETURNED = "RETURNED"
    MAINTENANCE = "MAINTENANCE"


class AccessoryStockStatus(StrEnum):
    """Allowed values for accessory_stock.status."""

    OPEN = "OPEN"
    CLOSED = "CLOSED"


class DeliveryDestinationType(StrEnum):
    """Allowed values for delivery_orders.destination_type."""

    TO_PROJECT = "TO_PROJECT"
    TO_SUPPLIER = "TO_SUPPLIER"


class CollectionSourceType(StrEnum):
    """Allowed values for collection_orders.source_type."""

    FROM_PROJECT = "FROM_PROJECT"
    FROM_SUPPLIER = "FROM_SUPPLIER"


class OrderLineType(StrEnum):
    """Allowed values for delivery_order_items.line_type and collection_order_items.line_type."""

    ASSET = "ASSET"
    ACCESSORY = "ACCESSORY"
