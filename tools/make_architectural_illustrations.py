"""
Generate 2x-supersampled (2752x1536 -> Lanczos 1376x768) warm architectural
perspective illustrations for rooms 05, 06, and 08, matching the warm-ivory
limewash, fluted Indian teak, cream terrazzo, brushed brass, and golden
afternoon sunlight palette of the existing architectural renders.

Each room preserves explicit unobstructed negative space for desktop callouts:
- 05_primary_bedroom.png: top-left calm ceiling & plaster wall
- 06_second_bedroom.png: top-right calm plaster wall & ceiling
- 08_spa_bathroom.png: bottom-left calm terrazzo floor & plain limewash wall
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "assets_src" / "renders"

W2, H2 = 2752, 1536
W, H = 1376, 768

# Palette sampled from 02/03/04/07 renders
WALL_LIGHT = (232, 223, 209)
WALL_MID = (218, 206, 189)
WALL_SHADE = (196, 182, 164)
CEIL_LIGHT = (238, 231, 220)
CEIL_SHADE = (212, 201, 184)
FLOOR_BASE = (224, 214, 198)
FLOOR_SHADE = (198, 186, 168)
TEAK_LIGHT = (168, 114, 68)
TEAK_MID = (138, 88, 48)
TEAK_DARK = (96, 58, 29)
TAUPE_LIGHT = (190, 177, 160)
TAUPE_MID = (166, 152, 134)
TAUPE_SHADE = (138, 125, 109)
LINEN_WHITE = (244, 239, 230)
LINEN_SHADE = (215, 206, 192)
BRASS = (182, 146, 78)
BRASS_DARK = (128, 98, 46)
INK = (68, 55, 45)
SUN_WARM = (255, 241, 206)


def make_canvas() -> Image.Image:
    return Image.new("RGB", (W2, H2), WALL_LIGHT)


def add_limewash_and_terrazzo(img: Image.Image, floor_y: int, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    arr = np.asarray(img, dtype=np.float32)

    # Subtle limewash mottling on walls
    noise_low = rng.normal(0.0, 5.5, (H2 // 16, W2 // 16, 1))
    noise_img = Image.fromarray(np.clip(noise_low[:, :, 0] + 128, 0, 255).astype(np.uint8)).resize(
        (W2, H2), Image.Resampling.BICUBIC
    )
    mottle = (np.asarray(noise_img, dtype=np.float32) - 128.0)[:, :, None] * 0.45

    # Fine plaster grain
    fine = rng.normal(0.0, 2.2, (H2, W2, 1))
    arr = arr + mottle + fine

    # Subtle terrazzo speckles below floor_y
    if floor_y < H2:
        speck = rng.random((H2 - floor_y, W2))
        warm_dots = speck > 0.992
        dark_dots = (speck > 0.986) & (speck <= 0.992)
        sub = arr[floor_y:, :]
        sub[warm_dots] = sub[warm_dots] + np.array([16, 14, 10], dtype=np.float32)
        sub[dark_dots] = sub[dark_dots] - np.array([22, 20, 18], dtype=np.float32)

    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def add_sunbeam(img: Image.Image, poly: list[tuple[int, int]], intensity: float = 0.22) -> Image.Image:
    overlay = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.polygon(poly, fill=(*SUN_WARM, int(255 * intensity)))
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=42))
    base = img.convert("RGBA")
    return Image.alpha_composite(base, overlay).convert("RGB")


def draw_fluted_panel(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, pitch: int = 16) -> None:
    draw.rectangle([x0, y0, x1, y1], fill=TEAK_MID, outline=INK, width=2)
    for x in range(x0 + 4, x1 - 4, pitch):
        draw.rectangle([x, y0 + 2, x + pitch // 2, y1 - 2], fill=TEAK_LIGHT)
        draw.line([(x + pitch // 2 + 2, y0 + 2), (x + pitch // 2 + 2, y1 - 2)], fill=TEAK_DARK, width=3)


def draw_sheer_curtains(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, folds: int = 12) -> None:
    # Window sky & greenery backdrop
    draw.rectangle([x0, y0, x1, y1], fill=(246, 237, 216), outline=INK, width=3)
    # Soft Kolkata foliage outside window
    green_y = y0 + int((y1 - y0) * 0.52)
    draw.rectangle([x0 + 10, green_y, x1 - 10, y1 - 16], fill=(162, 178, 144))
    draw.rectangle([x0 + 10, green_y + 40, x1 - 10, y1 - 16], fill=(134, 152, 118))
    # Mullions
    mx = (x0 + x1) // 2
    draw.line([(mx, y0), (mx, y1)], fill=(120, 112, 102), width=6)
    draw.line([(x0, y0 + int((y1 - y0) * 0.65)), (x1, y0 + int((y1 - y0) * 0.65))], fill=(120, 112, 102), width=6)
    # Left and right sheer linen panels
    panel_w = int((x1 - x0) * 0.24)
    for side_x0, side_x1 in [(x0 - 24, x0 + panel_w), (x1 - panel_w, x1 + 24)]:
        draw.rectangle([side_x0, y0 - 12, side_x1, y1 + 12], fill=LINEN_WHITE, outline=(180, 172, 160), width=2)
        step = max(14, (side_x1 - side_x0) // folds)
        for fx in range(side_x0 + step // 2, side_x1, step):
            draw.line([(fx, y0 - 10), (fx, y1 + 10)], fill=LINEN_SHADE, width=5)


def finalize_save(img: Image.Image, out_name: str) -> None:
    out_path = OUT_DIR / out_name
    final = img.resize((W, H), Image.Resampling.LANCZOS)
    final.save(out_path, "PNG")
    print(f"Saved architectural illustration -> {out_path} ({final.size})")


def build_primary_bedroom() -> None:
    """Room 05: Primary Bedroom — unobstructed negative space in top-left."""
    img = make_canvas()
    d = ImageDraw.Draw(img)

    # Perspective room shell: left wall ends at x=460, back wall x=460..2200, right wall x=2200..2752
    # Ceiling
    d.polygon([(0, 0), (W2, 0), (2200, 260), (460, 260)], fill=CEIL_LIGHT)
    # Cove ceiling recess on back wall
    d.polygon([(460, 260), (2200, 260), (2160, 295), (500, 295)], fill=(250, 236, 206))
    # Left wall (plain calm limewash in top-left for caption clearance!)
    d.polygon([(0, 0), (460, 260), (460, 1120), (0, 1440)], fill=WALL_MID)
    # Back wall
    d.rectangle([460, 295, 2200, 1120], fill=WALL_LIGHT)
    # Right wall
    d.polygon([(2200, 260), (W2, 0), (W2, 1480), (2200, 1120)], fill=WALL_SHADE)
    # Terrazzo floor
    d.polygon([(0, 1440), (460, 1120), (2200, 1120), (W2, 1480), (W2, H2), (0, H2)], fill=FLOOR_BASE)
    # Floor joint lines
    d.line([(460, 1120), (0, 1440)], fill=INK, width=2)
    d.line([(2200, 1120), (W2, 1480)], fill=INK, width=2)
    d.line([(460, 1120), (2200, 1120)], fill=INK, width=2)
    d.line([(1040, 1120), (760, H2)], fill=(195, 184, 168), width=2)
    d.line([(1620, 1120), (1920, H2)], fill=(195, 184, 168), width=2)

    # Tall sunlit window on lower-middle left wall (keeps top-left x=0..720 y=0..460 calm!)
    draw_sheer_curtains(d, 520, 360, 860, 1080, folds=8)

    # Fluted teak headboard feature wall behind bed (x=960..1920)
    draw_fluted_panel(d, 960, 340, 1920, 1120, pitch=18)

    # Woven jute rug under bed
    d.polygon([(820, 1210), (2060, 1210), (2240, 1470), (660, 1470)], fill=(194, 173, 144), outline=INK, width=2)

    # Upholstered low-profile king bed
    # Headboard cushion
    d.rounded_rectangle([1040, 680, 1840, 960], radius=18, fill=TAUPE_LIGHT, outline=INK, width=3)
    # Mattress & crisp ivory linen duvet
    d.polygon([(1040, 940), (1840, 940), (1920, 1280), (960, 1280)], fill=LINEN_WHITE, outline=INK, width=3)
    d.polygon([(960, 1280), (1920, 1280), (1920, 1370), (960, 1370)], fill=LINEN_SHADE, outline=INK, width=3)
    # Warm taupe throw blanket across lower bed
    d.polygon([(982, 1120), (1898, 1120), (1920, 1275), (960, 1275)], fill=TAUPE_MID, outline=INK, width=2)
    # Pillows
    for px0, px1 in [(1110, 1410), (1470, 1770)]:
        d.rounded_rectangle([px0, 770, px1, 920], radius=24, fill=LINEN_WHITE, outline=INK, width=2)
        d.rounded_rectangle([px0 + 30, 815, px1 - 30, 925], radius=18, fill=(235, 226, 210), outline=INK, width=2)
    # Teak bed legs
    d.rectangle([990, 1370, 1030, 1415], fill=TEAK_DARK, outline=INK, width=2)
    d.rectangle([1850, 1370, 1890, 1415], fill=TEAK_DARK, outline=INK, width=2)

    # Floating teak bedside tables + aged brass pendant/sconce lamps
    for nx0, nx1, lx in [(880, 1010, 945), (1870, 2000, 1935)]:
        d.rectangle([nx0, 950, nx1, 1050], fill=TEAK_MID, outline=INK, width=2)
        d.line([(lx, 295), (lx, 720)], fill=BRASS_DARK, width=4)
        d.ellipse([lx - 26, 720, lx + 26, 772], fill=BRASS, outline=INK, width=2)

    # Floor-to-ceiling flush matte warm-taupe wardrobes along right wall
    wardrobe_poly = [(2220, 275), (2660, 80), (2660, 1405), (2220, 1120)]
    d.polygon(wardrobe_poly, fill=TAUPE_LIGHT, outline=INK, width=3)
    # Vertical wardrobe door seams + long brushed brass pulls
    for frac in (0.25, 0.50, 0.75):
        wx = int(2220 + (2660 - 2220) * frac)
        wy_top = int(275 + (80 - 275) * frac)
        wy_bot = int(1120 + (1405 - 1120) * frac)
        d.line([(wx, wy_top), (wx, wy_bot)], fill=INK, width=2)
        ymid = (wy_top + wy_bot) // 2
        d.line([(wx - 12, ymid - 90), (wx - 12, ymid + 90)], fill=BRASS, width=7)

    # Plant in terracotta pot near window
    d.polygon([(520, 1020), (610, 1020), (595, 1135), (535, 1135)], fill=(182, 132, 98), outline=INK, width=2)
    for dx, dy in [(-45, -90), (0, -120), (48, -80), (-25, -50), (35, -45)]:
        d.ellipse([565 + dx - 32, 1000 + dy - 22, 565 + dx + 32, 1000 + dy + 22], fill=(108, 134, 86), outline=INK, width=2)

    img = add_limewash_and_terrazzo(img, 1120, seed=501)
    img = add_sunbeam(img, [(640, 420), (1480, 1120), (1760, 1420), (620, 1380)], intensity=0.16)
    finalize_save(img, "05_primary_bedroom.png")


def build_second_bedroom() -> None:
    """Room 06: Second Bedroom (Parents'/Guest Suite) — unobstructed negative space in top-right."""
    img = make_canvas()
    d = ImageDraw.Draw(img)

    # Room shell (camera angled slightly left so right wall & ceiling top-right are serene negative space)
    d.polygon([(0, 0), (W2, 0), (2260, 250), (480, 250)], fill=CEIL_LIGHT)
    d.polygon([(0, 0), (480, 250), (480, 1120), (0, 1460)], fill=WALL_SHADE)
    d.rectangle([480, 250, 2260, 1120], fill=WALL_LIGHT)
    # Calm right limewash wall (top-right negative space!)
    d.polygon([(2260, 250), (W2, 0), (W2, 1460), (2260, 1120)], fill=WALL_MID)
    # Terrazzo floor
    d.polygon([(0, 1460), (480, 1120), (2260, 1120), (W2, 1460), (W2, H2), (0, H2)], fill=FLOOR_BASE)
    d.line([(480, 1120), (2260, 1120)], fill=INK, width=2)
    d.line([(480, 1120), (0, 1460)], fill=INK, width=2)
    d.line([(2260, 1120), (W2, 1460)], fill=INK, width=2)

    # Cane-inset Indian teak wardrobes on left wall (x=90..460)
    d.polygon([(90, 90), (460, 270), (460, 1120), (90, 1385)], fill=TEAK_MID, outline=INK, width=3)
    for frac0, frac1 in [(0.08, 0.46), (0.52, 0.92)]:
        x0 = int(90 + (460 - 90) * frac0)
        x1 = int(90 + (460 - 90) * frac1)
        yt0 = int(90 + (270 - 90) * frac0) + 55
        yt1 = int(90 + (270 - 90) * frac1) + 55
        yb0 = int(1385 + (1120 - 1385) * frac0) - 95
        yb1 = int(1385 + (1120 - 1385) * frac1) - 95
        # Woven cane inset panel
        d.polygon([(x0, yt0), (x1, yt1), (x1, yb1), (x0, yb0)], fill=(214, 192, 152), outline=INK, width=2)
        for gx in range(x0 + 18, x1 - 12, 22):
            d.line([(gx, yt0 + 20), (gx, yb0 - 20)], fill=(176, 150, 108), width=2)
        # Brass pull
        d.ellipse([x1 - 24, (yt1 + yb1) // 2 - 10, x1 - 6, (yt1 + yb1) // 2 + 10], fill=BRASS, outline=INK, width=2)

    # Sunlit window on back-left (x=620..1020)
    draw_sheer_curtains(d, 620, 320, 1020, 1060, folds=9)

    # Framed minimal linen artwork above headboard (kept below y=620 and center-left so top-right is completely open)
    d.rectangle([1340, 460, 1620, 670], fill=LINEN_WHITE, outline=TEAK_DARK, width=8)
    d.ellipse([1425, 515, 1535, 625], fill=(208, 190, 166))

    # Woven dhurrie rug
    d.polygon([(940, 1200), (2060, 1200), (2220, 1460), (780, 1460)], fill=(204, 194, 178), outline=INK, width=2)
    for ry in (1255, 1320, 1390):
        d.line([(870, ry), (2130, ry)], fill=(154, 134, 112), width=4)

    # Teak bed frame + crisp linen bedding
    d.rounded_rectangle([1140, 720, 1840, 960], radius=14, fill=TEAK_LIGHT, outline=INK, width=3)
    d.polygon([(1140, 930), (1840, 930), (1910, 1280), (1070, 1280)], fill=LINEN_WHITE, outline=INK, width=3)
    d.polygon([(1070, 1280), (1910, 1280), (1910, 1360), (1070, 1360)], fill=LINEN_SHADE, outline=INK, width=3)
    d.polygon([(1086, 1135), (1894, 1135), (1910, 1275), (1070, 1275)], fill=(196, 166, 132), outline=INK, width=2)
    for px0, px1 in [(1200, 1460), (1520, 1780)]:
        d.rounded_rectangle([px0, 790, px1, 920], radius=22, fill=LINEN_WHITE, outline=INK, width=2)

    # Warm brass reading sconces flanking headboard
    for sx in (1060, 1920):
        d.rectangle([sx - 12, 680, sx + 12, 730], fill=BRASS, outline=INK, width=2)
        d.polygon([(sx - 28, 765), (sx + 28, 765), (sx + 18, 725), (sx - 18, 725)], fill=(246, 224, 170), outline=INK, width=2)
        d.rectangle([sx - 48, 950, sx + 48, 1055], fill=TEAK_MID, outline=INK, width=2)

    img = add_limewash_and_terrazzo(img, 1120, seed=602)
    img = add_sunbeam(img, [(760, 360), (1540, 1120), (1780, 1420), (740, 1380)], intensity=0.15)
    finalize_save(img, "06_second_bedroom.png")


def build_spa_bathroom() -> None:
    """Room 08: Contemporary Spa Bathroom — unobstructed negative space in bottom-left."""
    img = make_canvas()
    d = ImageDraw.Draw(img)

    # Room shell: calm warm terrazzo/limewash left wall & floor in bottom-left for CTA card clearance
    d.polygon([(0, 0), (W2, 0), (2280, 240), (540, 240)], fill=CEIL_LIGHT)
    d.polygon([(0, 0), (540, 240), (540, 1100), (0, 1480)], fill=WALL_MID)
    d.rectangle([540, 240, 2280, 1100], fill=WALL_LIGHT)
    d.polygon([(2280, 240), (W2, 0), (W2, 1480), (2280, 1100)], fill=WALL_SHADE)
    d.polygon([(0, 1480), (540, 1100), (2280, 1100), (W2, 1480), (W2, H2), (0, H2)], fill=FLOOR_BASE)

    # Large-format matte terrazzo wall & floor grid lines
    for y in (460, 760, 1100):
        d.line([(540, y), (2280, y)], fill=(198, 186, 168), width=2)
    for x in (960, 1400, 1840):
        d.line([(x, 240), (x, 1100)], fill=(198, 186, 168), width=2)
    d.line([(540, 1100), (0, 1480)], fill=INK, width=2)
    d.line([(2280, 1100), (W2, 1480)], fill=INK, width=2)
    d.line([(540, 1100), (2280, 1100)], fill=INK, width=2)

    # Frosted clerestory window on upper-center wall (x=760..1240, y=310..560)
    d.rectangle([760, 310, 1240, 560], fill=(246, 241, 228), outline=INK, width=3)
    d.line([(1000, 310), (1000, 560)], fill=(150, 142, 132), width=5)

    # Dry-wet frameless clear glass shower enclosure (right-center: x=1460..2260)
    # Recessed wet floor pan
    d.polygon([(1480, 1100), (2260, 1100), (2420, 1280), (1540, 1280)], fill=(208, 198, 184), outline=INK, width=2)
    # Brushed brass rain shower fixture inside shower zone
    d.line([(1940, 240), (1940, 390)], fill=BRASS, width=10)
    d.ellipse([1870, 385, 2010, 415], fill=BRASS, outline=INK, width=2)
    d.rectangle([1920, 590, 1960, 740], fill=BRASS, outline=INK, width=2)
    # Frameless glass partition with subtle highlight sheen
    glass_overlay = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glass_overlay)
    gd.polygon([(1480, 260), (1920, 260), (1920, 1100), (1480, 1100)], fill=(224, 236, 238, 72))
    gd.line([(1480, 260), (1480, 1100)], fill=(96, 112, 116, 210), width=6)
    gd.line([(1480, 260), (1920, 260)], fill=(96, 112, 116, 180), width=5)
    gd.line([(1520, 420), (1820, 760)], fill=(255, 255, 255, 95), width=28)
    img = Image.alpha_composite(img.convert("RGBA"), glass_overlay).convert("RGB")
    d = ImageDraw.Draw(img)

    # Floating fluted teak vanity + white quartz counter + round backlit mirror on right wall (x=2280..2680)
    # Round backlit mirror (positioned on back-right x=1960..2230 so it stays clean)
    # Wait: let's place vanity & round backlit mirror on center-right x=1940..2560, keeping bottom-left x=0..920 completely clear!
    d.ellipse([2045, 340, 2355, 680], fill=(252, 240, 208))  # warm halo
    d.ellipse([2065, 360, 2335, 660], fill=(236, 240, 242), outline=BRASS_DARK, width=6)
    # Floating teak vanity unit
    d.polygon([(1960, 820), (2620, 920), (2620, 1210), (1960, 1050)], fill=TEAK_MID, outline=INK, width=3)
    # White quartz countertop
    d.polygon([(1940, 795), (2640, 895), (2620, 935), (1960, 830)], fill=(248, 246, 242), outline=INK, width=3)
    # Vessel basin + brass mixer
    d.ellipse([2120, 760, 2340, 845], fill=(250, 249, 246), outline=INK, width=3)
    d.line([(2230, 780), (2230, 705), (2190, 718)], fill=BRASS, width=10)
    # Vertical vanity drawer lines
    for dx in (2180, 2400):
        d.line([(dx, 855), (dx, 1110)], fill=TEAK_DARK, width=3)

    # Minimal warm linen hand towel on right wall hook
    d.rounded_rectangle([2640, 680, 2720, 930], radius=10, fill=LINEN_WHITE, outline=INK, width=2)

    img = add_limewash_and_terrazzo(img, 1100, seed=804)
    img = add_sunbeam(img, [(820, 320), (1560, 1100), (1780, 1460), (760, 1420)], intensity=0.14)
    finalize_save(img, "08_spa_bathroom.png")


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    build_primary_bedroom()
    build_second_bedroom()
    build_spa_bathroom()
