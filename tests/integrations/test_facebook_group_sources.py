from __future__ import annotations

import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from apps.creator_facebook.facebook_pipeline.group_crawler import (
    GROUP_POST_EXTRACTOR_JS,
    build_group_video_items,
)
from apps.creator_facebook.facebook_pipeline.auth import chromium_launch_options
from apps.creator_facebook.facebook_pipeline.dash_download import (
    normalize_dash_url,
    select_dash_tracks,
)
from apps.creator_facebook.facebook_pipeline.hook_mode import prepare_hook_content
from apps.creator_facebook.facebook_pipeline.source_config import (
    EDIT_MODE_FULL_AI,
    EDIT_MODE_HOOK_THEN_ORIGINAL,
    build_crawl_url,
    normalize_source_record,
    parse_group_post_url,
    sanitize_group_source_payload,
    sanitize_page_source_payload,
    sanitize_source_payload,
)
from apps.creator_facebook.facebook_pipeline.source_repository import (
    GROUP_SOURCES_TABLE,
    PAGE_SOURCES_TABLE,
    load_active_sources,
)


class FacebookSourceConfigTests(unittest.TestCase):
    def test_page_payload_keeps_legacy_schema(self):
        payload = sanitize_page_source_payload(
            {
                "source_name": "Page cũ",
                "source_url": "https://facebook.com/vtv24",
                "source_type": "group",
                "edit_mode": EDIT_MODE_HOOK_THEN_ORIGINAL,
                "max_videos_per_scan": 3,
            }
        )
        self.assertNotIn("source_type", payload)
        self.assertNotIn("edit_mode", payload)
        self.assertNotIn("max_videos_per_scan", payload)

    def test_group_payload_is_group_only(self):
        payload = sanitize_group_source_payload(
            {
                "source_name": "Nhóm xe",
                "source_url": "https://facebook.com/groups/123/videos",
                "max_videos_per_scan": 3,
            }
        )
        self.assertEqual(
            payload["source_url"], "https://www.facebook.com/groups/123"
        )
        self.assertEqual(payload["edit_mode"], EDIT_MODE_HOOK_THEN_ORIGINAL)
        self.assertEqual(payload["max_videos_per_scan"], 3)

    def test_group_defaults_to_feed_and_hook_mode(self):
        source = normalize_source_record(
            {
                "source_url": "https://facebook.com/groups/123456789/videos/",
                "source_type": "group",
            }
        )
        self.assertEqual(source["edit_mode"], EDIT_MODE_HOOK_THEN_ORIGINAL)
        self.assertEqual(
            build_crawl_url(source["source_url"], source["source_type"]),
            "https://www.facebook.com/groups/123456789",
        )

    def test_page_keeps_legacy_full_ai_default(self):
        source = normalize_source_record(
            {"source_url": "https://facebook.com/vtv24"}
        )
        self.assertEqual(source["source_type"], "page")
        self.assertEqual(source["edit_mode"], EDIT_MODE_FULL_AI)

    def test_group_post_must_match_expected_group(self):
        self.assertIsNotNone(
            parse_group_post_url(
                "https://facebook.com/groups/123/posts/999?comment_id=1", "123"
            )
        )
        self.assertIsNone(
            parse_group_post_url(
                "https://facebook.com/groups/456/posts/999", "123"
            )
        )

    def test_group_url_rejected_when_page_type_selected(self):
        with self.assertRaises(ValueError):
            sanitize_source_payload(
                {
                    "source_name": "Sai loại",
                    "source_url": "https://facebook.com/groups/123",
                    "source_type": "page",
                }
            )


class _FakeQuery:
    def __init__(self, rows):
        self.rows = rows

    def select(self, *_args):
        return self

    def eq(self, *_args):
        return self

    def order(self, *_args):
        return self

    def execute(self):
        return type("Response", (), {"data": self.rows})()


class _FakeClient:
    def __init__(self, rows_by_table):
        self.rows_by_table = rows_by_table
        self.tables = []

    def table(self, name):
        self.tables.append(name)
        return _FakeQuery(self.rows_by_table.get(name, []))


class FacebookSourceRepositoryTests(unittest.TestCase):
    def test_page_and_group_are_loaded_from_separate_tables(self):
        client = _FakeClient(
            {
                PAGE_SOURCES_TABLE: [
                    {
                        "id": 1,
                        "source_name": "Page cũ",
                        "source_url": "https://facebook.com/vtv24",
                    }
                ],
                GROUP_SOURCES_TABLE: [
                    {
                        "id": 2,
                        "source_name": "Group mới",
                        "source_url": "https://facebook.com/groups/123",
                    }
                ],
            }
        )
        pages = load_active_sources(client, "page")
        self.assertEqual(client.tables, [PAGE_SOURCES_TABLE])
        self.assertEqual(pages[0]["source_type"], "page")

        client.tables.clear()
        groups = load_active_sources(client, "group")
        self.assertEqual(client.tables, [GROUP_SOURCES_TABLE])
        self.assertEqual(groups[0]["source_type"], "group")

    def test_multi_channel_sources_are_preserved(self):
        client = _FakeClient(
            {
                GROUP_SOURCES_TABLE: [
                    {
                        "id": 1,
                        "id_tiktok": "gbn.car.24h",
                        "source_name": "Hội xe 1",
                        "source_url": "https://facebook.com/groups/car1",
                    },
                    {
                        "id": 2,
                        "id_tiktok": "gbn.car.24h",
                        "source_name": "Hội xe 2",
                        "source_url": "https://facebook.com/groups/car2",
                    },
                    {
                        "id": 3,
                        "id_tiktok": "adsup_sport",
                        "source_name": "Hội thể thao",
                        "source_url": "https://facebook.com/groups/sport1",
                    },
                    {
                        "id": 4,
                        "id_tiktok": "Adsupnews",
                        "source_name": "Hội xe 1 (share tin)",
                        "source_url": "https://facebook.com/groups/car1",
                    },
                ]
            }
        )
        groups = load_active_sources(client, "group")
        self.assertEqual(len(groups), 4)
        self.assertEqual(
            [g["id_tiktok"] for g in groups],
            ["gbn.car.24h", "gbn.car.24h", "adsup_sport", "Adsupnews"],
        )


class FacebookGroupCrawlerFilterTests(unittest.TestCase):
    def test_dom_extractor_uses_top_level_feed_posts_not_comment_articles(self):
        from playwright.sync_api import sync_playwright

        html = """
        <div role="feed">
          <div aria-posinset="1">
            <a href="https://facebook.com/groups/123/posts/2001">2 phút</a>
            <div data-ad-preview="message">Video nằm trong bài chính</div>
            <video data-video-id="8001"></video>
            <div role="article">
              <a href="https://facebook.com/groups/123/posts/2001?comment_id=9">
                Bình luận
              </a>
            </div>
          </div>
          <div aria-posinset="2">
            <a href="https://facebook.com/groups/123/posts/2002">1 phút</a>
            <div data-ad-preview="message">Bài ảnh không được lấy</div>
            <a href="https://facebook.com/photo/?fbid=999"><img src="photo.jpg" /></a>
            <div role="article" aria-label="Bình luận dưới tên Nguyễn Văn A">
              <video data-video-id="8002"></video>
            </div>
          </div>
        </div>
        """
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **chromium_launch_options(headless=True)
            )
            page = browser.new_page()
            page.set_content(html)
            candidates = page.evaluate(
                GROUP_POST_EXTRACTOR_JS, {"expectedGroupKey": "123"}
            )
            browser.close()
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["post_id"], "2001")
        self.assertEqual(candidates[0]["video_id"], "8001")

    def test_dom_extractor_requires_video_inside_same_group_article(self):
        from playwright.sync_api import sync_playwright

        html = """
        <article role="article">
          <a href="https://facebook.com/groups/123/posts/1001">2 giờ</a>
          <div data-ad-preview="message">Bài hợp lệ có video</div>
          <video data-video-id="7001"></video>
        </article>
        <article role="article">
          <a href="https://facebook.com/groups/123/posts/1002">1 giờ</a>
          <div data-ad-preview="message">Bài chỉ có ảnh</div>
        </article>
        <article role="article">
          <a href="https://facebook.com/groups/999/posts/1003">30 phút</a>
          <video data-video-id="7003"></video>
        </article>
        <aside><video data-video-id="9999"></video></aside>
        """
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **chromium_launch_options(headless=True)
            )
            page = browser.new_page()
            page.set_content(html)
            candidates = page.evaluate(
                GROUP_POST_EXTRACTOR_JS, {"expectedGroupKey": "123"}
            )
            browser.close()
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["post_id"], "1001")
        self.assertEqual(candidates[0]["video_id"], "7001")

    def test_dom_extractor_handles_comet_dom_without_aria_posinset(self):
        from playwright.sync_api import sync_playwright

        html = """
        <div role="feed">
          <div class="html-div post-wrapper">
            <div data-ad-rendering-role="profile_name">
              <a href="/groups/1618339848938145/user/61559644005165/"><b>Thu Ngân Phùng</b></a>
            </div>
            <div id="_r_2dq_">20 giờ trước</div>
            <a aria-labelledby="_r_2dq_" href="?__cft__[0]=abc#?adc"><span>time</span></a>
            <div data-ad-rendering-role="story_message">
              <strong>Chịu cái nhà này thật</strong>
            </div>
            <div data-video-id="2195651491354767">
              <video playsinline poster="https://scontent.xx/poster.jpg"></video>
              <div aria-label="Video player" role="group">
                <div aria-label="Phát video" role="button"></div>
              </div>
            </div>
            <div data-ad-rendering-role="description">
              <span dir="auto">tzLIiINw2BU75kr6ZMOfTxGcfJuvSq1lyKc1V1PtL3OpQyDS73mTcDUXAs068NbtSKA5</span>
            </div>
            <div data-commentid="2399717574133698">
              <div aria-label="Bình luận dưới tên EfficientApricot449 vào 6 giờ trước" role="article">
                <a href="https://www.facebook.com/groups/1618339848938145/posts/2399114790860643/?comment_id=2399717574133698">6 giờ</a>
              </div>
            </div>
          </div>
        </div>
        """
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **chromium_launch_options(headless=True)
            )
            page = browser.new_page()
            page.set_content(html)
            candidates = page.evaluate(
                GROUP_POST_EXTRACTOR_JS, {"expectedGroupKey": "1618339848938145"}
            )
            browser.close()
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["post_id"], "2399114790860643")
        self.assertEqual(candidates[0]["video_id"], "2195651491354767")
        self.assertEqual(candidates[0]["caption"], "Chịu cái nhà này thật")
        self.assertTrue(bool(candidates[0]["published_at"]))

    def test_only_same_group_posts_with_native_video_are_kept(self):
        candidates = [
            {
                "post_url": "https://facebook.com/groups/123/posts/1001",
                "post_id": "1001",
                "video_id": "7001",
                "caption": "Video hợp lệ trong nhóm",
                "published_at": "2026-08-31T01:00:00+00:00",
                "has_native_video": True,
            },
            {
                "post_url": "https://facebook.com/groups/123/posts/1002",
                "post_id": "1002",
                "caption": "Bài chỉ có ảnh",
                "has_native_video": False,
            },
            {
                "post_url": "https://facebook.com/groups/999/posts/1003",
                "post_id": "1003",
                "video_id": "7003",
                "caption": "Video thuộc nhóm khác",
                "has_native_video": True,
            },
            {
                "post_url": "https://facebook.com/groups/123/posts/1004",
                "post_id": "1004",
                "video_id": "7004",
                "caption": "Video quá cũ",
                "published_at": "2026-08-20T01:00:00+00:00",
                "has_native_video": True,
            },
        ]
        items = build_group_video_items(
            candidates,
            source_url="https://facebook.com/groups/123",
            max_videos=5,
            max_age_hours=48,
            now=datetime(2026, 8, 31, 2, 0, tzinfo=timezone.utc),
        )
        self.assertEqual([item["post_id"] for item in items], ["1001"])
        self.assertEqual(items[0]["url"], "https://www.facebook.com/groups/123/posts/1001")

    def test_post_id_is_stable_fallback_when_video_id_is_hidden(self):
        items = build_group_video_items(
            [
                {
                    "post_url": "https://facebook.com/groups/mygroup/posts/5555",
                    "caption": "Facebook không lộ video id trong DOM",
                    "has_native_video": True,
                }
            ],
            source_url="https://facebook.com/groups/mygroup",
            max_videos=5,
        )
        self.assertEqual(items[0]["video_id"], "5555")

    def test_checkpoint_excludes_known_and_last_video_id(self):
        items = build_group_video_items(
            [
                {
                    "post_url": "https://facebook.com/groups/mygroup/posts/9001",
                    "post_id": "9001",
                    "video_id": "9001",
                    "caption": "Bài mới hôm nay",
                    "has_native_video": True,
                },
                {
                    "post_url": "https://facebook.com/groups/mygroup/posts/8000",
                    "post_id": "8000",
                    "video_id": "8000",
                    "caption": "Bài cũ hôm qua (last_video_id)",
                    "has_native_video": True,
                },
                {
                    "post_url": "https://facebook.com/groups/mygroup/posts/7000",
                    "post_id": "7000",
                    "video_id": "7000",
                    "caption": "Bài cũ đã nằm trong lịch sử",
                    "has_native_video": True,
                },
            ],
            source_url="https://facebook.com/groups/mygroup",
            max_videos=5,
            last_video_id="8000",
            known_video_ids={"7000"},
        )
        self.assertEqual([item["video_id"] for item in items], ["9001"])

    def test_auto_join_clicks_tham_gia_nhom_when_not_joined(self):
        from playwright.sync_api import sync_playwright
        from apps.creator_facebook.facebook_pipeline.group_crawler import ensure_group_joined

        html_not_joined = """
        <div class="header">
          <div aria-label="Tham gia nhóm" id="join-btn" role="button" tabindex="0"
               onclick="window.__joinClicked = (window.__joinClicked || 0) + 1; this.setAttribute('aria-label', 'Đã tham gia');">
            <span>Tham gia nhóm</span>
          </div>
        </div>
        <aside>
          <div aria-label="Tham gia nhóm" id="sidebar-btn" role="button"
               onclick="window.__sidebarClicked = true;">
            <span>Tham gia nhóm</span>
          </div>
        </aside>
        """
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **chromium_launch_options(headless=True)
            )
            page = browser.new_page()
            page.set_content(html_not_joined)

            # Lần 1: Chưa tham gia -> tự động ấn nút Tham gia nhóm ở header (không ấn nút ở aside)
            res1 = ensure_group_joined(page)
            self.assertTrue(res1["clicked"])
            self.assertEqual(page.evaluate("window.__joinClicked"), 1)
            self.assertIsNone(page.evaluate("window.__sidebarClicked"))

            # Lần 2: Đã tham gia -> không ấn lại
            res2 = ensure_group_joined(page)
            self.assertFalse(res2["clicked"])
            self.assertEqual(res2["status"], "already_member_or_pending")
            self.assertEqual(page.evaluate("window.__joinClicked"), 1)
            browser.close()

    def test_page_crawler_ignores_header_notifications_and_view_count_captions(self):
        from playwright.sync_api import sync_playwright
        from apps.creator_facebook.facebook_pipeline.page_crawler import crawl_page_videos

        html = """
        <div role="banner">
          <a href="https://www.facebook.com/watch/?v=3435506766636850&notif_id=1">
            UnreadIsaac Villegas mentioned you and other followers in his comments.1w
          </a>
        </div>
        <div role="main">
          <a href="https://www.facebook.com/reel/1506165691398710/">244K</a>
          <a href="https://www.facebook.com/watch/?v=999888777666&comment_id=123">Unread someone mentioned you</a>
          <a href="https://www.facebook.com/reel/1474893807921531/">Tin mới nóng tại Hà Nội</a>
        </div>
        """
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                **chromium_launch_options(headless=True)
            )
            page = browser.new_page()
            page.set_content(html)
            videos = crawl_page_videos(page, max_videos=5)
            browser.close()
        self.assertEqual([v["video_id"] for v in videos], ["1506165691398710", "1474893807921531"])
        self.assertEqual(videos[0]["caption"], "")
        self.assertEqual(videos[1]["caption"], "Tin mới nóng tại Hà Nội")


class FacebookDashDownloadTests(unittest.TestCase):
    def test_normalize_dash_url_removes_only_byte_range(self):
        normalized = normalize_dash_url(
            "https://cdn.example/video.mp4?token=abc&bytestart=946&byteend=1596565"
        )
        self.assertEqual(normalized, "https://cdn.example/video.mp4?token=abc")

    def test_selects_target_video_and_matching_audio(self):
        tracks = [
            {"path": "other.mp4", "types": {"video"}, "duration": 82.3, "width": 1280, "height": 720},
            {"path": "other.m4a", "types": {"audio"}, "duration": 82.31, "width": 0, "height": 0},
            {"path": "target.mp4", "types": {"video"}, "duration": 37.83, "width": 1080, "height": 1920},
            {"path": "target.m4a", "types": {"audio"}, "duration": 37.84, "width": 0, "height": 0},
        ]
        video, audio = select_dash_tracks(
            tracks,
            {"duration": 37.83, "width": 1080, "height": 1920},
        )
        self.assertEqual(video["path"], "target.mp4")
        self.assertEqual(audio["path"], "target.m4a")

    @patch("apps.creator_facebook.fb_downloader._download_playwright")
    @patch("apps.creator_facebook.fb_downloader._download_ytdlp")
    def test_group_bypasses_ytdlp_and_requires_exact_player(
        self, ytdlp_download, playwright_download
    ):
        from apps.creator_facebook.fb_downloader import download_video

        playwright_download.return_value = {"path": "target.mp4"}
        result = download_video(
            "https://facebook.com/groups/123/posts/456",
            "789",
            source_type="group",
        )
        self.assertEqual(result, {"path": "target.mp4"})
        ytdlp_download.assert_not_called()
        playwright_download.assert_called_once_with(
            "https://facebook.com/groups/123/posts/456",
            "789",
            require_target=True,
        )


class FacebookHookModeTests(unittest.TestCase):
    def test_hook_mode_never_keeps_full_script_or_beats(self):
        prepared = prepare_hook_content(
            {
                "hook": "Chiếc xe bất ngờ lao qua dòng nước ngay giữa khu dân cư",
                "script_voice": "Đây là phần kịch bản dài không được dùng.",
                "beats": [{"voice_over": "Không dùng"}],
                "should_make_video": True,
            },
            caption="Một chiếc xe đi qua vùng ngập nước",
            channel_id="Adsupnews",
            source_url="https://facebook.com/groups/123/posts/999",
        )
        self.assertTrue(prepared.report.passed)
        self.assertEqual(prepared.content["script_voice"], "")
        self.assertEqual(prepared.content["beats"], [])
        self.assertFalse(prepared.content["have_frame"])

    def test_clean_facebook_caption_strips_junk_and_duplicates(self):
        from apps.creator_facebook.facebook_pipeline.hook_mode import clean_facebook_caption

        self.assertEqual(clean_facebook_caption("10K"), "")
        self.assertEqual(clean_facebook_caption("204K lượt xem"), "")
        self.assertEqual(clean_facebook_caption("=))) =)))"), "")
        self.assertEqual(
            clean_facebook_caption("nghe đâu nym dắt nyc, đi đòi quà nghe đâu nym dắt nyc, đi đòi quà"),
            "nghe đâu nym dắt nyc, đi đòi quà",
        )
        self.assertEqual(
            clean_facebook_caption("-Mẹ dặn m nấu cơm, m nấu chưa mà ra đây hóng-  … Xem thêm"),
            "Mẹ dặn m nấu cơm, m nấu chưa mà ra đây hóng",
        )
        self.assertEqual(
            clean_facebook_caption("🔥 Sóng biển dữ dội tại Nhật Bản #tintuc https://fb.com/x ... Xem thêm"),
            "Sóng biển dữ dội tại Nhật Bản",
        )

    def test_low_data_short_title_reads_title_directly_as_hook(self):
        from apps.creator_facebook.facebook_pipeline.hook_mode import build_low_data_hook_fallback

        res = build_low_data_hook_fallback(
            {
                "should_make_video": False,
                "skip_reason": "Video ngắn 18 giây, chưa trích xuất được lời thoại.",
                "hook": "",
                "title_tiktok": "",
            },
            caption="Hình ảnh sóng biển ở Đà Nẵng sau khi một cơn bão lớn đổ bộ...… Xem thêm",
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=4414857688756256",
        )
        self.assertIsNotNone(res)
        prepared, strategy = res
        self.assertEqual(strategy, "short_caption_direct")
        self.assertTrue(prepared.report.passed)
        self.assertEqual(
            prepared.content["hook"],
            "Hình ảnh sóng biển ở Đà Nẵng sau khi một cơn bão lớn đổ bộ",
        )
        self.assertEqual(prepared.content["script_voice"], "")
        self.assertEqual(prepared.content["beats"], [])
        self.assertFalse(prepared.content["have_frame"])

        # Ngay cả title rất ngắn (4 từ) vẫn pass để đọc Voice AI + ghép video
        res_short = build_low_data_hook_fallback(
            {"should_make_video": False, "skip_reason": "Công cụ đọc video gặp lỗi"},
            caption="Giật cả mình à  … Xem thêm",
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=1642620324100314",
        )
        self.assertIsNotNone(res_short)
        prepared_short, strategy_short = res_short
        self.assertEqual(strategy_short, "short_caption_direct")
        self.assertEqual(prepared_short.content["hook"], "Giật cả mình à")

    def test_low_data_long_title_transforms_into_concise_hook(self):
        from apps.creator_facebook.facebook_pipeline.hook_mode import build_low_data_hook_fallback

        long_cap = (
            "E mất hết tất cả rồi mọi người ạ. Nhà cửa, hàng họ hết sạch rồi... "
            "nhà vừa xây sửa xong chưa kịp tân gia cũng khép lại  … Xem thêm"
        )
        # Trường hợp 1: AI đã biến tấu sẵn hook trong lần phân tích đầu -> dùng ngay, không cần gọi lại AI
        called = {"rewrite": 0}
        res_ai = build_low_data_hook_fallback(
            {
                "should_make_video": False,
                "skip_reason": "Chưa có lời thoại bóc tách để viết bản tin 50-55 giây",
                "hook": "Nhà chưa kịp tân gia, người đăng nói đã mất tất cả.",
                "title_tiktok": "Nhà vừa sửa xong chưa kịp tân gia, người đăng nghẹn ngào chia sẻ mất hết tài sản",
            },
            caption=long_cap,
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=1232152958849505",
            rewrite_hook_callback=lambda _cap: called.__setitem__("rewrite", called["rewrite"] + 1) or None,
        )
        self.assertIsNotNone(res_ai)
        prepared_ai, strategy_ai = res_ai
        self.assertEqual(strategy_ai, "long_caption_ai_hook")
        self.assertEqual(called["rewrite"], 0)
        self.assertEqual(
            prepared_ai.content["hook"],
            "Nhà chưa kịp tân gia, người đăng nói đã mất tất cả",
        )

        # Trường hợp 2: AI trả rỗng với title dài -> gọi rewrite_hook_callback biến tấu thành 1 đoạn hook
        yoga_cap = (
            "Một khi đã đam mê yoga thì mưa gió chỉ là thử thách, "
            "nắng nóng chỉ là gia vị, còn bỏ cuộc thì không có trong từ điển"
        )
        res_rw = build_low_data_hook_fallback(
            {"should_make_video": False, "hook": "", "title_tiktok": ""},
            caption=yoga_cap,
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=1014459204421058",
            rewrite_hook_callback=lambda cap: {
                "hook": "Đam mê yoga bất chấp mưa gió, nắng nóng vẫn không bỏ cuộc",
                "title_tiktok": "Đam mê yoga bất chấp mưa gió nắng nóng",
            },
        )
        self.assertIsNotNone(res_rw)
        prepared_rw, strategy_rw = res_rw
        self.assertEqual(strategy_rw, "long_caption_rewritten_by_ai")
        self.assertEqual(
            prepared_rw.content["hook"],
            "Đam mê yoga bất chấp mưa gió, nắng nóng vẫn không bỏ cuộc",
        )

        # Trường hợp 3: Callback lỗi -> tự động rút gọn sạch thành hook <= 18 từ
        res_local = build_low_data_hook_fallback(
            {"should_make_video": False, "hook": "", "title_tiktok": ""},
            caption=yoga_cap,
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=1014459204421058",
            rewrite_hook_callback=lambda _cap: None,
        )
        self.assertIsNotNone(res_local)
        prepared_local, strategy_local = res_local
        self.assertEqual(strategy_local, "long_caption_condensed")
        self.assertLessEqual(len(prepared_local.content["hook"].split()), 18)

    def test_low_data_fallback_handles_empty_caption_and_respects_safety(self):
        from apps.creator_facebook.facebook_pipeline.hook_mode import build_low_data_hook_fallback

        # Caption chỉ là '10K' nhưng AI nhìn hình viết được hook -> dùng hook AI
        res_visual = build_low_data_hook_fallback(
            {
                "should_make_video": False,
                "hook": "Vừa bày thịt lên nướng, cả bếp bất ngờ bốc cháy!",
                "title_tiktok": "Bếp thịt nướng bất ngờ bốc cháy",
            },
            caption="10K",
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=3377826105735149",
        )
        self.assertIsNotNone(res_visual)
        self.assertEqual(res_visual[1], "no_caption_ai_hook")
        self.assertEqual(
            res_visual[0].content["hook"],
            "Vừa bày thịt lên nướng, cả bếp bất ngờ bốc cháy!",
        )

        # Cả caption rác lẫn AI đều rỗng -> trả None (skip)
        res_empty = build_low_data_hook_fallback(
            {"should_make_video": False, "hook": "", "title_tiktok": ""},
            caption="204K",
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=1599394461875350",
        )
        self.assertIsNone(res_empty)

        # Từ chối vì vi phạm chính sách / cờ bạc -> tuyệt đối không cứu
        res_unsafe = build_low_data_hook_fallback(
            {
                "should_make_video": False,
                "skip_reason": "Nội dung quảng cáo cờ bạc vi phạm chính sách.",
                "hook": "Quảng cáo nhà cái",
            },
            caption="Link chơi game đổi thưởng cực hot",
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=999",
        )
        self.assertIsNone(res_unsafe)

    def test_qa_filter_allows_original_source_silence_but_blocks_broken_files(self):
        from apps.creator_facebook.facebook_pipeline.hook_mode import filter_qa_blocking_errors

        # A04: WATERMARK_DETECTED và FREEZE_FRAME_DETECTED chưa đối chiếu nguồn KHÔNG được tự bỏ qua
        blocking, downgraded = filter_qa_blocking_errors(
            ("WATERMARK_DETECTED", "LONG_SILENCE_DETECTED", "FREEZE_FRAME_DETECTED", "LOUDNESS_OUT_OF_RANGE"),
            preserve_original_audio=True,
        )
        self.assertEqual(blocking, ["WATERMARK_DETECTED", "FREEZE_FRAME_DETECTED"])
        self.assertEqual(downgraded, ["LONG_SILENCE_DETECTED", "LOUDNESS_OUT_OF_RANGE"])

        # Khi đối chiếu nguồn xác nhận nguồn tự tĩnh (source_static_verified=True), FREEZE_FRAME được phép đi tiếp
        blocking_static, downgraded_static = filter_qa_blocking_errors(
            ("FREEZE_FRAME_DETECTED", "LONG_SILENCE_DETECTED"),
            preserve_original_audio=True,
            source_static_verified=True,
        )
        self.assertEqual(blocking_static, [])
        self.assertEqual(downgraded_static, ["FREEZE_FRAME_DETECTED", "LONG_SILENCE_DETECTED"])

        # Lỗi kỹ thuật thật (mất audio / đen khung hình) luôn bị chặn
        blocking_hard, _ = filter_qa_blocking_errors(
            ("LONG_SILENCE_DETECTED", "AUDIO_MISSING", "BLACK_FRAME_DETECTED"),
            preserve_original_audio=True,
        )
        self.assertEqual(blocking_hard, ["AUDIO_MISSING", "BLACK_FRAME_DETECTED"])

        # Mode Full AI voiceover: cả WATERMARK_DETECTED và LONG_SILENCE_DETECTED đều bị chặn
        blocking_ai, _ = filter_qa_blocking_errors(
            ("WATERMARK_DETECTED", "LONG_SILENCE_DETECTED"),
            preserve_original_audio=False,
        )
        self.assertEqual(blocking_ai, ["WATERMARK_DETECTED", "LONG_SILENCE_DETECTED"])


class FacebookPerChannelViaTests(unittest.TestCase):
    def test_import_via_pipe_format_and_per_channel_fallback(self):
        import tempfile
        from pathlib import Path
        from apps.creator_facebook.facebook_pipeline import auth as fb_auth

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            with patch.object(fb_auth, "COOKIE_DIR", tmp_path), patch.object(
                fb_auth, "STORAGE_STATE_PATH", tmp_path / "fb_state.json"
            ), patch.object(
                fb_auth, "NETSCAPE_COOKIE_PATH", tmp_path / "fb_cookies.txt"
            ):
                # 1. Import shared Via cookie using UID|PASS|2FA|cookie format
                res_shared = fb_auth.import_facebook_cookies_to_storage(
                    "1000111222|matkhau|2FAKEY|c_user=1000111222; xs=shared_token_abc; datr=xyz",
                    channel_id=None,
                )
                self.assertEqual(res_shared["status"], "success")
                self.assertEqual(res_shared["c_user"], "1000111222")

                # 2. A channel without its own Via falls back to shared Via
                self.assertFalse(fb_auth.has_valid_facebook_session("gbn.car.24h", fallback_to_shared=False))
                self.assertTrue(fb_auth.has_valid_facebook_session("gbn.car.24h", fallback_to_shared=True))

                # 3. Import dedicated Via for gbn.car.24h
                res_car = fb_auth.import_facebook_cookies_to_storage(
                    "c_user=1000999888; xs=car_token_def;",
                    channel_id="gbn.car.24h",
                )
                self.assertEqual(res_car["status"], "success")
                self.assertEqual(res_car["c_user"], "1000999888")
                self.assertTrue(fb_auth.has_valid_facebook_session("gbn.car.24h", fallback_to_shared=False))
                self.assertEqual(
                    fb_auth.get_storage_state_path("gbn.car.24h").name,
                    "fb_state_gbn.car.24h.json",
                )

                # 4. Importing a NEW Via cookie must completely wipe all old cookies and origins
                import json
                fb_auth.import_facebook_cookies_to_storage(
                    "c_user=1000555666; xs=new_token_xyz;",
                    channel_id=None,
                )
                saved_state = json.loads((tmp_path / "fb_state.json").read_text(encoding="utf-8"))
                cookie_names = {c["name"] for c in saved_state["cookies"]}
                self.assertEqual(cookie_names, {"c_user", "xs"})
                self.assertNotIn("datr", cookie_names)
                self.assertEqual(saved_state["origins"], [])
                c_user_val = next(c["value"] for c in saved_state["cookies"] if c["name"] == "c_user")
                self.assertEqual(c_user_val, "1000555666")


if __name__ == "__main__":
    unittest.main()
