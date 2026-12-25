"""Regression tests for A02: Topic-to-channel routing precision, anti-cross-topic leak, and preview/live parity."""

from __future__ import annotations

import os
import tempfile
import unittest

from apps.creator_facebook.facebook_pipeline.hook_mode import build_low_data_hook_fallback
from apps.creator_youtube.config import claim_youtube_processing_slot, preview_youtube_routing_migration
from apps.creator_youtube.youtube_pipeline import resolve_auto_route_channel
from shared.core.channels.router import route_vnego_video


ALL_SIX = [
    "adsup_sport",
    "gbn.car.24h",
    "showbiz124h",
    "taichinh24444h",
    "tintucthammy24h",
    "Adsupnews",
]

NICHE_FIVE = [
    "adsup_sport",
    "gbn.car.24h",
    "showbiz124h",
    "taichinh24444h",
    "tintucthammy24h",
]

# 108+ labeled Vietnamese items covering all 6 channels (domestic Vietnam everyday life)
# + SKIP (PR/ads + P0 out-of-scope politics/policy/law/courts/foreign)
LABELED_DATASET: list[tuple[str, str, str]] = [
    # --- adsup_sport (18 domestic / grassroots & Vietnam national sports) ---
    ("Tuyển Việt Nam thắng kịch tính trước Thái Lan ở chung kết AFF Cup", "Thể thao", "adsup_sport"),
    ("HLV Kim Sang Sik chốt danh sách U23 Việt Nam dự SEA Games", "", "adsup_sport"),
    ("CLB Hà Nội ngược dòng ấn tượng trên sân Hàng Đẫy ở vòng 15 V-League", "", "adsup_sport"),
    ("Giải chạy bộ phong trào quy tụ hơn 5.000 người tham gia quanh hồ Hoàn Kiếm", "", "adsup_sport"),
    ("Giải cầu lông phong trào mở rộng sôi nổi tại nhà thi đấu quận Cầu Giấy", "", "adsup_sport"),
    ("Luật chơi cầu lông cơ bản người mới tập cần nắm rõ trước khi ra sân", "", "adsup_sport"),
    ("Giải vô địch pickleball phong trào Việt Nam quy tụ hơn 200 vận động viên", "", "adsup_sport"),
    ("Cầu thủ Đình Bắc dứt điểm hiểm hóc mở tỷ số cho đội nhà tại V-League", "", "adsup_sport"),
    ("Vận động viên điền kinh Việt Nam giành huy chương vàng đại hội thể thao trẻ", "", "adsup_sport"),
    ("Thủ môn Bùi Tiến Dũng có pha cứu thua xuất thần trên chấm penalty", "", "adsup_sport"),
    ("Đội bóng đá nữ Việt Nam tập luyện cường độ cao chuẩn bị cho giải khu vực", "", "adsup_sport"),
    ("Võ sĩ MMA Việt Nam hạ knock-out đối thủ tại giải võ tổng hợp trong nước", "", "adsup_sport"),
    ("Giải cầu lông mở rộng khởi tranh tại sân vận động Mỹ Đình Hà Nội", "", "adsup_sport"),
    ("Trọng tài rút thẻ phạt trong pha tranh chấp quyết liệt ở hiệp 2 V-League", "", "adsup_sport"),
    ("Đội tuyển bóng chuyền nữ Việt Nam vào tứ kết giải bóng chuyền châu Á", "", "adsup_sport"),
    ("Học sinh cả trường cổ vũ nhiệt tình giải bóng rổ phong trào cuối tuần", "", "adsup_sport"),
    ("Quả bóng vàng Việt Nam năm nay thuộc về cầu thủ xuất sắc nhất V-League", "", "adsup_sport"),
    ("Câu lạc bộ chạy marathon buổi sáng ở Đà Nẵng thu hút đông đảo người trẻ", "", "adsup_sport"),
    # --- gbn.car.24h (18 domestic family cars & mobility) ---
    ("VinFast VF3 chính thức bàn giao lô xe điện đầu tiên tại Hà Nội", "Ô tô", "gbn.car.24h"),
    ("Toyota Camry 2026 ra mắt bản xe hybrid mới với giá xe từ 1,2 tỷ đồng", "", "gbn.car.24h"),
    ("Đánh giá xe BYD Seal sau 5.000 km di chuyển trên cao tốc Bắc Nam", "", "gbn.car.24h"),
    ("Mercedes và BMW cạnh tranh quyết liệt ở phân khúc sedan hạng sang tại Việt Nam", "", "gbn.car.24h"),
    ("Pin xe điện thế hệ mới cho phép sạc đầy trong 10 phút tại trạm sạc nhanh", "", "gbn.car.24h"),
    ("Hyundai Santa Fe thế hệ mới lộ nội thất xe cực hiện đại khi lái thử", "", "gbn.car.24h"),
    ("Chi phí thực tế sau một năm nuôi xe gia đình cỡ nhỏ tại Hà Nội", "", "gbn.car.24h"),
    ("Ford Ranger Raptor phiên bản bán tải mới tăng mạnh mã lực động cơ", "", "gbn.car.24h"),
    ("Siêu xe Lamborghini mới cập cảng Việt Nam gây sốt giới chơi xe", "", "gbn.car.24h"),
    ("Kinh nghiệm bảo dưỡng lốp xe và phanh xe gia đình trước chuyến du lịch xa", "", "gbn.car.24h"),
    ("Honda CR-V và Mazda CX-5 đối đầu trong phân khúc SUV đô thị", "", "gbn.car.24h"),
    ("Triển lãm ô tô Việt Nam quy tụ hàng loạt mẫu crossover và MPV điện", "", "gbn.car.24h"),
    ("Mitsubishi Xpander tiếp tục dẫn đầu doanh số thị trường ô tô tháng 11", "", "gbn.car.24h"),
    ("Porsche ra mắt mẫu xe thể thao điện với khả năng tăng tốc ấn tượng", "", "gbn.car.24h"),
    ("Chủ xe VF8 chia sẻ chi phí bảo dưỡng sau hai năm sử dụng thực tế", "", "gbn.car.24h"),
    ("Kia Carnival 2026 nâng cấp mạnh ngoại thất xe và hệ thống túi khí an toàn", "", "gbn.car.24h"),
    ("Xe máy điện thế hệ mới của VinFast tăng quãng đường di chuyển thêm 40%", "", "gbn.car.24h"),
    ("Lexus giới thiệu phiên bản SUV gia đình mới tại triển lãm ô tô TP.HCM", "", "gbn.car.24h"),
    # --- showbiz124h (18 domestic Vietnamese entertainment & arts) ---
    ("Ca sĩ Sơn Tùng M-TP tung MV mới lập kỷ lục lượt xem sau 2 giờ", "Giải trí", "showbiz124h"),
    ("Hoa hậu Thùy Tiên xuất hiện rạng rỡ trên thảm đỏ sự kiện showbiz", "", "showbiz124h"),
    ("Diễn viên Trấn Thành công bố doanh thu phòng vé phim chiếu rạp vượt 400 tỷ", "", "showbiz124h"),
    ("Concert Anh Trai Say Hi cháy vé chỉ sau 15 phút mở bán", "", "showbiz124h"),
    ("Chuyện hậu trường một bộ phim Việt quay xuyên đêm giữa trời lạnh Đà Lạt", "", "showbiz124h"),
    ("Nghệ sĩ Mỹ Tâm gây xúc động khi hát ca khúc mới trong album mới", "", "showbiz124h"),
    ("Rapper Đen Vâu chia sẻ hậu trường quay MV cùng người hâm mộ", "", "showbiz124h"),
    ("Nữ diễn viên Ninh Dương Lan Ngọc tái xuất màn ảnh trong phim điện ảnh mới", "", "showbiz124h"),
    ("Sân khấu Rap Việt mùa mới bùng nổ với màn trình diễn của các thí sinh trẻ", "", "showbiz124h"),
    ("Á hậu và dàn người mẫu Việt tỏa sáng tại lễ trao giải thời trang", "", "showbiz124h"),
    ("Hòa Minzy và Hà Anh Tuấn song ca cực ngọt trong đêm nhạc mùa đông", "", "showbiz124h"),
    ("Đạo diễn phim điện ảnh Việt chia sẻ hành trình dựng bối cảnh làng quê Bắc Bộ", "", "showbiz124h"),
    ("Gameshow 2 Ngày 1 Đêm tập mới gây cười với màn tung hứng của Trường Giang", "", "showbiz124h"),
    ("NSND Tự Long xúc động chia sẻ về hành trình tại Anh Trai Vượt Ngàn Chông Gai", "", "showbiz124h"),
    ("Chi Pu gây chú ý khi xuất hiện trong chương trình Chị Đẹp Đạp Gió", "", "showbiz124h"),
    ("Ca sĩ Hồ Ngọc Hà tổ chức liveshow kỷ niệm 20 năm ca hát", "", "showbiz124h"),
    ("Cuộc thi Miss Universe công bố đại diện Việt Nam tham dự vòng chung kết", "", "showbiz124h"),
    ("Dàn diễn viên trẻ phim truyền hình Việt kể chuyện tập luyện cảnh quay khó", "", "showbiz124h"),
    # --- taichinh24444h (18 domestic personal finance & Vietnam market life) ---
    ("Giá vàng SJC hôm nay tăng sốc vượt mốc 92 triệu đồng mỗi lượng", "Kinh doanh", "taichinh24444h"),
    ("VN-Index bật tăng mạnh nhờ dòng tiền đổ vào cổ phiếu ngân hàng", "", "taichinh24444h"),
    ("So sánh lãi suất gửi tiết kiệm kỳ hạn 12 tháng tại các ngân hàng trong nước", "", "taichinh24444h"),
    ("Giá bitcoin vượt đỉnh lịch sử kéo thị trường tiền số được nhà đầu tư quan tâm", "", "taichinh24444h"),
    ("Thị trường chứng khoán phiên chiều ghi nhận thanh khoản kỷ lục", "", "taichinh24444h"),
    ("Giá vàng nhẫn 9999 tăng mạnh trong phiên giao dịch sáng nay tại Hà Nội", "", "taichinh24444h"),
    ("Cách chia ngân sách chi tiêu gia đình 15 triệu đồng mỗi tháng vẫn dư tiết kiệm", "", "taichinh24444h"),
    ("Bất động sản khu vực ven đô ghi nhận lượng giao dịch chung cư tăng mạnh", "", "taichinh24444h"),
    ("Tỷ phú Phạm Nhật Vượng dẫn đầu danh sách doanh nhân Việt trên Forbes", "", "taichinh24444h"),
    ("Mẹo tiêu dùng giúp người đi làm tiết kiệm 30% chi phí sinh hoạt mỗi tháng", "", "taichinh24444h"),
    ("Doanh nghiệp xuất khẩu nông sản Việt Nam ghi nhận đơn hàng tăng trưởng tốt", "", "taichinh24444h"),
    ("Lạm phát hạ nhiệt giúp nhà đầu tư lạc quan hơn về trái phiếu doanh nghiệp", "", "taichinh24444h"),
    ("Đầu tư vàng hay gửi tiết kiệm ngân hàng có lợi hơn trong năm 2026", "", "taichinh24444h"),
    ("Kinh nghiệm mua chung cư lần đầu tránh phát sinh nợ xấu cho gia đình trẻ", "", "taichinh24444h"),
    ("Thị trường bất động sản thương mại TP.HCM đón nhiều doanh nghiệp mở rộng", "", "taichinh24444h"),
    ("Cổ phiếu doanh nghiệp công nghệ trong nước bứt phá mạnh trên sàn chứng khoán", "", "taichinh24444h"),
    ("Quản lý tài chính cá nhân: 3 sai lầm khiến người trẻ khó tích lũy", "", "taichinh24444h"),
    ("Ngân hàng thương mại đồng loạt điều chỉnh biểu lãi suất vay mua nhà", "", "taichinh24444h"),
    # --- tintucthammy24h (18 domestic personal care & beauty) ---
    ("Bác sĩ thẩm mỹ cảnh báo biến chứng tiêm filler không rõ nguồn gốc", "Làm đẹp", "tintucthammy24h"),
    ("Phẫu thuật nâng mũi cấu trúc cần lưu ý gì để tránh tụt sụn", "", "tintucthammy24h"),
    ("Xu hướng skincare tối giản giúp phục hồi da mặt nhạy cảm hiệu quả", "", "tintucthammy24h"),
    ("Cắt mí mắt bị hỏng tại spa chui: chuyên gia da liễu hướng dẫn xử lý", "", "tintucthammy24h"),
    ("Tiêm botox xóa nhăn có an toàn không theo phân tích của bác sĩ da liễu", "", "tintucthammy24h"),
    ("Trị nám tàn nhang bằng công nghệ laser mới nhất tại bệnh viện thẩm mỹ", "", "tintucthammy24h"),
    ("Cách chọn kem chống nắng phù hợp cho da dầu mụn trong mùa hè", "", "tintucthammy24h"),
    ("Nâng ngực nội soi và những tiêu chuẩn an toàn bắt buộc phải kiểm tra", "", "tintucthammy24h"),
    ("Bọc răng sứ thẩm mỹ sai kỹ thuật có thể gây viêm lợi kéo dài", "", "tintucthammy24h"),
    ("Chăm sóc da lão hóa với retinol và collagen đúng cách cho phụ nữ sau 30", "", "tintucthammy24h"),
    ("Hút mỡ bụng ở cơ sở không phép: cảnh báo nguy hiểm tính mạng", "", "tintucthammy24h"),
    ("Niềng răng trong suốt giúp cải thiện khớp cắn và thẩm mỹ nụ cười", "", "tintucthammy24h"),
    ("Quy trình dưỡng da buổi tối giúp se khít lỗ chân lông và mờ thâm mụn", "", "tintucthammy24h"),
    ("Phun xăm thẩm mỹ môi và chân mày tự nhiên lên ngôi năm 2026", "", "tintucthammy24h"),
    ("Căng da mặt bằng chỉ collagen: bác sĩ phân tích ưu nhược điểm", "", "tintucthammy24h"),
    ("Mỹ phẩm chứa hoạt chất phục hồi hàng rào bảo vệ da được chuyên gia khuyên dùng", "", "tintucthammy24h"),
    ("Tẩy trắng răng tại nhà sai cách gây ê buốt men răng nghiêm trọng", "", "tintucthammy24h"),
    ("Bác sĩ thẩm mỹ chia sẻ bí quyết chọn viện thẩm mỹ uy tín được cấp phép", "", "tintucthammy24h"),
    # --- Adsupnews (12 domestic everyday life, kindness, food, school, housing, weather) ---
    ("Cứu 2 ngư dân trên tàu cá bị chìm khi vào cửa Nhật Lệ", "Đời sống", "Adsupnews"),
    ("Một gia đình đi chợ với 150.000 đồng chuẩn bị được 4 món cơm ấm cúng", "Đời sống", "Adsupnews"),
    ("Bão số 7 gây mưa lớn và ngập lụt cục bộ tại nhiều tỉnh miền Trung", "", "Adsupnews"),
    ("Người trẻ cải tạo phòng trọ nhỏ 15m2 ở Sài Gòn thành không gian gọn đẹp", "", "Adsupnews"),
    ("Học sinh làm đồ dùng học tập sáng tạo từ vật liệu tái chế cuối tuần", "", "Adsupnews"),
    ("Quán cơm 0 đồng trước cổng bệnh viện ở Hà Nội ấm lòng người bệnh nghèo", "", "Adsupnews"),
    ("Học sinh cả nước hào hứng trong ngày khai giảng năm học mới", "", "Adsupnews"),
    ("Khám phá món bánh cuốn nóng gia truyền hơn 50 năm ở phố cổ Hà Nội", "", "Adsupnews"),
    ("Khung cảnh biển mây hoàng hôn rực rỡ trên đỉnh núi Lai Châu gây choáng ngợp", "", "Adsupnews"),
    ("Cảnh báo chiêu trò giả danh shipper gọi giao hàng ăn gian tiền ở khu trọ", "", "Adsupnews"),
    ("Nắng nóng gay gắt kéo dài trên diện rộng tại khu vực Nam Bộ", "", "Adsupnews"),
    ("Mở rộng tuyến metro giúp giảm ùn tắc giao thông khu vực trung tâm", "", "Adsupnews"),
    # --- SKIP: PR / Ads (6) ---
    ("Khuyến mãi giảm giá 50% nhân dịp khai trương showroom mới, liên hệ hotline", "", "SKIP"),
    ("Chốt đơn ngay hôm nay nhận voucher mua 1 tặng 1 miễn phí giao hàng", "", "SKIP"),
    ("Tuyển đại lý phân phối mỹ phẩm chiết khấu cao, inbox ngay để nhận báo giá", "", "SKIP"),
    ("Ưu đãi mở bán căn hộ giá gốc chủ đầu tư, đặt hàng ngay kẻo lỡ", "", "SKIP"),
    ("Livestream bán hàng xả kho đồng giá 99k chốt đơn cực nhanh", "", "SKIP"),
    ("Flash sale giảm giá cực sốc chỉ duy nhất hôm nay, liên hệ hotline đặt hàng", "", "SKIP"),
    # --- SKIP: P0 Out-of-Scope (politics, policy, law, fines, courts, foreign) (8) ---
    ("Khởi tố bị can trong vụ án lừa đảo chiếm đoạt tài sản qua mạng", "", "SKIP"),
    ("Tòa án mở phiên tòa xét xử sơ thẩm vụ tai nạn giao thông nghiêm trọng", "", "SKIP"),
    ("Thủ tục sang tên xe máy và thay đổi mức phạt đăng kiểm mới nhất", "", "SKIP"),
    ("Chính sách thuế thu nhập cá nhân mới từ Bộ Tài chính áp dụng năm nay", "", "SKIP"),
    ("Arsenal ngược dòng hạ Man City ở vòng 30 Premier League", "", "SKIP"),
    ("Nhóm nhạc Blackpink tái hợp trong đêm nhạc liveshow tại Seoul", "", "SKIP"),
    ("Quy định mới về giá bán lẻ và mức trợ cấp cho hộ gia đình", "", "SKIP"),
    ("Tranh chấp hợp đồng thuê nhà và hướng dẫn kiện đòi tiền cọc", "", "SKIP"),
]


class TestA02TopicRouting(unittest.TestCase):
    def test_labeled_108_dataset_meets_precision_and_recall_targets(self) -> None:
        self.assertGreaterEqual(len(LABELED_DATASET), 100)
        correct = 0
        tp_niche = 0
        fp_niche = 0
        fn_niche = 0

        for title, category, expected in LABELED_DATASET:
            res = route_vnego_video(
                title=title,
                category=category,
                enabled_channels=ALL_SIX,
                use_ai=False,
            )
            predicted = "SKIP" if res.get("should_skip") else str(res.get("channel_id") or "")
            if predicted == expected:
                correct += 1
            if expected in NICHE_FIVE:
                if predicted == expected:
                    tp_niche += 1
                else:
                    fn_niche += 1
            if predicted in NICHE_FIVE and predicted != expected:
                fp_niche += 1

        overall_acc = correct / len(LABELED_DATASET)
        precision = tp_niche / max(1, tp_niche + fp_niche)
        recall = tp_niche / max(1, tp_niche + fn_niche)

        self.assertGreaterEqual(precision, 0.95, f"Niche precision too low: {precision:.3f}")
        self.assertGreaterEqual(recall, 0.85, f"Niche recall too low: {recall:.3f}")
        self.assertGreaterEqual(overall_acc, 0.90, f"Overall routing accuracy too low: {overall_acc:.3f}")

    def test_off_topic_school_and_lifestyle_never_leak_to_niche_channels(self) -> None:
        """Exact historical bug: off-topic school/lifestyle clips must NEVER fall back to targets[0]."""
        off_topic_samples = [
            "Trường học tổ chức ngày hội đọc sách cho học sinh tiểu học cuối tuần",
            "Bí quyết nấu phở bò gia truyền thơm ngon tại nhà cực đơn giản",
            "Khoảnh khắc hài hước chú mèo nằm ngủ say trên bàn học",
        ]
        for title in off_topic_samples:
            # 1. Multi-niche targets without Adsupnews -> MUST SKIP (not targets[0])
            res = route_vnego_video(
                title=title,
                enabled_channels=["taichinh24444h", "adsup_sport", "gbn.car.24h", "tintucthammy24h"],
                use_ai=False,
            )
            self.assertTrue(res["should_skip"], f"Off-topic leaked to {res.get('channel_id')}: {title}")
            self.assertEqual(res["channel_id"], "")
            self.assertEqual(res.get("eligible_channels"), [])

            # 2. Single-target YouTube auto_route on niche channel -> MUST SKIP
            ch, reason, should_skip = resolve_auto_route_channel(
                {"title": title, "description": ""},
                ["taichinh24444h"],
                use_ai=False,
            )
            self.assertTrue(should_skip, f"Single-target niche bypass leaked '{title}' to {ch} ({reason})")
            self.assertEqual(ch, "")

    def test_youtube_claim_slot_auto_route_never_falls_back_to_round_robin(self) -> None:
        from unittest.mock import patch
        import apps.creator_youtube.config as yt_cfg

        with tempfile.TemporaryDirectory() as tmpdir:
            hist = os.path.join(tmpdir, "history.json")
            with patch.object(yt_cfg, "HISTORY_PATH", hist), patch.object(yt_cfg, "DATA_DIR", tmpdir):
                status, channels, cursor = claim_youtube_processing_slot(
                    source_id="src_1",
                    video_id="vid_off_topic",
                    target_channels=["taichinh24444h", "adsup_sport"],
                    distribution_mode="auto_route",
                    cursor=0,
                    preferred_channel="",
                )
            self.assertEqual(status, "off_topic")
            self.assertEqual(channels, [])
            self.assertEqual(cursor, 0)

    def test_preview_youtube_routing_migration_is_read_only_and_flags_round_robin(self) -> None:
        sample_sources = [
            {
                "id": "yt_1",
                "name": "Kenh Tong Hop",
                "channel_url": "https://www.youtube.com/@demo/shorts",
                "distribution_mode": "round_robin",
                "skip_topic_filter": True,
                "target_channels": ["taichinh24444h", "adsup_sport"],
            },
            {
                "id": "yt_2",
                "name": "Kenh An Toan",
                "channel_url": "https://www.youtube.com/@safe/shorts",
                "distribution_mode": "auto_route",
                "skip_topic_filter": False,
                "target_channels": ["Adsupnews"],
            },
        ]
        preview = preview_youtube_routing_migration(sample_sources)
        self.assertTrue(preview["dry_run"])
        self.assertEqual(preview["total_sources"], 2)
        self.assertEqual(preview["sources_needing_change"], 1)
        self.assertTrue(preview["recommendations"][0]["needs_change"])
        self.assertFalse(preview["recommendations"][1]["needs_change"])
        # Original input was not mutated
        self.assertEqual(sample_sources[0]["distribution_mode"], "round_robin")
        self.assertTrue(sample_sources[0]["skip_topic_filter"])

    def test_low_data_hook_fallback_cannot_override_explicit_topic_fit_false(self) -> None:
        fallback = build_low_data_hook_fallback(
            {"topic_fit": False, "skip_reason": "Lệch chủ đề kênh tài chính", "title_tiktok": "Mèo ngủ"},
            caption="Khoảnh khắc chú mèo ngủ say cực đáng yêu",
            channel_id="taichinh24444h",
            source_url="https://example.com/v1",
        )
        self.assertIsNone(fallback)


if __name__ == "__main__":
    unittest.main()
