"""API v1 聚合路由。"""
from fastapi import APIRouter

from app.api.v1 import admin, ai, auth, budgets, categories, exchange_rates, health, ledgers, notifications, statistics, transactions

api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router, tags=["auth"])
api_router.include_router(ledgers.router, tags=["ledgers"])
api_router.include_router(categories.router, tags=["categories"])
api_router.include_router(transactions.router, tags=["transactions"])
api_router.include_router(statistics.router, tags=["statistics"])
api_router.include_router(budgets.router, tags=["budgets"])
api_router.include_router(ai.router, tags=["ai"])
api_router.include_router(notifications.router, tags=["notifications"])
api_router.include_router(exchange_rates.router, tags=["exchange-rates"])
api_router.include_router(admin.router, tags=["admin"])
