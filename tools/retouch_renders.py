"""
Surgical photographic cleanup for 04_modular_kitchen.png and 08_spa_bathroom.png:
1. 04_modular_kitchen.png: Remove the hanging cloth/dowel in the top-left limewash
   wall using adjacent limewash plaster gradient + feathered blending.
2. 08_spa_bathroom.png: Crop leftward (1084x610 -> 1376x768) to eliminate the
   sheer curtains inside the right wet shower area while keeping the vanity,
   backlit mirror, frameless glass partition, brass shower fixtures, and
   bottom-left negative space intact.
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RENDERS = ROOT / "assets_src" / "renders"


def retouch_kitchen() -> None:
    p = RENDERS / "04_modular_kitchen.png"
    arr = np.asarray(Image.open(p).convert("RGB"), dtype=np.float32)
    h, w, _ = arr.shape  # 768 x 1376

    # Source clean limewash strip immediately to the right of the cloth (x=155..325)
    # Cloth + dowel + string occupies x=0..145, y=0..295
    src_patch = arr[0:320, 165:335, :].copy()
    # Mirror horizontally so lighting/plaster gradient matches the left edge naturally
    src_flipped = src_patch[:, ::-1, :]

    # Create smooth alpha mask covering x=0..155, y=0..305 with 30px feather
    mask = np.zeros((320, 170), dtype=np.float32)
    mask[0:275, 0:132] = 1.0
    # Horizontal feather (x=132..165)
    for x in range(132, 165):
        mask[0:275, x] = 1.0 - (x - 132) / 33.0
    # Vertical feather (y=275..310)
    for y in range(275, 310):
        vy = 1.0 - (y - 275) / 35.0
        mask[y, :] = mask[274, :] * vy

    # Match column-wise brightness near the blend boundary so there is zero seam
    target_region = arr[0:320, 0:170, :]
    # Compare clean vertical strip at y=285..315, x=0..130 vs src_flipped
    t_mean = arr[295:320, 10:120, :].mean(axis=(0, 1))
    s_mean = src_flipped[295:320, 10:120, :].mean(axis=(0, 1))
    tone_adj = src_flipped * np.clip(t_mean / np.maximum(s_mean, 1.0), 0.92, 1.08)

    m3 = mask[:, :, None]
    arr[0:320, 0:170, :] = m3 * tone_adj + (1.0 - m3) * target_region
    out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    out.save(p, "PNG")
    print(f"Retouched {p.name}: clean limewash top-left corner ({out.size})")


def retouch_bathroom() -> None:
    p = RENDERS / "08_spa_bathroom.png"
    im = Image.open(p).convert("RGB")
    # Crop x=0..1084, y=14..624 (1084x610 -> ~16:9) excluding the right shower curtains completely
    # Double check: in 1376x768 image, shower rain head is around x=960..1015, glass divider around x=870,
    # curtains start around x=1095! So x=0..1084 keeps the full rain shower + handheld mixer cleanly!
    crop_w = 1084
    crop_h = int(round(crop_w * 768 / 1376))  # 605
    y0 = 24
    cropped = im.crop((0, y0, crop_w, y0 + crop_h))
    out = cropped.resize((1376, 768), Image.Resampling.LANCZOS)
    out.save(p, "PNG")
    print(f"Retouched {p.name}: cropped out wet-zone curtains -> ({out.size})")


if __name__ == "__main__":
    retouch_kitchen()
    retouch_bathroom()
