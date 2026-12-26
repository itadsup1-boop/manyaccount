"""Unit tests for Auto-Knowledge Harvester (URL / RSS / YouTube Subtitles / Google Trends VN)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from shared.core.knowledge_harvester import (
    DEFAULT_KNOWLEDGE_SOURCES,
    KnowledgeHarvester,
    _canonicalize_url,
    _strip_vtt_and_json3_subtitles,
    extract_article_text_from_html,
    is_tiktok_channel_url,
    is_tiktok_video_url,
    is_youtube_url,
    parse_rss_feed,
)


SAMPLE_ARTICLE_HTML = """
<!doctype html>
<html>
<head>
  <title>Giá vàng SJC biến động mạnh vì sao?</title>
  <meta name="description" content="Phân tích nguyên nhân chênh lệch giá vàng SJC và vàng nhẫn 9999." />
  <style>.ads{display:none}</style>
</head>
<body>
  <nav>Trang chủ | Kinh doanh | Đăng nhập để bình luận</nav>
  <article class="fck_detail">
    <h1>Giá vàng SJC biến động mạnh vì sao?</h1>
    <p>Trong tuần qua, giá vàng miếng SJC và vàng nhẫn trơn 9999 liên tục lập mặt bằng giá mới do ảnh hưởng từ giá vàng thế giới và nguồn cung nội địa hạn chế.</p>
    <p>Các chuyên gia tài chính khuyến cáo nhà đầu tư cần chú ý biên độ chênh lệch mua vào bán ra lên tới 2 đến 3 triệu đồng mỗi lượng trước khi xuống tiền.</p>
    <p>Đăng nhập để bình luận ngay bên dưới bài viết này.</p>
  </article>
  <footer>Bản quyền thuộc về báo điện tử ABC</footer>
</body>
</html>
"""

SAMPLE_RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>VnExpress Kinh doanh</title>
    <item>
      <title>Giá vàng SJC biến động mạnh vì sao?</title>
      <link>https://vnexpress.net/gia-vang-sjc-bien-dong-123.html?utm_source=rss</link>
      <description><![CDATA[<p>Phân tích chênh lệch mua bán vàng SJC.</p>]]></description>
      <pubDate>Fri, 04 Dec 2026 08:00:00 +0700</pubDate>
    </item>
    <item>
      <title>Lãi suất tiết kiệm ngân hàng tăng nhẹ cuối năm</title>
      <link>https://vnexpress.net/lai-suat-tiet-kiem-456.html</link>
      <description>Nhiều ngân hàng thương mại điều chỉnh biểu lãi suất kỳ hạn 12 tháng.</description>
    </item>
  </channel>
</rss>
"""

SAMPLE_GOOGLE_TRENDS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:ht="https://trends.google.com/trending/rss">
  <channel>
    <title>Daily Search Trends VN</title>
    <item>
      <title>Giá vàng hôm nay</title>
      <ht:approx_traffic>50,000+</ht:approx_traffic>
      <ht:news_item>
        <ht:news_item_title>Giá vàng SJC bật tăng mạnh đầu phiên</ht:news_item_title>
        <ht:news_item_url>https://example.com/vang-hom-nay</ht:news_item_url>
      </ht:news_item>
    </item>
    <item>
      <title>Luật giao thông mới 2026</title>
      <ht:approx_traffic>20,000+</ht:approx_traffic>
      <ht:news_item>
        <ht:news_item_title>Mức phạt vượt đèn đỏ tăng mạnh theo nghị định mới</ht:news_item_title>
        <ht:news_item_url>https://example.com/luat-giao-thong</ht:news_item_url>
      </ht:news_item>
    </item>
  </channel>
</rss>
"""

SAMPLE_VTT = """WEBVTT
Kind: captions
Language: vi

00:00:00.000 --> 00:00:03.200
Tưởng mua xe điện rẻ hơn xe xăng nhưng hóa ra chi phí pin mới là điều gây bất ngờ.

00:00:03.200 --> 00:00:07.000
<c>Trong video này chúng ta sẽ tính rõ từng khoản chi phí nuôi xe sau 5 năm sử dụng.</c>
"""


class KnowledgeHarvesterTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "knowledge_vault.db"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _fake_gemini(self, _prompt: str):
        return (
            {
                "entries": [
                    {
                        "kind": "domain_knowledge",
                        "title": "Biên độ chênh lệch mua bán vàng SJC",
                        "content": "Khi đưa tin giá vàng SJC tăng mạnh, luôn nêu rõ biên độ chênh lệch mua vào bán ra 2-3 triệu đồng/lượng.",
                        "example_text": "Vàng tăng sốc nhưng người mua lướt sóng có thể lỗ ngay 3 triệu vì chênh mua bán.",
                        "tags": ["vang", "sjc", "tai chinh"],
                    }
                ]
            },
            "gemini-2.5-flash",
        )

    def test_extract_article_html_and_subtitles(self) -> None:
        art = extract_article_text_from_html(SAMPLE_ARTICLE_HTML, url="https://vnexpress.net/test.html")
        self.assertEqual(art["title"], "Giá vàng SJC biến động mạnh vì sao?")
        self.assertIn("biên độ chênh lệch mua vào bán ra", art["text"])
        self.assertNotIn("Đăng nhập để bình luận", art["text"])
        self.assertGreater(art["word_count"], 30)

        cleaned_vtt = _strip_vtt_and_json3_subtitles(SAMPLE_VTT)
        self.assertIn("chi phí pin mới là điều gây bất ngờ", cleaned_vtt)
        self.assertNotIn("00:00:00", cleaned_vtt)
        self.assertNotIn("<c>", cleaned_vtt)

        self.assertTrue(is_youtube_url("https://www.youtube.com/watch?v=abc12345678"))
        self.assertTrue(is_youtube_url("https://youtu.be/abc12345678"))
        self.assertFalse(is_youtube_url("https://vnexpress.net/kinh-doanh.html"))

    def test_parse_rss_and_google_trends_xml(self) -> None:
        rss_items = parse_rss_feed(SAMPLE_RSS_XML)
        self.assertEqual(len(rss_items), 2)
        self.assertEqual(rss_items[0]["title"], "Giá vàng SJC biến động mạnh vì sao?")
        self.assertIn("vnexpress.net", rss_items[0]["url"])

        trend_items = parse_rss_feed(SAMPLE_GOOGLE_TRENDS_XML, is_google_trends=True)
        self.assertEqual(len(trend_items), 2)
        self.assertEqual(trend_items[0]["traffic"], "50,000+")
        self.assertIn("Giá vàng SJC bật tăng", trend_items[0]["summary"])

    def test_seed_defaults_and_harvest_single_url_and_youtube(self) -> None:
        def fake_fetch(url: str) -> str:
            return SAMPLE_ARTICLE_HTML

        def fake_yt(url: str) -> dict:
            return {
                "url": url,
                "title": "So sánh chi phí xe điện và xe xăng sau 5 năm",
                "uploader": "XeHay",
                "has_subtitles": True,
                "text": "Video YouTube: So sánh chi phí xe điện và xe xăng sau 5 năm. Chi phí sạc điện tiết kiệm nhưng người mua cần tính kỹ giá thuê pin và khấu hao pin.",
                "word_count": 32,
            }

        harvester = KnowledgeHarvester(
            db_path=self.db_path,
            fetch_fn=fake_fetch,
            youtube_extract_fn=fake_yt,
            gemini_fn=self._fake_gemini,
        )
        seeded = harvester.seed_default_sources()
        self.assertEqual(seeded["created"], len(DEFAULT_KNOWLEDGE_SOURCES))
        seeded_again = harvester.seed_default_sources()
        self.assertEqual(seeded_again["created"], 0)

        # Harvest single webpage URL -> P0 #4: classified as publisher_article (status=testing)
        res = harvester.harvest_single_url(
            channel_id="taichinh24444h",
            url="https://vnexpress.net/gia-vang-sjc-bien-dong-123.html?utm_source=fb",
        )
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["source_kind"], "url")
        self.assertEqual(res["source"], "publisher_article")
        self.assertEqual(res["created"], 1)
        self.assertEqual(res["entries"][0]["source"], "publisher_article")
        self.assertEqual(res["entries"][0]["status"], "testing")

        # Duplicate URL (even without utm param) is skipped automatically
        dup = harvester.harvest_single_url(
            channel_id="taichinh24444h",
            url="https://vnexpress.net/gia-vang-sjc-bien-dong-123.html",
        )
        self.assertEqual(dup["status"], "skipped_duplicate")

        # Harvest YouTube URL -> P0 #4: classified as competitor_video (status=testing)
        yt_res = harvester.harvest_single_url(
            channel_id="gbn.car.24h",
            url="https://www.youtube.com/watch?v=demo1234567",
        )
        self.assertEqual(yt_res["status"], "ok")
        self.assertEqual(yt_res["source_kind"], "youtube")
        self.assertEqual(yt_res["source"], "competitor_video")
        self.assertEqual(yt_res["created"], 1)
        self.assertEqual(yt_res["entries"][0]["source"], "competitor_video")
        self.assertEqual(yt_res["entries"][0]["status"], "testing")

    def test_harvest_rss_google_trends_and_daily_cap(self) -> None:
        def fake_fetch(url: str) -> str:
            if "trends.google.com" in url:
                return SAMPLE_GOOGLE_TRENDS_XML
            if url.endswith(".rss"):
                return SAMPLE_RSS_XML
            return SAMPLE_ARTICLE_HTML

        harvester = KnowledgeHarvester(
            db_path=self.db_path,
            fetch_fn=fake_fetch,
            gemini_fn=self._fake_gemini,
        )
        rss_src, created = harvester.add_source(
            channel_id="taichinh24444h",
            url="https://vnexpress.net/rss/kinh-doanh.rss",
            source_type="rss",
            label="VnExpress Kinh doanh",
            max_items_per_run=1,
        )
        self.assertTrue(created)

        rss_out = harvester.harvest_source(rss_src["id"])
        self.assertEqual(rss_out["status"], "ok")
        self.assertEqual(rss_out["processed_items"], 1)
        self.assertEqual(rss_out["created"], 1)

        # Daily cap prevents runaway flooding
        capped = harvester.harvest_source(rss_src["id"], daily_cap=1)
        self.assertEqual(capped["status"], "skipped_daily_cap")

        # Google Trends VN source creates daily briefing and deduplicates same-day rerun
        gt_src, _ = harvester.add_source(
            channel_id="Adsupnews",
            url="https://trends.google.com/trending/rss?geo=VN",
            source_type="google_trends",
            label="Google Trends VN",
        )
        gt_out = harvester.harvest_source(gt_src["id"])
        self.assertEqual(gt_out["status"], "ok")
        self.assertEqual(gt_out["processed_items"], 1)
        self.assertEqual(gt_out["created"], 1)
        gt_entries = harvester.vault.list_entries(channel_id="Adsupnews", include_global=False)
        self.assertEqual(gt_entries[0]["source"], "trend_signal")
        self.assertEqual(gt_entries[0]["status"], "testing")

        gt_rerun = harvester.harvest_source(gt_src["id"])
        self.assertEqual(gt_rerun["skipped_duplicate"], 1)
        self.assertEqual(gt_rerun["processed_items"], 0)

    def test_harvester_fastapi_routes(self) -> None:
        from adsup_central_hub.backend.routers.learning import router as learning_router

        app = FastAPI()
        app.include_router(learning_router)
        client = TestClient(app)

        def make_harvester(*_a, **_kw):
            return KnowledgeHarvester(
                db_path=self.db_path,
                fetch_fn=lambda u: SAMPLE_RSS_XML if u.endswith(".rss") else SAMPLE_ARTICLE_HTML,
                gemini_fn=self._fake_gemini,
            )

        with mock.patch("shared.core.knowledge_harvester.KnowledgeHarvester", side_effect=make_harvester):
            r_list = client.get("/api/learning/knowledge/sources?channel_id=taichinh24444h")
            self.assertEqual(r_list.status_code, 200)
            self.assertGreaterEqual(len(r_list.json()["items"]), 3)

            r_add = client.post(
                "/api/learning/knowledge/sources",
                json={
                    "channel_id": "taichinh24444h",
                    "url": "https://example.com/rss/custom-finance.rss",
                    "label": "Custom Finance RSS",
                },
            )
            self.assertEqual(r_add.status_code, 200)
            src_id = r_add.json()["source"]["id"]

            r_toggle = client.post(
                f"/api/learning/knowledge/sources/{src_id}/toggle",
                json={"enabled": False},
            )
            self.assertEqual(r_toggle.status_code, 200)
            self.assertFalse(r_toggle.json()["source"]["enabled"])

            r_run = client.post(f"/api/learning/knowledge/sources/{src_id}/run")
            self.assertEqual(r_run.status_code, 200)
            self.assertEqual(r_run.json()["processed_items"], 2)

            r_url = client.post(
                "/api/learning/knowledge/harvest-url",
                json={
                    "channel_id": "Adsupnews",
                    "url": "https://vnexpress.net/bai-phan-tich-moi-999.html",
                },
            )
            self.assertEqual(r_url.status_code, 200)
            self.assertEqual(r_url.json()["created"], 1)

            # Background job mode returns immediately (prevents Cloudflare HTTP 524) and completes cleanly
            r_bg = client.post(
                "/api/learning/knowledge/harvest-url",
                json={
                    "channel_id": "adsup_sport",
                    "url": "https://vnexpress.net/bai-phan-tich-nen-1000.html",
                    "background": True,
                },
            )
            self.assertEqual(r_bg.status_code, 200)
            self.assertEqual(r_bg.json()["status"], "accepted")
            job_id = r_bg.json()["job_id"]
            import time as _time
            job_state = {}
            for _ in range(40):
                job_state = client.get(f"/api/learning/knowledge/harvest-jobs/{job_id}").json()
                if job_state.get("status") in {"done", "error"}:
                    break
                _time.sleep(0.05)
            self.assertEqual(job_state.get("status"), "done")
            self.assertEqual(job_state["result"]["created"], 1)

            r_del = client.delete(f"/api/learning/knowledge/sources/{src_id}")
            self.assertEqual(r_del.status_code, 200)

    def test_tiktok_competitor_channel_and_video_harvest(self) -> None:
        self.assertTrue(is_tiktok_channel_url("@theanh28entertainment"))
        self.assertTrue(is_tiktok_channel_url("https://www.tiktok.com/@beatvn?lang=vi-VN"))
        self.assertFalse(is_tiktok_channel_url("https://www.tiktok.com/@beatvn/video/7412345678901234567"))
        self.assertTrue(is_tiktok_video_url("https://www.tiktok.com/@beatvn/video/7412345678901234567"))
        self.assertTrue(is_tiktok_video_url("https://vt.tiktok.com/ZS2abc123/"))
        self.assertEqual(
            _canonicalize_url("@theanh28entertainment"),
            "https://www.tiktok.com/@theanh28entertainment",
        )

        extracted_urls: list[str] = []

        def fake_tiktok_posts(_channel_url: str, _limit: int):
            return [
                {
                    "url": "https://www.tiktok.com/@theanh28entertainment/video/111111",
                    "video_id": "111111",
                    "title": "Video bình thường 10k view",
                    "view_count": 10_000,
                    "like_count": 300,
                    "comment_count": 10,
                    "duration": 35,
                },
                {
                    "url": "https://www.tiktok.com/@theanh28entertainment/video/222222",
                    "video_id": "222222",
                    "title": "Video triệu view nổ tương tác",
                    "view_count": 2_400_000,
                    "like_count": 140_000,
                    "comment_count": 4_200,
                    "duration": 48,
                },
            ]

        def fake_tiktok_extract(url: str, meta=None):
            extracted_urls.append(url)
            return {
                "url": url,
                "title": (meta or {}).get("title") or "Video viral",
                "username": "theanh28entertainment",
                "views": (meta or {}).get("view_count") or 2_400_000,
                "likes": (meta or {}).get("like_count") or 140_000,
                "comments": (meta or {}).get("comment_count") or 4_200,
                "has_transcript": True,
                "text": (
                    "VIDEO TIKTOK VIRAL CỦA ĐỐI THỦ (@theanh28entertainment):\n"
                    "- Chỉ số tương tác: 2,400,000 views\n"
                    "- Lời thoại: Tưởng đi chợ với 150.000 đồng là thiếu nhưng cách chia bữa cơm gia đình 4 món này khiến cả xóm bất ngờ chỉ trong 3 giây đầu..."
                ),
                "word_count": 38,
            }

        def fake_competitor_gemini(_prompt: str):
            return (
                {
                    "entries": [
                        {
                            "kind": "competitor_insight",
                            "title": "Bẻ ngược kỳ vọng 3 giây đầu kiểu Theanh28",
                            "content": "Mở bài bằng cú bẻ ngược kỳ vọng kèm con số chi tiêu đời sống cụ thể giúp kéo mạnh comment tranh luận.",
                            "example_text": "Tưởng đi chợ 150.000 đồng là thiếu nhưng mâm cơm 4 món này khiến ai xem cũng bất ngờ.",
                            "tags": ["theanh28", "hook tâm lý", "giữ chân"],
                        }
                    ]
                },
                "gemini-2.5-flash",
            )

        harvester = KnowledgeHarvester(
            db_path=self.db_path,
            tiktok_posts_fn=fake_tiktok_posts,
            tiktok_extract_fn=fake_tiktok_extract,
            gemini_fn=fake_competitor_gemini,
        )

        # Auto-detect tiktok_channel from bare @username
        src, created = harvester.add_source(
            channel_id="Adsupnews",
            url="@theanh28entertainment",
            max_items_per_run=1,
        )
        self.assertTrue(created)
        self.assertEqual(src["source_type"], "tiktok_channel")
        self.assertEqual(src["url"], "https://www.tiktok.com/@theanh28entertainment")
        self.assertIn("theanh28entertainment", src["label"])

        # Running the source picks the highest-viral video (222222) first!
        out = harvester.harvest_source(src["id"])
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["processed_items"], 1)
        self.assertEqual(out["created"], 1)
        self.assertEqual(
            extracted_urls,
            ["https://www.tiktok.com/@theanh28entertainment/video/222222"],
        )

        # Verify card stored as competitor_insight with source=competitor_video, status=testing, and full P1 #8 provenance!
        entries = harvester.vault.list_entries(channel_id="Adsupnews", kind="competitor_insight", include_global=False)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["source"], "competitor_video")
        self.assertEqual(entries[0]["status"], "testing")
        self.assertEqual(entries[0]["source_url"], "https://www.tiktok.com/@theanh28entertainment/video/222222")
        self.assertIn("theanh28entertainment", entries[0]["publisher_name"].lower())
        self.assertTrue(entries[0]["published_at"])
        self.assertTrue(entries[0]["evidence_excerpt"])
        self.assertIn("https://www.tiktok.com/@theanh28entertainment/video/222222", entries[0]["related_videos"])
        self.assertEqual(entries[0]["verification_method"], "unverified_observation")
        self.assertEqual(entries[0]["empirical_support"], 0.0)
        self.assertTrue(entries[0]["has_embedding"])
        self.assertIn("bẻ ngược kỳ vọng", entries[0]["content"].lower())

        # Direct paste of a channel URL into _global (2 videos < 3): redirected to _competitor_pool, NEVER straight to _global!
        direct_out = harvester.harvest_single_url(
            channel_id="_global",
            url="https://www.tiktok.com/@beatvn",
        )
        self.assertEqual(direct_out["status"], "ok")
        self.assertEqual(direct_out["source_kind"], "tiktok_channel")
        self.assertEqual(direct_out["processed_items"], 2)
        self.assertEqual(harvester.vault.list_entries(channel_id="_global", include_global=False), [])
        staged = harvester.vault.list_entries(channel_id="_competitor_pool", include_global=False)
        self.assertTrue(staged)
        self.assertTrue(all(e["status"] == "testing" and e["source"] == "competitor_video" for e in staged))


if __name__ == "__main__":
    unittest.main()
