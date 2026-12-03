"""Adsup Central Hub FastAPI entrypoint.

All domain endpoints are organized under `adsup_central_hub/backend/routers/`:
- `dashboard.py`    : `/api/dashboard/*`, `/api/stats/production`, `/api/workflow/live-stats`
- `article.py`      : `/api/article/*`
- `facebook.py`     : `/api/facebook/*`
- `tiktok.py`       : `/api/tiktok/*`
- `news_videos.py`  : `/api/vnego/*` (VnExpress VNE-GO, Dân Trí DT360, Tuổi Trẻ Video)
- `affiliate.py`    : `/api/affiliate/*`
- `learning.py`     : `/api/learning/*`, `/api/ai/*`, `/api/chatgpt/*`, `/api/gemini/*`
- `system.py`       : `/api/system/*`
- `auth.py`         : `/api/auth/*`
"""

from __future__ import annotations

import os
import sys

# Ensure project root is importable whether launched via `uvicorn main:app`
# inside `adsup_central_hub/backend/` or `adsup_central_hub.backend.main:app`.
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from adsup_central_hub.backend.core.deps import (  # noqa: E402, F401
    ENV_FILE,
    PERFORMANCE_DB_PATH,
    QUALITY_LOG_PATH,
    facebook_auth_manager,
    facebook_group_review_service,
    supabase_client,
)
from adsup_central_hub.backend.routers import ALL_ROUTERS, learning  # noqa: E402

app = FastAPI(title="Adsup Central Hub API")

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register all domain routers (100% identical `/api/*` paths)
for _router in ALL_ROUTERS:
    app.include_router(_router)


@app.on_event("startup")
def _start_daily_self_learning_scheduler():
    learning.start_daily_self_learning_scheduler()
    try:
        import threading
        from shared.database.maintenance import run_storage_maintenance

        threading.Thread(
            target=run_storage_maintenance,
            daemon=True,
            name="adsup-storage-maintenance",
        ).start()
    except Exception:
        pass


# Mount frontend/dist as static files for production (must be registered AFTER all API routes)
frontend_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "dist")
if os.path.exists(frontend_path):
    app.mount("/assets", StaticFiles(directory=os.path.join(frontend_path, "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str):
        index_file = os.path.join(frontend_path, "index.html")
        requested_file = os.path.join(frontend_path, full_path)
        if os.path.exists(requested_file) and os.path.isfile(requested_file):
            return FileResponse(requested_file)
        return FileResponse(index_file)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
