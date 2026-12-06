# Cấu trúc thư mục dự án TiktokNews

Tài liệu này mô tả bản đồ thư mục theo chức năng để dễ tìm kiếm, bảo trì và kiểm soát ranh giới giữa mã nguồn, cấu hình, công cụ vận hành và dữ liệu runtime.

```text
TiktokNews/
├── adsup_central_hub/          # Web Hub quản trị trung tâm (FastAPI + React/Vite)
│   ├── backend/
│   │   ├── core/               # Dependencies, Process Manager
│   │   ├── routers/            # REST API theo miền (article, facebook, learning, tiktok, channels...)
│   │   └── services/           # Business services (onboarding, production_jobs, facebook_*)
│   ├── frontend/src/
│   │   ├── api/                # HTTP clients theo từng miền API
│   │   ├── components/
│   │   │   ├── layout/         # Khung bố cục toàn app (Header, Sidebar)
│   │   │   ├── editors/        # Trình căn chỉnh canvas 9:16 dùng chung (VisualTextEditor, TitlePositionEditor, canvasUtils, EditorControlWidgets)
│   │   │   └── ui/             # Primitive UI dùng chung (ToolPageHeader, ToolTabs)
│   │   ├── context/            # React context (Auth)
│   │   ├── features/           # Module nghiệp vụ phân rã theo chức năng:
│   │   │   ├── learning/       # types/ (5 miền), components/{audit,brainMap,decisionLog,harvester,vault}/
│   │   │   ├── facebook/       # facebookUrlUtils, useFacebook{Controller,ViaAuth,ChannelConfig}, components/groupSources/
│   │   │   ├── article/        # components/importJson/ + các tab pipeline/config/profile/chrome/history
│   │   │   └── ...             # affiliate, channels, dashboard, news_videos, stats, tiktok, workflow
│   │   ├── pages/              # Entry pages định tuyến
│   │   └── styles/
│   │       ├── theme/          # CSS chia theo chức năng (base-layout-controls, visual-editor-pipeline, performance-dashboard, editorial-shell, affiliate-*, white-theme-shell, preview-modal)
│   │       └── ...             # tokens.css, primitives.css, shell.css, editors.css, responsive.css, app.css
│   └── start_hub.sh            # Khởi động full stack Web Hub (Linux)
│
├── apps/                       # Các ứng dụng sản xuất & phân phối độc lập
│   ├── creator_article/        # Pipeline tạo video từ bài báo mạng (crawl → script → media → render → publish)
│   ├── creator_facebook/       # Pipeline cào & remix video từ Facebook Page / Group
│   ├── creator_vnego/          # Pipeline lấy nguồn video VnExpress / Tuổi Trẻ / DT360
│   ├── news_hyperframes/       # Template & renderer JSON động cho tin tức
│   ├── telegram_bot/           # Bot Telegram điều khiển & sản xuất bài thủ công
│   └── uploader_tiktok/        # Desktop app & scheduler upload TikTok đa kênh
│
├── shared/                     # Thư viện lõi dùng chung cho toàn hệ thống
│   ├── core/
│   │   ├── dedup/              # Chống trùng lặp bài viết & video (semantic vector, story/video dedup)
│   │   ├── editorial/          # Prompt builder, content contract, validator, normalizer, accent
│   │   ├── learning/           # Hermes Self-Learning, Knowledge Vault (RAG), Experiment Manager, Scout
│   │   ├── quality/            # Evidence gate/guard, originality guard, rights guard, visual grounding
│   │   ├── runtime/            # AI provider factory, decision log, pipeline state, production ledger/stats
│   │   ├── tiktok_pipeline/    # Các stage pipeline TikTok dùng chung
│   │   └── video/              # Visual plan, beat timeline, FFmpeg utils, frame detector, VideoQA, safe zone
│   ├── database/               # Path registry tập trung & lớp lưu trữ SQLite / JSONL / Supabase
│   ├── modules/                # Xử lý media/video cấp thấp (subtitle, whisper, remix, logo, Google Drive)
│   ├── services/               # Client tích hợp ngoài (TTS, RapidAPI, ClipSaver, Sheet, Supabase, Telegram)
│   ├── assets/                 # Tài nguyên khung/logo/font chia sẻ cho các kênh
│   ├── data/                   # [Runtime] Trạng thái & hàng đợi từng kênh worker
│   └── logs/                   # [Runtime] Log chạy worker từng kênh
│
├── scripts/                    # Công cụ vận hành & launcher tách theo nền tảng / chức năng
│   ├── cli/                    # Python CLI vận hành (experiments, learning, metrics, detect_logo, download_bgm)
│   ├── linux/                  # Shell launchers Linux/macOS (tele bot, article, facebook, tiktok, drive, log)
│   └── windows/                # Batch & PowerShell launchers Windows (setup, run, hub, verify, whisper, log)
│
├── tests/                      # Bộ kiểm thử tự động phân chia theo miền chức năng
│   ├── editorial/              # Viết kịch bản, dấu tiếng Việt, evidence gate, dedup, quality gate
│   ├── integrations/           # Onboarding kênh, ChatGPT/Gemini, Facebook, TikTok, VneGo, Database
│   ├── learning/               # Hermes Critic, Knowledge Vault, RAG, Experiments, AI Scout, Decision Log
│   └── video/                  # Visual plan, media planner, real photo filter, renderer, VideoQA, logo/frame
│
├── config/                     # Cấu hình tĩnh & prompt mẫu (prompts/, profiles, policies, templates)
├── assets/                     # Tài nguyên media tĩnh (bgm/, sfx/, font/, frame/, logo/, channels/)
├── docs/                       # Tài liệu kỹ thuật, quy trình thử nghiệm & hướng dẫn hệ thống
├── hermes_skills/              # Skill định nghĩa cho Hermes agent
├── data/                       # [Runtime - gitignored] SQLite DBs, JSONL logs, jobs, chrome profiles, archives
└── temp/                       # [Runtime - gitignored] Thư mục làm việc tạm trong quá trình render/crawl
```

## Quy ước kiểm soát thư mục
1. **Không để file tạm hoặc script lẻ ở thư mục gốc**: mọi CLI Python đặt vào `scripts/cli/`, launcher Linux đặt vào `scripts/linux/`, launcher Windows đặt vào `scripts/windows/`.
2. **Không trộn mã nguồn vào `assets/` hoặc `data/`**: `assets/` chỉ chứa tài nguyên media tĩnh; `data/` và `temp/` chỉ chứa dữ liệu runtime.
3. **Frontend phân rã theo feature**: component dùng riêng cho một trang luôn nằm trong `adsup_central_hub/frontend/src/features/<domain>/components/`; chỉ component dùng chung đa tính năng mới đặt tại `src/components/`.
4. **Test phân chia theo miền**: chạy toàn bộ bằng `python -m unittest discover -s tests -p "test_*.py"` hoặc chạy riêng từng miền, ví dụ `python -m unittest discover -s tests/learning -p "test_*.py"`.
