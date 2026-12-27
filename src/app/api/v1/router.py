"""Aggregated API v1 router combining all domain modules."""

from fastapi import APIRouter

from app.modules.auth.router import router as auth_router
from app.modules.tasks.router import router as tasks_router
from app.modules.users.router import router as users_router

api_v1_router = APIRouter()
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(tasks_router)
