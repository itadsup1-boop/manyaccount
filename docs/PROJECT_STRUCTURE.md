# Cấu trúc thư mục dự án TiktokNews

Tài liệu này mô tả bản đồ thư mục theo kiến trúc **Modular Monolith theo nghiệp vụ + Ports/Adapters tại điểm tích hợp + Pipeline State Machine + Strangler Fig** (giữ tương thích ngược 100% cho các worker, desktop app và đường dẫn runtime).

```text
TiktokNews/
├── shared/                     # Modular Monolith lõi dùng chung cho toàn hệ thống
│   ├── contracts/              # Hợp đồng dữ liệu có version (zero upward deps)
│   │   ├── news_video_v2.py    # NewsVideoContractV2, HookVariantV2, EvidenceClaimV2, ScriptBeatV2
│   │   ├── visual_plan_v2.py   # VisualPlanContractV2, VisualSearchBriefV2, AssetManifestEntryV2
│   │   ├── production_job.py   # ProductionJobState, StateTransitionRecord, ProductionJobMeta
│   │   └── events.py           # DomainEvent, PipelineTransitionEvent, PipelineFailureEvent
│   │
│   ├── core/                   # Nghiệp vụ thuần (CHỈ import contracts, ports, platform — CẤM import adapters/apps/hub)
│   │   ├── channels/           # ChannelRegistry & Topic-to-Channel Router (tách khỏi creator_vnego)
│   │   ├── dedup/              # Chống trùng lặp bài viết & video (semantic vector, story/video dedup)
│   │   ├── editorial/          # Prompt builder, content contract, locked script, validator, normalizer, accent
│   │   ├── learning/           # Hermes Self-Learning, Experiment Manager, Critic + submodules:
│   │   │   ├── vault/          # 10 submodule tách từ knowledge_vault.py (constants, embeddings, schema, entries, promotion, retrieval, hypotheses, evaluation, graph, distill)
│   │   │   └── harvester/      # 5 submodule tách từ knowledge_harvester.py (constants, scout, extractors, store_mixin, runner_mixin)
│   │   ├── media/              # 5 submodule tách từ visual_plan.py (constants, brief_builder, query_builder, photo_filter, readiness)
│   │   ├── production/         # Pipeline State Machine thống nhất (ALLOWED_JOB_TRANSITIONS, PipelineStateMachine, ProductionJobService)
│   │   ├── publishing/         # Chính sách định tuyến Google Sheet & PublishingService theo Port
│   │   ├── quality/            # Evidence gate/guard, originality guard, rights guard, visual grounding
│   │   ├── rendering/          # Beat timeline, safe zones, encoding presets, FFmpeg utils, VideoQA
│   │   ├── runtime/            # Decision log, production ledger/stats, AI provider port dispatcher, context
│   │   ├── tiktok_pipeline/    # Các stage pipeline TikTok dùng chung
│   │   └── video/              # Strangler compatibility shims (visual_plan → shared.core.media)
│   │
│   ├── application/            # Điều phối use case (Commands, Policies, Handlers, Workflows — CẤM import apps/hub)
│   │   ├── article_to_video/   # Import locked script, operator approve, media readiness gate, preview/final render
│   │   ├── learning_cycle/     # Hermes P0-P5 guardrails, RAG retrieval, harvest, experiment eval, decision logs
│   │   ├── publish_video/      # Drive upload + Sheet persistence + Notifier + State Machine transition
│   │   └── social_to_video/    # Routing & orchestration cho Facebook / VneGo / TikTok
│   │
│   ├── ports/                  # Interface (typing.Protocol) kết nối ngoài (CHỈ import contracts)
│   │   ├── ai_provider.py      # VideoScriptGeneratorPort, ArticleScriptGeneratorPort
│   │   ├── asset_repository.py # ProductionJobRepositoryPort, AssetStoragePort
│   │   ├── image_search.py     # ImageSearchPort, StockMediaPort
│   │   ├── metrics_provider.py # MetricsProviderPort, PerformanceStorePort
│   │   ├── notifier.py         # NotifierPort
│   │   ├── publisher.py        # DriveUploadPort, SheetPublisherPort, SocialPublisherPort
│   │   ├── renderer.py         # PreviewRendererPort, VideoRendererPort
│   │   └── voice_provider.py   # VoiceSynthesisPort, TranscriptionPort
│   │
│   ├── adapters/               # Triển khai kỹ thuật implement Ports
│   │   ├── ai/                 # ChatGPT / Gemini adapters + registry bootstrap
│   │   ├── google_drive/       # GoogleDriveUploadAdapter
│   │   ├── google_sheets/      # GoogleSheetsPublisherAdapter (hợp nhất sheet_api + fb_sheet_api + article_sheet_api)
│   │   ├── image_search/       # StockMediaAdapter, WebImageSearchAdapter
│   │   ├── rendering/          # FFmpegVideoRendererAdapter, HyperframesRendererAdapter
│   │   ├── storage/            # FileSystemProductionJobRepository (backed by PipelineStateMachine)
│   │   ├── supabase/           # SupabaseAdapter
│   │   ├── telegram/           # TelegramNotifierAdapter
│   │   ├── tiktok/             # TikTokRapidAPIAdapter, TikTokClipSaverAdapter, TikTokWebhookAdapter
│   │   └── voice/              # AdsupVoiceTTSAdapter, WhisperTranscriberAdapter
│   │
│   ├── infra/                  # Hạ tầng runtime thuần (tránh đặt tên `platform/` vì trùng stdlib Python khi worker thêm `shared/` vào `sys.path`)
│   │   ├── paths.py            # Canonical path registry duy nhất cho toàn workspace
│   │   ├── settings.py         # Typed env & JSON config loaders
│   │   ├── database.py         # Atomic JSON, JSONL append, SQLite WAL helpers
│   │   ├── logging.py          # Structured logger factory
│   │   └── process_runner.py   # Safe subprocess runner (FFmpeg, FFprobe, Node)
│   │
│   ├── database/               # Strangler compatibility shims (paths.py → shared.infra.paths) & vector stores
│   ├── modules/                # Media/video low-level engines (subtitle, whisper, remix, logo, drive)
│   ├── services/               # Legacy integration clients (dần thu gọn qua shared/adapters/)
│   ├── assets/                 # Tài nguyên khung/logo/font chia sẻ cho các kênh
│   ├── data/                   # [Runtime] Trạng thái & hàng đợi từng kênh worker
│   └── logs/                   # [Runtime] Log chạy worker từng kênh
│
├── apps/                       # Entrypoint / Composition Root độc lập (CẤM import adsup_central_hub)
│   ├── creator_article/        # Pipeline bài báo → video
│   ├── creator_facebook/       # Pipeline Facebook Page / Group → video
│   ├── creator_vnego/          # Pipeline VnExpress / Tuổi Trẻ / DT360 (channel_router.py là shim → shared.core.channels)
│   ├── news_hyperframes/       # Template & renderer JSON động cho tin tức
│   ├── telegram_bot/           # Bot Telegram điều khiển & sản xuất bài thủ công
│   └── uploader_tiktok/        # Desktop app & scheduler upload TikTok đa kênh
│
├── adsup_central_hub/          # Web Hub quản trị trung tâm (FastAPI + React/Vite)
│   ├── backend/
│   │   ├── core/               # Dependencies, Process Manager
│   │   ├── routers/            # REST API theo miền (article, facebook, tiktok, channels, learning.py → learning_routes/*)
│   │   └── services/           # Strangler facades (production_jobs.py → shared.adapters.storage, onboarding, facebook_*)
│   ├── frontend/src/           # UI theo feature (không còn file > 575 dòng)
│   └── start_hub.sh            # Khởi động full stack Web Hub (Linux)
│
├── scripts/                    # CLI & launcher tách theo nền tảng (cli/, linux/, windows/)
├── tests/                      # Bộ kiểm thử tự động theo miền:
│   ├── architecture/           # AST Boundary Guard Tests, PipelineStateMachine Tests, Application Workflow Tests
│   ├── editorial/              # Viết kịch bản, dấu tiếng Việt, evidence gate, dedup, quality gate
│   ├── integrations/           # Onboarding kênh, ChatGPT/Gemini, Facebook, TikTok, VneGo, Database
│   ├── learning/               # Hermes Critic, Knowledge Vault, RAG, Experiments, AI Scout, Decision Log
│   └── video/                  # Visual plan, media planner, real photo filter, renderer, VideoQA, logo/frame
├── config/                     # Cấu hình tĩnh & prompt mẫu
├── assets/                     # Tài nguyên media tĩnh
├── docs/                       # Tài liệu kỹ thuật
├── hermes_skills/              # Skill định nghĩa cho Hermes agent
├── data/                       # [Runtime - gitignored] SQLite DBs, JSONL logs, production_jobs, chrome profiles
└── temp/                       # [Runtime - gitignored] Thư mục làm việc tạm
```

## Quy ước kiến trúc (được khóa cứng bằng AST CI Test tại `tests/architecture/test_architecture_boundaries.py`)
1. **Chiều phụ thuộc 1 chiều tuyệt đối:**
   - `shared/contracts/` & `shared/infra/` → chỉ import Python stdlib.
   - `shared/ports/` → chỉ import stdlib + `shared/contracts/`.
   - `shared/core/` → **0 import** từ `apps.*`, `adsup_central_hub.*`, `shared/adapters.*`.
   - `shared/application/` → **0 import** từ `apps.*`, `adsup_central_hub.*`.
   - `apps/` → **0 import** từ `adsup_central_hub.*`.
2. **State Machine làm chuẩn nguồn sự thật:** mọi thay đổi trạng thái `ProductionJob` đi qua `PipelineStateMachine` (`shared/core/production/state_machine.py`) và lưu vết `state_history[]` vào `job.json`.
3. **Không để file tạm hoặc script lẻ ở thư mục gốc**; chạy toàn bộ test qua `.venv/bin/python -m unittest discover -s tests -p "test_*.py"`.
