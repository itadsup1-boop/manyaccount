"""Regression tests for B04: Concrete script value, anti-vague-filler gates, and crash fixes."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from apps.creator_facebook.facebook_pipeline.hook_mode import prepare_hook_content
from shared.core.editorial.content_validator import (
    detect_vague_filler_phrases,
    has_concrete_anchor,
    validate_content,
)
from shared.core.editorial.editorial_writer import evaluate_editorial_rubric


def _base_valid_script() -> dict:
    return {
        "schema_version": 1,
        "source_type": "facebook",
        "story_type": "human_story",
        "title_tiktok": "Mây vàng phủ kín đỉnh núi lúc hoàng hôn tại thành phố Lai Châu",
        "main_idea": "Khoảnh khắc mây núi hòa quyện ánh nắng cuối ngày tại thành phố Lai Châu.",
        "main_angle": "Ghi nhận hiện tượng mây vàng bao phủ đỉnh núi hiếm gặp ngay giữa thành phố Lai Châu",
        "audience_payoff": "Biết rõ cảnh tượng mây phủ đỉnh núi lúc hoàng hôn diễn ra ngay tại thành phố Lai Châu",
        "hook_variants": [
            {
                "text": "Mây vàng phủ kín đỉnh núi lúc hoàng hôn ngay giữa thành phố Lai Châu.",
                "hook_type": "result",
                "promise": "nhìn rõ biển mây vàng trên đỉnh núi Lai Châu",
            },
            {
                "text": "Không phải vùng biển xa xôi, cảnh mây phủ đỉnh núi này ở ngay Lai Châu.",
                "hook_type": "conflict",
                "promise": "xác nhận địa điểm thật tại thành phố Lai Châu",
            },
            {
                "text": "Ai ghé thành phố Lai Châu buổi chiều muộn mới thấy trọn biển mây vàng này.",
                "hook_type": "impact",
                "promise": "gợi ý thời điểm ngắm mây núi cuối ngày ở Lai Châu",
            },
        ],
        "selected_hook": "Mây vàng phủ kín đỉnh núi lúc hoàng hôn ngay giữa thành phố Lai Châu.",
        "selected_hook_reason": "Nêu thẳng cảnh tượng mây vàng phủ đỉnh núi và địa danh Lai Châu ngay 2 giây đầu",
        "hook": "Mây vàng phủ kín đỉnh núi lúc hoàng hôn ngay giữa thành phố Lai Châu.",
        "script_voice": (
            "Chỉ trong vài chục giây chiều muộn, cả dãy núi phía sau quảng trường thành phố Lai Châu "
            "được bao phủ bởi lớp mây vàng rực dưới ánh nắng cuối ngày. Góc quay từ tuyến đường trung tâm "
            "cho thấy từng dải mây dày tràn sát sườn núi, tạo cảm giác đất trời như hòa làm một ngay trước "
            "mắt người đi đường. Nhiều người dân đang di chuyển bên dưới phải chậm lại để ghi hình khoảnh khắc "
            "thời tiết chuyển màu hiếm gặp này. Nhờ địa hình lòng chảo nằm sát dãy Hoàng Liên Sơn, Lai Châu "
            "thường xuất hiện những tầng mây thấp ôm trọn triền núi vào thời điểm giao mùa khi nền nhiệt giảm "
            "nhanh lúc chiều tà. Từ một góc phố rất đỗi quen thuộc, thiên nhiên Tây Bắc vẫn đủ sức khiến người "
            "xem dừng lại trọn vẹn mà không cần bất kỳ kỹ xảo nào. Bạn đã từng bắt gặp khung cảnh mây phủ đỉnh "
            "núi ở Lai Châu hay tỉnh Tây Bắc nào đẹp như vậy chưa?"
        ),
        "tone": "Tích cực",
        "music_mood": "positive_upbeat",
        "music_energy": 2,
        "is_sensitive": False,
        "beats": [
            {"beat_number": 1, "role": "hook", "voice_over": "Mây vàng phủ kín đỉnh núi lúc hoàng hôn ngay giữa thành phố Lai Châu.", "visual_query": "đỉnh núi phủ mây vàng thành phố Lai Châu"},
            {"beat_number": 2, "role": "context", "voice_over": "Ánh nắng cuối ngày nhuộm vàng dãy núi phía sau quảng trường.", "visual_query": "quảng trường thành phố Lai Châu hoàng hôn"},
            {"beat_number": 3, "role": "development", "voice_over": "Địa hình sát dãy Hoàng Liên Sơn tạo lớp mây thấp ôm sườn núi.", "visual_query": "dãy núi Hoàng Liên Sơn mây phủ"},
            {"beat_number": 4, "role": "payoff", "voice_over": "Khung cảnh tự nhiên hiếm gặp ngay từ góc phố quen thuộc.", "visual_query": "người dân Lai Châu ngắm mây trên đường phố"},
        ],
    }


class TestB04ScriptValueAndAntiFiller(unittest.TestCase):
    def test_vague_meaningless_hook_and_script_are_blocked(self) -> None:
        vague_hook = "KHOẢNH KHẮC ĐÁNG CHÚ Ý ĐANG GÂY XÔN XAO MẠNG XÃ HỘI"
        vague_script = (
            "Đoạn clip ghi lại diễn biến bất ngờ thu hút hàng trăm nghìn lượt xem. "
            "Nhiều người bày tỏ sự quan tâm trước tình huống thực tế trên đường phố. "
        ) * 6

        self.assertTrue(detect_vague_filler_phrases(vague_hook))
        self.assertFalse(has_concrete_anchor(vague_hook))

        bad = _base_valid_script()
        bad["selected_hook"] = vague_hook
        bad["hook"] = vague_hook
        bad["hook_variants"][0]["text"] = vague_hook
        bad["script_voice"] = vague_script

        report = validate_content(bad, source_type="facebook")
        err_codes = {e.code for e in report.errors}
        self.assertFalse(report.passed)
        self.assertIn("HOOK_VAGUE_CLICKBAIT", err_codes)
        self.assertIn("SCRIPT_VAGUE_FILLER", err_codes)

        # Hook-only mode (Facebook/VneGo) must also reject purely vague clickbait hooks
        hook_prepared = prepare_hook_content(
            {"hook": vague_hook, "title_tiktok": vague_hook},
            caption="",
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=1181873524569248",
        )
        self.assertFalse(hook_prepared.report.passed)
        self.assertIn("HOOK_VAGUE_CLICKBAIT", {e.code for e in hook_prepared.report.errors})

        # Editorial rubric penalizes vague filler heavily
        rubric = evaluate_editorial_rubric(bad, fact_base="Thành phố Lai Châu có mây vàng phủ đỉnh núi.")
        self.assertFalse(rubric["passed"])

    def test_concrete_lai_chau_script_passes_validator_and_hook_mode(self) -> None:
        good = _base_valid_script()
        report = validate_content(good, source_type="facebook")
        err_codes = {e.code for e in report.errors}
        self.assertNotIn("HOOK_VAGUE_CLICKBAIT", err_codes)
        self.assertNotIn("SCRIPT_VAGUE_FILLER", err_codes)
        self.assertTrue(report.passed, msg=[e.to_dict() for e in report.errors])

        hook_prepared = prepare_hook_content(
            {"hook": "Mây vàng phủ kín đỉnh núi lúc hoàng hôn tại thành phố Lai Châu"},
            caption="",
            channel_id="Adsupnews",
            source_url="https://facebook.com/watch/?v=1181873524569248",
        )
        self.assertTrue(hook_prepared.report.passed, msg=hook_prepared.report.to_dict())

    def test_bureaucratic_script_opener_no_longer_crashes_with_keyerror(self) -> None:
        item = _base_valid_script()
        item["script_voice"] = "Vụ việc xảy ra tại thành phố Lai Châu chiều hôm qua. " + item["script_voice"]
        report = validate_content(item, source_type="facebook")
        warn_codes = {w.code for w in report.warnings}
        self.assertIn("SCRIPT_BUREAUCRATIC_OPENER", warn_codes)
        self.assertIn("clarity", report.score_breakdown)


if __name__ == "__main__":
    unittest.main()
