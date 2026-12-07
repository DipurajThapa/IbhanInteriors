"""
Synthesize 4 continuous 24fps 1920x1080 MP4 clips (raw/clip1.mp4 .. raw/clip4.mp4)
starting INSIDE the designed Living & Dining Room (03_living_dining.png) and flowing
across all 7 interior rooms of the 3-BHK apartment concept:
  01. Living & Dining (03_living_dining.png)
  02. Balcony Sit-Out (02_balcony_entry.png)
  03. Parallel Modular Kitchen (04_modular_kitchen.png)
  04. Master Bedroom & Wardrobes (05_primary_bedroom.png)
  05. Second Bedroom (06_second_bedroom.png)
  06. Home Office & Guest Bedroom (07_third_bedroom_study.png)
  07. Dry-Wet Bathroom & Vanity (08_spa_bathroom.png)

Also exports 7 web-optimized 1280x720 WebP stills in site/assets/stills/.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RENDERS_DIR = ROOT / "assets_src" / "renders"
RAW_DIR = ROOT / "raw"
STILLS_DIR = ROOT / "site" / "assets" / "stills"

W, H = 1920, 1080
FPS = 24
STARTUP_HOLD_FRAMES = 6

STILL_NAMES = [
    ("03_living_dining.png", "01_living_dining.webp"),
    ("02_balcony_entry.png", "02_balcony.webp"),
    ("04_modular_kitchen.png", "03_kitchen.webp"),
    ("05_primary_bedroom.png", "04_primary_bedroom.webp"),
    ("06_second_bedroom.png", "05_second_bedroom.webp"),
    ("07_third_bedroom_study.png", "06_third_bedroom.webp"),
    ("08_spa_bathroom.png", "07_bathroom.webp"),
]


def _make_vignette(w: int, h: int, strength: float = 0.04) -> np.ndarray:
    y = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    x = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    r2 = np.clip((x * x + y * y) * 0.5, 0.0, 1.0)
    return (1.0 - strength * (r2 ** 1.4))[:, :, None]


VIGNETTE_1080 = _make_vignette(W, H, strength=0.04)


def harmonize_warm_daylight(im: Image.Image) -> Image.Image:
    arr = np.asarray(im, dtype=np.float32)
    mean_rgb = arr.mean(axis=(0, 1))
    target_mean = np.array([154.0, 143.0, 126.0], dtype=np.float32)
    gain = np.clip(target_mean / np.maximum(mean_rgb, 1.0), 0.90, 1.12)
    blended_gain = 1.0 + 0.45 * (gain - 1.0)
    out = np.clip(arr * blended_gain[None, None, :], 0.0, 255.0).astype(np.uint8)
    return Image.fromarray(out)


def load_cover(path: Path, target_w: int = W, target_h: int = H) -> Image.Image:
    im = Image.open(path).convert("RGB")
    sw, sh = im.size
    scale = max(target_w / sw, target_h / sh)
    nw, nh = int(round(sw * scale)), int(round(sh * scale))
    im = im.resize((nw, nh), Image.Resampling.LANCZOS)
    left = (nw - target_w) // 2
    top = (nh - target_h) // 2
    cropped = im.crop((left, top, left + target_w, top + target_h))
    return harmonize_warm_daylight(cropped)


def ease_in_out(t: float) -> float:
    return 0.5 - 0.5 * np.cos(np.pi * np.clip(t, 0.0, 1.0))


def ken_burns_frame(
    base: Image.Image,
    t: float,
    z0: float,
    z1: float,
    px0: float,
    px1: float,
    py0: float,
    py1: float,
) -> np.ndarray:
    e = ease_in_out(t)
    z = z0 + (z1 - z0) * e
    px = px0 + (px1 - px0) * e
    py = py0 + (py1 - py0) * e

    crop_w = W / z
    crop_h = H / z
    cx = W * 0.5 + px * (W - crop_w) * 0.5
    cy = H * 0.5 + py * (H - crop_h) * 0.5

    x0 = max(0.0, min(W - crop_w, cx - crop_w * 0.5))
    y0 = max(0.0, min(H - crop_h, cy - crop_h * 0.5))
    cropped = base.transform(
        (W, H),
        Image.Transform.EXTENT,
        (x0, y0, x0 + crop_w, y0 + crop_h),
        resample=Image.Resampling.BICUBIC,
    )
    arr = np.asarray(cropped, dtype=np.float32) * VIGNETTE_1080
    return np.clip(arr, 0, 255).astype(np.uint8)


def render_segment(img: Image.Image, n_frames: int, motion: tuple[float, float, float, float, float, float]) -> list[np.ndarray]:
    z0, z1, px0, px1, py0, py1 = motion
    return [
        ken_burns_frame(img, i / max(1, n_frames - 1), z0, z1, px0, px1, py0, py1)
        for i in range(n_frames)
    ]


def crossfade_pair(seg_a: list[np.ndarray], seg_b: list[np.ndarray], overlap: int = 20) -> list[np.ndarray]:
    if overlap <= 0:
        return seg_a + seg_b
    head = seg_a[:-overlap]
    tail = seg_b[overlap:]
    mid = []
    for k in range(overlap):
        alpha = ease_in_out((k + 1) / (overlap + 1))
        a = seg_a[-overlap + k].astype(np.float32)
        b = seg_b[k].astype(np.float32)
        blended = np.clip((1.0 - alpha) * a + alpha * b, 0, 255).astype(np.uint8)
        mid.append(blended)
    return head + mid + tail


def write_mp4(frames: list[np.ndarray], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "15",
        "-pix_fmt", "yuv420p", str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for fr in frames:
        proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed writing {out_path} with code {rc}")


def export_stills() -> None:
    STILLS_DIR.mkdir(parents=True, exist_ok=True)
    for old in STILLS_DIR.glob("*.webp"):
        old.unlink()
    for src_name, dst_name in STILL_NAMES:
        src = RENDERS_DIR / src_name
        if not src.exists():
            raise FileNotFoundError(f"Missing render: {src}")
        im = load_cover(src, 1280, 720)
        im.save(STILLS_DIR / dst_name, "WEBP", quality=84, method=4)
    print(f"Exported {len(STILL_NAMES)} interior stills -> {STILLS_DIR}")


def main() -> None:
    export_stills()
    imgs = [load_cover(RENDERS_DIR / src_name, W, H) for src_name, _ in STILL_NAMES]
    # imgs[0]=Living&Dining, imgs[1]=Balcony, imgs[2]=Kitchen,
    # imgs[3]=PrimaryBed, imgs[4]=SecondBed, imgs[5]=Study, imgs[6]=Bath

    # Clip 1: Living & Dining -> Balcony Sit-Out
    c1_a = render_segment(imgs[0], 72, (1.00, 1.12, -0.20, 0.22, 0.04, -0.04))
    c1_b = render_segment(imgs[1], 70, (1.02, 1.12, 0.16, 0.00, 0.06, 0.00))
    c1_body = crossfade_pair(c1_a, c1_b, overlap=20)
    c1_frames = [c1_body[0]] * STARTUP_HOLD_FRAMES + c1_body

    # Clip 2: Balcony -> Parallel Modular Kitchen
    c2_lead = render_segment(imgs[1], 22, (1.12, 1.15, 0.00, 0.00, 0.00, -0.04))
    c2_lead[0] = c1_frames[-1].copy()
    c2_a = render_segment(imgs[2], 96, (1.00, 1.13, 0.22, -0.16, 0.04, -0.04))
    c2_body = crossfade_pair(c2_lead, c2_a, overlap=18)
    c2_frames = [c2_body[0]] * STARTUP_HOLD_FRAMES + c2_body

    # Clip 3: Kitchen exit -> Master Bedroom -> Second Bedroom
    c3_lead = render_segment(imgs[2], 22, (1.13, 1.16, -0.16, -0.06, -0.04, 0.00))
    c3_lead[0] = c2_frames[-1].copy()
    c3_a = render_segment(imgs[3], 68, (1.00, 1.12, -0.24, 0.20, 0.04, -0.04))
    c3_b = render_segment(imgs[4], 66, (1.02, 1.12, 0.22, -0.18, 0.00, 0.04))
    c3_body = crossfade_pair(crossfade_pair(c3_lead, c3_a, overlap=16), c3_b, overlap=20)
    c3_frames = [c3_body[0]] * STARTUP_HOLD_FRAMES + c3_body

    # Clip 4: Second Bedroom -> Home Office & Guest Bedroom -> Dry-Wet Bathroom
    c4_lead = render_segment(imgs[4], 22, (1.12, 1.15, -0.18, -0.06, 0.04, 0.00))
    c4_lead[0] = c3_frames[-1].copy()
    c4_a = render_segment(imgs[5], 68, (1.00, 1.12, -0.24, 0.22, -0.04, 0.04))
    c4_b = render_segment(imgs[6], 68, (1.02, 1.13, 0.18, -0.08, 0.04, -0.04))
    c4_body = crossfade_pair(crossfade_pair(c4_lead, c4_a, overlap=16), c4_b, overlap=20)
    c4_frames = [c4_body[0]] * STARTUP_HOLD_FRAMES + c4_body

    for idx, frames in enumerate((c1_frames, c2_frames, c3_frames, c4_frames), start=1):
        out = RAW_DIR / f"clip{idx}.mp4"
        write_mp4(frames, out)
        print(f"Wrote {out.name}: {len(frames)} frames ({len(frames)/FPS:.2f}s)")


if __name__ == "__main__":
    main()
