# Báo cáo cập nhật (Tháng 12/2026)

- **Ngày lập báo cáo:** 18/12/2026 (`+07:00`)
- **Kho Git:** `TiktokNews` (`origin`: `git@github.com:itadsup1-boop/manyaccount.git`)
- **Nhánh làm việc:** `staff`
- **Nhánh chính:** `main` (tại `cf60c9e`, ngày 14/12/2026)
- **Phạm vi:** Giai đoạn `01/12/2026 – 17/12/2026` (kèm commit chốt ngày `18/12/2026` cho phần tồn chưa commit 14–17/12)

---

## 1. Tổng quan trạng thái Git

- Trong `01/12 – 17/12/2026`, `TiktokNews` có **14 commit** (tác giả `NguyenBaoLongg`):
  - `main` / `origin/main`: **13 commit** (`38d35b3` → `cf60c9e`), dừng lúc `14/12/2026 10:14`.
  - `staff` / `origin/staff`: **14 commit** (hơn `main` 1 commit `94a89aa` lúc `14/12/2026 10:28`).
  - `backup-local-1112`: không có commit tháng 12 (dừng ở `12/11/2026`, `d891558`).
- **Tổng biến động ròng `0771e6f..94a89aa` (25/11 → 14/12):** `582` file, `+110.319 / -28.894` dòng.
- Ngày `18/12/2026`, toàn bộ thay đổi chưa commit từ chiều `14/12` đến `17/12` đã được rà soát secret, kiểm thử và đóng gói vào commit **`3f27025`** trên nhánh `staff` (`100` file, `+11.344 / -2.979` dòng).
- **Mục giữ ngoài commit:**
  - `TiktokNews/docs/awesome-design-md-main/` (~5,1 MB, thư mục tài liệu tham khảo bên ngoài) — giữ untracked, chưa đưa vào Git.
  - `Video Affiliate/` — thư mục độc lập, **chưa khởi tạo Git**.
  - `Tool Media/khoi_dong_central_hub.sh` — nằm ngoài repo `TiktokNews` (thư mục `.git` ở gốc `Tool Media/` chỉ có `hooks/`, không phải repo Git hợp lệ).

---

## 2. Lịch sử commit (01/12 – 18/12/2026)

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

## 3. Tóm tắt các hạng mục đã hoàn thành

### 3.1. Trong `TiktokNews` (đã commit `02/12 – 18/12`)
- **02/12 (`38d35b3`):** Tách `backend/main.py` thành 9 router; thêm `apps/creator_vnego` (Tuổi Trẻ Video, VnEGo, DT360); bổ sung hệ thống AI Self-Learning 3 lớp (`self_learning_critic`, `hermes_bridge`, `prompt_audit_optimizer`, `editorial_writer`, `ToolAILearning`, `ToolStats`, `ToolWorkflowMap`); thêm `semantic_vector_db`, `story_dedup`, `video_vector_dedup`, `frame_detector`, migration `006_allow_multi_channel_facebook_sources.sql`.
- **03/12 (`7b2c0ba`, `f043831`, `a5728e7`, `ea464dd`):** Module hóa DB, frontend features, backend services, `shared/core`; tách pipeline worker/article/facebook thành 4 chặng `crawl → script → render → publish`; sửa ChatGPT automator theo nút gửi mới + xác minh submit; thêm luồng đăng ký kênh đa nguồn (`channel_onboarding.py`, `ToolChannelRegister.tsx`), tắt auto-reroute TikTok.
- **04/12 (`4b6ee20`, `ded5269`, `c18bedc`, `a3d9012`):** Thêm `KnowledgeVault` RAG, `KnowledgeHarvester` (URL/RSS/YouTube/Trends), `KnowledgeBrainMapPanel` & Heatmap; sửa CI (`python-multipart`, `opencv-python-headless`, `ffmpeg`).
- **06/12 (`3769dbd`, `d37f977`):**
  - Tách các component frontend lớn và `index.css` (8 file theme CSS); thêm `decision_log`, `originality_guard`, `visual_plan`; quy hoạch `scripts/{cli,linux,windows}/` và `tests/{editorial,integrations,learning,video}/`.
  - Chuẩn hóa kiến trúc `shared/{ports,adapters,application,contracts,infra}/`; chia `routers/learning.py` thành 5 router con trong `learning_routes/`; tách `vault/`, `harvester/`, `shared/core/media/`; thêm `state_machine.py` và `tests/architecture/`.
- **07/12 (`b35d404`):** Bổ sung xác thực, phân quyền và multi-tenancy (`auth_service.py`, `AccountSettingsPage`, `LoginPage`, `UserRolesPage`, bảo vệ các router chính); cập nhật `shared/database/maintenance.py` và `vietnamese_accent.py`.
- **14/12 (`cf60c9e`, `94a89aa`):**
  - Thêm quản lý Chrome Profile (`chrome_profiles.py`, `chrome_profile_manager.py`, `ChromeProfilesPage`), `apps/creator_youtube` (`ToolYouTube`, crawler, `ytsave_downloader`), Edit Studio (`CapCutEditWorkbench`, `ToolEditStudio`, `edit_mode_config.py`), `hermes_prompt_impact.py`, `chatgpt_logger.py`.
  - Sửa `self_learning_critic.py` (`94a89aa`) tránh loại nhầm video chứa từ `"quảng cáo"` theo nghĩa phản biện trong transcript và giữ `title` gốc cạnh `hook`.
- **14/12 chiều – 17/12 (commit `3f27025` ngày `18/12`):**
  - Thêm Gemini API multi-key rotation & failover pool (`shared/infra/gemini_keys.py`, `shared/core/gemini_keys.py`, `GeminiKeyPoolPanel.tsx`).
  - Thêm post-process gắn nguồn cuối video dọc (`shared/core/video/source_credit.py`) và truyền `source_name` trong `worker.py` / các pipeline render.
  - Tách `ToolYouTube.tsx` sang `features/youtube/`; thêm API cookie YouTube (`/api/youtube/cookies*`), cooldown chặn IP & bot-check (`youtube_crawler.py`), kiểm tra Cloudflare & fallback SaveNow/browser (`ytsave_downloader.py`); nâng `yt-dlp==2026.12.12`, `yt-dlp-ejs==0.9.0`.
  - Mở rộng Chrome Profiles (`/sync`, `/import-cookies`, UI `ChromeProfileDetails`, `ProfileActionDialog`).
  - Thêm `affiliate_service.py`, `AffiliateChromeTab.tsx` và mở rộng `routers/affiliate.py` trên Hub.
  - Gộp tab Google Sheet đầu ra về thống nhất tab `tổng` (`shared/core/publishing/policies.py` và các pipeline publish).
  - Cải thiện `story_dedup.py` (`is_recurring_daily_news`), `semantic_vector_db.py`, `vietnamese_accent.py`, `chatgpt_automator.py` / `article_chatgpt_automator.py` (chờ trả xong dữ liệu trước khi đóng trình duyệt), và ưu tiên đọc `VOICEBOX_API_KEY` từ `.env` (`tts_api.py`).

### 3.2. Ngoài Git (`Video Affiliate/` – 16/12 & 17/12)
- Dựng server local độc lập `local_affiliate_server.py` (`start_local_affiliate.sh`, cổng `8765`), tách khỏi `TiktokNews`.
- Hoàn thiện automation Google Flow (`flow_custom_runner.py`, `flow_custom_workflow.json`, `local_affiliate_service.py`, `local_ui.html`, `video_editor.py`):
  - Ô chat chính dưới đáy, chọn `Chỉ tạo ảnh` / `Tạo ảnh → Video`, 14 tỷ lệ khung hình, 3 model ảnh Nano Banana, 2 model video (`Omni 1.2 Flash`, `Veo 3.1 - Lite` — kiểm tra ở bước cấu hình và trước khi bấm gửi), `x1`–`x4`, giãn cách `2s/bước`, thu phóng `50%` native, hiển thị `Lưới` + `N`.
  - Bắt buộc có ảnh hợp lệ trước khi tạo video; lưu file tạm ở `assets/tmp_flow/` và tự dọn; chỉ trả MP4 ở job video.
  - Retry `<flow-error-tile>` tối đa 5 lần với lỗi tạm thời; dừng ngay khi có cảnh báo hoạt động bất thường / CAPTCHA / quota / policy hoặc khi trình duyệt bị đóng đột ngột.
  - Nối clip `8s / 16s / 24s / 32s` bằng FFmpeg (tách frame cuối, chuyển cảnh `xfade` / `acrossfade`), ô prompt động theo từng cảnh và dùng Gemini bù cảnh thiếu (`gemini-3.5-flash-lite` → `gemini-3-flash-preview` → `gemini-2.5-flash`).
  - Giữ các cảnh `2..N` chạy **trong cùng 1 project Flow** (7 bước, cập nhật `project_url`, truyền `seen_video_ids` chống tải trùng).
  - Ưu tiên cuộn vào giữa, hover đúng `flow-video-tile > div.container.fluid` rồi bấm nút `Tải xuống` (fallback tải trực tiếp `<video src>`).

---

## 4. Kiểm tra chất lượng trước khi commit (`3f27025`)

- **Vệ sinh secret:**
  - Gỡ 2 chỗ so sánh key Voicebox cũ bị hardcode trong `shared/services/tts_api.py` (giữ logic ưu tiên đọc `VOICEBOX_API_KEY` từ `.env`).
  - Thay 2 key Gemini thật trong fixture test `tests/learning/test_gemini_key_pool.py` bằng chuỗi giả (`FAKE.TEST_KEY_ALPHA_123456`, `FAKE.TEST_KEY_BETA_654321`).
  - Đối chiếu toàn bộ 16 giá trị nhạy cảm (dài `≥ 16` ký tự) trong `.env` với staged diff: **0 trùng khớp**.
- **Python compile:** `compileall -q apps shared adsup_central_hub/backend scripts tests run_self_learning.py` — **OK**.
- **Python unit tests:** `python -m unittest discover -s tests -p 'test_*.py'` — **416/416 OK** (`104.9s`). *(Đã chạy lại `tests/learning/test_gemini_key_pool.py` sau khi đổi fixture: 2/2 OK.)*
- **Frontend lint:** `npm run lint` (`oxlint`) — **0 lỗi, 7 cảnh báo** (`40ms`).
- **Frontend build:** `npm run build` (`tsc -b && vite build`) — **OK** (`754ms`, cảnh báo chunk JS `> 500 kB`).
