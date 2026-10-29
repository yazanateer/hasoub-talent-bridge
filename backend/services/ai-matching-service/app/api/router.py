from fastapi import APIRouter

from app.api import health, parse

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["health"])
api_router.include_router(parse.router, tags=["parse"])
