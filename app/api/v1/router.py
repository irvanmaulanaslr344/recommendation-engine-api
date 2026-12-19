from fastapi import APIRouter

from app.api.v1 import admin, auth, interactions, items, recommendations, users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(items.router)
api_router.include_router(interactions.router)
api_router.include_router(recommendations.router)
api_router.include_router(admin.router)