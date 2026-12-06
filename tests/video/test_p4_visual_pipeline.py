"""End-to-end verification tests for P4 — Visual Brief, Search Queries, 6-Gate Real-Photo Filter,
Media-Required Render Blocking & Complete 8-Field Visual Plan Schema (#18-#22).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFilter, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from adsup_central_hub.backend.services import production_jobs
from apps.creator_article.final_video import render_final_video
from apps.creator_article.image_searcher import ImageSearcher
from apps.creator_article.media_planner import (
    assign_manual_media_for_beat,
    plan_media_for_job,
    retry_missing_media_for_job,
)
from apps.creator_article.video_renderer import build_render_plan, render_preview
from shared.core.editorial.content_normalizer import normalize_content
from shared.core.editorial.locked_script import build_storyboard
from shared.core.video.visual_plan import (
    BRIEF_REQUIRED_FIELDS,
    VALID_ASSET_STATUSES,
    build_visual_search_brief,
    evaluate_job_media_readiness,
    filter_real_photo_asset,
    generate_search_queries_from_brief,
    is_vague_or_long_query,
    is_visual_search_brief_complete,
    validate_visual_plan_schema,
)
from shared.modules.logo_scanner import WatermarkScanResult


def _make_crisp_photo(path: str, size: tuple[int, int] = (1200, 1600)) -> str:
    """Create a realistic high-frequency textured JPEG that passes resolution & sharpness gates."""
    img = Image.new("RGB", size, (36, 62, 92))
    draw = ImageDraw.Draw(img)
    w, h = size
    for x in range(0, w, 32):
        draw.rectangle([x, 80, x + 18, h - 80], fill=((x * 5) % 220 + 25, (x * 3) % 200 + 30, 175))
    for y in range(80, h - 80, 36):
        draw.line([(0, y), (w, y)], fill=(235, 235, 235), width=3)
    draw.rectangle([w // 4, h // 4, 3 * w // 4, 3 * h // 4], outline=(250, 210, 80), width=6)
    img.save(path, format="JPEG", quality=92)
    return path


def _make_blurry_photo(path: str, size: tuple[int, int] = (1200, 1600)) -> str:
    """Create a heavily blurred JPEG that must be rejected by sharpness check."""
    crisp_tmp = path + ".src.jpg"
    _make_crisp_photo(crisp_tmp, size=size)
    with Image.open(crisp_tmp) as img:
        img.filter(ImageFilter.GaussianBlur(radius=12)).save(path, format="JPEG", quality=90)
    os.remove(crisp_tmp)
    return path


def _make_ai_metadata_png(path: str, size: tuple[int, int] = (1200, 1600)) -> str:
    """Create a crisp PNG containing embedded AI generator metadata (Midjourney / Stable Diffusion)."""
    crisp_tmp = path + ".src.jpg"
    _make_crisp_photo(crisp_tmp, size=size)
    meta = PngImagePlugin.PngInfo()
    meta.add_text("Software", "Midjourney v6.1")
    meta.add_text("parameters", "Steps: 30, Sampler: Euler a, Model: Stable Diffusion XL")
    with Image.open(crisp_tmp) as img:
        img.save(path, format="PNG", pnginfo=meta)
    os.remove(crisp_tmp)
    return path


def _clean_scanner(_path: str, _media_type: str) -> WatermarkScanResult:
    return WatermarkScanResult(detected=False, score=0.0, region="none")


def _dirty_scanner(_path: str, _media_type: str) -> WatermarkScanResult:
    return WatermarkScanResult(detected=True, score=0.045, region="bottom_right")


class TestP4Item18VisualSearchBrief(unittest.TestCase):
    """#18: Every beat has ONE unified visual_search_brief with all 8 required fields."""

    def test_normalizer_and_storyboard_populate_complete_brief(self):
        raw = {
            "channel_id": "Adsupnews",
            "title_tiktok": "Chung cư TP.HCM điều chỉnh khung phí quản lý 2026",
            "hook": "Cư dân chung cư TP.HCM bất ngờ với mức phí quản lý mới.",
            "script_voice": "UBND TP.HCM vừa công bố khung giá dịch vụ quản lý vận hành nhà chung cư.",
            "fact_sheet": {
                "who": ["cư dân chung cư", "UBND TP.HCM"],
                "where": "TP.HCM",
                "when": "tháng 12/2026",
                "what": "điều chỉnh khung phí quản lý chung cư",
            },
            "beats": [
                {
                    "beat_number": 1,
                    "role": "hook",
                    "duration_hint": 3.0,
                    "voice_over": "Cư dân chung cư TP.HCM bất ngờ trước khung phí mới.",
                    "visual_query": "chung cư cao tầng TP.HCM",
                    "on_screen_text": "PHÍ QUẢN LÝ MỚI",
                },
                {
                    "beat_number": 2,
                    "role": "evidence",
                    "duration_hint": 4.0,
                    "voice_over": "Ban quản trị kiểm tra bảng chi phí vận hành.",
                    "visual_query": "nhân viên kiểm tra tòa nhà chung cư tại TP.HCM",
                    "on_screen_text": "13.700Đ/M2",
                },
            ],
        }
        norm = normalize_content(raw, source_type="article", channel_id="Adsupnews")
        sb = build_storyboard(norm)

        for container in (norm["beats"], sb["beats"]):
            self.assertEqual(len(container), 2)
            for beat in container:
                brief = beat.get("visual_search_brief")
                self.assertIsInstance(brief, dict)
                ok, missing = is_visual_search_brief_complete(brief)
                self.assertTrue(ok, f"Brief missing fields: {missing}")
                for key in BRIEF_REQUIRED_FIELDS:
                    self.assertIn(key, brief)
                    self.assertTrue(brief[key], f"Brief field {key} empty")
                self.assertEqual(brief["country"], "Vietnam")
                self.assertEqual(brief["location"], "TP.HCM")
                self.assertIn("no_ai_generated", brief["exclusions"])
                self.assertIn("no_3d_render", brief["exclusions"])
                self.assertIn("no_watermark_logo", brief["exclusions"])
                # Single self-contained text summary exists too
                self.assertIn("TP.HCM", brief["brief_text"])
                self.assertIn("Vietnam", brief["brief_text"])

    def test_foreign_location_resolved_cleanly(self):
        brief = build_visual_search_brief(
            {
                "beat_number": 1,
                "role": "hook",
                "visual_query": "ca sĩ biểu diễn sân khấu concert Las Vegas Mỹ ban đêm",
            }
        )
        self.assertEqual(brief["country"], "United States")
        self.assertEqual(brief["location"], "Las Vegas")
        self.assertIn("ban đêm", brief["time_context"])

    def test_incomplete_brief_detected(self):
        ok, missing = is_visual_search_brief_complete({"country": "Vietnam", "location": "Hà Nội"})
        self.assertFalse(ok)
        self.assertIn("subject", missing)
        self.assertIn("exclusions", missing)


class TestP4Item19SearchQueriesFromBrief(unittest.TestCase):
    """#19: Generate 3-5 short, specific, bilingual VI+EN, location-anchored queries from brief."""

    def test_generates_3_to_5_bilingual_location_queries_no_vague_sentences(self):
        brief = build_visual_search_brief(
            {
                "beat_number": 1,
                "role": "development",
                "visual_query": (
                    "Hình ảnh chân thực sắc nét đẹp mắt mô tả cảnh người dân xếp hàng mua vàng miếng "
                    "tại tiệm vàng ở Hà Nội với góc máy điện ảnh siêu thực"
                ),
            }
        )
        queries = generate_search_queries_from_brief(brief)
        self.assertGreaterEqual(len(queries), 3, queries)
        self.assertLessEqual(len(queries), 5, queries)

        has_vi = any("Hà Nội" in q or "Việt Nam" in q for q in queries)
        has_en = any("Hanoi" in q or "Vietnam" in q for q in queries)
        self.assertTrue(has_vi, f"Expected Vietnamese query in {queries}")
        self.assertTrue(has_en, f"Expected English query in {queries}")

        for q in queries:
            self.assertFalse(is_vague_or_long_query(q), f"Query too long/vague: {q}")
            self.assertLessEqual(len(q), 65)
            # Must contain location or country
            q_low = q.lower()
            self.assertTrue(
                any(loc in q_low for loc in ("hà nội", "việt nam", "hanoi", "vietnam")),
                f"Query missing location/country: {q}",
            )

    def test_vague_or_long_query_detector(self):
        self.assertTrue(is_vague_or_long_query("a"))
        self.assertTrue(
            is_vague_or_long_query(
                "Một bức ảnh cực kỳ đẹp mắt mô tả toàn cảnh người dân đang đi bộ ngoài đường phố vào buổi sáng"
            )
        )
        self.assertTrue(is_vague_or_long_query("realistic photo of apartment building"))
        self.assertFalse(is_vague_or_long_query("chung cư cao tầng TP.HCM"))
        self.assertFalse(is_vague_or_long_query("apartment building Ho Chi Minh City"))


class TestP4Item20RealPhotoFilter(unittest.TestCase):
    """#20: 6-gate real-photo filter rejects low-res, blurry, watermarked, AI/3D, wrong-context, and unlicensed assets."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p4_filter_")
        self.brief = build_visual_search_brief(
            {
                "beat_number": 1,
                "role": "evidence",
                "visual_query": "chung cư cao tầng TP.HCM",
                "required_country": "Vietnam",
            }
        )
        self.crisp_path = _make_crisp_photo(os.path.join(self.tmp, "crisp.jpg"))
        self.base_candidate = {
            "provider": "unsplash",
            "media_type": "photo",
            "asset_url": "https://images.unsplash.com/photo-saigon-apartment.jpg",
            "page_url": "https://unsplash.com/photos/saigon-apartment",
            "description": "High rise apartment building in Ho Chi Minh City Vietnam",
            "license_source": "unsplash_license",
            "rights_status": "licensed",
            "country": "Vietnam",
        }

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_crisp_real_photo_passes_all_6_gates(self):
        report = filter_real_photo_asset(
            self.base_candidate,
            brief=self.brief,
            local_path=self.crisp_path,
            watermark_scanner=_clean_scanner,
            country_strict=True,
        )
        self.assertTrue(report.passed, report.to_dict())
        for gate in ("resolution", "sharpness", "watermark_logo", "ai_3d", "context_match", "rights"):
            self.assertTrue(report.checks[gate]["passed"], f"Gate {gate} failed: {report.checks[gate]}")

    def test_low_resolution_rejected(self):
        small_path = _make_crisp_photo(os.path.join(self.tmp, "small.jpg"), size=(400, 300))
        report = filter_real_photo_asset(
            self.base_candidate, brief=self.brief, local_path=small_path, watermark_scanner=_clean_scanner
        )
        self.assertFalse(report.passed)
        self.assertFalse(report.checks["resolution"]["passed"])

    def test_blurry_and_flat_images_rejected_by_sharpness(self):
        blurry_path = _make_blurry_photo(os.path.join(self.tmp, "blurry.jpg"))
        report = filter_real_photo_asset(
            self.base_candidate, brief=self.brief, local_path=blurry_path, watermark_scanner=_clean_scanner
        )
        self.assertFalse(report.passed)
        self.assertFalse(report.checks["sharpness"]["passed"])

        flat_path = os.path.join(self.tmp, "flat.jpg")
        Image.new("RGB", (1080, 1440), (120, 120, 120)).save(flat_path, format="JPEG")
        report_flat = filter_real_photo_asset(
            self.base_candidate, brief=self.brief, local_path=flat_path, watermark_scanner=_clean_scanner
        )
        self.assertFalse(report_flat.passed)
        self.assertFalse(report_flat.checks["sharpness"]["passed"])

        # ImageSearcher._verify_image also rejects blurry images
        searcher = ImageSearcher()
        self.assertIsNone(searcher._verify_image(blurry_path, []))

    def test_watermark_domain_and_pixel_scanner_rejected(self):
        wm_cand = {**self.base_candidate, "asset_url": "https://image.shutterstock.com/apartment-vietnam.jpg"}
        r1 = filter_real_photo_asset(wm_cand, brief=self.brief, local_path=self.crisp_path)
        self.assertFalse(r1.passed)
        self.assertFalse(r1.checks["watermark_logo"]["passed"])

        r2 = filter_real_photo_asset(
            self.base_candidate, brief=self.brief, local_path=self.crisp_path, watermark_scanner=_dirty_scanner
        )
        self.assertFalse(r2.passed)
        self.assertFalse(r2.checks["watermark_logo"]["passed"])

    def test_ai_and_3d_rejected_via_metadata_and_png_exif(self):
        ai_png = _make_ai_metadata_png(os.path.join(self.tmp, "ai_mj.png"))
        r_exif = filter_real_photo_asset(
            self.base_candidate, brief=self.brief, local_path=ai_png, watermark_scanner=_clean_scanner
        )
        self.assertFalse(r_exif.passed)
        self.assertFalse(r_exif.checks["ai_3d"]["passed"])

        render_3d = {**self.base_candidate, "description": "Phối cảnh 3D render chung cư cao tầng TP.HCM"}
        r_3d = filter_real_photo_asset(
            render_3d, brief=self.brief, local_path=self.crisp_path, watermark_scanner=_clean_scanner
        )
        self.assertFalse(r_3d.passed)
        self.assertFalse(r_3d.checks["ai_3d"]["passed"])

    def test_wrong_country_and_wrong_subject_rejected(self):
        wrong_country = {
            **self.base_candidate,
            "country": "",
            "description": "Apartment building in New York City United States",
        }
        r_country = filter_real_photo_asset(
            wrong_country, brief=self.brief, local_path=self.crisp_path, watermark_scanner=_clean_scanner
        )
        self.assertFalse(r_country.passed)
        self.assertFalse(r_country.checks["context_match"]["passed"])

        wrong_subject = {
            **self.base_candidate,
            "asset_url": "https://images.unsplash.com/photo-golden-puppy.jpg",
            "page_url": "https://unsplash.com/photos/golden-puppy",
            "description": "Cute golden retriever puppy sleeping on sofa",
        }
        r_subj = filter_real_photo_asset(
            wrong_subject, brief=self.brief, local_path=self.crisp_path, watermark_scanner=_clean_scanner
        )
        self.assertFalse(r_subj.passed)
        self.assertFalse(r_subj.checks["context_match"]["passed"])

    def test_unlicensed_or_blocked_rights_rejected(self):
        for bad_status in ("unlicensed", "blocked", "denied", "unknown"):
            cand = {**self.base_candidate, "rights_status": bad_status, "license_source": "", "provider": "web"}
            r = filter_real_photo_asset(
                cand, brief=self.brief, local_path=self.crisp_path, watermark_scanner=_clean_scanner
            )
            self.assertFalse(r.passed, f"Should reject rights_status={bad_status}")
            self.assertFalse(r.checks["rights"]["passed"])

    def test_media_planner_rejects_blurry_download_and_removes_file(self):
        jobs_dir = os.path.join(self.tmp, "jobs")
        blurry_src = _make_blurry_photo(os.path.join(self.tmp, "blurry_dl.jpg"), size=(1440, 2160))
        doc = {
            "schema_version": 1,
            "hook": "Chung cư TP.HCM",
            "script_voice": "Tin tức chung cư TP.HCM.",
            "beats": [
                {
                    "beat_number": 1,
                    "role": "hook",
                    "duration_hint": 2.0,
                    "visual_query": "apartment building Ho Chi Minh City",
                    "on_screen_text": "CHUNG CƯ",
                    "start_sec": 0.0,
                    "end_sec": 2.0,
                }
            ],
        }
        sb = build_storyboard(doc)
        job_id, _ = production_jobs.save_job(
            doc, channel_id="chan", validation={"passed": True, "beat_count": 1}, storyboard=sb, jobs_dir=jobs_dir
        )

        def fake_get(url: str, headers: dict) -> dict:
            if "/videos/search" in url:
                return {"videos": []}
            return {
                "photos": [
                    {
                        "id": 99,
                        "url": "https://www.pexels.com/photo/apartment-building-ho-chi-minh-city-99/",
                        "width": 1440,
                        "height": 2160,
                        "alt": "apartment building Ho Chi Minh City Vietnam",
                        "photographer": "Tester",
                        "src": {"original": "http://cdn/blurry_99.jpg"},
                    }
                ]
            }

        def fake_download(_url: str, dest: str) -> int:
            shutil.copy2(blurry_src, dest)
            return os.path.getsize(dest)

        res = plan_media_for_job(
            job_id,
            jobs_dir=jobs_dir,
            http_get=fake_get,
            http_download=fake_download,
            watermark_scanner=_clean_scanner,
        )
        beat = res["plan"]["beats"][0]
        self.assertEqual(beat["asset_status"], "rejected")
        self.assertIn("blurry_image", beat["reason"])
        self.assertEqual(res["manifest"], [])
        self.assertEqual(res["plan"]["job_status"], "media_required")
        self.assertFalse(os.path.isfile(os.path.join(jobs_dir, job_id, "assets", "stock_001.jpg")))


class TestP4Item21BlockRenderMediaRequired(unittest.TestCase):
    """#21: Every beat has asset_status; missing real media sets job to media_required and BLOCKS render."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p4_media_req_")
        self.jobs_dir = os.path.join(self.tmp, "jobs")
        self.crisp_photo = _make_crisp_photo(os.path.join(self.tmp, "real_photo.jpg"))
        self.blurry_photo = _make_blurry_photo(os.path.join(self.tmp, "blurry_photo.jpg"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _create_job(self, beats: list[dict]) -> str:
        doc = {
            "schema_version": 1,
            "hook": "Bản tin chung cư TP.HCM",
            "script_voice": "Nội dung chi tiết chung cư TP.HCM.",
            "beats": beats,
        }
        sb = build_storyboard(doc)
        job_id, _ = production_jobs.save_job(
            doc, channel_id="chan", validation={"passed": True, "beat_count": len(beats)}, storyboard=sb, jobs_dir=self.jobs_dir
        )
        return job_id

    def test_missing_media_sets_media_required_and_blocks_preview_and_final(self):
        job_id = self._create_job([
            {
                "beat_number": 1,
                "role": "hook",
                "duration_hint": 1.5,
                "visual_query": "DATA GRAPHIC: 13.700 đồng/m2",
                "on_screen_text": "13.700Đ/M2",
                "must_show": ["13.700"],
            },
            {
                "beat_number": 2,
                "role": "evidence",
                "duration_hint": 2.0,
                "visual_query": "apartment building Ho Chi Minh City",
                "on_screen_text": "CHUNG CƯ TP.HCM",
            },
        ])

        res = plan_media_for_job(
            job_id,
            jobs_dir=self.jobs_dir,
            http_get=lambda _u, _h: {"videos": [], "photos": []},
            http_download=lambda _u, _d: 0,
            watermark_scanner=_clean_scanner,
        )
        plan = res["plan"]
        self.assertEqual(plan["beats"][0]["asset_status"], "text_only_intentional")
        self.assertEqual(plan["beats"][1]["asset_status"], "media_required")
        self.assertEqual(plan["job_status"], "media_required")
        self.assertEqual(plan["missing_media_beats"], [2])

        # render_preview MUST BLOCK and mark job.json status = "media_required"
        with self.assertRaises(ValueError) as ctx_prev:
            render_preview(job_id, jobs_dir=self.jobs_dir)
        self.assertIn("MEDIA_REQUIRED", str(ctx_prev.exception))
        self.assertEqual(production_jobs.load_job(job_id, jobs_dir=self.jobs_dir)["status"], "media_required")

        # render_final_video MUST ALSO BLOCK before calling TTS
        with self.assertRaises(ValueError) as ctx_final:
            render_final_video(job_id, jobs_dir=self.jobs_dir)
        self.assertIn("MEDIA_REQUIRED", str(ctx_final.exception))

        # Manual selection with BLURRY photo MUST BE REJECTED by 6-gate filter
        with self.assertRaises(ValueError) as ctx_blur:
            assign_manual_media_for_beat(
                job_id, 2, self.blurry_photo, jobs_dir=self.jobs_dir, rights_status="owned",
                watermark_scanner=_clean_scanner,
            )
        self.assertIn("REAL_PHOTO_FILTER_REJECTED", str(ctx_blur.exception))

        # Manual selection with CRISP REAL photo recovers job to assets_ready!
        assigned = assign_manual_media_for_beat(
            job_id,
            2,
            self.crisp_photo,
            jobs_dir=self.jobs_dir,
            source_url="https://news.example.vn/photo-chung-cu.jpg",
            source_name="Phóng viên hiện trường",
            rights_status="owned",
            description="apartment building Ho Chi Minh City Vietnam",
            watermark_scanner=_clean_scanner,
        )
        self.assertEqual(assigned["plan"]["job_status"], "ready")
        self.assertEqual(assigned["plan"]["missing_media_beats"], [])
        self.assertEqual(assigned["plan"]["beats"][1]["asset_status"], "ready")
        self.assertEqual(production_jobs.load_job(job_id, jobs_dir=self.jobs_dir)["status"], "assets_ready")

    def test_retry_missing_media_recovers_job(self):
        job_id = self._create_job([
            {
                "beat_number": 1,
                "role": "hook",
                "duration_hint": 1.5,
                "visual_query": "apartment building Ho Chi Minh City",
                "on_screen_text": "CHUNG CƯ",
            }
        ])
        # First pass returns nothing -> media_required
        r1 = plan_media_for_job(
            job_id,
            jobs_dir=self.jobs_dir,
            http_get=lambda _u, _h: {"videos": [], "photos": []},
            http_download=lambda _u, _d: 0,
            watermark_scanner=_clean_scanner,
        )
        self.assertEqual(r1["plan"]["job_status"], "media_required")

        # Retry pass finds crisp photo -> ready
        crisp_hd = _make_crisp_photo(os.path.join(self.tmp, "crisp_hd.jpg"), size=(1440, 2160))

        def good_get(url: str, _headers: dict) -> dict:
            if "/videos/search" in url:
                return {"videos": []}
            return {
                "photos": [
                    {
                        "id": 202,
                        "url": "https://www.pexels.com/photo/apartment-building-ho-chi-minh-city-202/",
                        "width": 1440,
                        "height": 2160,
                        "alt": "apartment building Ho Chi Minh City Vietnam",
                        "photographer": "VNPhoto",
                        "src": {"original": "http://cdn/202.jpg"},
                    }
                ]
            }

        def good_dl(_url: str, dest: str) -> int:
            shutil.copy2(crisp_hd, dest)
            return os.path.getsize(dest)

        r2 = retry_missing_media_for_job(
            job_id,
            jobs_dir=self.jobs_dir,
            http_get=good_get,
            http_download=good_dl,
            watermark_scanner=_clean_scanner,
        )
        self.assertEqual(r2["retried_beats"], [1])
        self.assertEqual(r2["recovered_beats"], [1])
        self.assertEqual(r2["plan"]["job_status"], "ready")
        self.assertEqual(r2["plan"]["beats"][0]["asset_status"], "ready")

    def test_intentional_text_only_scene_allowed_without_real_photo(self):
        job_id = self._create_job([
            {
                "beat_number": 1,
                "role": "hook",
                "duration_hint": 1.5,
                "visual_query": "DATA GRAPHIC: 3 điểm mới",
                "on_screen_text": "3 ĐIỂM MỚI",
            },
            {
                "beat_number": 2,
                "role": "payoff",
                "duration_hint": 1.5,
                "visual_query": "tóm tắt quy định mới",
                "on_screen_text": "TÓM TẮT",
                "text_only_allowed": True,
            },
        ])
        res = plan_media_for_job(job_id, jobs_dir=self.jobs_dir)
        plan = res["plan"]
        self.assertEqual(plan["job_status"], "ready")
        self.assertEqual(plan["missing_media_beats"], [])
        self.assertEqual(
            [b["asset_status"] for b in plan["beats"]],
            ["text_only_intentional", "text_only_intentional"],
        )


class TestP4Item22VisualPlanSchemaAndRender(unittest.TestCase):
    """#22: Full 8-field visual_plan in JSON + strict pre-render schema validation + FFmpeg render."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="p4_schema_")
        self.jobs_dir = os.path.join(self.tmp, "jobs")
        self.crisp_photo = _make_crisp_photo(os.path.join(self.tmp, "crisp.jpg"), size=(1600, 900))
        self.portrait_photo = _make_crisp_photo(os.path.join(self.tmp, "portrait.jpg"), size=(1080, 1600))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_all_8_visual_plan_fields_populated_and_schema_validated(self):
        doc = {
            "schema_version": 1,
            "hook": "Bác sĩ bệnh viện TP.HCM cảnh báo thời tiết",
            "script_voice": "Các bác sĩ tại TP.HCM khuyến cáo người dân bảo vệ sức khỏe.",
            "beats": [
                {
                    "beat_number": 1,
                    "role": "hook",
                    "duration_hint": 1.0,
                    "visual_query": "bác sĩ bệnh viện TP.HCM",
                    "on_screen_text": "CẢNH BÁO Y TẾ",
                    "motion": "slow_push_in",
                },
                {
                    "beat_number": 2,
                    "role": "development",
                    "duration_hint": 1.0,
                    "visual_query": "đường phố TP.HCM giờ cao điểm",
                    "on_screen_text": "GIAO THÔNG",
                    "motion": "pan_left",
                    "visual_plan": {
                        "crop_mode": "fit_blur_bg",
                        "camera_motion": "pan_left",
                        "caption_zone": {"region": "lower_third_safe"},
                    },
                },
            ],
        }
        sb = build_storyboard(doc)
        job_id, _ = production_jobs.save_job(
            doc, channel_id="chan", validation={"passed": True, "beat_count": 2}, storyboard=sb, jobs_dir=self.jobs_dir
        )

        # Build initial plan (missing -> media_required) then assign real crisp photos
        plan_media_for_job(
            job_id,
            jobs_dir=self.jobs_dir,
            http_get=lambda _u, _h: {"videos": [], "photos": []},
            http_download=lambda _u, _d: 0,
            watermark_scanner=_clean_scanner,
        )
        assign_manual_media_for_beat(
            job_id, 1, self.portrait_photo, jobs_dir=self.jobs_dir,
            source_url="https://news.vn/bs.jpg", rights_status="owned",
            description="doctor hospital Ho Chi Minh City Vietnam", watermark_scanner=_clean_scanner,
        )
        final_assigned = assign_manual_media_for_beat(
            job_id, 2, self.crisp_photo, jobs_dir=self.jobs_dir,
            source_url="https://news.vn/street.jpg", rights_status="licensed",
            description="city street traffic Ho Chi Minh City Vietnam", watermark_scanner=_clean_scanner,
        )

        plan = final_assigned["plan"]
        self.assertTrue(plan["visual_plan_validation"]["passed"], plan["visual_plan_validation"])
        required_vp_fields = (
            "visual_role",
            "selected_asset",
            "source",
            "rights_status",
            "crop_mode",
            "camera_motion",
            "caption_zone",
            "fallback_plan",
        )
        for beat in plan["beats"]:
            self.assertIn(beat["asset_status"], VALID_ASSET_STATUSES)
            vp = beat["visual_plan"]
            for field_name in required_vp_fields:
                self.assertIn(field_name, vp, f"Missing visual_plan.{field_name}")
                self.assertIsNotNone(vp[field_name], f"Null visual_plan.{field_name}")

        # Beat 1 has doctor -> face_safe_crop; Beat 2 explicitly requested fit_blur_bg + pan_left
        self.assertEqual(plan["beats"][0]["visual_plan"]["crop_mode"], "face_safe_crop")
        self.assertEqual(plan["beats"][1]["visual_plan"]["crop_mode"], "fit_blur_bg")
        self.assertEqual(plan["beats"][1]["visual_plan"]["camera_motion"], "pan_left")

        # Invalid schema MUST FAIL pre-render validation and block render_preview!
        broken_plan = json.loads(json.dumps(plan))
        broken_plan["beats"][0]["visual_plan"]["crop_mode"] = "invalid_crop_xyz"
        broken_report = validate_visual_plan_schema(
            broken_plan, require_media_ready=True, job_dir=os.path.join(self.jobs_dir, job_id)
        )
        self.assertFalse(broken_report["passed"])
        self.assertIn("CROP_MODE_INVALID", {e["code"] for e in broken_report["errors"]})

        with self.assertRaises(ValueError) as ctx:
            build_render_plan(
                sb,
                broken_plan,
                final_assigned["manifest"],
                job_dir=os.path.join(self.jobs_dir, job_id),
                enforce_media_required=True,
                validate_schema=True,
            )
        self.assertIn("VISUAL_PLAN_INVALID", str(ctx.exception))

        # Valid full visual_plan renders cleanly with real FFmpeg (face_safe_crop + fit_blur_bg + pan_left)
        if shutil.which("ffmpeg"):
            rendered = render_preview(job_id, jobs_dir=self.jobs_dir)
            probe = rendered["report"]["probe"]
            self.assertEqual(probe["width"], 1080)
            self.assertEqual(probe["height"], 1920)
            self.assertEqual(probe["codec"], "h264")
            self.assertTrue(os.path.isfile(rendered["output_path"]))


if __name__ == "__main__":
    unittest.main()
