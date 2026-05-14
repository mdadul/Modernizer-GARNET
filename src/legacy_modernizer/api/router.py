"""Aggregated API router."""

from fastapi import APIRouter

from legacy_modernizer.api.routes import agent, discovery, health, jobs, repos, webhooks, worker

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(worker.router)
api_router.include_router(repos.router, prefix="/dashboard")
api_router.include_router(agent.router, prefix="/dashboard")
api_router.include_router(discovery.router, prefix="/dashboard")
api_router.include_router(jobs.router, prefix="/dashboard")
api_router.include_router(webhooks.router, prefix="/github")
