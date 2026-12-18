import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid


def _probe_video_info(video_path: str) -> dict:
    """Return basic stream metadata (width, height, fps, duration, has_audio) via ffprobe."""
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        video_path,
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe lỗi với {os.path.basename(video_path)}: {res.stderr.strip()}")
    data = json.loads(res.stdout or "{}")
    streams = data.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if v_stream is None:
        raise RuntimeError(f"File {os.path.basename(video_path)} không có luồng video hợp lệ.")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    width = int(v_stream.get("width") or 0)
    height = int(v_stream.get("height") or 0)
    if width <= 0 or height <= 0:
        raise RuntimeError(f"Không đọc được kích thước video {os.path.basename(video_path)}.")
    # libx264 + yuv420p require even dimensions
    width = max(2, width - (width % 2))
    height = max(2, height - (height % 2))

    fps = 24.0
    rate_raw = str(v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or "").strip()
    if "/" in rate_raw:
        try:
            num, den = rate_raw.split("/", 1)
            f_val = float(num) / float(den) if float(den) > 0 else 0.0
            if 5.0 <= f_val <= 120.0:
                fps = f_val
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    elif rate_raw:
        try:
            f_val = float(rate_raw)
            if 5.0 <= f_val <= 120.0:
                fps = f_val
        except (TypeError, ValueError):
            pass

    dur = 0.0
    for cand in (v_stream.get("duration"), (data.get("format") or {}).get("duration")):
        try:
            if cand is not None and float(cand) > 0:
                dur = float(cand)
                break
        except (TypeError, ValueError):
            pass
    return {
        "width": width,
        "height": height,
        "fps": fps,
        "duration": dur,
        "has_audio": has_audio,
    }


def extract_last_frame(video_path: str, out_image_path: str) -> str:
    """Extract the final decoded frame of `video_path` into `out_image_path` (PNG)."""
    if not video_path or not os.path.isfile(video_path):
        raise RuntimeError("Không tìm thấy video nguồn để trích xuất frame cuối.")
    out_dir = os.path.dirname(os.path.abspath(out_image_path))
    os.makedirs(out_dir, exist_ok=True)

    scratch_dir = tempfile.mkdtemp(prefix=".tmp_lastframe_", dir=out_dir)
    last_err = ""
    try:
        pattern = os.path.join(scratch_dir, "f_%05d.png")
        for seek_args in (["-sseof", "-0.6"], []):
            for old in os.listdir(scratch_dir):
                try:
                    os.remove(os.path.join(scratch_dir, old))
                except OSError:
                    pass
            cmd = [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                *seek_args,
                "-i",
                video_path,
                "-vsync",
                "0",
                pattern,
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            if res.stderr:
                last_err = res.stderr.strip()
            frames = sorted(f for f in os.listdir(scratch_dir) if f.endswith(".png"))
            if frames:
                chosen = os.path.join(scratch_dir, frames[-1])
                if os.path.getsize(chosen) > 0:
                    os.replace(chosen, out_image_path)
                    return out_image_path
        raise RuntimeError(f"Không trích xuất được frame cuối từ {os.path.basename(video_path)}: {last_err or '0 frame'}")
    finally:
        shutil.rmtree(scratch_dir, ignore_errors=True)


def concat_videos(video_list, final_output_path, *, transition: str = "fade", transition_duration: float = 0.5):
    if not video_list:
        raise Exception("Không có video nào để ghép!")

    out_abs = os.path.abspath(final_output_path)
    out_dir = os.path.dirname(out_abs)
    os.makedirs(out_dir, exist_ok=True)
    tmp_out = os.path.join(out_dir, f".tmp_concat_{uuid.uuid4().hex[:8]}.mp4")

    if len(video_list) == 1:
        src_abs = os.path.abspath(video_list[0])
        if src_abs == out_abs:
            return final_output_path
        try:
            shutil.copy2(src_abs, tmp_out)
            os.replace(tmp_out, out_abs)
            return final_output_path
        finally:
            if os.path.exists(tmp_out):
                try:
                    os.remove(tmp_out)
                except OSError:
                    pass

    try:
        infos = [_probe_video_info(v) for v in video_list]
        target_w = infos[0]["width"]
        target_h = infos[0]["height"]
        target_fps = infos[0]["fps"]
        any_audio = any(info["has_audio"] for info in infos)
        durations = [float(info["duration"] or 0.0) for info in infos]

        clean_trans = str(transition or "").strip().lower()
        if clean_trans in {"", "none", "off"} or not re.fullmatch(r"[a-z0-9_]+", clean_trans):
            clean_trans = ""
        req_fade = max(0.0, float(transition_duration or 0.0))
        use_xfade = False
        fade = 0.0
        if clean_trans and req_fade >= 0.05 and all(d > 0.0 for d in durations):
            fade = min(req_fade, min(durations) * 0.4)
            use_xfade = fade >= 0.05

        cmd = ["ffmpeg", "-y"]
        for vid in video_list:
            cmd.extend(["-i", os.path.abspath(vid)])

        filters = []
        concat_inputs = []
        fps_str = f"{target_fps:.6f}".rstrip("0").rstrip(".")
        for idx, info in enumerate(infos):
            filters.append(
                f"[{idx}:v]scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,"
                f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
                f"fps={fps_str},format=yuv420p,settb=AVTB,setpts=PTS-STARTPTS[v{idx}]"
            )
            concat_inputs.append(f"[v{idx}]")
            if any_audio:
                dur_sec = max(0.05, float(info["duration"] or 8.0))
                if info["has_audio"]:
                    if use_xfade:
                        # Align each audio clip length to its video duration so acrossfade stays in sync with xfade
                        filters.append(
                            f"[{idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                            f"apad,atrim=duration={dur_sec:.6f},asetpts=PTS-STARTPTS[a{idx}]"
                        )
                    else:
                        filters.append(
                            f"[{idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                            f"asetpts=PTS-STARTPTS[a{idx}]"
                        )
                else:
                    filters.append(
                        f"anullsrc=r=48000:cl=stereo,atrim=duration={dur_sec:.6f},asetpts=PTS-STARTPTS[a{idx}]"
                    )
                concat_inputs.append(f"[a{idx}]")

        n = len(video_list)
        if use_xfade:
            cur_v = "[v0]"
            cur_a = "[a0]"
            acc_dur = durations[0]
            for idx in range(1, n):
                offset = max(0.0, acc_dur - fade)
                out_v = "[outv]" if idx == n - 1 else f"[vx{idx}]"
                filters.append(
                    f"{cur_v}[v{idx}]xfade=transition={clean_trans}:duration={fade:.6f}:offset={offset:.6f}{out_v}"
                )
                if any_audio:
                    out_a = "[outa]" if idx == n - 1 else f"[ax{idx}]"
                    filters.append(f"{cur_a}[a{idx}]acrossfade=d={fade:.6f}:c1=tri:c2=tri{out_a}")
                    cur_a = out_a
                acc_dur = offset + durations[idx]
                cur_v = out_v
        elif any_audio:
            filters.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=1[outv][outa]")
        else:
            filters.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=0[outv]")

        cmd.extend([
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[outv]",
        ])
        if any_audio:
            cmd.extend(["-map", "[outa]", "-c:a", "aac", "-b:a", "192k"])
        cmd.extend([
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            "-preset",
            "fast",
            "-movflags",
            "+faststart",
            tmp_out,
        ])

        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if result.returncode != 0:
            raise Exception(f"Chi tiết lỗi từ FFmpeg:\n{result.stderr}")
        if not os.path.isfile(tmp_out) or os.path.getsize(tmp_out) < 1000:
            raise Exception("FFmpeg hoàn tất nhưng file ghép không hợp lệ.")
        os.replace(tmp_out, out_abs)
        return final_output_path
    except Exception as e:
        raise Exception(f"Lỗi khi ghép FFmpeg: {str(e)}")
    finally:
        if os.path.exists(tmp_out):
            try:
                os.remove(tmp_out)
            except OSError:
                pass
