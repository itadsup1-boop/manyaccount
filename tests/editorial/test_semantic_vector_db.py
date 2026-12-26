import os
import tempfile
import unittest

import numpy as np

from shared.core.semantic_vector_db import (
    _evaluate_semantic_pair,
    get_vector_db_stats,
    search_semantic_duplicate,
    upsert_story_vector,
)
from shared.core.story_dedup import check_duplicate_story, record_processed_story


def _unit(vec: list[float]) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32)
    return arr / (float(np.linalg.norm(arr)) + 1e-12)


class TestSemanticVectorDB(unittest.TestCase):
    def test_hybrid_guard_precision_and_recall(self):
        # 1. Rewritten duplicate of Shark Thủy (cos=0.86, shared entity)
        dup, reason = _evaluate_semantic_pair(
            0.86,
            cand_entities={"shark", "thuy", "ha_noi"},
            exist_entities={"shark", "thuy", "egroup"},
            cand_numbers={"28"},
            exist_numbers={"28", "8460"},
            cand_tokens={"hau", "toa", "shark", "thuy"},
            exist_tokens={"xet", "xu", "shark", "thuy"},
        )
        self.assertTrue(dup, msg=reason)

        # 2. Different person in same court domain (Shark Thủy vs Trương Mỹ Lan, cos=0.86) -> MUST NOT match
        dup_diff, _ = _evaluate_semantic_pair(
            0.86,
            cand_entities={"truong", "my", "lan", "scb"},
            exist_entities={"shark", "thuy", "egroup", "ha_noi"},
            cand_numbers={"12"},
            exist_numbers={"28"},
            cand_tokens={"xet", "xu", "truong", "lan", "ngan", "hang"},
            exist_tokens={"xet", "xu", "shark", "thuy", "giao", "duc"},
        )
        self.assertFalse(dup_diff)

        # 3. Same market topic with no conflicting named entities (Giá vàng, cos=0.87) -> duplicate
        dup_gold, _ = _evaluate_semantic_pair(
            0.87,
            cand_entities=set(),
            exist_entities={"sjc"},
            cand_numbers=set(),
            exist_numbers={"13.49"},
            cand_tokens={"gia", "vang", "giam", "manh", "thi", "truong"},
            exist_tokens={"gia", "vang", "lao", "doc", "thi", "truong"},
        )
        self.assertTrue(dup_gold)

        # 4. Different sports events (Bóng rổ vs Pickleball, cos=0.78) -> NOT duplicate
        dup_sport, _ = _evaluate_semantic_pair(
            0.78,
            cand_entities={"tphcm"},
            exist_entities={"tphcm"},
            cand_numbers=set(),
            exist_numbers=set(),
            cand_tokens={"pickleball", "vot", "giay", "san"},
            exist_tokens={"bong", "ro", "chung", "ket", "vo", "dich"},
        )
        self.assertFalse(dup_sport)

        # 5. Hanoi smog vs Hanoi 32°C weather (only generic 'ha noi' + calendar month '12', cos=0.86) -> NOT duplicate
        dup_hanoi_weather, _ = _evaluate_semantic_pair(
            0.86,
            cand_entities={"ha noi"},
            exist_entities={"bac bo", "ha noi", "sang", "trung"},
            cand_numbers={"12"},
            exist_numbers={"12", "20", "26", "32"},
            cand_tokens={"bui", "mu", "khong", "khi", "khau", "trang", "bau", "troi", "trang", "duc"},
            exist_tokens={"nong", "nhiet", "do", "mua", "dong", "buoi", "sang", "chieu", "nang", "troi"},
        )
        self.assertFalse(dup_hanoi_weather)

        # 6. Ben Thanh van fire vs Bac Ninh shop fire (conflicting specific locations, cos=0.89) -> NOT duplicate
        dup_fires, _ = _evaluate_semantic_pair(
            0.89,
            cand_entities={"ben thanh", "tran hung dao", "thanh", "tran"},
            exist_entities={"bac ninh", "bac giang", "le loi", "ninh"},
            cand_numbers={"12", "16"},
            exist_numbers={"10", "11", "2", "20", "29"},
            cand_tokens={"oto", "cho", "chay", "boc", "hoa", "hoan", "thieu", "rui", "ben", "thanh"},
            exist_tokens={"lua", "thieu", "rui", "cua", "hang", "do", "dien", "chay", "boc", "bac", "ninh"},
        )
        self.assertFalse(dup_fires)

        # 7. Different celebrities sharing only Vietnamese surname 'hoang' (Hậu Hoàng vs Hoàng Yến Chibi, cos=0.86) -> NOT duplicate
        dup_celebs, _ = _evaluate_semantic_pair(
            0.86,
            cand_entities={"hau hoang", "hoang"},
            exist_entities={"hoang yen chibi", "hoang", "chibi"},
            cand_numbers=set(),
            exist_numbers=set(),
            cand_tokens={"hau", "hoang", "nhac", "che", "trieu", "view"},
            exist_tokens={"hoang", "yen", "chibi", "giao", "thong", "san", "khau"},
        )
        self.assertFalse(dup_celebs)

        # 8. Two different beauty clips sharing only source hashtag 'theanh28' (cos=0.87) -> MUST NOT match
        dup_hashtag, _ = _evaluate_semantic_pair(
            0.87,
            cand_entities={"theanh28"},
            exist_entities={"theanh28"},
            cand_numbers=set(),
            exist_numbers=set(),
            cand_tokens={"phun", "moi", "quang", "cao", "tham", "my"},
            exist_tokens={"dao", "keo", "phau", "thuat", "rui", "ro"},
        )
        self.assertFalse(dup_hashtag)

        # 9. Two different clips sharing only fragment 'lan' (from 'Thái Lan') at cos=0.91 -> MUST NOT match
        dup_lan_frag, _ = _evaluate_semantic_pair(
            0.91,
            cand_entities={"lan", "thai lan"},
            exist_entities={"lan", "thai lan"},
            cand_numbers=set(),
            exist_numbers=set(),
            cand_tokens={"co", "dong", "vien", "xuc", "pham", "bong", "da"},
            exist_tokens={"youtuber", "phat", "iphone", "mien", "phi", "duong", "pho"},
        )
        self.assertFalse(dup_lan_frag)

    def test_sqlite_vector_db_upsert_search_and_story_dedup_integration(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "semantic.db")
            fp_path = os.path.join(tmpdir, "story_fp.json")

            # Deterministic synthetic 16-d embeddings
            base_shark = _unit([1.0, 0.2, 0.1, 0.0] + [0.0] * 12)
            near_shark = _unit([0.96, 0.32, 0.15, 0.05] + [0.0] * 12)  # cos ~ 0.98
            diff_lan = _unit([0.85, 0.52, 0.05, 0.0] + [0.0] * 12)     # cos ~ 0.91
            diff_sport = _unit([0.0, 0.0, 0.0, 1.0] + [0.0] * 12)      # cos ~ 0.0

            def fake_embed(text: str) -> np.ndarray:
                t = text.lower()
                if "trương mỹ lan" in t:
                    return diff_lan
                if "pickleball" in t:
                    return diff_sport
                if "diện mạo" in t:
                    return near_shark
                return base_shark

            ok = upsert_story_vector(
                title="Khung cảnh TAND Hà Nội xử Shark Thủy",
                body="Hơn 10.000 bị hại theo dõi phiên sơ thẩm xét xử Nguyễn Ngọc Thủy cùng 28 bị cáo.",
                url="https://www.tiktok.com/@theanh28entertainment/video/1",
                channel_id="Adsupnews",
                source_type="tiktok",
                entities=["shark", "thuy", "nguyen", "egroup"],
                numbers=["28", "10000"],
                tokens=["shark", "thuy", "phien", "toa", "xet", "xu"],
                db_path=db_path,
                embed_fn=fake_embed,
            )
            self.assertTrue(ok)
            stats = get_vector_db_stats(db_path)
            self.assertEqual(stats["count"], 1)

            # Rewritten DT360 title on the same Shark Thủy event -> caught!
            hit = search_semantic_duplicate(
                title="Diện mạo gầy gò của doanh nhân Egroup tại tòa sáng nay",
                body="Sau hai năm tám tháng tạm giam, bị cáo Nguyễn Ngọc Thủy xuất hiện trước vành móng ngựa.",
                url="https://dantri.com.vn/dt360/shark-thuy.htm",
                entities=["egroup", "nguyen", "thuy"],
                numbers=["2", "8"],
                tokens=["dien", "mao", "toa", "tam", "giam", "thuy"],
                db_path=db_path,
                embed_fn=fake_embed,
            )
            self.assertTrue(hit.is_duplicate, msg=hit)
            self.assertIn("Vector DB", hit.reason)

            # Different defendant with conflicting entities -> NOT caught!
            miss_lan = search_semantic_duplicate(
                title="Xét xử Trương Mỹ Lan vụ Vạn Thịnh Phát",
                body="TAND TPHCM xét xử bị cáo Trương Mỹ Lan liên quan ngân hàng SCB.",
                url="https://dantri.com.vn/dt360/truong-my-lan.htm",
                entities=["truong", "lan", "scb", "tphcm"],
                numbers=["677000"],
                tokens=["truong", "lan", "van", "thinh", "phat", "scb"],
                db_path=db_path,
                embed_fn=fake_embed,
            )
            self.assertFalse(miss_lan.is_duplicate, msg=miss_lan)

            # Different topic -> NOT caught!
            miss_sport = search_semantic_duplicate(
                title="Bạn trẻ TPHCM chi hàng chục triệu chơi pickleball",
                body="Phong trào pickleball phát triển mạnh.",
                url="https://dantri.com.vn/dt360/pickleball.htm",
                entities=["tphcm"],
                numbers=[],
                tokens=["pickleball", "tphcm"],
                db_path=db_path,
                embed_fn=fake_embed,
            )
            self.assertFalse(miss_sport.is_duplicate)

            # Ensure story_dedup record + check works end-to-end with isolated paths (no network required)
            record_processed_story(
                title="Cầu Mai Lĩnh mới dự kiến thông xe tháng 12/2026",
                body="Sau hơn một năm thi công, cầu Mai Lĩnh chuẩn bị thông xe một phần.",
                url="https://www.tiktok.com/@theanh28entertainment/video/2",
                channel_id="Adsupnews",
                source_type="tiktok",
                store_path=fp_path,
                use_semantic=False,
            )
            res_bridge = check_duplicate_story(
                title="Tiến độ cầu Mai Lĩnh sắp thông xe cuối năm 2026",
                body="Cầu Mai Lĩnh mới dự kiến thông xe một phần vào tháng 12/2026 sau một năm thi công.",
                url="https://vnexpress.net/cau-mai-linh.html",
                store_path=fp_path,
                use_semantic=False,
            )
            self.assertTrue(res_bridge.is_duplicate, msg=res_bridge)


if __name__ == "__main__":
    unittest.main()
