# Godrej Se7en, Joka — 3-BHK Interior Concept · Google Flow Shot Plan

> **Important Disclosure:** All visuals, plans, and walkthrough sequences for this Godrej Se7en, Joka 3-BHK showcase represent an **independent interior design concept by Ibhan Interiors**. Exterior approaches use an editorial architectural illustration or approved references rather than unverified site photography.

## 1. Visual & Lighting Anchor (Copy Verbatim Into Every Google Flow Prompt)

```text
Warm modern-classic Kolkata 3-BHK apartment interior concept, honed warm-ivory limewash plaster walls, natural Indian teak wood millwork, brushed aged brass hardware, honed cream terrazzo and white quartz stone, soft late-afternoon golden sunlight through sheer linen drapes, architectural photography on a 24mm rectilinear lens, stabilized constant-velocity Steadicam glide, consistent furniture placement and lighting across rooms, calm unobstructed negative space along edges for editorial captions, zero text, zero watermarks, zero logos.
```

---

## 2. Four-Stage Continuity Shot Plan (Last-Frame-to-First-Frame Conditioning)

### Stage 1 (`0% – 22%`) · `raw/clip1.mp4` — Aerial Approach to Balcony Threshold
- **Start Reference:** `assets_src/renders/01_aerial_approach.png` (editorial architectural illustration of the green Joka community)
- **End Target:** `assets_src/renders/02_balcony_entry.png` (sunlit teak-decked balcony looking inward toward the living room)
- **Google Flow Prompt:**
  > Smooth, stabilized aerial glide descending over a calm landscaped South Kolkata residential apartment community surrounded by palm trees in soft golden-hour daylight, smoothly approaching a private sunlit balcony terrace with natural teak decking, a woven cane lounge chair, and potted areca palms beside slim black-bronze sliding glass doors opening into a warm living room. Maintain constant camera speed, zero abrupt cuts, and [Visual & Lighting Anchor].

### Stage 2 (`22% – 48%`) · `raw/clip2.mp4` — Balcony → Living & Dining → Modular Kitchen
- **Start Frame:** Extract exact final frame of `clip1.mp4` via `./pipeline/extract_last_frame.ps1 -Clip raw/clip1.mp4 -Out frames_handoff/clip1_last.png`
- **Google Flow Prompt:**
  > Continuing seamlessly from the exact balcony threshold frame, glide smoothly forward through the open sliding glass doors into the open 3-BHK living and 6-seater dining room featuring a continuous fluted Indian teak feature wall, low-profile oatmeal bouclé sofa, and sculpted brass dining pendant, then curve gently left into the parallel modular kitchen with matte warm-taupe handleless cabinets, white quartz countertop, warm under-cabinet LED task lighting, and bright utility window. Maintain constant Steadicam glide and [Visual & Lighting Anchor].

### Stage 3 (`48% – 76%`) · `raw/clip3.mp4` — Kitchen → Primary Bedroom → Second Bedroom
- **Start Frame:** Extract exact final frame of `clip2.mp4` via `./pipeline/extract_last_frame.ps1 -Clip raw/clip2.mp4 -Out frames_handoff/clip2_last.png`
- **Google Flow Prompt:**
  > Continuing seamlessly from the kitchen corridor threshold, glide smoothly down the quiet ivory limewash passage into the serene primary bedroom featuring a fluted teak headboard wall, crisp off-white linen bedding, and floor-to-ceiling flush matte wardrobes, then pan continuously into the calm second bedroom with woven cane-inset teak wardrobes, brushed brass bedside sconces, and a woven dhurrie rug over honed terrazzo flooring. Maintain constant Steadicam velocity and [Visual & Lighting Anchor].

### Stage 4 (`76% – 100%`) · `raw/clip4.mp4` — Second Bedroom → Third Bedroom / Study → Spa Bathroom
- **Start Frame:** Extract exact final frame of `clip3.mp4` via `./pipeline/extract_last_frame.ps1 -Clip raw/clip3.mp4 -Out frames_handoff/clip3_last.png`
- **Google Flow Prompt:**
  > Continuing seamlessly from the second bedroom threshold, glide smoothly across the passage into the flexible third bedroom and home study featuring a built-in Indian teak desk, minimal floating shelves, and tailored daybed sofa, before gliding effortlessly into the contemporary spa bathroom with matte anti-skid terrazzo tiles, frameless clear glass dry-wet shower partition, floating teak vanity, backlit round mirror, and brushed brass fixtures. Come to a calm rest with generous unobstructed wall space on the left. Maintain [Visual & Lighting Anchor].

---

## 3. Handoff & Pipeline Instructions (When Swapping Approved Google Flow Clips)

1. Place your 4 approved Google Flow MP4 clips at:
   - `raw/clip1.mp4`
   - `raw/clip2.mp4`
   - `raw/clip3.mp4`
   - `raw/clip4.mp4`
2. Ensure every chained clip (`clip2`..`clip4`) was generated with **last-frame-to-first-frame conditioning** from the previous clip's final frame (`./pipeline/extract_last_frame.ps1`).
3. Run the automated pipeline from the workspace root:
   ```powershell
   powershell -ExecutionPolicy Bypass -File pipeline/build_frames.ps1
   ```
4. What `build_frames.ps1` automates:
   - Normalizes each clip to `1920x1080`, `24fps`, `yuv420p` and strips the first `6` AI startup-freeze frames.
   - Runs `pipeline/check_seams.py` to compute pixel MSE at every clip handoff (`clip1->clip2`, `clip2->clip3`, `clip3->clip4`).
   - Stitches clips with `4-frame` (`0.1667s`) `xfade` dissolves into `build/master_24.mp4`.
   - Exports `site/frames/desktop/frame_%04d.webp` (`1600x900`, `q80`, `24fps`) and `site/frames/mobile/frame_%04d.webp` (`720x1280` center-crop, `q75`, auto-stepping FPS so mobile frames remain strictly `<= 430` for iOS Safari memory safety).
   - Regenerates `site/js/frames-config.js` with exact frame counts, chapter seams, and a `?v=` build timestamp cache buster.
