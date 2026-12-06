import unittest

from shared.core.editorial_writer import (
    _has_invented_numbers,
    evaluate_editorial_rubric,
    polish_editorial_content,
)
from shared.core.production_ledger import extract_content_tags


def _sample_stage1_draft(*, with_script: bool = True) -> dict:
    script = (
        "Năm 1997, sân bay Long Thành lần đầu xuất hiện trong quy hoạch quốc gia. "
        "Năm 2011, diện tích 5.000 hecta chính thức được phê duyệt. "
        "Năm 2021, dự án giai đoạn một khởi công giữa thời điểm dịch bệnh phức tạp. "
        "Năm 2026, công trình trọng điểm này tiến sát mốc hoàn thiện với công suất thiết kế "
        "lên tới 100 triệu lượt hành khách mỗi năm. Nhiều hạng mục nhà ga, đường băng và hệ thống "
        "giao thông kết nối đang được đẩy nhanh tiến độ ngày đêm. Giới chuyên gia nhận định khi "
        "đi vào vận hành, công trình sẽ giảm tải mạnh cho sân bay Tân Sơn Nhất, đồng thời mở ra "
        "động lực tăng trưởng mới cho kinh tế khu vực phía Nam. Hàng nghìn kỹ sư và công nhân vẫn "
        "bám công trường liên tục để giữ đúng cam kết tiến độ. Bạn chờ đợi thay đổi nào nhất khi "
        "sân bay mới chính thức cất cánh?"
        if with_script
        else ""
    )
    return {
        "schema_version": 1,
        "source_type": "tiktok",
        "story_type": "explainer",
        "title_tiktok": "Sân bay Long Thành lột xác sau gần 30 năm",
        "main_idea": "Tiến độ sân bay Long Thành qua gần 30 năm quy hoạch và xây dựng.",
        "main_angle": "Liệt kê mốc thời gian xây dựng sân bay",
        "audience_payoff": "Biết tiến độ sân bay Long Thành",
        "hook_variants": [
            {"text": "Gần 30 năm, sân bay Long Thành tiến sát ngày khai thác.", "hook_type": "result", "promise": "xem tiến độ", "score": 7},
            {"text": "Vì sao dự án 5.000 hecta mất gần 30 năm mới thành hình?", "hook_type": "conflict", "promise": "xem lý do", "score": 7},
            {"text": "Người bay từ phía Nam sắp thoát cảnh quá tải nhờ Long Thành.", "hook_type": "impact", "promise": "xem lợi ích", "score": 7},
        ],
        "selected_hook": "Gần 30 năm, sân bay Long Thành tiến sát ngày khai thác.",
        "selected_hook_reason": "Ngắn gọn",
        "hook": "Gần 30 năm, sân bay Long Thành tiến sát ngày khai thác.",
        "script_voice": script,
        "should_make_video": True,
        "topic_fit": True,
        "have_frame": True,
        "detected_competitor_frame_end_sec": 6.4,
        "tone": "Tích cực",
        "music_mood": "positive_upbeat",
        "music_energy": 2,
        "is_sensitive": False,
        "beats": [
            {"beat_number": 1, "role": "hook", "voice_over": "Gần 30 năm, sân bay Long Thành tiến sát ngày khai thác.", "visual_query": "toàn cảnh sân bay Long Thành"},
            {"beat_number": 2, "role": "context", "voice_over": "context", "visual_query": "nhà ga sân bay Long Thành"},
            {"beat_number": 3, "role": "development", "voice_over": "dev", "visual_query": "đường băng đang thi công"},
            {"beat_number": 4, "role": "evidence", "voice_over": "ev", "visual_query": "công nhân trên công trường"},
            {"beat_number": 5, "role": "turn", "voice_over": "turn", "visual_query": "mô hình nhà ga hoa sen"},
            {"beat_number": 6, "role": "payoff", "voice_over": "payoff", "visual_query": "máy bay chuẩn bị cất cánh"},
        ],
    }


class TestEditorialWriter(unittest.TestCase):
    def test_invented_number_detector(self):
        fact = "Dự án rộng 5.000 hecta, công suất 100 triệu khách mỗi năm sau gần 30 năm quy hoạch."
        self.assertEqual(_has_invented_numbers("Công trình 5.000 hecta đón 100 triệu khách sau 30 năm.", fact), [])
        self.assertEqual(_has_invented_numbers("Tổng vốn tăng vọt lên 999 tỷ đô la.", fact), ["999"])

    def test_full_script_polish_upgrades_and_preserves_technical_fields(self):
        draft = _sample_stage1_draft(with_script=True)
        polished_script = (
            "Đại công trường rộng 5.000 hecta tại Đồng Nai đang chạy nước rút từng giờ để giải cơn khát quá tải "
            "cho bầu trời phía Nam. Ít ai nhớ công trình này từng nằm trên giấy gần 30 năm trước khi khởi công "
            "giữa dịch bệnh đầy biến động. Từ vùng đất trống ban đầu, nhà ga trung tâm và hệ thống đường băng "
            "hiện đại giờ đã lộ rõ trên thực địa. Hàng nghìn kỹ sư cùng công nhân vẫn chia ca xuyên ngày đêm "
            "để giữ chặt mốc hoàn thiện đã cam kết. Khi vận hành, sân bay mới phục vụ tới 100 triệu lượt khách "
            "mỗi năm, chia lửa trực tiếp cho Tân Sơn Nhất vốn căng cứng suốt thời gian dài. Siêu dự án này sẽ "
            "mở ra cực tăng trưởng mới cho cả vùng kinh tế phía Nam. Bạn kỳ vọng thay đổi nào rõ nhất?"
        )

        def fake_gemini(_prompt: str):
            return (
                {
                    "title_tiktok": "Siêu sân bay 5.000 hecta sắp giải cứu bầu trời phía Nam",
                    "main_angle": "Từ gần 30 năm chờ đợi tới bước ngoặt giải tỏa quá tải Tân Sơn Nhất",
                    "audience_payoff": "Thấy rõ diện mạo thực tế và tác động trực tiếp đến hành khách phía Nam",
                    "hook_variants": [
                        {"text": "Siêu sân bay 5.000 hecta sắp giải tỏa cảnh quá tải Tân Sơn Nhất!", "hook_type": "result", "promise": "tiến độ thực tế", "score": 9},
                        {"text": "Mất gần 30 năm chờ đợi, sân bay Long Thành giờ đã đổi khác ra sao?", "hook_type": "conflict", "promise": "bước ngoặt công trường", "score": 8},
                        {"text": "Hành khách phía Nam sắp đón siêu sân bay công suất 100 triệu lượt mỗi năm.", "hook_type": "impact", "promise": "lợi ích đi lại", "score": 8},
                    ],
                    "selected_hook": "Siêu sân bay 5.000 hecta sắp giải tỏa cảnh quá tải Tân Sơn Nhất!",
                    "selected_hook_reason": "Đánh thẳng vào quy mô 5.000 hecta và nỗi đau quá tải quen thuộc",
                    "script_voice": polished_script,
                },
                "gemini-3-flash-preview",
            )

        out, meta = polish_editorial_content(
            draft,
            channel_id="Adsupnews",
            source_type="tiktok",
            caption="Sân bay Long Thành 5.000 hecta, công suất 100 triệu khách",
            whisper_transcript="Quy hoạch từ 1997 gần 30 năm, diện tích 5.000 hecta tại Đồng Nai, công suất 100 triệu khách giúp giảm tải Tân Sơn Nhất.",
            gemini_fn=fake_gemini,
        )
        self.assertTrue(meta["applied"], msg=meta)
        self.assertEqual(out["hook"], "Siêu sân bay 5.000 hecta sắp giải tỏa cảnh quá tải Tân Sơn Nhất!")
        self.assertEqual(out["beats"][0]["voice_over"], out["hook"])
        # Technical fields untouched
        self.assertTrue(out["have_frame"])
        self.assertEqual(out["detected_competitor_frame_end_sec"], 6.4)
        self.assertEqual(out["music_mood"], "positive_upbeat")
        # Fixed timeline listing error from stage 1!
        self.assertLess(meta["after_errors"], meta["before_errors"])

    def test_blocks_hallucinated_numbers_and_falls_back_cleanly(self):
        draft = _sample_stage1_draft(with_script=True)

        def hallucinating_gemini(_prompt: str):
            return (
                {
                    "title_tiktok": "Siêu sân bay 999 tỷ đô sắp khai thác",
                    "main_angle": "Góc mới",
                    "audience_payoff": "Biết thêm",
                    "hook_variants": draft["hook_variants"],
                    "selected_hook": "Siêu dự án trị giá 999 tỷ đô la sắp mở cửa đón khách!",
                    "selected_hook_reason": "Sốc",
                    "script_voice": draft["script_voice"].replace("100 triệu", "999 tỷ"),
                },
                "gemini-3-flash-preview",
            )

        out, meta = polish_editorial_content(
            draft,
            channel_id="Adsupnews",
            source_type="tiktok",
            caption="Sân bay Long Thành 5.000 hecta",
            gemini_fn=hallucinating_gemini,
        )
        self.assertFalse(meta["applied"])
        self.assertIn("invented_numbers_blocked", meta["reason"])
        self.assertEqual(out["hook"], draft["hook"])

    def test_hook_only_mode_preserves_empty_script(self):
        draft = _sample_stage1_draft(with_script=False)

        def fake_hook_gemini(_prompt: str):
            return (
                {
                    "title_tiktok": "Siêu sân bay 5.000 hecta sắp giải tỏa Tân Sơn Nhất",
                    "main_angle": "Quy mô 5.000 hecta",
                    "audience_payoff": "Nhìn tận mắt công trường",
                    "hook_variants": [
                        {"text": "Siêu sân bay 5.000 hecta sắp giải tỏa cảnh quá tải Tân Sơn Nhất!", "hook_type": "result", "promise": "xem diện mạo", "score": 9},
                        {"text": "Mất gần 30 năm chờ đợi, công trường Long Thành giờ ra sao?", "hook_type": "conflict", "promise": "xem tiến độ", "score": 8},
                        {"text": "Hành khách phía Nam sắp đón sân bay công suất 100 triệu lượt mỗi năm.", "hook_type": "impact", "promise": "lợi ích", "score": 8},
                    ],
                    "selected_hook": "Siêu sân bay 5.000 hecta sắp giải tỏa cảnh quá tải Tân Sơn Nhất!",
                    "selected_hook_reason": "Trực diện",
                },
                "gemini-3-flash-preview",
            )

        out, meta = polish_editorial_content(
            draft,
            channel_id="Adsupnews",
            source_type="facebook",
            edit_mode="hook_then_original",
            caption="Sân bay Long Thành 5.000 hecta, công suất 100 triệu khách sau gần 30 năm",
            gemini_fn=fake_hook_gemini,
        )
        self.assertTrue(meta["applied"], msg=meta)
        self.assertEqual(out["script_voice"], "")
        self.assertEqual(out["hook"], "Siêu sân bay 5.000 hecta sắp giải tỏa cảnh quá tải Tân Sơn Nhất!")
        self.assertIn("editorial_rubric", out)

    def test_editorial_rubric_7_criteria_and_structural_tags(self):
        strong = _sample_stage1_draft(with_script=True)
        strong["hook"] = "Siêu sân bay 5.000 hecta sắp giải tỏa cảnh quá tải Tân Sơn Nhất!"
        strong["selected_hook"] = strong["hook"]
        strong["main_angle"] = "Từ gần 30 năm chờ đợi tới bước ngoặt giải tỏa quá tải hàng không"
        strong["audience_payoff"] = "Hành khách biết rõ tiến độ và tác động di chuyển trực tiếp"
        strong["script_voice"] = (
            "Đại công trường rộng 5.000 hecta tại Đồng Nai đang chạy nước rút từng giờ để giải cơn khát quá tải "
            "cho bầu trời phía Nam. Ít ai nhớ công trình này từng nằm trên giấy gần 30 năm trước khi khởi công "
            "giữa dịch bệnh đầy biến động. Từ vùng đất trống ban đầu, nhà ga trung tâm và hệ thống đường băng "
            "hiện đại giờ đã lộ rõ trên thực địa. Hàng nghìn kỹ sư cùng công nhân vẫn chia ca xuyên ngày đêm "
            "để giữ chặt mốc hoàn thiện đã cam kết. Khi vận hành, sân bay mới phục vụ tới 100 triệu lượt khách "
            "mỗi năm, chia lửa trực tiếp cho Tân Sơn Nhất vốn căng cứng suốt thời gian dài. Chi phí và thời gian "
            "di chuyển của hành khách cả vùng kinh tế phía Nam sẽ thay đổi rõ rệt ngay giai đoạn đầu khai thác."
        )
        fact = "Dự án sân bay Long Thành rộng 5.000 hecta tại Đồng Nai, gần 30 năm quy hoạch, công suất 100 triệu khách."
        rubric_ok = evaluate_editorial_rubric(strong, fact_base=fact, source_text=fact)
        self.assertEqual(
            set(rubric_ok["scores"].keys()),
            {
                "fact_accuracy",
                "angle_sharpness",
                "hook_specificity",
                "narrative_arc",
                "viewer_value",
                "prose_craft",
                "originality",
            },
        )
        self.assertTrue(rubric_ok["passed"], msg=rubric_ok)
        self.assertGreaterEqual(rubric_ok["total_score"], 80)

        weak = {
            "title_tiktok": "Tin mới",
            "main_angle": "",
            "audience_payoff": "",
            "hook_variants": [],
            "hook": "Màn sương mờ bao phủ cảnh vật sáng nay nghe đồn 999 tỷ.",
            "selected_hook": "Màn sương mờ bao phủ cảnh vật sáng nay nghe đồn 999 tỷ.",
            "script_voice": "Video cho thấy cảnh quay. Theo bạn thì sao?",
        }
        rubric_bad = evaluate_editorial_rubric(weak, fact_base=fact, source_text=fact)
        self.assertFalse(rubric_bad["passed"])
        self.assertLess(rubric_bad["total_score"], 55)
        self.assertIn("fact_accuracy", rubric_bad["weak_criteria"])

        tags = extract_content_tags(
            title_tiktok="Giá vàng SJC bất ngờ giảm mạnh nhưng người mua vẫn xếp hàng",
            hook="Giá vàng SJC bất ngờ giảm mạnh nhưng người mua vẫn xếp hàng?",
            script_voice=strong["script_voice"],
            story_type="explainer",
            edit_mode="no_frame_voice",
            have_frame=True,
            duration_sec=52.0,
            source_type="article",
            channel_id="taichinh24444h",
        )
        self.assertEqual(tags["hook_type"], "question")
        self.assertEqual(tags["narrative_structure"], "explainer_breakdown")
        self.assertEqual(tags["visual_type"], "article_ai_broll")
        self.assertEqual(tags["pacing_style"], "news_bulletin_standard")
        self.assertEqual(tags["topic_cluster"], "finance_economy")
        self.assertEqual(tags["source_type"], "article")


if __name__ == "__main__":
    unittest.main()
