"""Dashboard HTTP routers (aggregate under ``/dashboard``)."""

from __future__ import annotations

from fastapi import APIRouter

from legacy_modernizer.dashboard.routes import agent, discovery, repos

dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"])
dashboard_router.include_router(repos.router)
dashboard_router.include_router(discovery.router)
dashboard_router.include_router(agent.router)

__all__ = ["dashboard_router"]
