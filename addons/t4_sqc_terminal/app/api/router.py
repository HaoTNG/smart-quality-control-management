"""Main API router combining all sub-routers."""
from fastapi import APIRouter

from app.api.routes import status, controls, readwrite, webmin, websocket

api_router = APIRouter()

api_router.include_router(status.router)
api_router.include_router(controls.router)
api_router.include_router(readwrite.router)
api_router.include_router(webmin.router)
api_router.include_router(websocket.router)
