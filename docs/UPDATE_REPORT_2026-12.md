# Báo cáo cập nhật & Tổng hợp chức năng đã làm (Tháng 12/2026)

- **Ngày lập báo cáo:** 18/12/2026 (`+07:00`)
- **Kho Git:** `TiktokNews` (`origin`: `git@github.com:itadsup1-boop/manyaccount.git`)
- **Nhánh làm việc:** `staff`
- **Nhánh chính:** `main` (tại `cf60c9e`, ngày 14/12/2026)
- **Phạm vi:** Giai đoạn `01/12/2026 – 17/12/2026` (kèm commit `3f27025` ngày `18/12/2026` chốt toàn bộ thay đổi chưa commit từ 14–17/12)

---

## 1. Tổng quan trạng thái Git

- Trong `01/12 – 17/12/2026`, `TiktokNews` có **14 commit** (tác giả `NguyenBaoLongg`):
  - `main` / `origin/main`: **13 commit** (`38d35b3` → `cf60c9e`), dừng lúc `14/12/2026 10:14`.
  - `staff` / `origin/staff`: **14 commit** (hơn `main` 1 commit `94a89aa` lúc `14/12/2026 10:28`).
  - `backup-local-1112`: không có commit tháng 12 (dừng ở `12/11/2026`, `d891558`).
- Ngày `18/12/2026`, toàn bộ thay đổi chiều `14/12 – 17/12` đã được commit vào **`3f27025`** trên nhánh `staff` (`100` file, `+11.344 / -2.979` dòng).
- **Tổng biến động ròng (so với `0771e6f` ngày 25/11):**
  - `0771e6f..94a89aa` (đến 14/12): `582` file, `+110.319 / -28.894` dòng.
  - `0771e6f..3f27025` (gồm phần 14–17/12 chốt ngày 18/12): `607` file, `+119.220 / -29.430` dòng.
- **Mục ngoài commit:**
  - `TiktokNews/docs/awesome-design-md-main/` (~5,1 MB, tài liệu tham khảo bên ngoài) — giữ `untracked`.
  - `Video Affiliate/` — thư mục độc lập, **chưa khởi tạo Git**.
  - `Tool Media/khoi_dong_central_hub.sh` — nằm ngoài repo `TiktokNews` (thư mục `.git` ở gốc `Tool Media/` chỉ chứa `hooks/`, không phải repo Git hợp lệ).

---

## 2. Tổng hợp các chức năng đã làm

### 2.1. Tài khoản, phân quyền & đăng ký kênh
- **Xác thực & phân quyền multi-tenancy:** Đăng nhập, đăng ký, cài đặt tài khoản, quản trị người dùng & vai trò (`/login`, `/register`, `/account`, `/admin/users`); áp dụng phân quyền và bảo vệ trên các router chính (`article`, `facebook`, `tiktok`, `channels`, `dashboard`, `learning_routes/*`) qua `auth_service.py` và `routers/auth.py`.
- **Đăng ký kênh đa nguồn hợp nhất:** Wizard UI `/channels` (`ToolChannelRegister.tsx`) và `channel_onboarding.py` gồm 4 bước (Identity/Editorial, Multi-Sources, Voice/Visuals, Review) kèm danh sách kênh đã đăng ký.

### 2.2. Quản lý Chrome Profile & Cookie
- **Quản trị Chrome Profile:** Trang `/admin/chrome-profiles` (`ChromeProfilesPage.tsx`), `routers/chrome_profiles.py` và `chrome_profile_manager.py` hỗ trợ liệt kê/lọc, xem chi tiết, đồng bộ cấu hình sang profile đích (`POST /sync`) và import cookie (`POST /import-cookies`).
- **Import & quản lý cookie nguồn:** Thêm `shared/core/chatgpt_cookie_importer.py` cho ChatGPT và bộ API cookie YouTube (`/api/youtube/cookies/status`, `POST/DELETE /api/youtube/cookies`).

### 2.3. Nguồn tin & Pipeline sản xuất video đa nền tảng
- **Tool YouTube Shorts (`/youtube`, `apps/creator_youtube`):**
  - Crawler, downloader `ytsave_downloader.py`, cấu hình và pipeline xử lý video Shorts.
  - Giao diện tách thành `features/youtube/` (thêm nguồn, thẻ nguồn, cookie panel, tab pipeline, lịch sử).
  - Xử lý chặn/lỗi tải: cooldown khi IP bị chặn, nhận diện bot-check & Cloudflare challenge, fallback SaveNow và browser; nâng `yt-dlp==2026.12.12`, `yt-dlp-ejs==0.9.0`.
- **Tool Tin tức Video (`/news-videos`, `apps/creator_vnego`):**
  - Bổ sung crawler Tuổi Trẻ Video (`tuoitre_crawler.py`), VnEGo (`vnego_crawler.py`), DT360 (`dt360_crawler.py`), downloader, bộ định tuyến kênh (`channel_router.py`) và trang `ToolVneGo.tsx`.
- **Pipeline Facebook, Báo mạng & TikTok (`/facebook`, `/article`, `/tiktok`):**
  - Cho phép nhiều kênh dùng chung nguồn Facebook (`006_allow_multi_channel_facebook_sources.sql`).
  - Tách pipeline `creator_article`, `creator_facebook` và `worker` / `tiktok_pipeline` thành 4 chặng độc lập `crawl → script → render → publish`.
  - Cập nhật `chatgpt_automator.py` và `article_chatgpt_automator.py`: hỗ trợ nút gửi mới, xác minh thay thế prompt & gửi, chờ ChatGPT trả xong dữ liệu trước khi đóng trình duyệt; thêm `chatgpt_logger.py`.
  - Tắt auto-reroute TikTok, thêm guard tránh tiêu đề bare body, và gộp tab Google Sheet đầu ra về thống nhất tab `tổng` cho mọi kênh (`shared/core/publishing/policies.py`).

### 2.4. Biên tập video, kiểm duyệt chất lượng & chống trùng
- **Edit Studio (`/edit-studio`):** Thêm `ToolEditStudio.tsx`, `CapCutEditWorkbench.tsx`, `EditModePreviewStudio.tsx`, danh mục chế độ dựng `editModesCatalog.ts`, cấu hình `shared/core/video/edit_mode_config.py`; nâng cấp `VisualTextEditor` và `TitlePositionEditor`.
- **Gắn nguồn cuối video (Source Credit):** Thêm `shared/core/video/source_credit.py` (hậu kỳ video dọc có điều kiện, tự bỏ qua khi `source_name` trống) và truyền `source_name` qua `worker.py` vào các pipeline render.
- **Lập kế hoạch hình ảnh & QA video:** Thêm `visual_plan.py` (tách thành gói `shared/core/media/`: `brief_builder`, `photo_filter`, `query_builder`, `readiness`), `frame_detector.py`, nâng cấp `video_qa.py` và `video_remix.py`.
- **Chống trùng & kiểm duyệt nội dung:** Thêm `semantic_vector_db.py`, `story_dedup.py` (có `is_recurring_daily_news`), `video_vector_dedup.py`, `originality_guard.py`, `editorial_writer.py`; cải thiện `vietnamese_accent.py` giảm báo nhầm tiếng Việt không dấu.
- **TTS / Voice:** Cập nhật `shared/services/tts_api.py` ưu tiên đọc `VOICEBOX_API_KEY` từ `.env`.

### 2.5. AI Self-Learning, Kho tri thức RAG & Thống kê
- **AI Self-Learning 3 lớp (`/learning`, `ToolAILearning.tsx`):** Thêm `self_learning_critic.py`, `hermes_bridge.py`, `prompt_audit_optimizer.py`, `run_self_learning.py`, skill `hermes_skills/adsup-self-learning/SKILL.md`; nâng cấp `channel_learning.py`, `experiment_manager.py`, `performance_analyzer.py`.
- **Cải thiện lọc chủ đề Hermes (`94a89aa`):** Không loại nhầm video đúng ngách nhắc từ `"quảng cáo"` theo nghĩa phản biện trong transcript (chỉ đánh dấu `ad_or_pr` khi tiêu đề cũng kích hoạt gate); giữ `title` gốc cạnh `hook` trong prompt critic.
- **KnowledgeVault RAG & Auto-Knowledge Harvester:** Kho tri thức (`shared/core/learning/vault/`, 10 file) kết hợp bộ thu thập tự động từ URL/RSS/YouTube/Trends (`shared/core/learning/harvester/`, 5 file), chưng cất storytelling ưu tiên craft-first, mặc định full-auto và cơ chế fallback.
- **Brain Map, Heatmap & Decision Log:** Giao diện `KnowledgeBrainMapPanel` (bản đồ chòm sao, digest, heatmap, inspector, toolbar) và `decision_log.py` / `VideoDecisionLogPanel` giải trình quyết định từng video.
- **Thống kê & Đo tác động Prompt (`/stats`, `/flow`):** Thêm `ToolStats.tsx`, `ToolWorkflowMap.tsx`, `metrics_collector.py`, `production_ledger.py`, `production_stats.py`, `hermes_prompt_impact.py`, biểu đồ `StatsHermesCharts` và so sánh prompt `StatsHermesPromptComparison`.
- **Gemini API Key Pool:** Bộ xoay vòng & failover nhiều API key (`shared/infra/gemini_keys.py`, `shared/core/gemini_keys.py`) kèm UI `GeminiKeyPoolPanel.tsx`, đấu nối vào các module AI/learning/article/facebook.

### 2.6. Tool Video Affiliate
- **Trên Central Hub (`/affiliate`, `TiktokNews`):** Thêm `affiliate_service.py` (dual engine Google Flow & Grok AI), tab `AffiliateChromeTab.tsx`, mở rộng `routers/affiliate.py` (cài đặt, quản lý Chrome profiles, import cookies, phân tích motion, live logs, quản lý queue và file đầu vào/đầu ra).
- **Server local độc lập (`Video Affiliate/`, ngoài Git):**
  - Server chạy riêng `local_affiliate_server.py` (`start_local_affiliate.sh`, cổng `8765`), tách khỏi `TiktokNews`.
  - Tự động hóa giao diện chính Google Flow: ô chat dưới đáy, chế độ `Chỉ tạo ảnh` / `Tạo ảnh → Video`, 14 tỷ lệ khung hình, 3 model ảnh Nano Banana, 2 model video (`Omni 1.2 Flash`, `Veo 3.1 - Lite` — kiểm tra ở bước cấu hình và ngay trước khi gửi), số lượng `x1`–`x4`, giãn cách `2s/bước`, thu phóng `50%` native, hiển thị `Lưới` + `N`.
  - Cổng bắt buộc có ảnh hợp lệ trước khi tạo video; lưu & tự dọn file tạm trong `assets/tmp_flow/`; chỉ trả MP4 ở job video.
  - Tự retry `<flow-error-tile>` tối đa 5 lần với lỗi tạm thời; dừng ngay khi gặp cảnh báo hoạt động bất thường / CAPTCHA / quota / policy hoặc khi trình duyệt bị đóng đột ngột.
  - Nối clip theo thời lượng `8s / 16s / 24s / 32s` bằng FFmpeg (tách frame cuối, ghép chuyển cảnh mờ dần `xfade` / `acrossfade`), ô nhập prompt động theo từng cảnh và gọi Gemini bù cảnh thiếu (`gemini-3.5-flash-lite` → `gemini-3-flash-preview` → `gemini-2.5-flash`).
  - Giữ các cảnh `2..N` chạy **trong cùng 1 project Flow** (7 bước, cập nhật `project_url` và truyền `seen_video_ids` chống tải trùng clip cũ).
  - Cuộn vào giữa, hover đúng `flow-video-tile > div.container.fluid` của video mới và bấm nút `Tải xuống` (chặn bấm nhầm tile cũ bị recycle, chọn mục menu chất lượng nếu có, fallback tải trực tiếp `<video src>`).

### 2.7. Kiến trúc, Giao diện & Hạ tầng (`TiktokNews`)
- **Backend & Domain Architecture:** Tách `backend/main.py` thành 9 router (+ 5 router con `learning_routes/`), `core/deps.py`, `core/process_manager.py`, `shared/services/sheet_api.py`; chuẩn hóa `shared/{ports,adapters,application,contracts,infra}/`, `shared/core/production/state_machine.py`, `job_service.py`, `shared/core/channels/{registry,router}.py`.
- **Frontend & CSS:** Tách `index.css` thành 8 file theme CSS, thêm `vercel-editorial-override.css`; chia nhỏ các component lớn (`ImportJsonPanel`, `FacebookGroupSourcesPanel`, `KnowledgeVaultPanel`, `KnowledgeBrainMapPanel`, `ToolYouTube`).
- **Tổ chức mã nguồn & CI:** Quy hoạch `scripts/{cli,linux,windows}/` và `tests/{architecture,editorial,integrations,learning,video}/`, thêm `docs/PROJECT_STRUCTURE.md`, cập nhật `shared/database/maintenance.py`; bổ sung `ffmpeg` vào `.github/workflows/ci.yml` cùng `python-multipart` và `opencv-python-headless` vào `requirements.txt`.

---

## 3. Lịch sử commit (`TiktokNews`, 01/12 – 18/12/2026)

| # | Ngày giờ (`+07`) | Commit | Nhánh | Quy mô | Nội dung commit |
|---|---|---|---|---|---|
| 1 | 02/12 18:41 | `38d35b3` | `main`, `staff` | 101 file (`+25.926 / -4.149`) | `refactor(backend): split Hub API into 9 routers; add Tuoi Tre Video, 3-layer AI Self-Learning, Editorial Writer, Semantic Vector DB & Vision image guard` |
| 2 | 03/12 09:34 | `7b2c0ba` | `main`, `staff` | 187 file (`+9.958 / -15.451`) | `refactor: modularize database, frontend features, backend services, shared/core domains, and clean unused files` |
| 3 | 03/12 10:11 | `f043831` | `main`, `staff` | 23 file (`+6.180 / -5.603`) | `refactor: split worker, article, and facebook pipelines into crawl-script-render-publish stages` |
| 4 | 03/12 14:17 | `a5728e7` | `main`, `staff` | 3 file (`+656 / -44`) | `fix(chatgpt): support new submit button UI, verify prompt replacement and submission` |
| 5 | 03/12 17:09 | `ea464dd` | `main`, `staff` | 24 file (`+4.342 / -30`) | `feat(hub): add unified multi-source channel registration; disable TikTok auto-reroute and guard bare body title` |
| 6 | 04/12 10:37 | `4b6ee20` | `main`, `staff` | 16 file (`+5.766 / -52`) | `feat(learning): add KnowledgeVault RAG, Auto-Knowledge Harvester (URL/RSS/YouTube/Trends) & fallback protection` |
| 7 | 04/12 11:32 | `ded5269` | `main`, `staff` | 10 file (`+2.482 / -32`) | `feat(learning): add Brain Map & Heatmap UI, craft-first storytelling distillation, and full-auto default` |
| 8 | 04/12 11:49 | `c18bedc` | `main`, `staff` | 1 file (`+1`) | `fix(ci): add python-multipart to requirements.txt for FastAPI Form/UploadFile routes` |
| 9 | 04/12 11:54 | `a3d9012` | `main`, `staff` | 2 file (`+4`) | `fix(ci): install ffmpeg in CI workflow and add opencv-python-headless to requirements.txt` |
| 10 | 06/12 10:21 | `3769dbd` | `main`, `staff` | 176 file (`+29.462 / -13.368`) | `update612` |
| 11 | 06/12 18:48 | `d37f977` | `main`, `staff` | 148 file (`+18.333 / -12.156`) | `update 612` |
| 12 | 07/12 13:32 | `b35d404` | `main`, `staff` | 50 file (`+5.557 / -944`) | `update 712` |
| 13 | 14/12 10:14 | `cf60c9e` | `main`, `staff` | 94 file (`+25.404 / -842`) | `add manager profile` |
| 14 | 14/12 10:28 | `94a89aa` | `staff` | 2 file (`+28 / -3`) | `fix CI regression and Hermes topic filtering` |
| 15 | 18/12 10:34 | `3f27025` | `staff` | 100 file (`+11.344 / -2.979`) | `feat(hub): add Gemini key pool, source credit, affiliate service & YouTube/Chrome updates` |

---

## 4. Chi tiết theo mốc ngày

- **02/12 (`38d35b3`):** Tách `backend/main.py` thành 9 router; thêm `creator_vnego` (Tuổi Trẻ Video, VnEGo, DT360), AI Self-Learning 3 lớp, `ToolAILearning`, `ToolStats`, `ToolWorkflowMap`, `semantic_vector_db`, `story_dedup`, `video_vector_dedup`, `frame_detector`, migration `006`.
- **03/12 (`7b2c0ba`, `f043831`, `a5728e7`, `ea464dd`):** Module hóa DB/frontend/backend/`shared/core`; tách pipeline thành 4 chặng `crawl → script → render → publish`; sửa nút gửi & xác minh submit ChatGPT; thêm đăng ký kênh đa nguồn, tắt auto-reroute TikTok.
- **04/12 (`4b6ee20`, `ded5269`, `c18bedc`, `a3d9012`):** Thêm `KnowledgeVault` RAG, `KnowledgeHarvester`, `KnowledgeBrainMapPanel` & Heatmap; sửa CI (`python-multipart`, `opencv-python-headless`, `ffmpeg`).
- **06/12 (`3769dbd`, `d37f977`):** Tách component frontend & 8 theme CSS; thêm `decision_log`, `originality_guard`, `visual_plan`; quy hoạch `scripts/` & `tests/`; chuẩn hóa `shared/{ports,adapters,application,contracts,infra}/`; chia `routers/learning.py` thành 5 router con; tách `vault/`, `harvester/`, `shared/core/media/`; thêm `state_machine.py` & `tests/architecture/`.
- **07/12 (`b35d404`):** Thêm xác thực, phân quyền & multi-tenancy (`auth_service.py`, `AccountSettingsPage`, `LoginPage`, `UserRolesPage`); cập nhật `maintenance.py` và `vietnamese_accent.py`.
- **14/12 (`cf60c9e`, `94a89aa`):** Thêm Chrome Profile Manager, `creator_youtube` (`ToolYouTube`), Edit Studio (`CapCutEditWorkbench`, `edit_mode_config`), `hermes_prompt_impact`, `chatgpt_logger`; sửa lọc chủ đề Hermes (`94a89aa`).
- **14/12 chiều – 17/12 (commit `3f27025` ngày 18/12):**
  - **14/12:** Thêm `source_credit.py`, tách `features/youtube/` + API cookie YouTube, thêm Gemini API Key Pool + `GeminiKeyPoolPanel`, thêm `run_self_learning.py` và `vercel-editorial-override.css`.
  - **15/12:** Cập nhật `youtube_crawler.py` (cooldown IP, bot-check), `ytsave_downloader.py` (Cloudflare, SaveNow/browser fallback), Chrome Profiles (`/sync`, `/import-cookies`), `story_dedup.py` (`is_recurring_daily_news`), `semantic_vector_db.py`.
  - **16/12:** Gộp tab Google Sheet đầu ra về `tổng`; thêm `affiliate_service.py` & `AffiliateChromeTab.tsx`; sửa `vietnamese_accent.py` và chờ trả đủ kết quả ở `chatgpt_automator.py` / `article_chatgpt_automator.py`. *(Ngoài Git: dựng `Video Affiliate/local_affiliate_server.py`.)*
  - **17/12:** Truyền `source_name` trong `worker.py`; ưu tiên đọc `VOICEBOX_API_KEY` từ `.env` trong `tts_api.py`. *(Ngoài Git: hoàn thiện automation Google Flow trong `Video Affiliate/` — cấu hình ảnh/video, 50% zoom, `Lưới` + `N`, retry lỗi tạm, nối clip `8–32s` crossfade + Gemini bù prompt, giữ cùng 1 project ở cảnh `2..N`, hover đúng `div.container.fluid` để tải video.)*

---

## 5. Kiểm tra chất lượng trước khi commit (`3f27025`)

- **Vệ sinh secret:**
  - Gỡ 2 chỗ so sánh key Voicebox cũ bị hardcode trong `shared/services/tts_api.py`.
  - Thay 2 key Gemini thật trong fixture test `tests/learning/test_gemini_key_pool.py` bằng chuỗi giả (`FAKE.TEST_KEY_ALPHA_123456`, `FAKE.TEST_KEY_BETA_654321`).
  - Đối chiếu toàn bộ 16 giá trị nhạy cảm (dài `≥ 16` ký tự) trong `.env` với staged diff: **0 trùng khớp**.
  - Quét lại toàn bộ diff `94a89aa..HEAD` theo các mẫu tiền tố key (`AQ.`, `AIza`, `ya29.`, `gh*`, `xox*`, `sk-`, `vbox_`): **0 kết quả**.
- **Python compile:** `compileall -q apps shared adsup_central_hub/backend scripts tests run_self_learning.py` — **OK**.
- **Python unit tests:** `python -m unittest discover -s tests -p 'test_*.py'` — **416/416 OK** (`104.9s`); chạy lại `tests/learning/test_gemini_key_pool.py` sau khi đổi fixture: **2/2 OK**.
- **Frontend lint:** `npm run lint` (`oxlint`) — **0 lỗi, 7 cảnh báo** (`40ms`).
- **Frontend build:** `npm run build` (`tsc -b && vite build`) — **OK** (`754ms`, cảnh báo chunk JS `> 500 kB`).
