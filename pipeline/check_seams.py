"""
Verify frame-to-frame pixel MSE at every clip handoff seam in build/norm_clip*.mp4.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path
import numpy as np
from PIL import Image


def extract_frame(video_path: Path, last: bool, out_png: Path) -> None:
    if last:
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-sseof", "-0.12", "-i", str(video_path),
            "-update", "1", str(out_png),
        ]
    else:
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(video_path),
            "-vf", "select=eq(n\\,0)", "-vframes", "1", str(out_png),
        ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_png.exists():
        raise RuntimeError(f"Failed extracting frame from {video_path}: {res.stderr}")


def main() -> int:
    work_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("build")
    clips = sorted(
        work_dir.glob("norm_clip*.mp4"),
        key=lambda p: int("".join(ch for ch in p.stem if ch.isdigit()) or 0),
    )
    if len(clips) < 2:
        print("Seam check: single clip only, skipping MSE check.")
        return 0

    max_mse = 0.0
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for i in range(len(clips) - 1):
            a_png = tmp / f"a_{i}.png"
            b_png = tmp / f"b_{i}.png"
            extract_frame(clips[i], last=True, out_png=a_png)
            extract_frame(clips[i + 1], last=False, out_png=b_png)
            arr_a = np.asarray(Image.open(a_png).convert("RGB"), dtype=np.float32)
            arr_b = np.asarray(Image.open(b_png).convert("RGB"), dtype=np.float32)
            mse = float(np.mean((arr_a - arr_b) ** 2))
            max_mse = max(max_mse, mse)
            status = "OK" if mse <= 350.0 else "HIGH_DRIFT (recommend adjusting trim)"
            print(f"  Seam {clips[i].name} -> {clips[i+1].name}: MSE = {mse:.2f} [{status}]")

    print(f"Max seam MSE: {max_mse:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
