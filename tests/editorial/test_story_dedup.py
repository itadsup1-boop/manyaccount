import os
import tempfile
import unittest

from shared.core.story_dedup import (
    check_duplicate_story,
    record_processed_story,
)


class TestStoryVectorDedup(unittest.TestCase):
    def setUp(self):
        self.tmp_file = tempfile.mktemp(suffix=".json")

    def tearDown(self):
        if os.path.exists(self.tmp_file):
            os.remove(self.tmp_file)

    def test_article_flow_dedup_on_crawled_content_before_chatgpt(self):
        """Bài báo: chỉ cần cào được Title + Content trên báo là đối chiếu Vector loại ngay trước ChatGPT."""
        record_processed_story(
            title="Bốn chiếc Toyota Highlander tồn kho 10 năm bất ngờ được rao bán tiền tỷ",
            body="4 chiếc xe Toyota Highlander sản xuất năm 2016 bị bỏ quên tại cảng Hải Phòng vừa được đấu giá và chào bán lại với giá hơn 1,6 tỷ đồng mỗi chiếc.",
            url="https://dantri.com.vn/o-to-xe-may/bon-chiec-toyota-highlander.htm",
            channel_id="oto_channel",
            store_path=self.tmp_file,
        )

        # Báo khác giật tít ẩn tên trên Title nhưng Content bài báo trùng vụ việc
        dup = check_duplicate_story(
            title="Xôn xao lô xế hộp tiền tỷ nằm đắp chiếu suốt một thập kỷ vừa tìm được chủ mới",
            body="Theo tìm hiểu, lô 4 chiếc xe Toyota Highlander đời 2016 nằm tại cảng Hải Phòng suốt 10 năm qua sau khi đấu giá đã được đơn vị mua phát giá 1,6 tỷ đồng mỗi chiếc.",
            url="https://24h.com.vn/o-to/xon-xao-lo-xe-hop.html",
            channel_id="oto_channel",
            store_path=self.tmp_file,
        )
        self.assertTrue(dup.is_duplicate)
        self.assertGreaterEqual(dup.similarity, 0.70)

    def test_facebook_tiktok_flow_dedup_after_chatgpt_returns_title_and_content(self):
        """Facebook & TikTok: sau khi ChatGPT trả về Title + Content (script_voice) thì so sánh Vector để loại."""
        # Video FB/TikTok 1 đã làm thành công và lưu Vector từ kết quả ChatGPT
        record_processed_story(
            title="Cháy lớn kho xưởng gỗ tại Bình Dương lúc rạng sáng | Lửa bao trùm khu xưởng rộng hơn 2000m2",
            body="Vào khoảng 3 giờ sáng tại phường Thuận Giao, thành phố Thuận An, Bình Dương, một vụ hỏa hoạn lớn đã bùng phát tại xưởng sản xuất đồ gỗ rộng 2000 mét vuông khiến lực lượng cứu hỏa phải điều 12 xe chữa cháy.",
            url="https://www.facebook.com/reel/111111111",
            channel_id="news_channel",
            store_path=self.tmp_file,
        )

        # Video TikTok/FB 2 từ nguồn khác quay cùng vụ cháy, sau khi ChatGPT trả về Title + Content:
        dup_fb = check_duplicate_story(
            title="Hiện trường vụ cháy xưởng gỗ 2000m2 ở Thuận An Bình Dương | Điều động 12 xe cứu hỏa dập lửa",
            body="Rạng sáng nay tại phường Thuận Giao, Thuận An, tỉnh Bình Dương xảy ra vụ cháy dữ dội tại kho xưởng gỗ hơn 2000m2. Cảnh sát PCCC đã huy động 12 xe cứu hỏa tới hiện trường.",
            url="https://www.tiktok.com/@tintuc/video/222222222",
            channel_id="news_channel",
            store_path=self.tmp_file,
        )
        self.assertTrue(dup_fb.is_duplicate)
        self.assertIn("title_vec=", dup_fb.reason)
        self.assertIn("content_vec=", dup_fb.reason)

    def test_different_events_same_brand_are_not_blocked(self):
        """Hai bài cùng hãng xe nhưng khác vụ việc/mẫu xe không bị loại nhầm."""
        record_processed_story(
            title="Bốn chiếc Toyota Highlander tồn kho 10 năm bất ngờ được rao bán tiền tỷ",
            body="4 chiếc xe Toyota Highlander sản xuất năm 2016 bị bỏ quên tại cảng Hải Phòng vừa được đấu giá 1,6 tỷ đồng.",
            url="https://dantri.com.vn/o-to-xe-may/bon-chiec-toyota-highlander.htm",
            channel_id="oto_channel",
            store_path=self.tmp_file,
        )

        diff = check_duplicate_story(
            title="Toyota Hilux 2026 ra mắt với động cơ mạnh mẽ và khả năng off-road vượt trội",
            body="Mẫu bán tải Toyota Hilux 2026 vừa chính thức trình làng tại đường thử địa hình với hệ thống treo mới.",
            url="https://vnexpress.net/toyota-hilux-2026.html",
            channel_id="oto_channel",
            store_path=self.tmp_file,
        )
        self.assertFalse(diff.is_duplicate)

    def test_false_positive_regressions_are_never_blocked(self):
        """Chặn tuyệt đối các lỗi nhận nhầm thực tế: chữ 'năm'!=5, hashtag #theanh28, số ngày 12, tin thời tiết cách ngày."""
        import time
        from shared.core.story_dedup import extract_key_numbers, extract_named_entities

        # 1. Chữ 'năm' (year) không bao giờ bị biến thành số '5'
        nums_year = extract_key_numbers("Quê nhà đón thầy giáo ra trận trở về sau 56 năm")
        self.assertIn("56", nums_year)
        self.assertNotIn("5", nums_year)

        # 2. Hashtag kênh nguồn (#theanh28, #thethao247) và âm tiết lẻ ('ninh', 'lan') không bị hút làm thực thể
        ents = extract_named_entities(
            "Hiện trường vụ cháy nhà thờ hơn 100 năm tuổi ở Ninh Bình #theanh28 #thethao247",
            "Tin mới về Thái Lan và Ninh Bình.",
        )
        self.assertNotIn("theanh28", ents)
        self.assertNotIn("thethao247", ents)
        self.assertNotIn("ninh", ents)
        self.assertNotIn("lan", ents)
        self.assertIn("ninh binh", ents)

        # 3. Hai bài báo tài chính tháng 12 chỉ chung 'sjc'/'usd' + ngày '12' nhưng nội dung khác -> không trùng
        record_processed_story(
            title="Giá vàng SJC ngày 12/12 tăng sốc lập đỉnh mới trên thị trường",
            body="Sáng 12/12, giá vàng miếng SJC và tỷ giá USD biến động mạnh khi Fed giữ nguyên lãi suất.",
            url="https://dantri.com.vn/kinh-doanh/gia-vang-12-12.htm",
            channel_id="taichinh24444h",
            store_path=self.tmp_file,
        )
        # Giả lập bài cũ đã qua 3 ngày -> bản tin thời tiết / giá vàng định kỳ hôm nay không bị chặn
        import json
        with open(self.tmp_file, "r", encoding="utf-8") as fh:
            saved = json.load(fh)
        saved[-1]["created_at"] = time.time() - (3 * 86400)
        with open(self.tmp_file, "w", encoding="utf-8") as fh:
            json.dump(saved, fh, ensure_ascii=False)

        fresh_gold = check_duplicate_story(
            title="Giá vàng SJC ngày 15/12 bất ngờ quay đầu giảm mạnh theo giá thế giới",
            body="Phiên sáng 15/12, giá vàng SJC và USD điều chỉnh sâu.",
            url="https://dantri.com.vn/kinh-doanh/gia-vang-15-12.htm",
            channel_id="taichinh24444h",
            store_path=self.tmp_file,
        )
        self.assertFalse(fresh_gold.is_duplicate, msg=fresh_gold.reason)

    def test_video_visual_vector_detects_reup_with_frame_and_trim(self):
        """Video Re-up bị đè frame trên/dưới, cắt bớt đầu/cuối và nén lại vẫn bị bắt bởi Video Vector."""
        import shutil
        import subprocess
        from shared.core.video_vector_dedup import (
            check_duplicate_video_vector,
            record_processed_video_vector,
        )

        if shutil.which("ffmpeg") is None:
            self.skipTest("ffmpeg không có trong PATH")

        v_orig = tempfile.mktemp(suffix="_orig.mp4")
        v_reup = tempfile.mktemp(suffix="_reup.mp4")
        v_diff = tempfile.mktemp(suffix="_diff.mp4")
        try:
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi",
                    "-i", "testsrc=size=720x1280:rate=15:duration=6",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", v_orig,
                ],
                check=True, capture_output=True,
            )
            # Bản re-up: cắt đầu cuối + đè frame trên dưới + đổi kích thước
            subprocess.run(
                [
                    "ffmpeg", "-y", "-ss", "0.4", "-t", "5.2", "-i", v_orig,
                    "-vf", "drawbox=x=0:y=0:w=iw:h=180:color=red@1.0:t=fill,drawbox=x=0:y=ih-180:w=iw:h=180:color=black@1.0:t=fill,scale=540:960",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", v_reup,
                ],
                check=True, capture_output=True,
            )
            # Video khác hẳn
            subprocess.run(
                [
                    "ffmpeg", "-y", "-f", "lavfi",
                    "-i", "mandelbrot=size=720x1280:rate=15", "-t", "6",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", v_diff,
                ],
                check=True, capture_output=True,
            )

            record_processed_video_vector(
                v_orig, video_url="https://facebook.com/reel/1", channel_id="ch", store_path=self.tmp_file
            )
            dup_res, _ = check_duplicate_video_vector(
                v_reup, video_url="https://tiktok.com/@a/video/2", channel_id="ch", store_path=self.tmp_file
            )
            self.assertTrue(dup_res.is_duplicate)

            diff_res, _ = check_duplicate_video_vector(
                v_diff, video_url="https://facebook.com/reel/3", channel_id="ch", store_path=self.tmp_file
            )
            self.assertFalse(diff_res.is_duplicate)
        finally:
            for p in (v_orig, v_reup, v_diff):
                if os.path.exists(p):
                    os.remove(p)


if __name__ == "__main__":
    unittest.main()
