# Ibhan Interiors

Production web application for **Ibhan Interiors** (South Kolkata residential interior design studio for 2 & 3 BHK flats and single-room upgrades) — combining a scroll-scrubbed 7-room 3D walkthrough, dedicated service & concept galleries, server-rendered homeowner planning guides, a deterministic Studio AI Assistant, and a zero-dependency Python/SQLite Blog CMS, Newsletter Studio, and Lead CRM.

---

## Key Capabilities

### Homeowner Experience & SEO / AEO / GEO
- **7-Room Interactive Scroll Walkthrough (`/`)**: Native passive scroll-scrubbed `<canvas>` tour (`452` desktop `1600×900` frames and `339` mobile `720×1280` frames) with reduced-motion/slow-connection still-image fallback, skip controls, and progressive idle-deferred frame preloading (Frame `0` preloaded solo at `fetchpriority="high"` for fast LCP, followed by room-anchor keyframes and `requestIdleCallback` background fill).
- **Dedicated About & Studio Leadership Page (`/about.html`)**: Accountable studio leadership profile (**Dipuraj Thapa** — *Founder & Lead Project / Program Manager*), plain 4-stage residential workflow (*Review Site & Layout · Agree Drawings & Quote · Build & Install · Check Work & Hand Over*), Design-Only vs. Full Design & Build tracks, South Kolkata locality coverage, and `AboutPage` + `FAQPage` JSON-LD.
- **Services Hub & Full-Window Architectural Gallery Showcase (`/services.html`, `/services/*.html`)**:
  - Six dedicated service pages: **Full-Home Interiors (2 & 3 BHK)**, **Modular Kitchens**, **Wardrobes & Storage**, **False Ceiling & Lighting**, **Home & Bathroom Renovation**, and **Living, Balcony & Pooja**.
  - Unified scope-based indicative timelines and explicit project-subjective pricing/schedule disclaimers.
  - **22 deduplicated interior concept visuals** served through a full-viewport two-column architectural showcase lightbox (`service-gallery.js`) with ambient blurred backdrop, floating navigation controls, interactive thumbnail switcher, and direct concept consultation prefill.
- **Joka 3-BHK Independent Design Concept (`/portfolio/godrej-se7en-joka-3bhk.html`)**: Top-down floor plan study and 7-room proposed interior breakdown with transparent independent concept study disclosures.
- **Server-Side Rendered (SSR) Planning Guides (`/blog.html`, `/blog.html?post=<slug>`)**:
  - `tools/server.py` pre-renders article `<title>`, `<meta name="description">`, self-canonical URLs, Open Graph tags, `Article` JSON-LD, and full HTML blocks directly from SQLite so search engines and generative AI crawlers index full articles without relying on client-side API fetches, while returning HTTP `404` for unknown slugs.
  - Interactive hub with topic filters, live search, auto-generated table of contents, and share controls.
- **Unified Global Chrome, Preferred-Slot Consultation & Studio AI Chat (`site/js/common.js`)**:
  - Single-source header, mobile drawer, newsletter bar, customer footer (with staff links excluded from public navigation), and shared modal/inline consultation form.
  - Captures optional budget bands (`"I'd prefer to discuss it"` default for CRM lead scoring) and optional **Preferred Consultation Date & Time Slot** (confirmed by callback) with instant **Add Preferred Slot to Google Calendar** (`IST -> UTC` template link) + WhatsApp handoff.
  - Icon-only **Deterministic Studio AI Assistant** (`CHAT_KB`) answering questions on South Kolkata areas, scope-based timelines, BOQ cost drivers, humid-kitchen materials, and design-only vs. fit-out options with zero external LLM latency or cost.

### Performance, Caching & Media Optimization
- **In-Memory Pre-Gzipped Static Cache (`tools/server.py`)**: Mtime/size-validated in-memory cache (`STATIC_ASSET_CACHE`) compresses HTML, CSS, JS, JSON, SVG, and XML (`71%–84%` wire size reduction) and serves warm requests in `~2–15 ms`.
- **Tiered `Cache-Control` + Strong `ETag` (`304 Not Modified`) + Byte-Range Streaming**:
  - Versioned static assets (`?v=...` CSS, JS, WebP frames): `public, max-age=31536000, immutable` (1 year).
  - CMS uploads (`/assets/uploads/*`): `public, max-age=2592000, immutable` (30 days) + **HTTP `206 Partial Content`** byte-range support for instant `.mp4`/`.webm` video scrubbing.
  - Unversioned media (`/assets/*`): `public, max-age=604800, stale-while-revalidate=86400` + `ETag`.
  - Public HTML & public read-only JSON (`/api/services`, `/api/content`, `/api/cms/posts`): `public, max-age=0, must-revalidate` / `public, no-cache` + SHA-256 `ETag` (`0`-byte `304` revalidation).
  - Staff pages & privileged APIs (`/cms*`, `/crm*`, `/staff-login`, `/api/crm/*`, `/api/auth/*`): strictly `Cache-Control: no-store`.
- **Self-Hosted Zero-Dependency SVG Icons (`site/js/icons.js`)**: Replaces the `~380 KB` (`~95 KB` gzipped) third-party `unpkg.com/lucide` CDN script with a **`2.7 KB` gzipped** local immutable runtime containing the exact 41 vector icons used across public and staff pages.
- **High-PSNR Media Pipeline**: Lossless PNG compression (`compress_level=9`), `method=6` WebP assets gated at `PSNR >= 41.0 dB`, `-compression_level 6` WebP walkthrough sequences, and `-crf 19 -movflags +faststart` H.264 source clips.

### Staff Back-Office (Authentication-Gated)
- **Blog & Monthly Newsletter CMS Studio (`/cms.html` / `/cms`)**: Structured block editor (text, image, video, callout, checklist), magic-byte-validated local media upload (`POST /api/cms/upload`), draft preview (`?post=<slug>&preview=1`), and Monthly Newsletter Studio (auto-draft from published guides, HTML preview, campaign send, and one-click token unsubscribe).
- **Automated Studio CRM & Analytics (`/crm.html` / `/crm`)**: Lead scoring (`Hot` / `Warm` / `Standard`), idempotent `submission_id` deduplication, appointment slot tracking, optimistic-concurrency stage transitions (`New -> Contacted -> Consultation -> Proposal -> Won`), debounced lead search, SMTP vs. `local_outbox` spool/failure tracking, drip email templates, and source attribution tables.

---

## Repository Structure

```text
.
├── site/
│   ├── index.html                        # Home + 7-room walkthrough + consultation spotlight
│   ├── about.html                        # Founder leadership, 4-stage process & South Kolkata coverage
│   ├── services.html                     # Services hub (Full-Home vs. Single-Room options)
│   ├── services/*.html                   # 6 dedicated service detail & concept gallery pages
│   ├── portfolio/godrej-se7en-joka-3bhk.html
│   ├── blog.html                         # SSR + interactive homeowner planning guides
│   ├── privacy.html & terms.html         # Privacy disclosure & subjective cost/timeline terms
│   ├── cms.html & crm.html               # Staff-only Blog/Newsletter CMS & Lead CRM
│   ├── css/styles.css                    # Mobile-first design system & full-window lightbox
│   ├── js/                               # common.js, main.js, service-gallery.js, icons.js, site-config.js, frames-config.js
│   ├── data/                             # content.json & services.json
│   ├── assets/                           # Brand SVGs, Founder portrait, stills & deduplicated galleries
│   └── frames/                           # 452 desktop (1600x900) & 339 mobile (720x1280) WebP frames
├── tools/
│   └── server.py                         # Zero-dependency Python 3.12+ HTTP server, SSR, caching, CMS & SQLite CRM
├── pipeline/
│   ├── build_frames.ps1                  # FFmpeg normalize -> seam check -> xfade -> method-6 WebP pipeline
│   └── check_seams.py                    # Transition seam MSE validator
├── deploy/
│   └── Caddyfile                         # Automatic HTTPS, zstd/gzip, www->apex redirect & edge cache headers
├── tests/
│   └── test_audit_regression.py          # 16 end-to-end security, CRM, CMS, SSR, gallery & caching tests
└── Dockerfile                            # Non-root Python 3.12 production container image
```

---

## Quick Start (Local Development)

Requires **Python 3.12+** (standard library only — zero `pip` packages required to run the server).

```bash
python tools/server.py 8090
```

Open [http://127.0.0.1:8090/](http://127.0.0.1:8090/). On first run, `data/crm.sqlite3` and starter planning guides initialize automatically, and a local development password is written to `data/.staff_password`.

- **Public Pages:** `/` · `/services.html` · `/portfolio/godrej-se7en-joka-3bhk.html` · `/about.html` · `/blog.html`
- **Staff Pages (Sign-In Required):** `/cms` (`/cms.html`) · `/crm` (`/crm.html`) · `/staff-login`
- **Health Check:** `/healthz` or `/api/health`

---

## Security & Access Control

- **Authentication Gate:** `/crm*`, `/cms*`, `/staff-login`, and all privileged `/api/crm/*`, `/api/cms/*`, and `PUT /api/content` routes require a signed `HttpOnly; SameSite=Strict` session cookie (`Secure` over HTTPS) or `Authorization: Bearer` header.
- **Fail-Closed Production Mode:** Setting `IBHAN_ENV=production` requires explicit `IBHAN_STAFF_PASSWORD` (or `IBHAN_STAFF_PASSWORD_HASH` in `pbkdf2_sha256$<iters>$<salt>$<hex>` format) and `IBHAN_SESSION_SECRET`; startup aborts if missing or weak.
- **Hardening:** Login rate limiting (`429` with `Retry-After` after 8 failed attempts in 5 minutes), `Origin`/`Referer` CSRF validation on cookie-authenticated mutations, magic-byte file signature checks on uploads, normalized path traversal blocking (`/data/*` and dotfiles return `404`), and strict security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Content-Security-Policy`, and `Strict-Transport-Security` over HTTPS).

---

## Production Deployment

1. **Verify Studio Contact Details:** Confirm phone, WhatsApp, email, and studio address in [`site/js/site-config.js`](site/js/site-config.js).
2. **Single-Instance Runtime:** Run **one** container/process (`python tools/server.py`) with a persistent volume mounted to `/app/data` (since SQLite `crm.sqlite3` and `/app/data/uploads` reside on local disk).
3. **Environment Variables:**
   - `IBHAN_ENV=production`
   - `HOST=0.0.0.0`, `PORT=8090`, `IBHAN_DATA_DIR=/app/data`
   - `IBHAN_STAFF_PASSWORD=<strong-password>` (or `IBHAN_STAFF_PASSWORD_HASH`)
   - `IBHAN_SESSION_SECRET=<32+-char-random-secret>`
   - `IBHAN_API_TOKEN=<optional-automation-bearer-token>`
   - `OWNER_EMAIL=ibhaninteriors@gmail.com`
   - `SMTP_HOST`, `SMTP_PORT` (default `587`), `SMTP_USER`, `SMTP_PASS`, `SMTP_FROM` *(required for external email delivery; otherwise emails spool safely in `local_outbox`)*
   - `CRM_WEBHOOK_URL` *(optional webhook forwarding)*
4. **Docker & Caddy HTTPS Reverse Proxy:**
   ```bash
   docker build -t ibhan-interiors .
   docker run -d --name ibhan \
     -p 127.0.0.1:8090:8090 \
     -v ibhan_data:/app/data \
     -e IBHAN_ENV=production \
     -e IBHAN_STAFF_PASSWORD="change-me-strong-secret" \
     -e IBHAN_SESSION_SECRET="change-me-32-char-random-session-secret" \
     ibhan-interiors
   ```
   Place [`deploy/Caddyfile`](deploy/Caddyfile) in front of `127.0.0.1:8090` for automatic TLS, `www` -> apex canonical redirect, `zstd`/`gzip` compression, and edge cache headers.
5. **Backups:**
   ```bash
   sqlite3 "$IBHAN_DATA_DIR/crm.sqlite3" ".backup '$BACKUP_DIR/crm.sqlite3'"
   ```
   Archive `$IBHAN_DATA_DIR/uploads`, `$IBHAN_DATA_DIR/notifications`, and `$IBHAN_DATA_DIR/content.json` alongside the database backup.

---

## Media Frame Rebuild Pipeline (Optional Asset Task)

Optimized walkthrough frames are already committed under `site/frames/`. To rebuild frames from `raw/clip1.mp4..clip4.mp4` (requires Windows PowerShell, `ffmpeg`/`ffprobe`, Python, `numpy`, and `Pillow`):

```powershell
pwsh -File pipeline/build_frames.ps1
```

---

## Automated Test Suite

Run syntax validation and all **16** end-to-end security, CRM, CMS, newsletter, appointment-booking, blog SSR/`404`, gallery uniqueness, HTTP caching/`304`/`gzip`/`206`-range, and page load-time regression tests:

```bash
python -m py_compile tools/server.py pipeline/check_seams.py
python -m unittest discover -s tests -p "test_*.py" -v
```
