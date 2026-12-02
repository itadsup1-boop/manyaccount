import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Workflow,
  Newspaper,
  Users,
  Video,
  Send,
  ShieldCheck,
  Mic,
  BrainCircuit,
  Film,
  CheckCircle2,
  CloudUpload,
  ClipboardCheck,
  BarChart3,
  Sparkles,
  BookOpen,
  RefreshCw,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  ExternalLink,
  ArrowRight,
  Database,
  Filter,
} from 'lucide-react';

interface LiveStats {
  total_channels: number;
  analytics_videos: number;
  analytics_synced_at: string;
  active_playbooks: number;
  pending_playbooks: number;
  story_vectors: number;
  video_vectors: number;
  ledger_items: number;
  issues_3d: number;
  top_issue: string;
  hermes_installed: boolean;
}

interface FlowNode {
  id: string;
  x: number;
  y: number;
  title: string;
  subtitle: string;
  category: 'trigger' | 'process' | 'ai' | 'qa' | 'output' | 'learning';
  icon: React.ElementType;
  badge?: (stats: LiveStats | null) => string;
  description: string;
  inputs: string[];
  outputs: string[];
  internals: string[];
  files: string[];
  route?: string;
  routeLabel?: string;
}

interface FlowEdge {
  from: string;
  to: string;
  label?: string;
  isFeedback?: boolean;
  color?: string;
}

interface WorkflowDef {
  id: string;
  label: string;
  summary: string;
  width: number;
  height: number;
  nodes: FlowNode[];
  edges: FlowEdge[];
}

const NODE_W = 228;
const NODE_H = 88;

const CATEGORY_COLORS: Record<FlowNode['category'], { border: string; bg: string; iconBg: string; text: string }> = {
  trigger: { border: '#3b82f6', bg: '#eff6ff', iconBg: '#2563eb', text: '#1d4ed8' },
  process: { border: '#0ea5e9', bg: '#f0f9ff', iconBg: '#0284c7', text: '#0369a1' },
  ai: { border: '#8b5cf6', bg: '#f5f3ff', iconBg: '#7c3aed', text: '#6d28d9' },
  qa: { border: '#f59e0b', bg: '#fffbeb', iconBg: '#d97706', text: '#b45309' },
  output: { border: '#10b981', bg: '#ecfdf5', iconBg: '#059669', text: '#047857' },
  learning: { border: '#ec4899', bg: '#fdf2f8', iconBg: '#db2777', text: '#be185d' },
};

const WORKFLOWS: WorkflowDef[] = [
  {
    id: 'master',
    label: '🌐 Toàn Bộ Hệ Thống (Master Flow)',
    summary: 'Toàn cảnh quy trình khép kín từ 4 nguồn đầu vào → Chống trùng → AI Biên Tập → Dựng Video & QA → Đăng TikTok → Đo chỉ số (:4000) → Hermes & Gemini 3 Tự Học bơm ngược lại Prompt.',
    width: 1620,
    height: 760,
    nodes: [
      {
        id: 'src_article',
        x: 40,
        y: 50,
        title: '1A. Nguồn Bài Báo',
        subtitle: 'VnExpress, 24h, CafeF...',
        category: 'trigger',
        icon: Newspaper,
        description: 'Tự động quét bài báo mới theo danh sách đầu báo đã gắn cho từng kênh đích.',
        inputs: ['URL chuyên mục báo theo kênh'],
        outputs: ['Tiêu đề bài báo + Nội dung + Ảnh gốc'],
        internals: [
          'Cào RSS / HTML bài mới nhất trong ngày',
          'Chặn trùng URL trong article_processed_links.json',
          'Chặn trùng sự kiện bằng Story Vector',
        ],
        files: ['apps/creator_article/article_pipeline_core.py'],
        route: '/article',
        routeLabel: 'Mở Tool Bài Báo',
      },
      {
        id: 'src_fb_page',
        x: 40,
        y: 185,
        title: '1B. Facebook Fanpage',
        subtitle: 'Reels / Video Fanpage',
        category: 'trigger',
        icon: Users,
        description: 'Dùng Via Facebook (theo kênh hoặc Via chung) quét Reels/Video mới nhất trong vùng [role="main"] của Fanpage.',
        inputs: ['Link Fanpage + Cookie Via + Mốc last_video_id'],
        outputs: ['Video MP4 + Caption gốc (yt-dlp)'],
        internals: [
          'Lọc sạch thông báo (Unread...), bỏ bài chỉ có ảnh',
          'Tự dừng cuộn khi chạm mốc bài cũ của lần quét trước',
          'Tải video bằng yt-dlp / Playwright fallback',
        ],
        files: ['apps/creator_facebook/facebook_pipeline/page_crawler.py', 'apps/creator_facebook/fb_downloader.py'],
        route: '/facebook?tab=sources',
        routeLabel: 'Mở Nguồn Page',
      },
      {
        id: 'src_fb_group',
        x: 40,
        y: 320,
        title: '1C. Facebook Group',
        subtitle: 'Auto-Join + Chỉ lấy Video',
        category: 'trigger',
        icon: Users,
        description: 'Tự động bấm "Tham gia nhóm" nếu Via chưa vào, bóc bài Comet DOM mới và chỉ giữ bài viết có video thật.',
        inputs: ['Link Group + Cookie Via + Mốc ngày'],
        outputs: ['Video MP4 đúng data-video-id + Caption bài đăng'],
        internals: [
          'Tự động kiểm tra & ấn "Tham gia nhóm"',
          'Loại bỏ bài chỉ có ảnh (kể cả khi comment có video/GIF)',
          'Tải chính xác stream DASH bằng Playwright',
        ],
        files: ['apps/creator_facebook/facebook_pipeline/group_crawler.py'],
        route: '/facebook?tab=groups',
        routeLabel: 'Mở Nguồn Group',
      },
      {
        id: 'src_tiktok',
        x: 40,
        y: 455,
        title: '1D. TikTok Matrix & TeleBot',
        subtitle: 'Kênh TikTok nguồn / Gửi tay',
        category: 'trigger',
        icon: Video,
        description: 'Quét video viral từ các kênh TikTok nguồn theo từng tài khoản hoặc nhận link gửi trực tiếp từ Telegram Bot.',
        inputs: ['Danh sách kênh TikTok nguồn / Link Telegram'],
        outputs: ['Video nguồn MP4 + Caption'],
        internals: [
          'Tải qua TikWM / yt-dlp',
          'TeleBot hỗ trợ 4 chế độ biên tập + đẩy thẳng làn ưu tiên',
        ],
        files: ['shared/core/worker.py', 'apps/creator_facebook/fb_pipeline.py'],
        route: '/tiktok',
        routeLabel: 'Mở Tool TikTok',
      },
      {
        id: 'dedup',
        x: 340,
        y: 250,
        title: '2. Chống Trùng 3 Lớp',
        subtitle: 'DB ID · Hash · Vector',
        category: 'process',
        icon: ShieldCheck,
        badge: (s) => (s ? `${s.story_vectors} story · ${s.video_vectors} vid` : '...'),
        description: 'Chặn tuyệt đối việc làm trùng 1 sự kiện hoặc 1 video bị re-up cắt ghép lại từ nhiều Page/Group/Báo khác nhau.',
        inputs: ['URL, Video ID, File MP4, Tiêu đề'],
        outputs: ['Bài sạch duy nhất đi tiếp vào AI'],
        internals: [
          'Lớp 1: Kiểm tra ID bài / URL trên Supabase',
          'Lớp 2: SHA-256 File Hash + Video Vector 512 chiều (10 dHash)',
          'Lớp 3: Story Vector (thực thể + số liệu + độ tương đồng ngữ nghĩa)',
        ],
        files: ['shared/core/video_vector_dedup.py', 'shared/core/story_dedup.py'],
      },
      {
        id: 'ai_brain',
        x: 640,
        y: 250,
        title: '3. Whisper + ChatGPT Web',
        subtitle: 'Bơm Playbook tự học + Kịch bản',
        category: 'ai',
        icon: BrainCircuit,
        badge: (s) => (s ? `${s.active_playbooks}/${s.total_channels} kênh có Playbook` : '...'),
        description: 'Bóc lời thoại tiếng Việt bằng Faster-Whisper, sau đó gửi Video + Thoại + Bài học từ AI Tự Học sang ChatGPT/Gemini Web viết JSON kịch bản.',
        inputs: ['Video MP4 / Bài báo + Whisper Transcript + channel_learning.json'],
        outputs: ['JSON: title_tiktok, hook, script_voice, tone, beats'],
        internals: [
          'Faster-Whisper (CPU int8) bóc tách lời thoại gốc (70% bám thoại)',
          'prompt_builder.py tự động chèn Playbook v1/v2 của kênh',
          'Nếu bài thiếu dữ liệu → Tự chuyển Hook + Video gốc (title ngắn đọc luôn, title dài biến tấu thành Hook)',
        ],
        files: ['shared/core/prompt_builder.py', 'apps/creator_facebook/chatgpt_automator.py', 'apps/creator_facebook/facebook_pipeline/hook_mode.py'],
      },
      {
        id: 'render_qa',
        x: 940,
        y: 250,
        title: '4. Voice AI + FFmpeg + QA',
        subtitle: 'TTS · Blur Logo · VideoQA',
        category: 'qa',
        icon: Film,
        badge: (s) => (s ? `${s.issues_3d} lỗi/skip (3 ngày)` : '...'),
        description: 'Tạo giọng đọc AI theo tone cảm xúc, dựng video 1080x1920 (Full AI hoặc Hook + Video gốc), tự blur watermark và kiểm định VideoQA.',
        inputs: ['Hook / Script + Video gốc + Frame & Font kênh'],
        outputs: ['File MP4 chuẩn 1080x1920 30fps đạt VideoQA'],
        internals: [
          'Voicebox TTS đọc Hook & Script theo tone cảm xúc',
          'Tự phát hiện & blur vùng logo/watermark đối thủ',
          'VideoQA kiểm tra codec, đen khung hình, mất tiếng (cho phép im lặng tự nhiên ở clip gốc)',
        ],
        files: ['apps/creator_facebook/fb_pipeline.py', 'shared/core/video_qa.py'],
      },
      {
        id: 'out_sheet',
        x: 1245,
        y: 120,
        title: '5A. Drive + Google Sheet',
        subtitle: 'Page / Báo / TikTok đăng thẳng',
        category: 'output',
        icon: CloudUpload,
        badge: (s) => (s ? `${s.ledger_items} bài trong sổ cái` : '...'),
        description: 'Video từ Fanpage, Bài Báo, TikTok Matrix bỏ qua duyệt tay: upload thẳng Google Drive, ghi Google Sheet chờ lịch đăng & lưu Sổ cái sản xuất.',
        inputs: ['MP4 đạt QA + Metadata kịch bản'],
        outputs: ['Link Google Drive + Dòng Google Sheet + Bản ghi Production Ledger'],
        internals: [
          'Upload MP4 lên Google Drive',
          'Ghi dòng mới vào Google Sheet (trạng thái uploaded)',
          'Ghi vào data/production_ledger.jsonl để sau khớp chỉ số TikTok',
        ],
        files: ['shared/core/production_ledger.py', 'apps/creator_facebook/fb_sheet_api.py'],
      },
      {
        id: 'out_review',
        x: 1245,
        y: 355,
        title: '5B. Chờ Duyệt Group',
        subtitle: 'Duyệt tay trên Web Hub',
        category: 'qa',
        icon: ClipboardCheck,
        description: 'Riêng video nguồn Facebook Group dừng ở hàng chờ duyệt trên Web Hub để bạn xem trước rồi bấm Duyệt & Đăng (hoặc Xóa).',
        inputs: ['MP4 Group + bản ghi facebook_group_videos (pending_review)'],
        outputs: ['Bấm Duyệt → Upload Drive + Ghi Google Sheet'],
        internals: [
          'Cập nhật bản ghi claim thành pending_review (đã sửa lỗi 23505)',
          'Xem preview trực tiếp trên media.adsup.vn',
          'Duyệt xong tự xóa file local giữ sạch ổ cứng',
        ],
        files: ['apps/creator_facebook/facebook_pipeline/group_review.py'],
        route: '/facebook?tab=group-review',
        routeLabel: 'Mở Chờ Duyệt Group',
      },
      {
        id: 'analytics',
        x: 1245,
        y: 575,
        title: '6. TikTok Analytics (:4000)',
        subtitle: 'Đo Views · Likes · Shares · Giờ vàng',
        category: 'learning',
        icon: BarChart3,
        badge: (s) => (s ? `${s.analytics_videos.toLocaleString()} video đã đo` : '...'),
        description: 'Hệ thống tiktok-analytics-dashboard tự động cào chỉ số thật sau khi đăng (views, likes, comments, shares, growth 24h, 24 khung giờ vàng).',
        inputs: ['6 kênh TikTok đang hoạt động'],
        outputs: ['API http://127.0.0.1:4000/api/videos & /best-posting-times'],
        internals: [
          'Ánh xạ đủ 6 kênh (Adsupnews ↔ adsup.news_, adsup_sport ↔ adsup_sport8...)',
          'Khớp ngược tiêu đề TikTok với Sổ cái sản xuất & lịch sử ChatGPT',
          'Chấm điểm chống ngoại lệ theo trung vị (median)',
        ],
        files: ['shared/core/metrics_collector.py'],
        route: '/learning',
        routeLabel: 'Mở AI Tự Học',
      },
      {
        id: 'hermes_learn',
        x: 640,
        y: 575,
        title: '7. Hermes + Gemini 3 Tự Học',
        subtitle: 'Rút kinh nghiệm → Playbook v1/v2',
        category: 'learning',
        icon: Sparkles,
        badge: (s) => (s ? (s.hermes_installed ? 'Hermes v0.23.4 OK' : 'Built-in Critic') : '...'),
        description: 'Hermes Agent (Nous Research) & Gemini 3 Flash (chỉ đọc TEXT, 0đ Free Tier) soi bài lỗi/skip + Top 5 thắng vs Bottom 5 flop để viết Playbook cải thiện.',
        inputs: ['Top 5 thắng · Bottom 5 flop · quality_log lỗi · Khung giờ vàng'],
        outputs: ['Playbook v1/v2/v3 (Bán tự động duyệt 1 nút / Full-Auto + Rollback)'],
        internals: [
          'Không cần gửi file video — chỉ phân tích TEXT siêu nhẹ',
          'Chế độ Bán tự động: đề xuất lên Web Hub chờ bạn bấm Duyệt',
          'Khi duyệt → ghi vào data/channel_learning.json bơm ngược lại Bước 3!',
        ],
        files: ['shared/core/self_learning_critic.py', 'shared/core/hermes_bridge.py', 'hermes_skills/adsup-self-learning/SKILL.md'],
        route: '/learning',
        routeLabel: 'Duyệt Playbook',
      },
    ],
    edges: [
      { from: 'src_article', to: 'dedup' },
      { from: 'src_fb_page', to: 'dedup' },
      { from: 'src_fb_group', to: 'dedup' },
      { from: 'src_tiktok', to: 'dedup' },
      { from: 'dedup', to: 'ai_brain', label: 'Bài sạch' },
      { from: 'ai_brain', to: 'render_qa', label: 'JSON Kịch bản' },
      { from: 'render_qa', to: 'out_sheet', label: 'Page / Báo / TikTok' },
      { from: 'render_qa', to: 'out_review', label: 'Riêng Group' },
      { from: 'out_review', to: 'out_sheet', label: 'Sau khi Duyệt' },
      { from: 'out_sheet', to: 'analytics', label: 'Đăng TikTok & Đo chỉ số' },
      { from: 'analytics', to: 'hermes_learn', label: 'Top Win / Flop / Lỗi' },
      { from: 'hermes_learn', to: 'ai_brain', label: 'Vòng hồi tiếp: Bơm Playbook vào Prompt', isFeedback: true, color: '#db2777' },
    ],
  },
  {
    id: 'facebook',
    label: '📘 Luồng Facebook (Page & Group)',
    summary: 'Chi tiết luồng cào Facebook Fanpage & Group: Via Cookie riêng theo kênh, tự tham gia nhóm, lọc chỉ lấy video, Whisper, tự lùi về Hook + Video gốc khi thiếu dữ liệu.',
    width: 1520,
    height: 540,
    nodes: [
      {
        id: 'fb_via',
        x: 40,
        y: 180,
        title: '1. Cookie Via & Chọn Kênh',
        subtitle: 'Xóa sạch cookie cũ khi dán mới',
        category: 'trigger',
        icon: Users,
        description: 'Mỗi kênh có thể gắn 1 Via riêng (hoặc dùng Via chung). Trước khi bấm Chạy, bạn tick chọn các kênh cần cào.',
        inputs: ['Cookie Via (c_user, xs...) + Danh sách kênh đã tick'],
        outputs: ['Phiên Playwright sạch cho từng kênh'],
        internals: ['Xóa hoàn toàn fb_state/origins cũ khi nạp cookie mới', 'Chạy tuần tự các nguồn thuộc kênh đã chọn'],
        files: ['apps/creator_facebook/facebook_pipeline/auth.py'],
        route: '/facebook',
        routeLabel: 'Mở Tool Facebook',
      },
      {
        id: 'fb_crawl',
        x: 330,
        y: 180,
        title: '2. Cào & Lọc Chỉ Lấy Video',
        subtitle: 'Auto-Join Group · Chặn bài ảnh',
        category: 'process',
        icon: Filter,
        description: 'Page: chỉ quét trong [role="main"] (chặn thông báo Unread). Group: tự bấm Tham gia nhóm, phân tích Comet DOM và loại bài chỉ có ảnh.',
        inputs: ['URL Page / Group + Lịch sử bài cũ'],
        outputs: ['Danh sách bài có video thật (bỏ qua bài cũ)'],
        internals: ['Dừng cuộn sớm khi chạm mốc last_video_id', 'SourceRanker chỉ sắp xếp ưu tiên, không loại oan caption ngắn'],
        files: ['apps/creator_facebook/facebook_pipeline/page_crawler.py', 'apps/creator_facebook/facebook_pipeline/group_crawler.py'],
      },
      {
        id: 'fb_dl_whisper',
        x: 620,
        y: 180,
        title: '3. Tải Video + Faster-Whisper',
        subtitle: 'Bóc lời thoại tiếng Việt (int8)',
        category: 'process',
        icon: Mic,
        description: 'Tải MP4 + trích caption sạch (bỏ rác 10K/Xem thêm), kiểm tra trùng Hash & Video Vector, rồi chạy Faster-Whisper bóc lời thoại.',
        inputs: ['Link bài Facebook'],
        outputs: ['File MP4 + Clean Caption + Whisper Transcript'],
        internals: ['Group tải bằng Playwright theo đúng data-video-id', 'Chặn trùng Video Vector 512 chiều trước khi tốn lượt AI'],
        files: ['apps/creator_facebook/fb_downloader.py', 'shared/modules/whisper_transcriber.py'],
      },
      {
        id: 'fb_ai_fallback',
        x: 910,
        y: 180,
        title: '4. AI Biên Tập + Auto Fallback',
        subtitle: 'Đủ dữ liệu: Full AI · Thiếu: Hook+Video',
        category: 'ai',
        icon: BrainCircuit,
        description: 'Gửi Video + Whisper + Playbook tự học sang ChatGPT/Gemini. Nếu bài thiếu dữ liệu → tự chuyển sang Voice AI đọc Hook + giữ nguyên Video gốc.',
        inputs: ['MP4 + Caption sạch + Whisper + Playbook kênh'],
        outputs: ['Full AI Script HOẶC Hook + Video gốc'],
        internals: [
          'Title ngắn (≤18 từ) + thiếu dữ liệu → lấy luôn title cho Voice AI đọc',
          'Title dài đầy đủ nội dung → biến tấu thành 1 đoạn Hook 7–18 từ',
          'Chỉ bỏ qua nếu trùng Vector hoặc vi phạm chính sách nặng',
        ],
        files: ['apps/creator_facebook/fb_pipeline.py', 'apps/creator_facebook/facebook_pipeline/hook_mode.py'],
      },
      {
        id: 'fb_render_split',
        x: 1200,
        y: 80,
        title: '5A. Fanpage → Drive & Sheet',
        subtitle: 'Không cần duyệt tay',
        category: 'output',
        icon: CloudUpload,
        description: 'Dựng xong & qua VideoQA (không chặn im lặng clip gốc) → upload thẳng Drive, ghi Sheet chờ đăng & ghi Production Ledger.',
        inputs: ['MP4 Fanpage đạt QA'],
        outputs: ['Link Drive + Google Sheet (uploaded)'],
        internals: ['Chờ Tool TikTok đến lịch tự đăng', 'Ghi sổ cái để Hermes tự học về sau'],
        files: ['apps/creator_facebook/fb_pipeline.py'],
      },
      {
        id: 'fb_group_queue',
        x: 1200,
        y: 280,
        title: '5B. Group → Chờ Duyệt',
        subtitle: 'Update claim (hết lỗi 23505)',
        category: 'qa',
        icon: ClipboardCheck,
        description: 'Cập nhật bản ghi đã claim trong facebook_group_videos thành pending_review để bạn xem preview và bấm Duyệt trên Web Hub.',
        inputs: ['MP4 Group đạt QA'],
        outputs: ['Hàng chờ duyệt trên media.adsup.vn/facebook?tab=group-review'],
        internals: ['Đã sửa lỗi trùng khóa 23505 (UPDATE thay vì INSERT)', 'Duyệt xong mới đẩy Drive & Sheet'],
        files: ['apps/creator_facebook/facebook_pipeline/group_review.py'],
        route: '/facebook?tab=group-review',
        routeLabel: 'Mở Chờ Duyệt Group',
      },
    ],
    edges: [
      { from: 'fb_via', to: 'fb_crawl' },
      { from: 'fb_crawl', to: 'fb_dl_whisper', label: 'Chỉ bài có Video' },
      { from: 'fb_dl_whisper', to: 'fb_ai_fallback', label: 'MP4 + Whisper' },
      { from: 'fb_ai_fallback', to: 'fb_render_split', label: 'Nguồn Fanpage' },
      { from: 'fb_ai_fallback', to: 'fb_group_queue', label: 'Nguồn Group' },
    ],
  },
  {
    id: 'learning',
    label: '🧠 Luồng AI Tự Học (Hermes + Gemini 3)',
    summary: 'Chi tiết vòng lặp tự học 0đ Free Tier: đồng bộ 6 kênh từ API :4000, soi bài bị lỗi/skip, Hermes Agent & Gemini 3 Flash rút kinh nghiệm và bơm ngược vào tất cả các nguồn.',
    width: 1520,
    height: 540,
    nodes: [
      {
        id: 'lr_sources',
        x: 40,
        y: 90,
        title: '1A. Sổ Cái & Log Lỗi',
        subtitle: 'Ledger · quality_log · chatgpt_logs',
        category: 'trigger',
        icon: Database,
        badge: (s) => (s ? `${s.issues_3d} lỗi/skip (3 ngày)` : '...'),
        description: 'Ghi nhận toàn bộ kịch bản đã sản xuất từ Bài Báo, FB Page, FB Group, TikTok và lý do các bài bị skip/fail.',
        inputs: ['production_ledger.jsonl + quality_log.jsonl + chatgpt_logs'],
        outputs: ['Hồ sơ kịch bản gốc & thống kê lỗi lặp lại'],
        internals: ['Bắt được các lỗi phổ biến như SCRIPT_TOO_LONG, UNACCENTED_HOOK, ChatGPT fail'],
        files: ['shared/core/production_ledger.py', 'shared/core/hermes_bridge.py'],
      },
      {
        id: 'lr_api',
        x: 40,
        y: 280,
        title: '1B. API Analytics (:4000)',
        subtitle: '6 kênh · Views · Shares · Giờ vàng',
        category: 'trigger',
        icon: BarChart3,
        badge: (s) => (s ? `${s.analytics_videos.toLocaleString()} video` : '...'),
        description: 'Kéo trực tiếp số liệu công khai từ tiktok-analytics-dashboard (http://127.0.0.1:4000) không cần auth.',
        inputs: ['/api/channels · /api/videos · /api/dashboard/best-posting-times'],
        outputs: ['Snapshot hiệu suất & Top khung giờ vàng của 6 kênh'],
        internals: ['Ánh xạ chuẩn Adsupnews ↔ adsup.news_ và adsup_sport ↔ adsup_sport8'],
        files: ['shared/core/metrics_collector.py'],
      },
      {
        id: 'lr_score',
        x: 360,
        y: 185,
        title: '2. Khớp Kịch Bản & Chấm Điểm',
        subtitle: 'Dual-Mode Median Score (0–100)',
        category: 'process',
        icon: CheckCircle2,
        description: 'Khớp tiêu đề TikTok ngược về nguồn gốc (Báo/Page/Group/TikTok) và chấm điểm chống ngoại lệ theo trung vị kênh.',
        inputs: ['Số liệu Analytics + Sổ cái sản xuất'],
        outputs: ['Top 5 Thắng · Bottom 5 Flop · Bảng điểm từng nguồn'],
        internals: ['45% View tương đối (nén log) + 15% Growth 24h + 20% Shares + 10% Comments + 10% Likes'],
        files: ['shared/core/metrics_collector.py', 'shared/core/channel_learning.py'],
      },
      {
        id: 'lr_hermes',
        x: 680,
        y: 185,
        title: '3. Hermes + Gemini 3 Flash',
        subtitle: 'Chỉ đọc TEXT · 0đ Free Tier',
        category: 'ai',
        icon: Sparkles,
        badge: (s) => (s?.hermes_installed ? 'Hermes v0.23.4 + Gemini 3' : 'Gemini 3 Flash'),
        description: 'Phân tích nguyên nhân bài flop/lỗi vs bài thắng, ghi nhớ dài hạn vào MEMORY.md (Hermes) và đề xuất Playbook cải thiện.',
        inputs: ['Báo cáo TEXT: Top 5 Win + Bottom 5 Flop + Top Lỗi'],
        outputs: ['Playbook: 5 Nên Làm · 5 Cần Tránh · Mẫu Hook thắng'],
        internals: [
          'Ưu tiên gemini-3-flash-preview, tự lùi về gemini-2.5-flash nếu chạm giới hạn',
          'Skill adsup-self-learning đã cài trong Hermes Agent v0.23.4',
        ],
        files: ['shared/core/self_learning_critic.py', 'hermes_skills/adsup-self-learning/SKILL.md'],
      },
      {
        id: 'lr_approve',
        x: 990,
        y: 185,
        title: '4. Duyệt Playbook & Rollback',
        subtitle: 'Bán tự động (mặc định) / Full-Auto',
        category: 'qa',
        icon: BookOpen,
        badge: (s) => (s ? `${s.active_playbooks} đang bật · ${s.pending_playbooks} chờ` : '...'),
        description: 'Lưu bản đề xuất có phiên bản (v1, v2, v3...) trên Web Hub để bạn duyệt 1 nút, hoặc gạt Full-Auto kèm tự Rollback nếu tụt >15%.',
        inputs: ['Playbook đề xuất từ Hermes / Critic'],
        outputs: ['data/channel_learning.json (đã duyệt)'],
        internals: ['Có thể sửa trực tiếp từng dòng bài học trước khi bấm Duyệt', 'Rollback 1 nút về bản cũ bất cứ lúc nào'],
        files: ['adsup_central_hub/frontend/src/pages/ToolAILearning.tsx'],
        route: '/learning',
        routeLabel: 'Mở Trang Duyệt',
      },
      {
        id: 'lr_inject',
        x: 1280,
        y: 185,
        title: '5. Bơm Vào Toàn Bộ Nguồn',
        subtitle: 'Bài Báo · Page · Group · TikTok',
        category: 'output',
        icon: Send,
        description: 'Mọi lần gọi ChatGPT / Gemini Web viết kịch bản mới đều tự động chèn khối BÀI HỌC HIỆU SUẤT KÊNH vào prompt.',
        inputs: ['data/channel_learning.json'],
        outputs: ['Prompt thông minh hơn cho toàn bộ 4 nguồn'],
        internals: [
          'prompt_builder.py (Bài Báo, FB Page, TikTok Matrix)',
          'hook_mode.py (Facebook Group & Fallback Hook+Video)',
          'title_mode.py (Chế độ chỉ sửa tiêu đề)',
        ],
        files: ['shared/core/prompt_builder.py', 'apps/creator_facebook/facebook_pipeline/hook_mode.py'],
      },
    ],
    edges: [
      { from: 'lr_sources', to: 'lr_score' },
      { from: 'lr_api', to: 'lr_score' },
      { from: 'lr_score', to: 'lr_hermes', label: 'TEXT Top/Flop' },
      { from: 'lr_hermes', to: 'lr_approve', label: 'Đề xuất Playbook' },
      { from: 'lr_approve', to: 'lr_inject', label: 'Sau khi Duyệt' },
    ],
  },
];

function computeEdgePath(src: FlowNode, dst: FlowNode, isFeedback?: boolean): { d: string; labelX: number; labelY: number } {
  if (isFeedback) {
    // Vòng hồi tiếp đi từ cạnh trên của node Tự Học lên cạnh dưới của node AI Brain
    const sx = src.x + NODE_W / 2;
    const sy = src.y;
    const tx = dst.x + NODE_W / 2;
    const ty = dst.y + NODE_H;
    const midY = (sy + ty) / 2;
    const d = `M ${sx} ${sy} C ${sx} ${midY}, ${tx} ${midY}, ${tx} ${ty}`;
    return { d, labelX: (sx + tx) / 2, labelY: midY - 8 };
  }

  // Nếu dst nằm ngay bên dưới src (cùng cột x) -> nối từ đáy src xuống đỉnh dst
  if (Math.abs(src.x - dst.x) < 40 && dst.y > src.y) {
    const sx = src.x + NODE_W / 2;
    const sy = src.y + NODE_H;
    const tx = dst.x + NODE_W / 2;
    const ty = dst.y;
    const midY = (sy + ty) / 2;
    return { d: `M ${sx} ${sy} C ${sx} ${midY}, ${tx} ${midY}, ${tx} ${ty}`, labelX: sx + 8, labelY: midY };
  }

  // Nếu dst nằm ngay phía trên src (cùng cột x, VD Group duyệt -> Drive & Sheet)
  if (Math.abs(src.x - dst.x) < 40 && dst.y < src.y) {
    const sx = src.x + NODE_W / 2;
    const sy = src.y;
    const tx = dst.x + NODE_W / 2;
    const ty = dst.y + NODE_H;
    const midY = (sy + ty) / 2;
    return { d: `M ${sx} ${sy} C ${sx} ${midY}, ${tx} ${midY}, ${tx} ${ty}`, labelX: sx + 8, labelY: midY };
  }

  // Nếu đi từ phải sang trái (VD Analytics -> Hermes)
  if (dst.x < src.x) {
    const sx = src.x;
    const sy = src.y + NODE_H / 2;
    const tx = dst.x + NODE_W;
    const ty = dst.y + NODE_H / 2;
    const dx = Math.max(60, Math.abs(sx - tx) * 0.45);
    return {
      d: `M ${sx} ${sy} C ${sx - dx} ${sy}, ${tx + dx} ${ty}, ${tx} ${ty}`,
      labelX: (sx + tx) / 2,
      labelY: (sy + ty) / 2 - 10,
    };
  }

  // Mặc định chuẩn n8n: từ cổng phải của src sang cổng trái của dst
  const sx = src.x + NODE_W;
  const sy = src.y + NODE_H / 2;
  const tx = dst.x;
  const ty = dst.y + NODE_H / 2;
  const dx = Math.max(55, Math.abs(tx - sx) * 0.48);
  return {
    d: `M ${sx} ${sy} C ${sx + dx} ${sy}, ${tx - dx} ${ty}, ${tx} ${ty}`,
    labelX: (sx + tx) / 2,
    labelY: (sy + ty) / 2 - 10,
  };
}

export default function ToolWorkflowMap() {
  const navigate = useNavigate();
  const [activeWorkflowId, setActiveWorkflowId] = useState<string>('master');
  const [selectedNodeId, setSelectedNodeId] = useState<string>('ai_brain');
  const [stats, setStats] = useState<LiveStats | null>(null);
  const [loadingStats, setLoadingStats] = useState<boolean>(false);
  const [zoom, setZoom] = useState<number>(0.88);
  const [pan, setPan] = useState<{ x: number; y: number }>({ x: 16, y: 16 });
  const dragRef = useRef<{ dragging: boolean; startX: number; startY: number; origX: number; origY: number }>({
    dragging: false,
    startX: 0,
    startY: 0,
    origX: 0,
    origY: 0,
  });

  const workflow = WORKFLOWS.find((w) => w.id === activeWorkflowId) || WORKFLOWS[0];
  const selectedNode = workflow.nodes.find((n) => n.id === selectedNodeId) || workflow.nodes[0];

  const fetchStats = async () => {
    setLoadingStats(true);
    try {
      const res = await fetch('/api/workflow/live-stats');
      if (res.ok) {
        setStats(await res.json());
      }
    } catch {
      // ignore
    } finally {
      setLoadingStats(false);
    }
  };

  useEffect(() => {
    fetchStats();
  }, []);

  const switchWorkflow = (wfId: string) => {
    setActiveWorkflowId(wfId);
    const next = WORKFLOWS.find((w) => w.id === wfId) || WORKFLOWS[0];
    setSelectedNodeId(next.nodes[0]?.id || '');
    setPan({ x: 16, y: 16 });
    setZoom(wfId === 'master' ? 0.85 : 0.92);
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('[data-flow-node="true"]')) return;
    dragRef.current = {
      dragging: true,
      startX: e.clientX,
      startY: e.clientY,
      origX: pan.x,
      origY: pan.y,
    };
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!dragRef.current.dragging) return;
    setPan({
      x: dragRef.current.origX + (e.clientX - dragRef.current.startX),
      y: dragRef.current.origY + (e.clientY - dragRef.current.startY),
    });
  };

  const handleMouseUp = () => {
    dragRef.current.dragging = false;
  };

  const nodeById = Object.fromEntries(workflow.nodes.map((n) => [n.id, n]));

  return (
    <div style={{ padding: '16px 20px', height: 'calc(100vh - 64px)', display: 'flex', flexDirection: 'column', gap: 12, boxSizing: 'border-box' }}>
      {/* Top Toolbar */}
      <div
        style={{
          background: '#fff',
          border: '1px solid #e2e8f0',
          borderRadius: 12,
          padding: '12px 16px',
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 10,
        }}
      >
        <div>
          <h1 style={{ margin: 0, fontSize: 19, display: 'flex', alignItems: 'center', gap: 8, color: '#0f172a' }}>
            <Workflow size={22} color="#4f46e5" />
            Sơ Đồ Luồng Quy Trình (n8n Visual Flow)
          </h1>
          <div style={{ fontSize: 12, color: '#64748b', marginTop: 2 }}>{workflow.summary}</div>
        </div>

        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          {WORKFLOWS.map((wf) => (
            <button
              key={wf.id}
              type="button"
              onClick={() => switchWorkflow(wf.id)}
              style={{
                padding: '7px 12px',
                borderRadius: 8,
                border: activeWorkflowId === wf.id ? '1.5px solid #4f46e5' : '1px solid #cbd5e1',
                background: activeWorkflowId === wf.id ? '#eef2ff' : '#fff',
                color: activeWorkflowId === wf.id ? '#3730a3' : '#334155',
                fontWeight: 600,
                fontSize: 13,
                cursor: 'pointer',
              }}
            >
              {wf.label}
            </button>
          ))}

          <button
            type="button"
            onClick={fetchStats}
            disabled={loadingStats}
            style={{
              display: 'inline-flex',
              alignItems: 'center',
              gap: 5,
              padding: '7px 11px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              background: '#fff',
              color: '#0f172a',
              fontSize: 13,
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            <RefreshCw size={14} />
            {loadingStats ? '...' : 'Cập nhật live'}
          </button>
        </div>
      </div>

      {/* Main Split: n8n Canvas + Right Node Inspector */}
      <div style={{ flex: 1, minHeight: 0, display: 'grid', gridTemplateColumns: '1fr 350px', gap: 12 }}>
        {/* Canvas */}
        <div
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onMouseLeave={handleMouseUp}
          style={{
            position: 'relative',
            overflow: 'hidden',
            borderRadius: 12,
            border: '1px solid #cbd5e1',
            backgroundColor: '#f8fafc',
            backgroundImage: 'radial-gradient(#cbd5e1 1.25px, transparent 1.25px)',
            backgroundSize: '22px 22px',
            cursor: 'grab',
            userSelect: 'none',
          }}
        >
          {/* Floating Zoom Controls */}
          <div
            style={{
              position: 'absolute',
              bottom: 14,
              left: 14,
              zIndex: 20,
              display: 'flex',
              alignItems: 'center',
              gap: 4,
              background: '#fff',
              padding: '4px 6px',
              borderRadius: 8,
              border: '1px solid #cbd5e1',
              boxShadow: '0 2px 8px rgba(15,23,42,0.08)',
            }}
          >
            <button type="button" onClick={() => setZoom((z) => Math.max(0.5, +(z - 0.1).toFixed(2)))} style={{ border: 'none', background: 'transparent', padding: 5, cursor: 'pointer' }} title="Thu nhỏ">
              <ZoomOut size={15} />
            </button>
            <span style={{ fontSize: 12, fontWeight: 600, minWidth: 42, textAlign: 'center', color: '#334155' }}>
              {Math.round(zoom * 100)}%
            </span>
            <button type="button" onClick={() => setZoom((z) => Math.min(1.4, +(z + 0.1).toFixed(2)))} style={{ border: 'none', background: 'transparent', padding: 5, cursor: 'pointer' }} title="Phóng to">
              <ZoomIn size={15} />
            </button>
            <button type="button" onClick={() => { setZoom(activeWorkflowId === 'master' ? 0.85 : 0.92); setPan({ x: 16, y: 16 }); }} style={{ border: 'none', background: 'transparent', padding: 5, cursor: 'pointer' }} title="Căn lại">
              <RotateCcw size={14} />
            </button>
          </div>

          {/* Hint badge */}
          <div
            style={{
              position: 'absolute',
              top: 12,
              left: 14,
              zIndex: 20,
              fontSize: 12,
              color: '#475569',
              background: 'rgba(255,255,255,0.92)',
              padding: '5px 10px',
              borderRadius: 99,
              border: '1px solid #e2e8f0',
            }}
          >
            💡 Kéo nền để di chuyển · Bấm vào bất kỳ ô nào để xem chi tiết bên phải
          </div>

          {/* Transformed Stage */}
          <div
            style={{
              transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
              transformOrigin: '0 0',
              width: workflow.width,
              height: workflow.height,
              position: 'relative',
            }}
          >
            {/* SVG Edges */}
            <svg
              width={workflow.width}
              height={workflow.height}
              style={{ position: 'absolute', inset: 0, pointerEvents: 'none', overflow: 'visible' }}
            >
              <defs>
                <marker id="arrow-default" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#64748b" />
                </marker>
                <marker id="arrow-active" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#4f46e5" />
                </marker>
                <marker id="arrow-feedback" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#db2777" />
                </marker>
              </defs>

              {workflow.edges.map((edge, idx) => {
                const src = nodeById[edge.from];
                const dst = nodeById[edge.to];
                if (!src || !dst) return null;
                const { d, labelX, labelY } = computeEdgePath(src, dst, edge.isFeedback);
                const isConnected = selectedNode && (edge.from === selectedNode.id || edge.to === selectedNode.id);
                const strokeColor = edge.isFeedback
                  ? '#db2777'
                  : isConnected
                  ? '#4f46e5'
                  : '#94a3b8';
                const markerEnd = edge.isFeedback
                  ? 'url(#arrow-feedback)'
                  : isConnected
                  ? 'url(#arrow-active)'
                  : 'url(#arrow-default)';

                return (
                  <g key={`${edge.from}-${edge.to}-${idx}`}>
                    <path
                      d={d}
                      fill="none"
                      stroke={strokeColor}
                      strokeWidth={isConnected || edge.isFeedback ? 3 : 2.2}
                      strokeDasharray={edge.isFeedback ? '7 5' : undefined}
                      markerEnd={markerEnd}
                    />
                    {/* Animated flowing dot along edge */}
                    <circle r={isConnected || edge.isFeedback ? 4 : 3} fill={edge.isFeedback ? '#db2777' : '#4f46e5'}>
                      <animateMotion dur={edge.isFeedback ? '3.5s' : '2.8s'} repeatCount="indefinite" path={d} />
                    </circle>
                    {edge.label && (
                      <g transform={`translate(${labelX}, ${labelY})`}>
                        <rect
                          x={-edge.label.length * 3.4 - 8}
                          y={-11}
                          width={edge.label.length * 6.8 + 16}
                          height={20}
                          rx={10}
                          fill={edge.isFeedback ? '#fdf2f8' : '#ffffff'}
                          stroke={edge.isFeedback ? '#f9a8d4' : '#cbd5e1'}
                        />
                        <text
                          textAnchor="middle"
                          y={3}
                          fontSize={11}
                          fontWeight={600}
                          fill={edge.isFeedback ? '#be185d' : '#475569'}
                        >
                          {edge.label}
                        </text>
                      </g>
                    )}
                  </g>
                );
              })}
            </svg>

            {/* HTML n8n Node Cards */}
            {workflow.nodes.map((node) => {
              const Icon = node.icon;
              const palette = CATEGORY_COLORS[node.category];
              const isSelected = selectedNode?.id === node.id;
              const badgeText = node.badge ? node.badge(stats) : '';

              return (
                <div
                  key={node.id}
                  data-flow-node="true"
                  onClick={() => setSelectedNodeId(node.id)}
                  style={{
                    position: 'absolute',
                    left: node.x,
                    top: node.y,
                    width: NODE_W,
                    minHeight: NODE_H,
                    background: '#fff',
                    borderRadius: 12,
                    border: isSelected ? `2.5px solid ${palette.border}` : '1.5px solid #cbd5e1',
                    boxShadow: isSelected
                      ? `0 0 0 4px ${palette.bg}, 0 8px 20px rgba(15,23,42,0.12)`
                      : '0 3px 10px rgba(15,23,42,0.06)',
                    padding: '10px 12px',
                    boxSizing: 'border-box',
                    cursor: 'pointer',
                    transition: 'box-shadow 0.15s ease, border-color 0.15s ease',
                  }}
                >
                  {/* Input / Output Ports */}
                  <span
                    style={{
                      position: 'absolute',
                      left: -6,
                      top: NODE_H / 2 - 5,
                      width: 10,
                      height: 10,
                      borderRadius: '50%',
                      background: '#fff',
                      border: `2px solid ${palette.border}`,
                    }}
                  />
                  <span
                    style={{
                      position: 'absolute',
                      right: -6,
                      top: NODE_H / 2 - 5,
                      width: 10,
                      height: 10,
                      borderRadius: '50%',
                      background: palette.border,
                      border: '2px solid #fff',
                    }}
                  />

                  <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    <div
                      style={{
                        width: 36,
                        height: 36,
                        borderRadius: 9,
                        background: palette.iconBg,
                        color: '#fff',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        flexShrink: 0,
                      }}
                    >
                      <Icon size={18} />
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: 13, fontWeight: 700, color: '#0f172a', lineHeight: 1.25 }}>
                        {node.title}
                      </div>
                      <div style={{ fontSize: 11, color: '#64748b', marginTop: 2, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {node.subtitle}
                      </div>
                    </div>
                  </div>

                  {badgeText && (
                    <div
                      style={{
                        marginTop: 8,
                        fontSize: 11,
                        fontWeight: 600,
                        color: palette.text,
                        background: palette.bg,
                        padding: '2px 8px',
                        borderRadius: 99,
                        display: 'inline-block',
                      }}
                    >
                      ● {badgeText}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Right Node Inspector */}
        {selectedNode && (
          <div
            style={{
              background: '#fff',
              borderRadius: 12,
              border: '1px solid #e2e8f0',
              padding: 16,
              overflowY: 'auto',
              display: 'flex',
              flexDirection: 'column',
              gap: 14,
            }}
          >
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <div
                  style={{
                    width: 32,
                    height: 32,
                    borderRadius: 8,
                    background: CATEGORY_COLORS[selectedNode.category].iconBg,
                    color: '#fff',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'center',
                  }}
                >
                  <selectedNode.icon size={16} />
                </div>
                <div>
                  <h2 style={{ margin: 0, fontSize: 16, color: '#0f172a' }}>{selectedNode.title}</h2>
                  <div style={{ fontSize: 12, color: '#64748b' }}>{selectedNode.subtitle}</div>
                </div>
              </div>
              <p style={{ margin: '10px 0 0', fontSize: 13, color: '#334155', lineHeight: 1.5 }}>
                {selectedNode.description}
              </p>
            </div>

            {selectedNode.badge && stats && (
              <div
                style={{
                  padding: '8px 12px',
                  borderRadius: 8,
                  background: CATEGORY_COLORS[selectedNode.category].bg,
                  color: CATEGORY_COLORS[selectedNode.category].text,
                  fontSize: 13,
                  fontWeight: 700,
                }}
              >
                Trạng thái Live: {selectedNode.badge(stats)}
              </div>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 8 }}>
              <div style={{ padding: 10, borderRadius: 8, background: '#f8fafc', border: '1px solid #e2e8f0' }}>
                <div style={{ fontSize: 11, fontWeight: 700, color: '#64748b', textTransform: 'uppercase' }}>Đầu vào (Input)</div>
                {selectedNode.inputs.map((item, i) => (
                  <div key={i} style={{ fontSize: 13, color: '#0f172a', marginTop: 4, display: 'flex', gap: 6, alignItems: 'flex-start' }}>
                    <ArrowRight size={14} style={{ marginTop: 3, flexShrink: 0, color: '#3b82f6' }} />
                    <span>{item}</span>
                  </div>
                ))}
              </div>
              <div style={{ padding: 10, borderRadius: 8, background: '#f8fafc', border: '1px solid #e2e8f0' }}>
                <div style={{ fontSize: 11, fontWeight: 700, color: '#64748b', textTransform: 'uppercase' }}>Đầu ra (Output)</div>
                {selectedNode.outputs.map((item, i) => (
                  <div key={i} style={{ fontSize: 13, color: '#0f172a', marginTop: 4, display: 'flex', gap: 6, alignItems: 'flex-start' }}>
                    <CheckCircle2 size={14} style={{ marginTop: 3, flexShrink: 0, color: '#10b981' }} />
                    <span>{item}</span>
                  </div>
                ))}
              </div>
            </div>

            <div>
              <div style={{ fontSize: 12, fontWeight: 700, color: '#0f172a', marginBottom: 6 }}>
                Bên trong bước này chạy những gì?
              </div>
              <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, color: '#334155', lineHeight: 1.55 }}>
                {selectedNode.internals.map((step, i) => (
                  <li key={i} style={{ marginBottom: 4 }}>{step}</li>
                ))}
              </ul>
            </div>

            <div>
              <div style={{ fontSize: 12, fontWeight: 700, color: '#0f172a', marginBottom: 6 }}>
                File thực tế đang chạy
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                {selectedNode.files.map((file, i) => (
                  <code
                    key={i}
                    style={{
                      fontSize: 11,
                      background: '#f1f5f9',
                      color: '#334155',
                      padding: '4px 8px',
                      borderRadius: 6,
                      wordBreak: 'break-all',
                    }}
                  >
                    {file}
                  </code>
                ))}
              </div>
            </div>

            {selectedNode.route && (
              <button
                type="button"
                onClick={() => navigate(selectedNode.route!)}
                style={{
                  marginTop: 'auto',
                  display: 'inline-flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 6,
                  padding: '9px 14px',
                  borderRadius: 8,
                  border: 'none',
                  background: '#4f46e5',
                  color: '#fff',
                  fontWeight: 600,
                  fontSize: 13,
                  cursor: 'pointer',
                }}
              >
                <ExternalLink size={15} />
                {selectedNode.routeLabel || 'Mở trang cấu hình'}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
