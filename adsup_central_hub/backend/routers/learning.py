"""AI Self-Learning, Prompt Optimizer, ChatGPT Audit, Knowledge Vault, Harvester, and Decision Logs router.

Composes 5 cohesive FastAPI sub-routers under ``learning_routes/`` while exposing
the exact same ``router`` and ``start_daily_self_learning_scheduler`` entrypoint.
"""

from __future__ import annotations

from fastapi import APIRouter

from adsup_central_hub.backend.routers.learning_routes.ai_runtime_routes import (
    router as ai_runtime_router,
    start_daily_self_learning_scheduler,
)
from adsup_central_hub.backend.routers.learning_routes.critic_audit_routes import (
    router as critic_audit_router,
)
from adsup_central_hub.backend.routers.learning_routes.experiment_routes import (
    router as experiment_router,
)
from adsup_central_hub.backend.routers.learning_routes.harvester_and_logs_routes import (
    router as harvester_and_logs_router,
)
from adsup_central_hub.backend.routers.learning_routes.vault_routes import (
    router as vault_router,
)

router = APIRouter(tags=["learning-ai"])
router.include_router(ai_runtime_router)
router.include_router(critic_audit_router)
router.include_router(vault_router)
router.include_router(experiment_router)
router.include_router(harvester_and_logs_router)

__all__ = [
    "router",
    "start_daily_self_learning_scheduler",
]
