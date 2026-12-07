# Ibhan Interiors

Full residential interior showcase, dedicated climate-focused services galleries, SQLite-backed Blog CMS, and Lead CRM application.

## Highlights

- **7-Room Interactive Walkthrough & 4-Phase Delivery Scope (`/`):** Frame-locked residential walkthrough, transparent glassmorphism storytelling, and a phase-locked 4-stage scope & timeline breakup (`Weeks 1–2` Audit, `Weeks 3–4` 3D & BOQ, `Weeks 5–12` Factory Joinery & Site Build, `Weeks 13–14` Snag-Check & Handover).
- **Services Hub & Dedicated Concept Galleries (`/services.html`, `/services/*.html`):** Six residential service pages (`Full 2-BHK & 3-BHK Homes`, `Modular Kitchens`, `Wardrobes & Storage`, `False Ceiling & Lighting`, `Home Renovation & Bathrooms`, and `Living, Balcony & Pooja`) with Indian-climate engineering notes, deliverables, and interactive lightbox concept galleries.
- **Sectioned Editorial Blog (`/blog.html`):** Homeowner guides featuring category filters, search, auto-generated table of contents, rich text/image/video/checklist blocks, climate callouts, and `Article` structured data.
- **Blog & Monthly Newsletter CMS Studio (`/cms.html`):** Structured publishing editor backed by SQLite (`data/crm.sqlite3`) with local cover/inline media upload (`POST /api/cms/upload`), YouTube/Vimeo embeds, and a **Monthly Newsletter Studio** (`auto-draft` from published posts, HTML preview, scheduled monthly digest automation, and one-click unsubscribe links).
- **Lead Generation & CRM (`/crm.html`):** Homeowner enquiry capture with idempotent submission IDs, WhatsApp handoff tracking, last-touch campaign attribution, optimistic-concurrency stage transitions, SMTP/spool/failure-aware email queue, and funnel analytics.

## Local Setup

Start the Python backend and static server from the project root:

```bash
python tools/server.py 8090
```

Then open [http://127.0.0.1:8090/](http://127.0.0.1:8090/) in your browser. On first launch, `data/crm.sqlite3` and starter blog articles auto-initialize automatically.

- **Website:** `http://127.0.0.1:8090/`
- **Services:** `http://127.0.0.1:8090/services.html`
- **Blog Journal:** `http://127.0.0.1:8090/blog.html`
- **Blog CMS Studio:** `http://127.0.0.1:8090/cms.html` (staff sign-in required)
- **CRM Dashboard:** `http://127.0.0.1:8090/crm.html` (staff sign-in required)

### Staff Access & Security Layer

- **Authentication Gate:** `/crm.html`, `/cms.html`, `/crm`, `/cms`, `/staff-login`, and all privileged `/api/crm/*`, `/api/cms/*`, and `PUT /api/content` endpoints require an authenticated staff session cookie (`HttpOnly; SameSite=Strict`) or `Authorization: Bearer` token. Path normalization prevents case or dot-segment bypasses, and `/data/*` and dotfiles are blocked from static serving.
- **Password Configuration:** Set `IBHAN_STAFF_PASSWORD` (or `IBHAN_STAFF_PASSWORD_HASH` in `pbkdf2_sha256$<iters>$<salt>$<hex>` format) and `IBHAN_SESSION_SECRET` in the environment. When `IBHAN_ENV=production`, startup fails closed if no password or hash is configured. Locally, if unset, a random password is generated in `data/.staff_password`.
- **Hardening Controls:** Login brute-force rate limiting (`429` after 8 failed attempts in 5 minutes), `Origin`/`Referer` CSRF verification on cookie-authenticated mutations, magic-byte validation on media uploads, and security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Content-Security-Policy`, and `HSTS` over HTTPS).

## Production Deployment

- **Runtime:** Python 3.12+ (standard library only, zero external pip dependencies).
- **Process model:** Run a **single instance and single worker process** (`python tools/server.py`) while SQLite (`crm.sqlite3`) and local uploads/notifications live on local storage.
- **TLS & Reverse Proxy:** Terminate HTTPS in front of `127.0.0.1:8090` using the included [`deploy/Caddyfile`](deploy/Caddyfile), or deploy the [`Dockerfile`](Dockerfile) with a persistent volume mounted at `/app/data`.
- **Health Probe:** `GET /healthz` or `GET /api/health` (verifies SQLite connectivity and writable `IBHAN_DATA_DIR`).
- **Environment Variables:**
  - `HOST` (default `127.0.0.1`), `PORT` (default `8090`), `IBHAN_ENV` (set `production` in live environments)
  - `IBHAN_DATA_DIR` (default `./data`; stores `crm.sqlite3`, `content.json`, `uploads/`, and `notifications/`)
  - `IBHAN_STAFF_PASSWORD` or `IBHAN_STAFF_PASSWORD_HASH`, `IBHAN_API_TOKEN` (optional Bearer token), `IBHAN_SESSION_SECRET`
  - `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `OWNER_EMAIL`, `CRM_WEBHOOK_URL`
- **Backup & Restore:**
  - Backup: `sqlite3 "$IBHAN_DATA_DIR/crm.sqlite3" ".backup '$BACKUP_DIR/crm.sqlite3'"` and archive `$IBHAN_DATA_DIR/uploads`, `$IBHAN_DATA_DIR/notifications`, and `$IBHAN_DATA_DIR/content.json`.
  - Restore: Stop the server process, restore `crm.sqlite3` and directories into `IBHAN_DATA_DIR`, and restart.

## Media Pipeline (Asset Task)

Checked-in WebP frames live under `site/frames/`. Regenerating frames from `raw/clip*.mp4` is a separate asset build task (`pipeline/build_frames.ps1`, requiring Windows PowerShell, FFmpeg/FFprobe, Python, NumPy, and Pillow). The script stages both desktop and mobile exports and verifies non-empty output before replacing `site/frames/`.

## Verification

Run the automated regression and audit test suite:

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```
