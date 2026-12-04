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
    _strip_vtt_and_json3_subtitles,
    extract_article_text_from_html,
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

        # Harvest single webpage URL
        res = harvester.harvest_single_url(
            channel_id="taichinh24444h",
            url="https://vnexpress.net/gia-vang-sjc-bien-dong-123.html?utm_source=fb",
        )
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["source_kind"], "url")
        self.assertEqual(res["created"], 1)

        # Duplicate URL (even without utm param) is skipped automatically
        dup = harvester.harvest_single_url(
            channel_id="taichinh24444h",
            url="https://vnexpress.net/gia-vang-sjc-bien-dong-123.html",
        )
        self.assertEqual(dup["status"], "skipped_duplicate")

        # Harvest YouTube URL
        yt_res = harvester.harvest_single_url(
            channel_id="gbn.car.24h",
            url="https://www.youtube.com/watch?v=demo1234567",
        )
        self.assertEqual(yt_res["status"], "ok")
        self.assertEqual(yt_res["source_kind"], "youtube")
        self.assertEqual(yt_res["created"], 1)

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

            r_del = client.delete(f"/api/learning/knowledge/sources/{src_id}")
            self.assertEqual(r_del.status_code, 200)


if __name__ == "__main__":
    unittest.main()
