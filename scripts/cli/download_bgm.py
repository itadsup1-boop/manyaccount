#!/usr/bin/env python3
"""Download royalty-free BGM tracks into assets/bgm/."""

from pathlib import Path
import subprocess

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BGM_DIR = PROJECT_ROOT / "assets" / "bgm"

QUERIES = {
    "Vui_ve": "happy upbeat no copyright background music",
    "Hoi_hop": "suspense dark no copyright background music",
    "Cam_dong": "sad emotional piano no copyright background music",
    "Kich_tinh": "epic action no copyright background music",
    "Nhe_nhang": "chill lofi hiphop no copyright background music",
    "Trung_tinh": "corporate inspiring no copyright background music",
}


def main() -> None:
    BGM_DIR.mkdir(parents=True, exist_ok=True)
    for tone, query in QUERIES.items():
        print(f"Downloading {tone}...")
        cmd = [
            "yt-dlp",
            f"ytsearch3:{query}",
            "--match-filter", "duration < 240",
            "-x", "--audio-format", "mp3",
            "-o", f"{BGM_DIR}/{tone}_%(id)s.%(ext)s",
        ]
        subprocess.run(cmd, check=False)


if __name__ == "__main__":
    main()
