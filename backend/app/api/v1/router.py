"""API v1 router registry aggregating active domain module routers."""

from fastapi import APIRouter

from app.modules.accessory_stock.router import router as accessory_stock_router
from app.modules.asset_units.router import router as asset_units_router
from app.modules.orders.router import co_router, do_router
from app.modules.products.router import router as products_router

api_v1_router = APIRouter()

api_v1_router.include_router(products_router)
api_v1_router.include_router(asset_units_router)
api_v1_router.include_router(accessory_stock_router)
api_v1_router.include_router(do_router)
api_v1_router.include_router(co_router)
