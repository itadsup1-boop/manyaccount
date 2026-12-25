"""Render approved picture ranges against recorded narration, without remote services."""
from __future__ import annotations

import math
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from shared.core.video.ffmpeg_utils import ffmpeg_command, ffprobe_command
from shared.core.video.video_encoding import final_output_args
from shared.core.video.video_qa import verify_audio_subtitle_sync

FONT_DIR = Path(__file__).resolve().parents[3] / "assets" / "font"
FONT = FONT_DIR / "Inter_18pt-Bold.ttf"
NAVY = "#0B1729"
WHITE = "#F4F7FC"
MINT = "#53E2C4"


def _font(size):
    return ImageFont.truetype(str(FONT), size)


def _stamp(cs):
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def caption_groups(text):
    """Balance two-line cards, preferring sentence boundaries and avoiding orphans."""
    words = text.split()
    font = _font(57)
    n = len(words)
    best = {n: (0, [])}
    for start in range(n - 1, -1, -1):
        options = []
        for stop in range(start + 1, min(n, start + 13) + 1):
            if stop not in best:
                continue
            count = stop - start
            boundary = words[stop - 1].endswith((".", ",", "!", "?", ";"))
            cost = (count - 9) ** 2 + (0 if boundary else 10)
            if count < 4:
                cost += 70
            for mid in range(start + 1, stop + 1):
                if max(mid - start, stop - mid) > 7:
                    continue
                lines = [" ".join(words[start:mid]), " ".join(words[mid:stop])]
                widths = [font.getlength(line) for line in lines]
                if max(widths) > 805:
                    continue
                balance = abs(widths[0] - widths[1]) / 70 if lines[1] else 0
                if words[mid - 1].endswith((".", ",", "!", "?")):
                    balance -= 4
                options.append((cost + balance + best[stop][0],
                                [[line for line in lines if line]] + best[stop][1]))
        if options:
            best[start] = min(options, key=lambda x: x[0])
    if not words or 0 not in best:
        raise ValueError("Caption cannot fit inside the safe zone")
    return best[0][1]


def write_script_captions(beats, path, durations, *, offset=0):
    """One contiguous centisecond clock. Respect each measured audio boundary."""
    from shared.modules.subtitle_renderer import _get_ass_header

    lines = [_get_ass_header(font_size=64, margin_v=338, margin_l=80, margin_r=170,
                             font_name="Inter", hex_color="#FFFFFF", outline=3, text_align="left")]
    cur = float(offset)
    for beat, seconds in zip(beats, durations, strict=True):
        parts = caption_groups(beat["voice_over"])
        if not parts or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("Invalid narration or duration")
        weights = [sum(len(line.split()) for line in group) for group in parts]
        start = round(cur * 100)
        for i, group in enumerate(parts):
            end = round(100 * (cur + seconds * sum(weights[:i + 1]) / sum(weights)))
            if end <= start:
                raise ValueError("Narration interval too short")
            text = r"\N".join(re.sub(r"[{}\\]", "", part) for part in group)
            lines.append(f"Dialogue: 0,{_stamp(start)},{_stamp(end)},Default,,0,0,0,,{text}\n")
            start = end
        cur += seconds
    Path(path).write_text("".join(lines), encoding="utf-8")
    if not verify_audio_subtitle_sync(cur, str(path))["sync_ok"]:
        raise ValueError("Invalid subtitle timing")
    return str(path)


def _heading(draw, text, y, max_size=66):
    for size in range(max_size, 29, -2):
        font = _font(size)
        words = text.split()
        lines = [""]
        for word in words:
            proposal = (lines[-1] + " " + word).strip()
            if font.getlength(proposal) > 845:
                lines.append(word)
            else:
                lines[-1] = proposal
        if len(lines) <= 2 and all(font.getlength(line) <= 845 for line in lines):
            for j, line in enumerate(lines):
                draw.text((78, y + j * (size + 10)), line, font=font, fill=WHITE, anchor="lt")
            return
    raise ValueError("Shorten the scene heading")


def _panel(beat, i, count, source, category, photo=None):
    panel = Image.new("RGB", (1080, 1920), NAVY)
    d = ImageDraw.Draw(panel)
    d.rectangle((0, 0, 1079, 1320), fill="#10253B")
    d.rectangle((0, 1320, 1079, 1326), fill=MINT)
    if photo:
        with Image.open(photo) as raw:
            image = ImageOps.exif_transpose(raw).convert("RGB")
            fitted = ImageOps.contain(image, (1032, 832), Image.Resampling.LANCZOS)
            panel.paste(fitted, ((1080 - fitted.width) // 2, 827 - fitted.height // 2))
        d.rounded_rectangle((78, 120, 95, 162), radius=6, fill=MINT)
        d.text((115, 122), category.upper(), font=_font(37), fill=MINT, anchor="lt")
        _heading(d, beat.get("on_screen_text") or category, 215)
        d.text((78, 1256), beat.get("stat_label", ""), font=_font(36), fill=MINT, anchor="lt")
    else:
        # Side rails stay outside the entire source image.
        for x in (36, 1034):
            d.rectangle((x, 55, x + 5, 1250), fill="#20435B")
            d.rectangle((x, 55, x + 5, 55 + int(1195 * (i + 1) / count)), fill=MINT)
    d.text((80, 1375), category.upper(), font=_font(32), fill=MINT, anchor="lt")
    d.text((900, 1375), f"{i + 1:02} / {count:02}", font=_font(32), fill=MINT, anchor="rt")
    d.line((80, 1640, 994, 1640), fill="#33475C", width=3)
    d.text((80, 1685), source, font=_font(29), fill="#B4C9DA", anchor="lt")
    _heading(d, beat.get("chapter", ""), 1765, 41)
    return panel


def get_editorial_plan(content, source, *, photos=False):
    """Opt in per job. Never infer evidence or the clean status of an unknown source."""
    plan = content.get("editorial_plan")
    if not isinstance(plan, dict) or plan.get("mode") != "narrated_cut":
        return None
    beats = content.get("beats") or []
    if not beats or any(not row.get("voice_over") for row in beats):
        raise ValueError("Missing narration in cut list")
    if not photos and any(not row.get("source_range") for row in beats):
        raise ValueError("Missing source_range in cut list")
    result = {"source": str(source or "").strip(), "category": str(plan.get("category") or "Đời sống")}
    if not photos:
        result["wide"] = plan.get("wide") is True
        result["active_rect"] = plan.get("active_rect")
    return result


def render_editorial_cut(output, beats, voice_files, *, category, source, video=None, photos=None,
                         wide=False, active_rect=None):
    """Use measured beat durations and local media only. Keep an uncropped context view."""
    if bool(video) == bool(photos) or not beats or not voice_files:
        raise ValueError("Expected narration and exactly one visual source")
    if photos and len(photos) != len(beats):
        raise ValueError("Expected one photo for each beat")
    durations = [float(b["duration_hint"]) for b in beats]
    if not all(math.isfinite(d) and d >= 1 / 30 for d in durations):
        raise ValueError("Invalid beat duration")
    def length(file):
        media = Path(file).resolve(strict=True)
        result = subprocess.check_output(ffprobe_command(
            "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(media)
        ), text=True, timeout=20)
        return float(result.strip())

    audio_length = sum(length(file) for file in voice_files)
    if len(voice_files) == 2 and len(beats) >= 2:
        hook = length(voice_files[0])
        scale = (audio_length - hook) / sum(durations[1:])
        durations = [hook, *(d * scale for d in durations[1:])]
    elif abs(audio_length - sum(durations)) > 0.12:
        raise ValueError("The cut list does not match the measured narration length")
    source_length = length(video) if video else 0
    dest = Path(output).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="cut_") as folder:
        tmp = Path(folder)
        write_script_captions(beats, tmp / "captions.ass", durations)
        args = ["-y", "-loglevel", "error", "-filter_complex_threads", "3"]
        graph = []
        idx = 0
        elapsed = 0
        for i, (beat, duration) in enumerate(zip(beats, durations)):
            panel = _panel(beat, i, len(beats), source, category, photos[i] if photos else None)
            panel.save(tmp / f"{i}.png", compress_level=1)
            frames = round((elapsed + duration) * 30) - round(elapsed * 30)
            elapsed += duration
            args += ["-loop", "1", "-framerate", "30", "-i", f"{i}.png"]
            graph.append(f"[{idx}:v]trim=end_frame={frames},setpts=PTS-STARTPTS,format=yuv420p[p{i}]")
            idx += 1
            if video:
                start, end = map(float, beat["source_range"])
                if not 0 <= start < end <= source_length + 0.04:
                    raise ValueError("Invalid source range")
                args += ["-threads", "2", "-ss", str(start), "-t", str(end - start),
                         "-i", str(Path(video).resolve())]
                chain = f"[{idx}:v]setpts=(PTS-STARTPTS)*{duration/(end-start):.9f},fps=30,"
                if active_rect:
                    x, y, w, h = active_rect
                    chain += f"crop={int(w)}:{int(h)}:{int(x)}:{int(y)},"
                chain += f"tpad=stop_mode=clone:stop_duration=0.25,trim=end_frame={frames},setsar=1"
                if wide:
                    focus = max(0, min(1, float(beat.get("focus_x", .5))))
                    graph += [
                        chain + f",split=2[context{i}][detail{i}]",
                        f"[context{i}]scale=1080:608[full{i}]",
                        f"[detail{i}]crop=trunc(ih*0.88/2)*2:trunc(ih*0.58/2)*2:(iw-ow)*{focus}:(ih-oh)*0.55,scale=1080:710[zoom{i}]",
                        f"[p{i}][full{i}]overlay=0:0[base{i}]",
                        f"[base{i}][zoom{i}]overlay=0:610[v{i}]",
                    ]
                else:
                    graph += [chain + f",scale=1080:1320:force_original_aspect_ratio=decrease:"
                              f"force_divisible_by=2:flags=lanczos,setsar=1[pic{i}]",
                              f"[p{i}][pic{i}]overlay=(W-w)/2:(1320-h)/2[v{i}]"]
                idx += 1
            else:
                graph.append(f"[p{i}]null[v{i}]")
        graph.append("".join(f"[v{i}]" for i in range(len(beats))) + f"concat=n={len(beats)}:v=1:a=0[all]")
        graph.append(f"color=c=0x53E2C4:s=1080x8:r=30:d={elapsed+.1}[bar]")
        graph.append(f"[all][bar]overlay=x='-W+W*t/{elapsed}':y=1636:shortest=1[progress]")
        graph.append(f"[progress]subtitles=captions.ass:fontsdir='{FONT_DIR}'[v]")
        for j, file in enumerate(voice_files):
            args += ["-i", str(Path(file).resolve())]
            graph.append(f"[{idx+j}:a]aresample=48000,aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[a{j}]")
        graph.append("".join(f"[a{j}]" for j in range(len(voice_files))) +
                     f"concat=n={len(voice_files)}:v=0:a=1,loudnorm=I=-16:TP=-1.5:LRA=9[a]")
        cmd = ffmpeg_command(*args, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
                             *final_output_args(), "-threads", "6", "render.mp4")
        subprocess.run(cmd, cwd=folder, check=True, timeout=600)
        if abs(length(tmp / "render.mp4") - audio_length) > 0.12:
            raise RuntimeError("Output timeline drifted from narration")
        (tmp / "captions.ass").replace(dest.with_suffix(".ass"))
        (tmp / "render.mp4").replace(dest)
    return {"final_path": str(dest), "subtitle_ass_path": str(dest.with_suffix(".ass")),
            "source_credit_applied": True, "encode_passes": 1}
