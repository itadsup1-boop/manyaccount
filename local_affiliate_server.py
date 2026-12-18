"""100% self-contained standalone local server for Tool Video Affiliate.

Lives entirely inside `Video Affiliate/` — never touches or modifies any file in `TiktokNews/`,
so editing or testing Affiliate locally will NEVER trigger uvicorn/vite reloads on the live web hub.
"""

from __future__ import annotations

import argparse
import os
import sys

AFFILIATE_DIR = os.path.dirname(os.path.abspath(__file__))
TIKTOKNEWS_DIR = os.path.abspath(os.path.join(AFFILIATE_DIR, "..", "TiktokNews"))
UI_HTML_PATH = os.path.join(AFFILIATE_DIR, "local_ui.html")

for p in (AFFILIATE_DIR, TIKTOKNEWS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

# Read-only load of Gemini API keys from .env if present
try:
    from dotenv import load_dotenv

    env_path = os.path.join(TIKTOKNEWS_DIR, ".env")
    if os.path.isfile(env_path):
        load_dotenv(env_path, override=False)
except Exception:
    pass

from fastapi import FastAPI  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import HTMLResponse  # noqa: E402

from local_affiliate_router import router as affiliate_router  # noqa: E402

app = FastAPI(title="Tool Video Affiliate — Local Test Studio", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(affiliate_router)


@app.get("/", response_class=HTMLResponse)
def serve_local_ui() -> HTMLResponse:
    with open(UI_HTML_PATH, "r", encoding="utf-8") as f:
        return HTMLResponse(
            content=f.read(),
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "standalone_video_affiliate_only"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy Tool Video Affiliate độc lập ở local")
    parser.add_argument("--host", default="127.0.0.1", help="Host lắng nghe (mặc định: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Port lắng nghe (mặc định: 8765)")
    args = parser.parse_args()

    import uvicorn

    print("=" * 64)
    print("🎬 Tool Video Affiliate (STANDALONE 100% TRONG Video Affiliate/)")
    print(f"👉 Mở trình duyệt tại: http://{args.host}:{args.port}")
    print("🛡️  Hoàn toàn tách biệt — KHÔNG đụng vào TiktokNews/ (:8000 / :5173)")
    print("=" * 64)
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
