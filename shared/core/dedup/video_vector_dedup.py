"""Băm Video thành Vector đặc trưng hình ảnh (Perceptual Video Vector) để chống trùng video re-up.

Giải quyết bài toán khi đẩy mạnh nguồn Video (Facebook Page/Group, TikTok):
Cùng một video gốc thường bị nhiều Page/Kênh khác nhau đăng lại (re-up) với:
- Bitrate / độ phân giải bị nén lại khác nhau (làm SHA-256 file hash thay đổi 100%)
- Bị gắn thêm Frame tiêu đề ở trên/dưới hoặc chèn Logo ở góc
- Bị cắt ngắn 1-3 giây ở đầu hoặc cuối video.

Cơ chế hoạt động (chạy bằng FFmpeg pipe + NumPy trong ~0.3 giây, TRƯỚC khi gửi ChatGPT):
1. Cắt lấy vùng trung tâm khung hình (Center ROI: x=15%..85%, y=25%..75%) để loại bỏ
   hoàn toàn phần Frame/Logo/Phụ đề mà các trang đối thủ chèn ở viền.
2. Trích xuất N=10 khung hình trải đều trong khoảng giữa của video -> đưa về ma trận
   32x32 RGB bằng một lệnh FFmpeg rawvideo pipe duy nhất (không tạo file ảnh rác).
3. Từ 10 khung hình trung tâm, tính:
   - ``visual_vector`` (512 chiều, chuẩn hóa L2): Kết hợp cấu trúc không gian (Spatial
     Luma + Horizontal/Vertical Gradient) và phân bố màu (Normalized RGB Histogram).
   - ``frame_hashes`` (10 mã dHash 64-bit): Dùng để so khớp trượt thời gian (Sliding
     Window), bắt dính cả khi video bị cắt đầu/cuối.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np

from shared.core.ffmpeg_utils import ffprobe_command, resolve_ffmpeg_binary

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
DEFAULT_VIDEO_VECTOR_STORE_PATH = os.path.join(PROJECT_ROOT, "data", "video_vectors.json")

_STORE_LOCK = threading.RLock()
NUM_SAMPLE_FRAMES = 10
GRID_SIZE = 32
VIDEO_VECTOR_DIM = 512
RETENTION_DAYS = 21
MAX_STORED_VIDEOS = 800


def _probe_duration(video_path: str) -> float:
    try:
        res = subprocess.run(
            ffprobe_command(
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                video_path,
            ),
            capture_output=True,
            text=True,
            timeout=15,
        )
        return float((res.stdout or "0").strip() or 0.0)
    except Exception:
        return 0.0


def extract_center_frames_rgb(
    video_path: str,
    *,
    num_frames: int = NUM_SAMPLE_FRAMES,
    grid_size: int = GRID_SIZE,
) -> np.ndarray | None:
    """Trích xuất ``num_frames`` khung hình vùng trung tâm (32x32x3 RGB) bằng 1 pipe FFmpeg."""
    if not video_path or not os.path.isfile(video_path):
        return None
    duration = _probe_duration(video_path)
    if duration <= 0.3:
        return None

    # Bỏ 10% đầu và 10% cuối video (thường là intro/outro của các page re-up)
    trim_start = round(duration * 0.10, 3) if duration >= 3.0 else 0.0
    usable_dur = max(0.4, duration - (2.0 * trim_start))
    fps_val = max(0.2, num_frames / usable_dur)

    # Crop vùng lõi trung tâm (70% chiều ngang x 50% chiều dọc ở giữa màn hình)
    # để bỏ qua mọi loại Frame trên/dưới và Logo ở góc của đối thủ.
    vf_chain = (
        f"fps={fps_val:.4f},"
        f"crop=iw*0.70:ih*0.50:iw*0.15:ih*0.25,"
        f"scale={grid_size}:{grid_size}:flags=bilinear"
    )
    ffmpeg_bin = resolve_ffmpeg_binary()
    cmd = [
        ffmpeg_bin,
        "-v", "error",
        "-ss", f"{trim_start:.3f}",
        "-t", f"{usable_dur:.3f}",
        "-i", video_path,
        "-vf", vf_chain,
        "-frames:v", str(num_frames),
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=30)
        if proc.returncode != 0 or not proc.stdout:
            return None
        frame_bytes = grid_size * grid_size * 3
        total_frames = len(proc.stdout) // frame_bytes
        if total_frames < 2:
            return None
        raw_arr = np.frombuffer(
            proc.stdout[: total_frames * frame_bytes], dtype=np.uint8
        ).reshape((total_frames, grid_size, grid_size, 3))
        return raw_arr
    except Exception:
        return None


def _compute_dhash_64(gray_frame: np.ndarray) -> int:
    """Tính mã băm dHash 64-bit (8x9) từ một frame grayscale 32x32."""
    # Downsample 32x32 về 8x9 bằng cách lấy trung bình khối
    h_idx = np.linspace(0, gray_frame.shape[0] - 1, 8).astype(int)
    w_idx = np.linspace(0, gray_frame.shape[1] - 1, 9).astype(int)
    small = gray_frame[np.ix_(h_idx, w_idx)]
    diff = small[:, 1:] > small[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return bits


def build_video_signature(video_path: str) -> dict[str, Any] | None:
    """Băm một file video thành Vector hình ảnh 512 chiều + danh sách 10 mã dHash 64-bit."""
    frames = extract_center_frames_rgb(video_path)
    if frames is None or len(frames) == 0:
        return None

    # Chuyển sang float32 0..1
    rgb = frames.astype(np.float32) / 255.0
    # Kênh độ sáng (Luma): 0.299 R + 0.587 G + 0.114 B -> shape (T, 32, 32)
    luma = 0.299 * rgb[:, :, :, 0] + 0.587 * rgb[:, :, :, 1] + 0.114 * rgb[:, :, :, 2]

    # 1. Tính dHash 64-bit cho từng frame để đối chiếu trượt thời gian (Sliding Window)
    frame_hashes = [f"{_compute_dhash_64(luma[i]):016x}" for i in range(len(luma))]

    # 2. Tạo Vector 512 chiều đại diện cho cấu trúc hình ảnh & chuyển động của video:
    # - Mean spatial luma downsampled 16x16 = 256 chiều (đã chuẩn hóa zero-mean để kháng đổi độ sáng)
    luma_16 = luma.reshape((len(luma), 16, 2, 16, 2)).mean(axis=(2, 4))
    mean_spatial = luma_16.mean(axis=0).flatten()  # 256 chiều
    mean_spatial = mean_spatial - float(np.mean(mean_spatial))

    # - Temporal standard deviation (biến thiên chuyển động trên lưới 8x8 = 64 chiều)
    luma_8 = luma.reshape((len(luma), 8, 4, 8, 4)).mean(axis=(2, 4))
    temporal_std = luma_8.std(axis=0).flatten()  # 64 chiều

    # - Spatial Gradients ngang & dọc trung bình trên lưới 8x8 (64 + 64 = 128 chiều)
    grad_x = np.abs(luma_8[:, :, 1:] - luma_8[:, :, :-1]).mean(axis=0).flatten()  # 56 chiều
    grad_y = np.abs(luma_8[:, 1:, :] - luma_8[:, :-1, :]).mean(axis=0).flatten()  # 56 chiều

    # - Phân bố màu RGB trên lưới 4x4x3 = 48 chiều + padding = 80 chiều
    rgb_4 = rgb.reshape((len(rgb), 4, 8, 4, 8, 3)).mean(axis=(0, 2, 4)).flatten()  # 48 chiều
    color_hist = np.concatenate([
        np.histogram(rgb[:, :, :, 0], bins=11, range=(0.0, 1.0))[0].astype(np.float32),
        np.histogram(rgb[:, :, :, 1], bins=11, range=(0.0, 1.0))[0].astype(np.float32),
        np.histogram(rgb[:, :, :, 2], bins=10, range=(0.0, 1.0))[0].astype(np.float32),
    ])
    if np.sum(color_hist) > 0:
        color_hist /= float(np.sum(color_hist))

    raw_vec = np.concatenate([
        mean_spatial * 1.4,   # 256
        temporal_std * 1.2,   # 64
        grad_x * 1.5,         # 56
        grad_y * 1.5,         # 56
        rgb_4 * 0.8,          # 48
        color_hist * 1.0,     # 32
    ]).astype(np.float32)     # Tổng = 512 chiều!

    norm = float(np.linalg.norm(raw_vec))
    if norm > 1e-8:
        raw_vec /= norm

    return {
        "frame_hashes": frame_hashes,
        "vector": [round(float(x), 4) for x in raw_vec],
        "duration": round(_probe_duration(video_path), 2),
    }


def _hamming_hex(h1: str, h2: str) -> int:
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except ValueError:
        return 64


def compare_video_signatures(
    sig_a: Mapping[str, Any],
    sig_b: Mapping[str, Any],
    *,
    threshold: float = 0.84,
) -> tuple[bool, float, str]:
    """So sánh 2 chữ ký Vector Video. Trả về ``(is_duplicate, similarity, reason)``."""
    vec_a = np.array(sig_a.get("vector") or [], dtype=np.float32)
    vec_b = np.array(sig_b.get("vector") or [], dtype=np.float32)
    if vec_a.size != VIDEO_VECTOR_DIM or vec_b.size != VIDEO_VECTOR_DIM:
        return False, 0.0, ""

    norm_a = float(np.linalg.norm(vec_a))
    norm_b = float(np.linalg.norm(vec_b))
    if norm_a <= 1e-8 or norm_b <= 1e-8:
        return False, 0.0, ""
    cosine_sim = float(np.dot(vec_a / norm_a, vec_b / norm_b))
    cosine_sim = max(0.0, min(1.0, cosine_sim))

    # So khớp chuỗi dHash trượt thời gian: với mỗi frame của video A, tìm frame gần nhất
    # trong video B (cho phép video B bị cắt đầu/cuối hoặc lệch nhịp).
    hashes_a = list(sig_a.get("frame_hashes") or [])
    hashes_b = list(sig_b.get("frame_hashes") or [])
    frame_sim = 0.0
    matched_frames = 0
    if hashes_a and hashes_b:
        min_dists = [min(_hamming_hex(ha, hb) for hb in hashes_b) for ha in hashes_a]
        # Khoảng cách Hamming <= 14/64 bit (tương đồng >= 78% cấu trúc cạnh) coi là khớp frame
        matched_frames = sum(1 for d in min_dists if d <= 14)
        avg_bit_sim = 1.0 - (sum(min_dists) / (len(min_dists) * 64.0))
        frame_match_ratio = matched_frames / len(hashes_a)
        frame_sim = 0.55 * avg_bit_sim + 0.45 * frame_match_ratio

    combined = round(0.55 * cosine_sim + 0.45 * frame_sim, 3)

    # Nếu >= 60% số frame khớp trực diện (Hamming <= 14) và Vector Cosine >= 0.82 -> chắc chắn cùng 1 video
    is_dup = (
        combined >= threshold
        or (cosine_sim >= 0.88 and matched_frames >= max(4, len(hashes_a) // 2))
        or (matched_frames >= max(6, int(len(hashes_a) * 0.7)) and cosine_sim >= 0.78)
    )
    if is_dup:
        score_display = max(combined, round(cosine_sim, 3))
        reason = (
            f"Trùng hình ảnh Video {int(score_display * 100)}% "
            f"(vector_cosine={int(cosine_sim * 100)}%, khớp {matched_frames}/{len(hashes_a)} khung hình lõi)"
        )
        return True, score_display, reason
    return False, combined, ""


@dataclass(frozen=True)
class VideoVectorMatchResult:
    is_duplicate: bool
    similarity: float
    matched_url: str = ""
    matched_channel: str = ""
    reason: str = ""


def _load_video_store(store_path: str = DEFAULT_VIDEO_VECTOR_STORE_PATH) -> list[dict[str, Any]]:
    with _STORE_LOCK:
        if not os.path.isfile(store_path):
            return []
        try:
            with open(store_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                return []
            cutoff = time.time() - (RETENTION_DAYS * 86400)
            return [x for x in data if isinstance(x, dict) and float(x.get("created_at") or 0) >= cutoff]
        except Exception:
            return []


def _save_video_store(items: list[dict[str, Any]], store_path: str = DEFAULT_VIDEO_VECTOR_STORE_PATH) -> None:
    with _STORE_LOCK:
        try:
            os.makedirs(os.path.dirname(store_path), exist_ok=True)
            cutoff = time.time() - (RETENTION_DAYS * 86400)
            valid = [x for x in items if isinstance(x, dict) and float(x.get("created_at") or 0) >= cutoff]
            valid = valid[-MAX_STORED_VIDEOS:]
            tmp = store_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(valid, f, ensure_ascii=False, indent=2)
            os.replace(tmp, store_path)
        except Exception:
            pass


def check_duplicate_video_vector(
    video_path: str,
    *,
    video_url: str = "",
    channel_id: str = "",
    threshold: float = 0.84,
    store_path: str = DEFAULT_VIDEO_VECTOR_STORE_PATH,
) -> tuple[VideoVectorMatchResult, dict[str, Any] | None]:
    """Băm video thành Vector và đối chiếu với kho video đã làm.

    Trả về ``(match_result, computed_signature)`` để nếu không trùng thì tái sử dụng
    luôn ``computed_signature`` lúc lưu sau khi làm xong (không cần băm lại lần 2).
    """
    sig = build_video_signature(video_path)
    if sig is None:
        return VideoVectorMatchResult(False, 0.0), None

    stored = _load_video_store(store_path=store_path)
    best_sim = 0.0
    for item in reversed(stored):
        is_dup, sim, reason = compare_video_signatures(sig, item, threshold=threshold)
        if is_dup:
            return (
                VideoVectorMatchResult(
                    is_duplicate=True,
                    similarity=sim,
                    matched_url=str(item.get("url") or ""),
                    matched_channel=str(item.get("channel_id") or ""),
                    reason=reason,
                ),
                sig,
            )
        if sim > best_sim:
            best_sim = sim

    return VideoVectorMatchResult(False, best_sim), sig


def record_processed_video_vector(
    video_path_or_sig: str | Mapping[str, Any],
    *,
    video_url: str = "",
    channel_id: str = "",
    title: str = "",
    store_path: str = DEFAULT_VIDEO_VECTOR_STORE_PATH,
) -> dict[str, Any] | None:
    """Lưu Vector hình ảnh của video vào kho sau khi đã làm thành công."""
    if isinstance(video_path_or_sig, Mapping):
        sig = dict(video_path_or_sig)
    else:
        sig = build_video_signature(str(video_path_or_sig)) or {}
    if not sig or not sig.get("vector"):
        return None

    record = {
        "url": str(video_url or "").strip(),
        "channel_id": str(channel_id or "").strip(),
        "title": str(title or "").strip(),
        "created_at": time.time(),
        "duration": sig.get("duration", 0.0),
        "frame_hashes": sig.get("frame_hashes", []),
        "vector": sig.get("vector", []),
    }
    with _STORE_LOCK:
        items = _load_video_store(store_path=store_path)
        clean_url = record["url"]
        if clean_url:
            items = [x for x in items if str(x.get("url") or "").strip() != clean_url]
        items.append(record)
        _save_video_store(items, store_path=store_path)
    return record
