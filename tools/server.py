"""
Local HTTP server + Lightweight SQLite CRM + Funnel Analytics + Editable Content Store
for Ibhan Interiors (c:/dev/101/3Dwebsite).

Usage:
  python tools/server.py [port]
Default port: 8090

Optional Environment Variables for live forwarding:
  SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASS, OWNER_EMAIL
  CRM_WEBHOOK_URL (optional JSON webhook to HubSpot/Zoho/Make/Google Apps Script)
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import hmac
import html
import json
import mimetypes
import os
import posixpath
import re
import secrets
import shutil
import smtplib
import sqlite3
import sys
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from http.cookies import SimpleCookie
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "site"
DATA_DIR = Path(os.environ.get("IBHAN_DATA_DIR", str(ROOT / "data"))).resolve()
NOTIF_DIR = DATA_DIR / "notifications"
EMAIL_OUTBOX_DIR = NOTIF_DIR / "emails"
UPLOAD_DIR = Path(os.environ.get("IBHAN_UPLOAD_DIR", str(DATA_DIR / "uploads"))).resolve()
LEGACY_UPLOAD_DIR = SITE_DIR / "assets" / "uploads"
DB_PATH = DATA_DIR / "crm.sqlite3"
CONTENT_PATH = Path(os.environ.get("IBHAN_CONTENT_PATH", str(DATA_DIR / "content.json"))).resolve()
SEED_CONTENT_PATH = SITE_DIR / "data" / "content.json"
PUBLIC_ORIGIN = os.environ.get("PUBLIC_ORIGIN", "https://ibhaninteriors.com").rstrip("/")
AUTOMATION_LOCK = threading.Lock()
SESSION_COOKIE_NAME = "ibhan_staff_session"
SESSION_TTL_SECONDS = 12 * 3600
LOGIN_RATE_LOCK = threading.Lock()
LOGIN_FAILURES: dict[str, list[float]] = {}
LOGIN_MAX_ATTEMPTS = 8
LOGIN_WINDOW_SEC = 300


def log_event(level: str, event: str, **fields: Any) -> None:
    record = {"ts": utc_now(), "level": level, "event": event, **fields}
    print(json.dumps(record, ensure_ascii=False), flush=True)

ALLOWED_UPLOAD_EXTS = {
    ".webp": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
    ".gif": "image",
    ".mp4": "video",
    ".webm": "video",
}
MAX_UPLOAD_BYTES = 25 * 1024 * 1024

VALID_STAGES = ("New", "Contacted", "Consultation", "Proposal", "Won", "Lost")
VALID_AUDIENCES = ("Homeowner", "Builder")


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def utc_offset(hours: int = 0, days: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours, days=days)).replace(microsecond=0).isoformat()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D+", "", raw or "")
    if len(digits) > 10 and digits.startswith("91"):
        digits = digits[-10:]
    return digits


def normalize_email(raw: str) -> str:
    return (raw or "").strip().lower()


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_valid_email(raw: str) -> bool:
    return bool(EMAIL_RE.match(normalize_email(raw)))


def is_valid_phone(raw: str) -> bool:
    digits = normalize_phone(raw)
    return 8 <= len(digits) <= 15


def is_valid_date_str(raw: str, *, allow_year_month: bool = False) -> bool:
    val = (raw or "").strip()
    if not val:
        return True
    for fmt in (("%Y-%m-%d", "%Y-%m") if allow_year_month else ("%Y-%m-%d",)):
        try:
            datetime.strptime(val, fmt)
            return True
        except ValueError:
            continue
    return False


def is_valid_budget(raw: str) -> bool:
    val = (raw or "").strip()
    if not val:
        return True
    if len(val) > 80:
        return False
    if re.search(r"(?:^|\s)-\s*\d", val):
        return False
    return True


def _get_or_create_secret_file(path: Path, generator: Any) -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if path.exists():
        val = path.read_text(encoding="utf-8").strip()
        if val:
            return val
    val = generator()
    path.write_text(val, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return val


def get_staff_password() -> str:
    env_pw = (os.environ.get("IBHAN_STAFF_PASSWORD") or os.environ.get("ADMIN_PASSWORD") or "").strip()
    if env_pw:
        return env_pw
    if os.environ.get("IBHAN_ENV", "").strip().lower() == "production" and not os.environ.get("IBHAN_STAFF_PASSWORD_HASH", "").strip():
        raise RuntimeError("IBHAN_STAFF_PASSWORD or IBHAN_STAFF_PASSWORD_HASH must be set when IBHAN_ENV=production.")
    pw_file = DATA_DIR / ".staff_password"
    existed = pw_file.exists()
    pw = _get_or_create_secret_file(pw_file, lambda: secrets.token_urlsafe(16))
    if not existed:
        print(f"[Ibhan Auth] Generated local staff password in {pw_file}: {pw}", flush=True)
    return pw


def verify_staff_password(candidate: str) -> bool:
    if not candidate:
        return False
    pw_hash = os.environ.get("IBHAN_STAFF_PASSWORD_HASH", "").strip()
    if pw_hash.startswith("pbkdf2_sha256$"):
        parts = pw_hash.split("$", 3)
        if len(parts) == 4 and parts[1].isdigit():
            iters = int(parts[1])
            salt = parts[2].encode("utf-8")
            expected = parts[3]
            derived = hashlib.pbkdf2_hmac("sha256", candidate.encode("utf-8"), salt, iters).hex()
            return hmac.compare_digest(derived, expected)
    return hmac.compare_digest(candidate, get_staff_password())


def is_valid_media_magic(ext: str, blob: bytes) -> bool:
    if ext == ".png":
        return blob.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in (".jpg", ".jpeg"):
        return blob.startswith(b"\xff\xd8\xff")
    if ext == ".gif":
        return blob.startswith(b"GIF87a") or blob.startswith(b"GIF89a")
    if ext == ".webp":
        return len(blob) >= 12 and blob[:4] == b"RIFF" and blob[8:12] == b"WEBP"
    if ext == ".mp4":
        return len(blob) >= 12 and b"ftyp" in blob[4:12]
    if ext == ".webm":
        return blob.startswith(b"\x1a\x45\xdf\xa3")
    return False


def get_session_secret() -> bytes:
    env_sec = os.environ.get("IBHAN_SESSION_SECRET", "").strip()
    if env_sec:
        return env_sec.encode("utf-8")
    sec_file = DATA_DIR / ".session_secret"
    return _get_or_create_secret_file(sec_file, lambda: secrets.token_hex(32)).encode("utf-8")


def create_session_token() -> str:
    exp = int(time.time()) + SESSION_TTL_SECONDS
    nonce = secrets.token_hex(12)
    payload = f"{exp}.{nonce}"
    sig = hmac.new(get_session_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def verify_session_token(token: str) -> bool:
    parts = (token or "").strip().split(".")
    if len(parts) != 3:
        return False
    exp_s, nonce, sig = parts
    if not exp_s.isdigit() or not nonce:
        return False
    if int(exp_s) < int(time.time()):
        return False
    expected = hmac.new(get_session_secret(), f"{exp_s}.{nonce}".encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def classify_source(utm_source: str, utm_medium: str, referrer: str, cta_source: str) -> str:
    s = (utm_source or "").strip().lower()
    m = (utm_medium or "").strip().lower()
    r = (referrer or "").strip().lower()
    c = (cta_source or "").strip().lower()
    if "builder" in s or "outreach" in s or "outreach" in m:
        return "Builder Outreach"
    if "facebook" in s or s == "fb" or s.startswith("fb_") or "facebook." in r or "fb." in r:
        return "Facebook"
    if "insta" in s or "instagram" in r:
        return "Instagram"
    if "social" in m:
        return "Social"
    if "ref" in s or "referral" in m or "whatsapp" in s:
        return "Referral"
    if "google" in s or "bing" in s or "search" in m or "organic" in m or "google." in r:
        return "Search"
    if s:
        return utm_source.strip()
    if "builder" in c:
        return "Builder Outreach"
    return "Direct"


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    NOTIF_DIR.mkdir(parents=True, exist_ok=True)
    EMAIL_OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT DEFAULT '',
                email TEXT DEFAULT '',
                audience_tag TEXT NOT NULL DEFAULT 'Homeowner',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS enquiries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id TEXT NOT NULL UNIQUE,
                contact_id INTEGER NOT NULL,
                audience_tag TEXT NOT NULL,
                project_location TEXT NOT NULL,
                brief TEXT NOT NULL,
                budget_range TEXT DEFAULT '',
                target_start_date TEXT DEFAULT '',
                appointment_date TEXT DEFAULT '',
                appointment_slot TEXT DEFAULT '',
                stage TEXT NOT NULL DEFAULT 'New',
                next_followup_date TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                landing_page TEXT DEFAULT '/',
                cta_source TEXT DEFAULT '',
                utm_source TEXT DEFAULT '',
                utm_medium TEXT DEFAULT '',
                utm_campaign TEXT DEFAULT '',
                referrer TEXT DEFAULT '',
                source_channel TEXT NOT NULL DEFAULT 'Direct',
                lead_score INTEGER NOT NULL DEFAULT 0,
                priority TEXT NOT NULL DEFAULT 'Standard',
                assigned_step TEXT NOT NULL DEFAULT 'Welcome & Discovery',
                last_contacted_at TEXT DEFAULT '',
                converted_at TEXT DEFAULT '',
                deal_value INTEGER NOT NULL DEFAULT 0,
                auto_followup_paused INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (contact_id) REFERENCES contacts(id)
            );

            CREATE TABLE IF NOT EXISTS funnel_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                audience_tag TEXT DEFAULT '',
                source_channel TEXT NOT NULL DEFAULT 'Direct',
                landing_page TEXT DEFAULT '/',
                cta_source TEXT DEFAULT '',
                meta_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS owner_notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                enquiry_id INTEGER NOT NULL,
                channel TEXT NOT NULL,
                recipient TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (enquiry_id) REFERENCES enquiries(id)
            );

            CREATE TABLE IF NOT EXISTS newsletter_subscribers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                source_page TEXT DEFAULT '/',
                status TEXT NOT NULL DEFAULT 'active',
                unsubscribe_token TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS newsletter_campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_month TEXT NOT NULL,
                title TEXT NOT NULL,
                subject TEXT NOT NULL,
                preheader TEXT DEFAULT '',
                intro_text TEXT DEFAULT '',
                featured_post_ids_json TEXT NOT NULL DEFAULT '[]',
                cta_label TEXT DEFAULT 'Explore Services & Book Consultation',
                cta_url TEXT DEFAULT 'https://ibhaninteriors.com/services.html',
                status TEXT NOT NULL DEFAULT 'draft',
                scheduled_for TEXT DEFAULT '',
                sent_at TEXT DEFAULT '',
                recipient_count INTEGER NOT NULL DEFAULT 0,
                sent_count INTEGER NOT NULL DEFAULT 0,
                spooled_count INTEGER NOT NULL DEFAULT 0,
                failed_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS blog_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                subtitle TEXT DEFAULT '',
                category TEXT NOT NULL DEFAULT 'Budget & Planning',
                tags_json TEXT DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'published',
                read_time TEXT DEFAULT '4 min read',
                published_at TEXT NOT NULL,
                cover_image TEXT DEFAULT '',
                cover_caption TEXT DEFAULT '',
                excerpt TEXT DEFAULT '',
                blocks_json TEXT NOT NULL DEFAULT '[]',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                template_key TEXT NOT NULL UNIQUE,
                stage_trigger TEXT NOT NULL,
                delay_hours INTEGER NOT NULL DEFAULT 0,
                name TEXT NOT NULL,
                subject TEXT NOT NULL,
                body_text TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS email_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                enquiry_id INTEGER DEFAULT 0,
                recipient_email TEXT NOT NULL,
                recipient_name TEXT DEFAULT '',
                template_key TEXT NOT NULL,
                subject TEXT NOT NULL,
                body_text TEXT NOT NULL,
                body_html TEXT NOT NULL,
                scheduled_for TEXT NOT NULL,
                sent_at TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'scheduled',
                delivery_channel TEXT DEFAULT '',
                error_msg TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS automation_rules (
                rule_key TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                is_enabled INTEGER NOT NULL DEFAULT 1,
                last_run_at TEXT DEFAULT '',
                runs_count INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS lead_activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                enquiry_id INTEGER NOT NULL,
                activity_type TEXT NOT NULL,
                summary TEXT NOT NULL,
                actor TEXT NOT NULL DEFAULT 'system',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        for col, col_def in (
            ("lead_score", "INTEGER NOT NULL DEFAULT 0"),
            ("priority", "TEXT NOT NULL DEFAULT 'Standard'"),
            ("assigned_step", "TEXT NOT NULL DEFAULT 'Welcome & Discovery'"),
            ("last_contacted_at", "TEXT DEFAULT ''"),
            ("converted_at", "TEXT DEFAULT ''"),
            ("deal_value", "INTEGER NOT NULL DEFAULT 0"),
            ("auto_followup_paused", "INTEGER NOT NULL DEFAULT 0"),
            ("submitted_name", "TEXT DEFAULT ''"),
            ("submitted_phone", "TEXT DEFAULT ''"),
            ("submitted_email", "TEXT DEFAULT ''"),
            ("appointment_date", "TEXT DEFAULT ''"),
            ("appointment_slot", "TEXT DEFAULT ''"),
        ):
            _ensure_column(conn, "enquiries", col, col_def)
        for col, col_def in (
            ("status", "TEXT NOT NULL DEFAULT 'active'"),
            ("unsubscribe_token", "TEXT DEFAULT ''"),
        ):
            _ensure_column(conn, "newsletter_subscribers", col, col_def)
        # Migrate legacy local_outbox rows previously marked 'sent' to 'spooled'
        conn.execute(
            "UPDATE email_queue SET status = 'spooled' WHERE status = 'sent' AND delivery_channel = 'local_outbox'"
        )
        # Prevent duplicate newsletter campaign deliveries per recipient
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_email_queue_campaign_recip
            ON email_queue (template_key, recipient_email)
            WHERE template_key LIKE 'newsletter_campaign:%' AND status IN ('scheduled', 'sent', 'spooled')
            """
        )
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        if not CONTENT_PATH.exists() and SEED_CONTENT_PATH.exists():
            CONTENT_PATH.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SEED_CONTENT_PATH, CONTENT_PATH)
        seed_blog_posts_if_empty(conn)
        reconcile_starter_blog_posts_v2(conn)
        seed_automation_if_empty(conn)
    get_staff_password()
    get_session_secret()


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s or f"post-{uuid.uuid4().hex[:6]}"


def row_to_post(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "slug": row["slug"],
        "title": row["title"],
        "subtitle": row["subtitle"] or "",
        "category": row["category"] or "Homeowner Guide",
        "tags": json.loads(row["tags_json"] or "[]"),
        "status": row["status"] or "published",
        "read_time": row["read_time"] or "4 min read",
        "published": (row["published_at"] or "")[:10],
        "published_at": row["published_at"] or "",
        "cover_image": row["cover_image"] or "",
        "cover_caption": row["cover_caption"] or "",
        "excerpt": row["excerpt"] or "",
        "blocks": json.loads(row["blocks_json"] or "[]"),
        "updated_at": row["updated_at"] or "",
    }


STARTER_BLOG_POSTS: list[dict[str, Any]] = [
    {
        "slug": "3bhk-interior-cost-guide",
        "title": "What affects the cost of a 3-BHK interior in Kolkata?",
        "subtitle": "Compare 3-BHK interior estimates by floor plan, room scope, and material choices — with illustrative Kolkata ballparks and what to check in a written quote.",
        "category": "Budget & Planning",
        "tags": ["3 BHK Interior Cost", "BOQ Planning", "Kolkata Home Interiors"],
        "status": "published",
        "read_time": "5 min read",
        "published_at": "2026-12-08",
        "cover_image": "/assets/stills/01_living_dining.webp",
        "cover_caption": "Independent concept visual: proposed 3-BHK living and dining layout used to illustrate room-by-room scope planning.",
        "excerpt": "Compare 3-BHK interior estimates by room, materials, and scope, with wide non-binding Kolkata ballparks and a written BOQ checklist.",
        "blocks": [
            {
                "type": "callout",
                "title": "Pricing Disclaimer · Subjective & Project-Specific",
                "body": "All rupee ranges in this guide are wide, non-binding illustrative ballparks for South Kolkata flats. Actual project cost is subjective and changes with your floor-plan measurements, rooms included, material and hardware grades, civil/electrical condition, and the scope agreed in your written quote."
            },
            {
                "type": "text",
                "heading": "1. Start From Your Floor Plan, Not Brochure Area",
                "body": "Two 3-BHK flats can need very different work. Brochure super built-up area includes lobbies, shafts, and thick walls, whereas interior joinery, false ceilings, and painting depend on actual room dimensions and wall elevations. Ask for a Bill of Quantities (BOQ) — a plain room-by-room list of items, dimensions, materials, and rates — measured from your floor plan and site check."
            },
            {
                "type": "image",
                "url": "/assets/stills/03_kitchen.webp",
                "caption": "Independent concept visual: parallel modular kitchen planned around sink, hob, and appliance zones."
            },
            {
                "type": "text",
                "heading": "2. Illustrative 3-BHK Cost Ballparks in Kolkata (Non-Binding)",
                "body": "For initial homeowner orientation only: essential 3-BHK modular work (a functional modular kitchen, bedroom wardrobes, basic TV unit, and core electrical/lighting points) often falls in a wide illustrative ballpark of ₹8.5L to ₹13L+. Comprehensive full-home fit-outs adding custom living-dining storage, false ceilings, quartz counters, bathroom upgrades, and painting often span ₹13L to ₹24L+ or higher. These figures are illustrative examples, not package rates — your written quote can be lower or higher depending on rooms and finishes selected."
            },
            {
                "type": "text",
                "heading": "3. Materials, Joinery & Quote Inclusions to Compare",
                "body": "Factory-finished modular cabinets work cleanly for kitchens and straight wardrobes, while on-site carpentry helps around uneven beams, pooja units, or custom wall panelling. When comparing two quotes, check whether IS:710 BWP marine plywood is specified for wet sink and vanity carcasses, which hardware models (such as Hettich or Blum) are listed, and whether appliances, loose furniture, civil/plumbing work, painting, and applicable taxes are included or priced separately."
            },
            {
                "type": "checklist",
                "heading": "What to Check Before Approving a Written Quote",
                "items": [
                    "Share your floor plan, locality, and priority rooms first (plus a rough budget if you have one).",
                    "Confirm board grade, shutter finish, edge sealing, and hardware brand are listed per room.",
                    "Check clear inclusions and exclusions for civil work, painting, appliances, loose furniture, and taxes.",
                    "Align payment stages with clear design, delivery, and installation milestones."
                ]
            }
        ]
    },
    {
        "slug": "apartment-handover-checklist",
        "title": "What to check at flat handover before interiors begin",
        "subtitle": "Walk through your flat with the floor plan, record drainage, electrical, and measurement issues, and share photos before finalizing interior drawings.",
        "category": "Handover Prep",
        "tags": ["Flat Handover", "Site Inspection", "Apartment Checklist"],
        "status": "published",
        "read_time": "4 min read",
        "published_at": "2026-12-08",
        "cover_image": "/assets/stills/07_bathroom.webp",
        "cover_caption": "Independent concept visual: bathroom dry-wet partition and vanity planned after checking drainage and plumbing access.",
        "excerpt": "Record issues with doors, windows, drains, electrical points, AC routes, and room measurements before finalizing your flat's interior drawings.",
        "blocks": [
            {
                "type": "text",
                "heading": "1. Walk Through Your Flat With the Floor Plan",
                "body": "Before finalizing interior drawings or ordering woodwork, walk through every room with your builder floor plan. Note anything that needs attention, take dated photos, and share the snag list with both the builder's handover team and your interior designer so civil or plumbing fixes happen before cabinets arrive."
            },
            {
                "type": "image",
                "url": "/assets/joka-3bhk-concept-plan.webp",
                "caption": "Independent 3-BHK concept floor plan showing room circulation, wet zones, and furniture clearances."
            },
            {
                "type": "checklist",
                "heading": "6 Practical Checks at Flat Handover",
                "items": [
                    "1. Check doors, windows, locks, and balcony sliding tracks for smooth closing and rain sealing.",
                    "2. Run taps and check bathroom, utility, and balcony floor drainage plus any signs of wall dampness.",
                    "3. Note electrical switchboards, DB labelling, and plumbing points — confirm heavy-appliance socket ratings with a qualified electrician.",
                    "4. Check AC copper-pipe sleeves, outdoor ledge access, and condensate drain routes before planning false ceilings.",
                    "5. Measure wall lengths, beam drops, and ceiling heights to compare against your drawing dimensions.",
                    "6. Send a dated list of snags and photos to the builder or society office before interior work starts."
                ]
            }
        ]
    },
    {
        "slug": "bwp-plywood-modular-kitchen",
        "title": "How to choose cabinet materials for a humid kitchen",
        "subtitle": "Compare core boards, edge sealing, and hardware for under-sink cabinets, base units, and dry overhead storage in Kolkata flats.",
        "category": "Materials & Finishes",
        "tags": ["BWP Plywood", "Modular Kitchen", "Kitchen Materials"],
        "status": "published",
        "read_time": "4 min read",
        "published_at": "2026-12-08",
        "cover_image": "/assets/stills/03_kitchen.webp",
        "cover_caption": "Independent concept visual: modular kitchen layout separating wet sink cabinetry from dry overhead storage.",
        "excerpt": "Compare IS:710 BWP plywood, HDHMR, and particle board by kitchen zone, and learn which edge-sealing and fitting details to verify in your quote.",
        "blocks": [
            {
                "type": "text",
                "heading": "1. Check the Under-Sink and Wet Base Cabinets First",
                "body": "Under-sink cabinets and wet base units face regular splashes, humid air, and occasional pipe leaks. Ask your designer which core board is specified for wet carcasses, how cut edges around sink and hob cut-outs are sealed, and how you will reach traps and valves for routine plumbing maintenance."
            },
            {
                "type": "callout",
                "title": "Comparing Core Boards by Kitchen Zone",
                "body": "IS:710 BWP (Boiling Water Proof) marine-grade plywood is suited to under-sink units, wet base carcasses, and bathroom vanities. HDHMR (high-density moisture-resistant fibreboard) is commonly chosen for smooth painted, acrylic, or laminate shutters and dry overhead cabinets. Standard particle board is best avoided in wet or damp zones."
            },
            {
                "type": "text",
                "heading": "2. Edge Sealing, Hardware & Care Details to Confirm",
                "body": "Machine-applied PVC/ABS edge-band tape bonded with moisture-resistant adhesive helps protect exposed board edges from steam and wiping moisture. Pair durable boards with soft-close hinges and drawer channels (such as Hettich or Blum), keep sink silicone joints maintained, and allow airflow in utility cabinets."
            }
        ]
    }
]


def seed_blog_posts_if_empty(conn: sqlite3.Connection) -> None:
    seeded = conn.execute("SELECT value FROM app_meta WHERE key = 'blog_seed_completed'").fetchone()
    if seeded is not None and seeded[0] == "1":
        return
    cnt = conn.execute("SELECT COUNT(*) FROM blog_posts").fetchone()[0]
    if cnt > 0:
        conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('blog_seed_completed', '1')")
        conn.commit()
        return
    now = utc_now()
    for post in STARTER_BLOG_POSTS:
        conn.execute(
            """
            INSERT INTO blog_posts (
                slug, title, subtitle, category, tags_json, status, read_time,
                published_at, cover_image, cover_caption, excerpt, blocks_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                post["slug"],
                post["title"],
                post["subtitle"],
                post["category"],
                json.dumps(post["tags"], ensure_ascii=False),
                post["status"],
                post["read_time"],
                post["published_at"],
                post["cover_image"],
                post["cover_caption"],
                post["excerpt"],
                json.dumps(post["blocks"], ensure_ascii=False),
                now,
            ),
        )
    conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('blog_seed_completed', '1')")
    conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('blog_audit_2026_12_v2', '1')")
    conn.commit()


def reconcile_starter_blog_posts_v2(conn: sqlite3.Connection) -> None:
    migrated = conn.execute("SELECT value FROM app_meta WHERE key = 'blog_audit_2026_12_v2'").fetchone()
    if migrated is not None and migrated[0] == "1":
        return
    now = utc_now()
    for post in STARTER_BLOG_POSTS:
        conn.execute(
            """
            UPDATE blog_posts
               SET title = ?, subtitle = ?, category = ?, tags_json = ?,
                   read_time = ?, published_at = ?, cover_image = ?,
                   cover_caption = ?, excerpt = ?, blocks_json = ?, updated_at = ?
             WHERE slug = ?
            """,
            (
                post["title"],
                post["subtitle"],
                post["category"],
                json.dumps(post["tags"], ensure_ascii=False),
                post["read_time"],
                post["published_at"],
                post["cover_image"],
                post["cover_caption"],
                post["excerpt"],
                json.dumps(post["blocks"], ensure_ascii=False),
                now,
                post["slug"],
            ),
        )
    conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES ('blog_audit_2026_12_v2', '1')")
    conn.commit()


STAGE_TRANSITION_NEXT = {
    "New": "Contacted",
    "Contacted": "Consultation",
    "Consultation": "Proposal",
    "Proposal": "Won",
}

STAGE_FOLLOWUP_DAYS = {
    "New": 1,
    "Contacted": 2,
    "Consultation": 2,
    "Proposal": 3,
}

# Old public URLs that moved. Keeps shared links and search results working.
LEGACY_REDIRECTS = {
    "/portfolio/godrej-se7en-joka-3bhk.html": "/portfolio/joka-3bhk-concept.html",
    "/partners/se7en": "/partners/se7en.html",
}

SOUTH_CORRIDOR_KEYS = (
    "behala", "thakurpukur", "joka", "amtala", "pailan", "tollygunge",
    "bansdroni", "naktala", "garia", "sonarpur", "parnasree", "sakher bazar",
    "kudghat", "godrej se7en", "se7en", "diamond harbour",
)


def seed_automation_if_empty(conn: sqlite3.Connection) -> None:
    now = utc_now()
    rules = [
        (
            "auto_qualify_and_sla",
            "Auto-Score Leads & Set Follow-Up SLA",
            "Scores incoming enquiries (0-100), assigns Hot/Warm/Standard priority, estimates value, and sets due dates automatically.",
            1,
        ),
        (
            "instant_client_welcome",
            "Instant Client Welcome & Guide Email",
            "Automatically sends a warm Brand Kit confirmation email with cost guide and WhatsApp details to leads and subscribers.",
            1,
        ),
        (
            "auto_advance_on_welcome",
            "Auto-Convert New -> Contacted on First Touch",
            "Moves qualified enquiries from New to Contacted automatically once their welcome follow-up email is dispatched.",
            1,
        ),
        (
            "drip_sequence_scheduler",
            "Stage Drip Email Sequences",
            "Schedules Day-1 nudges, Day-3 monsoon guides, Consultation checklists, Proposal 48h follow-ups, and Won onboarding emails.",
            1,
        ),
        (
            "stale_lead_escalation",
            "Overdue SLA Reminder & Escalation",
            "Flags open enquiries whose next follow-up date is overdue and logs a daily owner reminder without duplicating alerts.",
            1,
        ),
        (
            "monthly_newsletter_digest",
            "Monthly Newsletter Digest Automation",
            "Automatically dispatches scheduled monthly newsletter campaigns to active subscribers when due.",
            1,
        ),
    ]
    for rk, name, desc, enabled in rules:
        conn.execute(
            """
            INSERT OR IGNORE INTO automation_rules (rule_key, name, description, is_enabled, last_run_at, runs_count)
            VALUES (?, ?, ?, ?, '', 0)
            """,
            (rk, name, desc, enabled),
        )

    templates = [
        (
            "lead_instant_welcome",
            "on_create",
            0,
            "01 · Instant Homeowner Welcome",
            "Thank you {{name}} · Your {{location}} home enquiry with Ibhan Interiors",
            (
                "Hello {{name}},\n\n"
                "Thank you for reaching out to Ibhan Interiors regarding {{location}}.\n\n"
                "We have noted your brief and scheduled our initial review ({{priority}} priority · follow-up by {{next_followup_date}}).\n"
                "While we prepare your notes, you may find our honest 3-BHK Cost & Material Clarity Guide helpful:\n"
                "https://ibhaninteriors.com/blog.html?post=3bhk-interior-cost-guide\n\n"
                "For quick floor-plan sharing anytime, call or WhatsApp +91 96119 87667.\n\n"
                "Warm regards,\n"
                "Ibhan Interiors · +91 96119 87667"
            ),
        ),
        (
            "followup_24h_nudge",
            "stage:New",
            24,
            "02 · 24-Hour Gentle Check-In",
            "Quick follow-up for your {{location}} apartment · Ibhan Interiors",
            (
                "Hello {{name}},\n\n"
                "Checking in gently on your {{location}} enquiry from yesterday.\n"
                "If you already have the builder floor plan PDF or tentative possession month ready, reply here or share it on WhatsApp (+91 96119 87667) so we can prepare a realistic layout and BOQ band.\n\n"
                "Warm regards,\n"
                "Ibhan Interiors"
            ),
        ),
        (
            "followup_day3_guide",
            "stage:Contacted",
            72,
            "03 · Day-3 Indian Climate Material Guide",
            "Monsoon-ready kitchen & wardrobe material notes for {{location}}",
            (
                "Hello {{name}},\n\n"
                "Before locking any interior quote for {{location}}, here is a quick material comparison for humid summers and heavy monsoons:\n"
                "- Specify IS:710 BWP marine plywood around sinks and vanities.\n"
                "- Pair wipe-clean quartz counters with 2mm PUR edge-banding.\n"
                "- Compare room concepts on our modular kitchen gallery: https://ibhaninteriors.com/services/modular-kitchens.html\n\n"
                "Let us know a comfortable time this week for a calm 20-minute floor-plan walkthrough.\n\n"
                "Warm regards,\n"
                "Ibhan Interiors · +91 96119 87667"
            ),
        ),
        (
            "consultation_prep",
            "stage:Consultation",
            0,
            "04 · Consultation Booked & Prep Checklist",
            "Your Ibhan Interiors Consultation Checklist for {{location}}",
            (
                "Hello {{name}},\n\n"
                "We are glad to confirm your Consultation stage for {{location}} (follow-up date: {{next_followup_date}}).\n\n"
                "To make our review practical and relaxed, please keep these 3 items handy if available:\n"
                "1. Apartment carpet-area plan or builder floor plan\n"
                "2. Must-keep appliances or existing furniture sizes\n"
                "3. Broad wardrobe / kitchen storage wish-list\n\n"
                "Reach us anytime on +91 96119 87667 or reply directly to this email.\n\n"
                "Warm regards,\n"
                "Ibhan Interiors"
            ),
        ),
        (
            "proposal_followup_48h",
            "stage:Proposal",
            48,
            "05 · 48-Hour Proposal & BOQ Review Follow-Up",
            "Questions on your itemized BOQ for {{location}}? · Ibhan Interiors",
            (
                "Hello {{name}},\n\n"
                "Sharing a polite follow-up on the itemized BOQ & finish proposal we prepared for {{location}}.\n"
                "Would you like to walk through any room specifications, hardware options, or phasing adjustments together? Happy to refine every detail so your budget feels clear before starting.\n\n"
                "Warm regards,\n"
                "Ibhan Interiors · +91 96119 87667"
            ),
        ),
        (
            "won_onboarding",
            "stage:Won",
            0,
            "06 · Project Confirmed & Welcome Onboarding",
            "Welcome aboard {{name}} · Starting your {{location}} home journey",
            (
                "Hello {{name}},\n\n"
                "Thank you for trusting Ibhan Interiors with your home at {{location}}!\n\n"
                "Our team is now initializing site measurement verification, drawing schedules, and weekly milestone tracking so everything moves smoothly from handover checks to move-in day.\n"
                "Save our direct helpline (+91 96119 87667) for immediate milestone updates.\n\n"
                "Warm regards,\n"
                "Ibhan Interiors"
            ),
        ),
        (
            "newsletter_welcome",
            "on_subscribe",
            0,
            "07 · Seasonal Newsletter Welcome",
            "Welcome to Ibhan Interiors Home Planning Notes",
            (
                "Hello,\n\n"
                "Thank you for subscribing to Ibhan Interiors seasonal planning notes.\n"
                "Start with our practical handover and budget guides anytime:\n"
                "https://ibhaninteriors.com/blog.html\n\n"
                "Zero spam · Written for homeowners planning thoughtful interiors.\n\n"
                "Warm regards,\n"
                "Ibhan Interiors · +91 96119 87667\n\n"
                "Unsubscribe anytime: {{unsubscribe_url}}"
            ),
        ),
    ]
    for key, trig, delay_h, name, subj, body_t in templates:
        conn.execute(
            """
            INSERT OR IGNORE INTO email_templates (
                template_key, stage_trigger, delay_hours, name, subject, body_text, is_active, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (key, trig, delay_h, name, subj, body_t, now),
        )
    conn.commit()


def is_rule_enabled(conn: sqlite3.Connection, rule_key: str) -> bool:
    row = conn.execute("SELECT is_enabled FROM automation_rules WHERE rule_key = ?", (rule_key,)).fetchone()
    return bool(row and int(row[0]) == 1)


def compute_lead_score(
    phone: str,
    email: str,
    location: str,
    brief: str,
    budget_range: str,
    target_start_date: str,
) -> tuple[int, str, int]:
    score = 15  # baseline for verified form submission
    if len(normalize_phone(phone)) >= 10:
        score += 20
    if is_valid_email(email):
        score += 20
    if budget_range.strip() and is_valid_budget(budget_range):
        score += 15
    if target_start_date.strip() and is_valid_date_str(target_start_date, allow_year_month=True):
        score += 10
    loc_l = (location or "").lower()
    if any(k in loc_l for k in SOUTH_CORRIDOR_KEYS):
        score += 10
    brief_l = (brief or "").lower()
    if len(brief_l) >= 24 or any(w in brief_l for w in ("bhk", "kitchen", "wardrobe", "turnkey", "renovation")):
        score += 10
    score = min(100, max(10, score))
    priority = "Hot" if score >= 75 else ("Warm" if score >= 45 else "Standard")

    est_value = 750000
    if "3bhk" in brief_l or "3-bhk" in brief_l or "3 bhk" in brief_l:
        est_value = 1250000
    elif "2bhk" in brief_l or "2-bhk" in brief_l or "2 bhk" in brief_l:
        est_value = 850000
    elif "kitchen" in brief_l:
        est_value = 320000
    elif "wardrobe" in brief_l:
        est_value = 240000
    elif "renovation" in brief_l:
        est_value = 950000
    return score, priority, est_value


def log_lead_activity(
    conn: sqlite3.Connection,
    enquiry_id: int,
    activity_type: str,
    summary: str,
    actor: str = "system",
    created_at: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO lead_activities (enquiry_id, activity_type, summary, actor, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (enquiry_id, activity_type, summary, actor, created_at or utc_now()),
    )


def build_email_html(subject: str, body_text: str) -> str:
    paragraphs = "".join(
        f'<p style="margin:0 0 14px;color:#23252B;font-size:15px;line-height:1.6;">{html.escape(line)}</p>'
        for line in body_text.split("\n")
        if line.strip()
    )
    return (
        '<!doctype html><html><body style="margin:0;padding:24px;background:#F5F1E8;'
        'font-family:Outfit,Arial,sans-serif;color:#23252B;">'
        '<div style="max-width:600px;margin:0 auto;background:#FFFFFF;border:1px solid #DFD7C8;'
        'border-top:4px solid #C2A05A;border-radius:14px;overflow:hidden;">'
        '<div style="background:#0E1F3D;padding:20px 24px;color:#F5F1E8;">'
        '<div style="font-size:11px;letter-spacing:0.14em;text-transform:uppercase;color:#C2A05A;">Ibhan Interiors</div>'
        f'<h2 style="margin:6px 0 0;font-size:20px;font-weight:600;color:#F5F1E8;">{html.escape(subject)}</h2>'
        '</div>'
        f'<div style="padding:24px;">{paragraphs}'
        '<div style="margin-top:20px;padding-top:16px;border-top:1px solid #ECE6DA;font-size:12px;color:#4E5158;">'
        'Ibhan Interiors · +91 96119 87667 · ibhaninteriors@gmail.com'
        '</div></div></div></body></html>'
    )


def render_template_fields(tpl: sqlite3.Row, ctx: dict[str, str]) -> tuple[str, str, str]:
    subj = tpl["subject"]
    body = tpl["body_text"]
    for k, v in ctx.items():
        placeholder = "{{" + k + "}}"
        subj = subj.replace(placeholder, str(v or ""))
        body = body.replace(placeholder, str(v or ""))
    return subj, body, build_email_html(subj, body)


def enqueue_template_email(
    conn: sqlite3.Connection,
    enquiry_id: int,
    recipient_email: str,
    recipient_name: str,
    template_key: str,
    ctx: dict[str, str],
    *,
    force_delay_hours: int | None = None,
    send_immediately: bool = False,
    defer_dispatch: bool = False,
) -> int | None:
    email_addr = normalize_email(recipient_email)
    if not is_valid_email(email_addr):
        return None
    tpl = conn.execute(
        "SELECT * FROM email_templates WHERE template_key = ? AND is_active = 1",
        (template_key,),
    ).fetchone()
    if tpl is None:
        return None

    if enquiry_id > 0:
        dup = conn.execute(
            "SELECT id FROM email_queue WHERE enquiry_id = ? AND template_key = ? AND status IN ('scheduled', 'sent', 'spooled')",
            (enquiry_id, template_key),
        ).fetchone()
        if dup is not None:
            return int(dup[0])

    delay_h = int(tpl["delay_hours"]) if force_delay_hours is None else int(force_delay_hours)
    now = utc_now()
    scheduled_for = now if delay_h <= 0 else utc_offset(hours=delay_h)
    subj, body_t, body_h = render_template_fields(tpl, ctx)

    cur = conn.execute(
        """
        INSERT INTO email_queue (
            enquiry_id, recipient_email, recipient_name, template_key,
            subject, body_text, body_html, scheduled_for, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'scheduled', ?)
        """,
        (enquiry_id, email_addr, recipient_name, template_key, subj, body_t, body_h, scheduled_for, now),
    )
    qid = int(cur.lastrowid)
    if enquiry_id > 0:
        log_lead_activity(conn, enquiry_id, "email_scheduled", f"Queued '{tpl['name']}' for {email_addr}", "system", now)
    if not defer_dispatch and (send_immediately or delay_h <= 0):
        q_row = conn.execute("SELECT * FROM email_queue WHERE id = ?", (qid,)).fetchone()
        if q_row is not None:
            dispatch_email_item(conn, q_row, now)
    return qid


def dispatch_email_item(conn: sqlite3.Connection, q_row: sqlite3.Row, now_iso: str | None = None) -> dict[str, Any]:
    now = now_iso or utc_now()
    qid = int(q_row["id"])
    recipient = q_row["recipient_email"]
    tpl_key = str(q_row["template_key"] or "")
    subject = q_row["subject"]
    body_text = q_row["body_text"]
    body_html = q_row["body_html"]

    # Recheck subscriber opt-in status immediately before dispatching newsletter mail
    if tpl_key.startswith("newsletter_campaign:") or tpl_key == "newsletter_welcome":
        sub_row = conn.execute(
            "SELECT COALESCE(status, 'active') AS status FROM newsletter_subscribers WHERE email = ?",
            (normalize_email(recipient),),
        ).fetchone()
        if sub_row is not None and sub_row["status"] != "active":
            conn.execute(
                "UPDATE email_queue SET status = 'cancelled', error_msg = ? WHERE id = ?",
                ("Subscriber unsubscribed prior to dispatch", qid),
            )
            if tpl_key.startswith("newsletter_campaign:"):
                camp_id_s = tpl_key.split(":", 1)[1]
                if camp_id_s.isdigit():
                    sync_newsletter_campaign_stats(conn, int(camp_id_s))
            return {"id": qid, "status": "cancelled", "delivery_channel": "none", "error_msg": "unsubscribed"}

    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    channel = "local_outbox"
    final_status = "spooled"
    err_msg = "SMTP_HOST not configured; spooled locally"
    sent_at_val = ""

    if smtp_host:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = os.environ.get("SMTP_USER", os.environ.get("OWNER_EMAIL", "ibhaninteriors@gmail.com"))
            msg["To"] = recipient
            msg.set_content(body_text)
            msg.add_alternative(body_html, subtype="html")
            port = int(os.environ.get("SMTP_PORT", "587"))
            with smtplib.SMTP(smtp_host, port, timeout=6) as server:
                server.starttls()
                user = os.environ.get("SMTP_USER", "")
                pw = os.environ.get("SMTP_PASS", "")
                if user and pw:
                    server.login(user, pw)
                server.send_message(msg)
            channel = "smtp_email"
            final_status = "sent"
            err_msg = ""
            sent_at_val = now
        except Exception as exc:
            err_msg = f"SMTP delivery failed ({exc})"
            channel = "smtp_failed"
            final_status = "failed"
            sent_at_val = ""

    EMAIL_OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    html_file = EMAIL_OUTBOX_DIR / f"email_{qid}.html"
    meta_file = EMAIL_OUTBOX_DIR / f"email_{qid}.json"
    html_file.write_text(body_html, encoding="utf-8")
    meta_file.write_text(
        json.dumps(
            {
                "id": qid,
                "enquiry_id": int(q_row["enquiry_id"] or 0),
                "recipient_email": recipient,
                "recipient_name": q_row["recipient_name"] or "",
                "template_key": q_row["template_key"],
                "subject": subject,
                "status": final_status,
                "delivery_channel": channel,
                "error_msg": err_msg,
                "processed_at": now,
                "sent_at": sent_at_val,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    conn.execute(
        """
        UPDATE email_queue
        SET status = ?, sent_at = ?, delivery_channel = ?, error_msg = ?
        WHERE id = ?
        """,
        (final_status, sent_at_val, channel, err_msg, qid),
    )
    enq_id = int(q_row["enquiry_id"] or 0)
    if enq_id > 0:
        if final_status == "sent":
            conn.execute(
                "UPDATE enquiries SET last_contacted_at = ?, updated_at = ? WHERE id = ?",
                (now, now, enq_id),
            )
            log_lead_activity(conn, enq_id, "email_sent", f"Sent '{subject}' to {recipient} ({channel})", "system", now)
        elif final_status == "spooled":
            log_lead_activity(conn, enq_id, "email_spooled", f"Spooled '{subject}' locally for {recipient} (SMTP disabled)", "system", now)
        else:
            log_lead_activity(conn, enq_id, "email_failed", f"Failed sending '{subject}' to {recipient}: {err_msg}", "system", now)
    if tpl_key.startswith("newsletter_campaign:"):
        camp_id_s = tpl_key.split(":", 1)[1]
        if camp_id_s.isdigit():
            sync_newsletter_campaign_stats(conn, int(camp_id_s))
    return {"id": qid, "status": final_status, "delivery_channel": channel, "error_msg": err_msg}


def build_lead_context(lead_row: sqlite3.Row, contact_row: sqlite3.Row | None) -> dict[str, str]:
    name = (contact_row["name"] if contact_row else "") or "Homeowner"
    phone = (contact_row["phone"] if contact_row else "") or "+91 96119 87667"
    email = (contact_row["email"] if contact_row else "") or ""
    return {
        "name": name,
        "location": lead_row["project_location"],
        "brief": lead_row["brief"],
        "stage": lead_row["stage"],
        "priority": lead_row["priority"] if "priority" in lead_row.keys() else "Standard",
        "next_followup_date": lead_row["next_followup_date"] or utc_now()[:10],
        "phone": phone,
        "email": email,
    }


def dispatch_email_ids(email_ids: list[int]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if not email_ids:
        return results
    now = utc_now()
    for qid in email_ids:
        with db_conn() as conn:
            q_row = conn.execute("SELECT * FROM email_queue WHERE id = ?", (qid,)).fetchone()
            if q_row is not None and q_row["status"] in ("scheduled", "failed"):
                results.append(dispatch_email_item(conn, q_row, now))
    return results


def apply_stage_transition(
    conn: sqlite3.Connection,
    lead_id: int,
    target_stage: str,
    *,
    expected_stage: str | None = None,
    notes: str | None = None,
    next_followup_date: str | None = None,
    deal_value: int | None = None,
    auto_followup_paused: int | None = None,
    actor: str = "owner",
    defer_dispatch: bool = False,
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
    if row is None:
        raise KeyError("Lead not found")

    old_stage = row["stage"]
    if expected_stage is not None and old_stage != expected_stage:
        raise ValueError(f"Stage conflict: expected '{expected_stage}', current stage is '{old_stage}'")

    now = utc_now()
    final_notes = row["notes"] if notes is None else notes.strip()
    final_deal = int(row["deal_value"] or 0) if deal_value is None else int(deal_value)

    if next_followup_date is not None:
        final_followup = next_followup_date.strip()
    elif target_stage != old_stage:
        if target_stage in ("Won", "Lost"):
            final_followup = ""
        else:
            final_followup = utc_offset(days=STAGE_FOLLOWUP_DAYS.get(target_stage, 2))[:10]
    else:
        final_followup = row["next_followup_date"] or ""

    converted_at = row["converted_at"] or ""
    if target_stage in ("Consultation", "Proposal", "Won") and not converted_at:
        converted_at = now

    if auto_followup_paused is not None:
        paused = int(bool(auto_followup_paused))
    elif target_stage in ("Won", "Lost"):
        paused = 1
    elif old_stage in ("Won", "Lost"):
        paused = 0
    else:
        paused = int(row["auto_followup_paused"] or 0)

    assigned_step = {
        "New": "Welcome & Discovery",
        "Contacted": "Floor-Plan Collection",
        "Consultation": "Design & Budget Walkthrough",
        "Proposal": "Itemized BOQ Review",
        "Won": "Onboarding & Site Execution",
        "Lost": "Closed / Archived",
    }.get(target_stage, "Follow-Up")

    if expected_stage is not None:
        upd_cur = conn.execute(
            """
            UPDATE enquiries
            SET stage = ?, next_followup_date = ?, notes = ?, deal_value = ?,
                converted_at = ?, auto_followup_paused = ?, assigned_step = ?, updated_at = ?
            WHERE id = ? AND stage = ?
            """,
            (target_stage, final_followup, final_notes, final_deal, converted_at, paused, assigned_step, now, lead_id, expected_stage),
        )
        if upd_cur.rowcount == 0:
            raise ValueError(f"Stage conflict: expected '{expected_stage}', stage changed concurrently")
    else:
        conn.execute(
            """
            UPDATE enquiries
            SET stage = ?, next_followup_date = ?, notes = ?, deal_value = ?,
                converted_at = ?, auto_followup_paused = ?, assigned_step = ?, updated_at = ?
            WHERE id = ?
            """,
            (target_stage, final_followup, final_notes, final_deal, converted_at, paused, assigned_step, now, lead_id),
        )

    immediate_email_ids: list[int] = []
    if target_stage != old_stage:
        log_lead_activity(conn, lead_id, "stage_change", f"Stage converted: {old_stage} -> {target_stage}", actor, now)
        ev_map = {
            "Consultation": "consultation_booked",
            "Proposal": "proposal_sent",
            "Won": "lead_won",
        }
        if target_stage in ev_map:
            ev_name = ev_map[target_stage]
            already_ev = conn.execute(
                """
                SELECT 1 FROM funnel_events
                WHERE event_type = ? AND json_extract(meta_json, '$.lead_id') = ?
                LIMIT 1
                """,
                (ev_name, lead_id),
            ).fetchone()
            if already_ev is None:
                conn.execute(
                    """
                    INSERT INTO funnel_events (event_type, audience_tag, source_channel, landing_page, cta_source, meta_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev_name,
                        row["audience_tag"],
                        row["source_channel"],
                        row["landing_page"],
                        row["cta_source"],
                        json.dumps({"lead_id": lead_id, "from": old_stage, "to": target_stage}),
                        now,
                    ),
                )

        # Cancel superseded pending drip emails from previous stages
        conn.execute(
            """
            UPDATE email_queue
            SET status = 'cancelled', error_msg = ?
            WHERE enquiry_id = ? AND status = 'scheduled' AND template_key != 'lead_instant_welcome'
            """,
            (f"Superseded by stage transition to {target_stage}", lead_id),
        )

        # Schedule/dispatch stage-matched email sequence
        if paused == 0 and is_rule_enabled(conn, "drip_sequence_scheduler"):
            updated_row = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
            contact_row = conn.execute("SELECT * FROM contacts WHERE id = ?", (row["contact_id"],)).fetchone()
            if updated_row is not None and contact_row is not None and contact_row["email"]:
                ctx = build_lead_context(updated_row, contact_row)
                tpls = conn.execute(
                    "SELECT * FROM email_templates WHERE stage_trigger = ? AND is_active = 1",
                    (f"stage:{target_stage}",),
                ).fetchall()
                for tpl in tpls:
                    is_imm = int(tpl["delay_hours"]) == 0
                    qid = enqueue_template_email(
                        conn,
                        lead_id,
                        contact_row["email"],
                        contact_row["name"],
                        tpl["template_key"],
                        ctx,
                        send_immediately=is_imm,
                        defer_dispatch=defer_dispatch,
                    )
                    if qid is not None and is_imm and defer_dispatch:
                        immediate_email_ids.append(qid)
    elif final_notes != (row["notes"] or ""):
        log_lead_activity(conn, lead_id, "note", f"Updated notes: {final_notes[:120]}", actor, now)

    latest = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
    result = dict(latest) if latest else {"id": lead_id, "stage": target_stage}
    result["_immediate_email_ids"] = immediate_email_ids
    return result


def row_to_campaign(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "issue_month": row["issue_month"],
        "title": row["title"],
        "subject": row["subject"],
        "preheader": row["preheader"] or "",
        "intro_text": row["intro_text"] or "",
        "featured_post_ids": json.loads(row["featured_post_ids_json"] or "[]"),
        "cta_label": row["cta_label"] or "Explore Services & Book Consultation",
        "cta_url": row["cta_url"] or "https://ibhaninteriors.com/services.html",
        "status": row["status"] or "draft",
        "scheduled_for": row["scheduled_for"] or "",
        "sent_at": row["sent_at"] or "",
        "recipient_count": int(row["recipient_count"] or 0),
        "sent_count": int(row["sent_count"] or 0),
        "spooled_count": int(row["spooled_count"] or 0),
        "failed_count": int(row["failed_count"] or 0),
        "created_at": row["created_at"] or "",
        "updated_at": row["updated_at"] or "",
    }


def render_newsletter_campaign(
    campaign: dict[str, Any],
    featured_posts: list[dict[str, Any]],
    unsubscribe_url: str = "",
) -> tuple[str, str, str]:
    subj = campaign["subject"]
    preheader = campaign.get("preheader") or ""
    intro = campaign.get("intro_text") or ""
    cta_label = campaign.get("cta_label") or "Explore Services"
    cta_url = campaign.get("cta_url") or "https://ibhaninteriors.com/services.html"

    text_lines = [
        f"Ibhan Interiors · Monthly Home Planning Notes ({campaign['issue_month']})",
        "",
        intro,
        "",
    ]
    post_cards_html: list[str] = []
    for p in featured_posts:
        post_url = f"https://ibhaninteriors.com/blog.html?post={p['slug']}"
        text_lines.append(f"- {p['title']} ({p['category']}): {p.get('excerpt') or ''}")
        text_lines.append(f"  Read: {post_url}")
        post_cards_html.append(
            '<div style="margin:0 0 16px;padding:16px;border:1px solid #ECE6DA;border-radius:10px;background:#FAF8F3;">'
            f'<div style="font-size:11px;letter-spacing:0.1em;text-transform:uppercase;color:#B35C3E;font-weight:600;">{html.escape(p["category"])} · {html.escape(p["read_time"])}</div>'
            f'<h3 style="margin:6px 0;font-size:17px;color:#0E1F3D;">{html.escape(p["title"])}</h3>'
            f'<p style="margin:0 0 10px;font-size:14px;line-height:1.55;color:#4E5158;">{html.escape(p.get("excerpt") or p.get("subtitle") or "")}</p>'
            f'<a href="{html.escape(post_url)}" style="font-size:13px;font-weight:600;color:#0E1F3D;text-decoration:underline;">Read Guide →</a>'
            '</div>'
        )

    text_lines.extend(["", f"{cta_label}: {cta_url}", "", "Ibhan Interiors · +91 96119 87667"])
    if unsubscribe_url:
        text_lines.append(f"Unsubscribe: {unsubscribe_url}")

    intro_html = "".join(
        f'<p style="margin:0 0 14px;color:#23252B;font-size:15px;line-height:1.6;">{html.escape(line)}</p>'
        for line in intro.split("\n")
        if line.strip()
    )
    unsub_html = (
        f' · <a href="{html.escape(unsubscribe_url)}" style="color:#4E5158;">Unsubscribe</a>'
        if unsubscribe_url
        else ""
    )
    pre_html = (
        f'<div style="display:none;max-height:0;overflow:hidden;opacity:0;">{html.escape(preheader)}</div>'
        if preheader
        else ""
    )
    body_html = (
        '<!doctype html><html><body style="margin:0;padding:24px;background:#F5F1E8;'
        'font-family:Outfit,Arial,sans-serif;color:#23252B;">'
        f'{pre_html}'
        '<div style="max-width:620px;margin:0 auto;background:#FFFFFF;border:1px solid #DFD7C8;'
        'border-top:4px solid #C2A05A;border-radius:14px;overflow:hidden;">'
        '<div style="background:#0E1F3D;padding:22px 24px;color:#F5F1E8;">'
        f'<div style="font-size:11px;letter-spacing:0.14em;text-transform:uppercase;color:#C2A05A;">Ibhan Interiors · {html.escape(campaign["issue_month"])}</div>'
        f'<h2 style="margin:6px 0 0;font-size:21px;font-weight:600;color:#F5F1E8;">{html.escape(subj)}</h2>'
        '</div>'
        f'<div style="padding:24px;">{intro_html}'
        f'{"".join(post_cards_html)}'
        f'<div style="margin:22px 0 6px;"><a href="{html.escape(cta_url)}" style="display:inline-block;padding:12px 20px;background:#0E1F3D;color:#F5F1E8;text-decoration:none;border-radius:8px;font-size:14px;font-weight:600;">{html.escape(cta_label)}</a></div>'
        '<div style="margin-top:22px;padding-top:16px;border-top:1px solid #ECE6DA;font-size:12px;color:#4E5158;">'
        f'Ibhan Interiors · +91 96119 87667 · ibhaninteriors@gmail.com{unsub_html}'
        '</div></div></div></body></html>'
    )
    return subj, "\n".join(text_lines), body_html


def parse_iso_utc(raw: str) -> str | None:
    val = (raw or "").strip()
    if not val:
        return ""
    norm = val[:-1] + "+00:00" if val.endswith("Z") else val
    try:
        dt = datetime.fromisoformat(norm)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def get_published_posts_by_ids(conn: sqlite3.Connection, post_ids: list[int]) -> tuple[list[dict[str, Any]], list[int]]:
    clean_ids = [int(pid) for pid in post_ids if str(pid).isdigit()]
    if not clean_ids:
        return [], []
    placeholders = ",".join("?" for _ in clean_ids)
    rows = conn.execute(
        f"SELECT * FROM blog_posts WHERE id IN ({placeholders}) AND status = 'published' ORDER BY published_at DESC, id DESC",
        clean_ids,
    ).fetchall()
    published = [row_to_post(r) for r in rows]
    found_ids = {p["id"] for p in published}
    omitted_ids = [pid for pid in clean_ids if pid not in found_ids]
    return published, omitted_ids


def queue_newsletter_campaign(conn: sqlite3.Connection, campaign_id: int, scheduled_for: str | None = None) -> list[int]:
    c_row = conn.execute("SELECT * FROM newsletter_campaigns WHERE id = ?", (campaign_id,)).fetchone()
    if c_row is None:
        raise KeyError("Campaign not found")
    camp = row_to_campaign(c_row)
    featured_posts, _ = get_published_posts_by_ids(conn, camp["featured_post_ids"])

    subs = conn.execute(
        "SELECT id, email, unsubscribe_token FROM newsletter_subscribers WHERE COALESCE(status, 'active') = 'active' ORDER BY id ASC"
    ).fetchall()
    now = utc_now()
    sched_time = scheduled_for or camp["scheduled_for"] or now
    tpl_key = f"newsletter_campaign:{campaign_id}"
    queued_ids: list[int] = []
    for sub in subs:
        email_addr = normalize_email(sub["email"])
        if not is_valid_email(email_addr):
            continue
        token = sub["unsubscribe_token"] or secrets.token_urlsafe(12)
        if not sub["unsubscribe_token"]:
            conn.execute("UPDATE newsletter_subscribers SET unsubscribe_token = ? WHERE id = ?", (token, sub["id"]))
        dup = conn.execute(
            "SELECT id FROM email_queue WHERE template_key = ? AND recipient_email = ? AND status IN ('scheduled', 'sent', 'spooled')",
            (tpl_key, email_addr),
        ).fetchone()
        if dup is not None:
            continue
        unsub_url = f"{PUBLIC_ORIGIN}/api/newsletter/unsubscribe?token={token}"
        subj, body_t, body_h = render_newsletter_campaign(camp, featured_posts, unsub_url)
        cur = conn.execute(
            """
            INSERT INTO email_queue (
                enquiry_id, recipient_email, recipient_name, template_key,
                subject, body_text, body_html, scheduled_for, status, created_at
            ) VALUES (0, ?, ?, ?, ?, ?, ?, ?, 'scheduled', ?)
            """,
            (email_addr, email_addr.split("@")[0].title(), tpl_key, subj, body_t, body_h, sched_time, now),
        )
        queued_ids.append(int(cur.lastrowid))

    conn.execute(
        """
        UPDATE newsletter_campaigns
        SET recipient_count = ?, scheduled_for = ?, updated_at = ?
        WHERE id = ?
        """,
        (len(subs), sched_time, now, campaign_id),
    )
    return queued_ids


def sync_newsletter_campaign_stats(conn: sqlite3.Connection, campaign_id: int) -> dict[str, Any]:
    tpl_key = f"newsletter_campaign:{campaign_id}"
    counts = conn.execute(
        """
        SELECT
            SUM(CASE WHEN status = 'sent' THEN 1 ELSE 0 END) AS sent_cnt,
            SUM(CASE WHEN status = 'spooled' THEN 1 ELSE 0 END) AS spooled_cnt,
            SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_cnt,
            SUM(CASE WHEN status = 'scheduled' THEN 1 ELSE 0 END) AS sched_cnt
        FROM email_queue
        WHERE template_key = ?
        """,
        (tpl_key,),
    ).fetchone()
    sent_c = int(counts["sent_cnt"] or 0) if counts else 0
    spooled_c = int(counts["spooled_cnt"] or 0) if counts else 0
    failed_c = int(counts["failed_cnt"] or 0) if counts else 0
    sched_c = int(counts["sched_cnt"] or 0) if counts else 0

    now = utc_now()
    if sched_c > 0:
        new_status = "scheduled"
        sent_at = ""
    elif sent_c > 0 and failed_c == 0:
        new_status = "sent"
        sent_at = now
    elif spooled_c > 0 and sent_c == 0 and failed_c == 0:
        new_status = "spooled"
        sent_at = ""
    elif failed_c > 0 and (sent_c > 0 or spooled_c > 0):
        new_status = "partial"
        sent_at = now if sent_c > 0 else ""
    elif failed_c > 0:
        new_status = "failed"
        sent_at = ""
    else:
        new_status = "no_recipients"
        sent_at = ""

    conn.execute(
        """
        UPDATE newsletter_campaigns
        SET status = ?, sent_at = COALESCE(NULLIF(?, ''), sent_at),
            sent_count = ?, spooled_count = ?, failed_count = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_status, sent_at, sent_c, spooled_c, failed_c, now, campaign_id),
    )
    row = conn.execute("SELECT * FROM newsletter_campaigns WHERE id = ?", (campaign_id,)).fetchone()
    return row_to_campaign(row)


def run_automation_cycle(
    force_due: bool = False,
    email_id: int | None = None,
    retry_failed: bool = False,
) -> dict[str, Any]:
    with AUTOMATION_LOCK:
        now = utc_now()
        today_str = now[:10]
        summary = {
            "sent_emails": 0,
            "spooled_emails": 0,
            "failed_emails": 0,
            "scheduled_drips": 0,
            "auto_advanced": 0,
            "escalated": 0,
            "newsletters_processed": 0,
            "run_at": now,
        }

        with db_conn() as conn:
            # 1. Dispatch due (or targeted) emails
            if email_id is not None:
                due_rows = conn.execute(
                    "SELECT * FROM email_queue WHERE id = ? AND status IN ('scheduled', 'failed')",
                    (email_id,),
                ).fetchall()
            elif retry_failed:
                due_rows = conn.execute(
                    "SELECT * FROM email_queue WHERE status = 'failed' ORDER BY id ASC"
                ).fetchall()
            elif force_due:
                due_rows = conn.execute(
                    "SELECT * FROM email_queue WHERE status = 'scheduled' ORDER BY id ASC"
                ).fetchall()
            else:
                due_rows = conn.execute(
                    "SELECT * FROM email_queue WHERE status = 'scheduled' AND scheduled_for <= ? ORDER BY id ASC",
                    (now,),
                ).fetchall()

            for q_row in due_rows:
                res = dispatch_email_item(conn, q_row, now)
                if res["status"] == "sent":
                    summary["sent_emails"] += 1
                elif res["status"] == "spooled":
                    summary["spooled_emails"] += 1
                else:
                    summary["failed_emails"] += 1

            # 2. Auto-advance New leads whose instant welcome email was actually sent by provider
            if is_rule_enabled(conn, "auto_advance_on_welcome"):
                new_rows = conn.execute(
                    """
                    SELECT e.id FROM enquiries e
                    JOIN email_queue q ON q.enquiry_id = e.id
                    WHERE e.stage = 'New' AND e.auto_followup_paused = 0
                      AND q.template_key = 'lead_instant_welcome' AND q.status = 'sent'
                    GROUP BY e.id
                    """
                ).fetchall()
                for nr in new_rows:
                    apply_stage_transition(conn, int(nr["id"]), "Contacted", actor="automation")
                    summary["auto_advanced"] += 1
                conn.execute(
                    "UPDATE automation_rules SET last_run_at = ?, runs_count = runs_count + ? WHERE rule_key = 'auto_advance_on_welcome'",
                    (now, 1 if summary["auto_advanced"] or force_due else 0),
                )

            # 3. Schedule missing stage drip emails for active leads
            if is_rule_enabled(conn, "drip_sequence_scheduler"):
                active_leads = conn.execute(
                    """
                    SELECT e.*, c.name AS c_name, c.phone AS c_phone, c.email AS c_email
                    FROM enquiries e
                    JOIN contacts c ON c.id = e.contact_id
                    WHERE e.stage IN ('New', 'Contacted', 'Consultation', 'Proposal')
                      AND e.auto_followup_paused = 0 AND c.email != ''
                    """
                ).fetchall()
                for lead in active_leads:
                    tpls = conn.execute(
                        "SELECT * FROM email_templates WHERE stage_trigger = ? AND is_active = 1",
                        (f"stage:{lead['stage']}",),
                    ).fetchall()
                    for tpl in tpls:
                        exists = conn.execute(
                            "SELECT 1 FROM email_queue WHERE enquiry_id = ? AND template_key = ?",
                            (lead["id"], tpl["template_key"]),
                        ).fetchone()
                        if exists is None:
                            ctx = build_lead_context(lead, {"name": lead["c_name"], "phone": lead["c_phone"], "email": lead["c_email"]})  # type: ignore[arg-type]
                            enqueue_template_email(
                                conn,
                                int(lead["id"]),
                                lead["c_email"],
                                lead["c_name"],
                                tpl["template_key"],
                                ctx,
                                send_immediately=False,
                            )
                            summary["scheduled_drips"] += 1
                conn.execute(
                    "UPDATE automation_rules SET last_run_at = ?, runs_count = runs_count + 1 WHERE rule_key = 'drip_sequence_scheduler'",
                    (now,),
                )

            # 4. Escalate overdue follow-ups (once per lead per day)
            if is_rule_enabled(conn, "stale_lead_escalation"):
                overdue = conn.execute(
                    """
                    SELECT e.id, e.project_location, e.next_followup_date, e.stage, c.name
                    FROM enquiries e
                    JOIN contacts c ON c.id = e.contact_id
                    WHERE e.stage IN ('New', 'Contacted', 'Consultation', 'Proposal')
                      AND e.next_followup_date != '' AND e.next_followup_date < ?
                    """,
                    (today_str,),
                ).fetchall()
                for od in overdue:
                    already_logged = conn.execute(
                        """
                        SELECT 1 FROM lead_activities
                        WHERE enquiry_id = ? AND activity_type = 'sla_escalation' AND created_at LIKE ?
                        """,
                        (od["id"], f"{today_str}%"),
                    ).fetchone()
                    if already_logged is None:
                        log_lead_activity(
                            conn,
                            int(od["id"]),
                            "sla_escalation",
                            f"Follow-up overdue (due {od['next_followup_date']} while in {od['stage']})",
                            "automation",
                            now,
                        )
                        summary["escalated"] += 1
                conn.execute(
                    "UPDATE automation_rules SET last_run_at = ?, runs_count = runs_count + 1 WHERE rule_key = 'stale_lead_escalation'",
                    (now,),
                )

            # 5. Dispatch due monthly newsletter campaigns
            if is_rule_enabled(conn, "monthly_newsletter_digest"):
                if force_due:
                    due_camps = conn.execute(
                        "SELECT id FROM newsletter_campaigns WHERE status = 'scheduled' ORDER BY id ASC"
                    ).fetchall()
                else:
                    due_camps = conn.execute(
                        "SELECT id FROM newsletter_campaigns WHERE status = 'scheduled' AND scheduled_for != '' AND scheduled_for <= ? ORDER BY id ASC",
                        (now,),
                    ).fetchall()
                for camp_row in due_camps:
                    cid = int(camp_row["id"])
                    qids = queue_newsletter_campaign(conn, cid, scheduled_for=now)
                    for qid in qids:
                        q_row = conn.execute("SELECT * FROM email_queue WHERE id = ?", (qid,)).fetchone()
                        if q_row is not None and q_row["status"] == "scheduled":
                            res = dispatch_email_item(conn, q_row, now)
                            if res["status"] == "sent":
                                summary["sent_emails"] += 1
                            elif res["status"] == "spooled":
                                summary["spooled_emails"] += 1
                            else:
                                summary["failed_emails"] += 1
                    sync_newsletter_campaign_stats(conn, cid)
                    summary["newsletters_processed"] += 1
                conn.execute(
                    "UPDATE automation_rules SET last_run_at = ?, runs_count = runs_count + ? WHERE rule_key = 'monthly_newsletter_digest'",
                    (now, 1 if due_camps or force_due else 0),
                )

            # 6. Recover any pending owner_notifications left uncommitted/unspooled
            pending_notifs = conn.execute(
                "SELECT n.*, e.audience_tag, e.project_location, e.brief, e.budget_range, e.target_start_date, e.source_channel, e.landing_page, e.utm_campaign, e.cta_source, COALESCE(NULLIF(e.submitted_name,''), c.name) AS c_name, COALESCE(NULLIF(e.submitted_phone,''), c.phone) AS c_phone, COALESCE(NULLIF(e.submitted_email,''), c.email) AS c_email FROM owner_notifications n JOIN enquiries e ON e.id = n.enquiry_id JOIN contacts c ON c.id = e.contact_id WHERE n.status = 'pending' AND n.created_at <= ?",
                (utc_offset(hours=0),),
            ).fetchall()

        for pn in pending_notifs:
            deliver_owner_notification(
                int(pn["id"]),
                int(pn["enquiry_id"]),
                pn["recipient"],
                pn["subject"],
                pn["body"],
                pn["created_at"],
                {
                    "name": pn["c_name"],
                    "phone": pn["c_phone"],
                    "email": pn["c_email"],
                    "audience_tag": pn["audience_tag"],
                    "project_location": pn["project_location"],
                    "brief": pn["brief"],
                    "budget_range": pn["budget_range"],
                    "target_start_date": pn["target_start_date"],
                    "source_channel": pn["source_channel"],
                    "landing_page": pn["landing_page"],
                    "utm_campaign": pn["utm_campaign"],
                    "cta_source": pn["cta_source"],
                },
            )

        return summary


def automation_worker_loop() -> None:
    while True:
        time.sleep(30)
        try:
            run_automation_cycle(force_due=False)
        except Exception as exc:
            log_event("error", "automation_worker_error", error=str(exc))


def db_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def queue_owner_notification(
    conn: sqlite3.Connection,
    enquiry_id: int,
    lead_payload: dict[str, Any],
) -> tuple[int, str, str, str, str]:
    owner_email = os.environ.get("OWNER_EMAIL", "ibhaninteriors@gmail.com")
    subject = f"[Ibhan Interiors CRM] New {lead_payload['audience_tag']} Enquiry · {lead_payload['name']} ({lead_payload['project_location']})"
    body = (
        f"New enquiry saved in CRM (Lead #{enquiry_id})\n"
        f"Audience Tag: {lead_payload['audience_tag']}\n"
        f"Name: {lead_payload['name']}\n"
        f"Phone: {lead_payload.get('phone') or '-'}\n"
        f"Email: {lead_payload.get('email') or '-'}\n"
        f"Project Location: {lead_payload['project_location']}\n"
        f"Budget (Optional): {lead_payload.get('budget_range') or 'Not specified'}\n"
        f"Target Start (Optional): {lead_payload.get('target_start_date') or 'Not specified'}\n"
        f"Appointment Date (Optional): {lead_payload.get('appointment_date') or 'Not specified'}\n"
        f"Appointment Slot (Optional): {lead_payload.get('appointment_slot') or 'Not specified'}\n"
        f"Brief: {lead_payload['brief']}\n"
        f"Source Channel: {lead_payload['source_channel']}\n"
        f"Landing Page: {lead_payload.get('landing_page') or '/'}\n"
        f"Campaign: {lead_payload.get('utm_campaign') or '-'}\n"
        f"CTA Source: {lead_payload.get('cta_source') or '-'}\n"
    )
    now = utc_now()
    cur = conn.execute(
        """
        INSERT INTO owner_notifications (enquiry_id, channel, recipient, subject, body, status, created_at)
        VALUES (?, 'pending', ?, ?, ?, 'pending', ?)
        """,
        (enquiry_id, owner_email, subject, body, now),
    )
    return int(cur.lastrowid), owner_email, subject, body, now


def deliver_owner_notification(
    notif_id: int,
    enquiry_id: int,
    owner_email: str,
    subject: str,
    body: str,
    created_at: str,
    lead_payload: dict[str, Any],
) -> None:
    channel = "local_spool"
    status = "spooled_local"
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    if smtp_host:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = os.environ.get("SMTP_USER", owner_email)
            msg["To"] = owner_email
            msg.set_content(body)
            port = int(os.environ.get("SMTP_PORT", "587"))
            with smtplib.SMTP(smtp_host, port, timeout=6) as server:
                server.starttls()
                user = os.environ.get("SMTP_USER", "")
                pw = os.environ.get("SMTP_PASS", "")
                if user and pw:
                    server.login(user, pw)
                server.send_message(msg)
            channel = "smtp_email"
            status = "sent"
        except Exception as exc:
            channel = "smtp_failed"
            status = f"failed ({exc})"

    webhook_note = ""
    webhook = os.environ.get("CRM_WEBHOOK_URL", "").strip()
    if webhook:
        try:
            req = urllib.request.Request(
                webhook,
                data=json.dumps({"enquiry_id": enquiry_id, **lead_payload}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=4).read()
            webhook_note = "webhook_sent"
        except Exception as exc:
            webhook_note = f"webhook_failed ({exc})"

    NOTIF_DIR.mkdir(parents=True, exist_ok=True)
    spool_file = NOTIF_DIR / f"notif_{notif_id}.json"
    spool_file.write_text(
        json.dumps(
            {
                "id": notif_id,
                "enquiry_id": enquiry_id,
                "channel": channel,
                "recipient": owner_email,
                "subject": subject,
                "body": body,
                "status": status,
                "webhook_status": webhook_note,
                "created_at": created_at,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    with db_conn() as conn:
        conn.execute(
            "UPDATE owner_notifications SET channel = ?, status = ? WHERE id = ?",
            (channel, status if not webhook_note else f"{status}; {webhook_note}", notif_id),
        )
        if webhook_note.startswith("webhook_failed"):
            log_lead_activity(conn, enquiry_id, "webhook_failed", f"Owner webhook failed: {webhook_note}", "system")


def upsert_contact(
    conn: sqlite3.Connection,
    name: str,
    phone: str,
    email: str,
    audience_tag: str,
    now: str,
) -> int:
    norm_phone = normalize_phone(phone)
    norm_email = normalize_email(email)

    phone_row = (
        conn.execute("SELECT id, name, phone, email FROM contacts WHERE phone = ?", (norm_phone,)).fetchone()
        if norm_phone
        else None
    )
    email_row = (
        conn.execute("SELECT id, name, phone, email FROM contacts WHERE email = ?", (norm_email,)).fetchone()
        if norm_email
        else None
    )

    # Prevent silent merges when phone and email point to two different existing contacts
    if phone_row is not None and email_row is not None and int(phone_row["id"]) != int(email_row["id"]):
        cur = conn.execute(
            """
            INSERT INTO contacts (name, phone, email, audience_tag, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (name, norm_phone, norm_email, audience_tag, now, now),
        )
        return int(cur.lastrowid)

    row = phone_row if phone_row is not None else email_row
    if row is not None:
        cid = int(row["id"])
        new_phone = norm_phone or row["phone"]
        new_email = norm_email or row["email"]
        # Preserve existing contact name if already present; enquiry stores its own submitted_name snapshot
        keep_name = row["name"] or name
        conn.execute(
            """
            UPDATE contacts
            SET name = ?, phone = ?, email = ?, audience_tag = ?, updated_at = ?
            WHERE id = ?
            """,
            (keep_name, new_phone, new_email, audience_tag, now, cid),
        )
        return cid

    cur = conn.execute(
        """
        INSERT INTO contacts (name, phone, email, audience_tag, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (name, norm_phone, norm_email, audience_tag, now, now),
    )
    return int(cur.lastrowid)


STAFF_LOGIN_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Staff Sign In | Ibhan Interiors</title>
  <style>
    body { margin: 0; font-family: system-ui, -apple-system, sans-serif; background: #F5F1E8; color: #23252B; display: grid; place-items: center; min-height: 100vh; padding: 20px; }
    .card { width: 100%; max-width: 400px; background: #fff; border: 1px solid #DFD7C8; border-top: 4px solid #C2A05A; border-radius: 14px; padding: 28px; box-shadow: 0 12px 32px rgba(14,31,61,0.08); }
    .eyebrow { font-size: 11px; letter-spacing: 0.14em; text-transform: uppercase; color: #9C7938; font-weight: 600; }
    h1 { margin: 6px 0 8px; font-size: 22px; color: #0E1F3D; }
    p { margin: 0 0 18px; font-size: 14px; color: #4E5158; line-height: 1.5; }
    label { display: block; font-size: 13px; font-weight: 600; margin-bottom: 6px; color: #0E1F3D; }
    input[type="password"] { width: 100%; box-sizing: border-box; padding: 10px 12px; border: 1px solid #C8C0B0; border-radius: 8px; font-size: 15px; margin-bottom: 14px; }
    button { width: 100%; padding: 11px 16px; border: 0; border-radius: 8px; background: #0E1F3D; color: #F5F1E8; font-size: 14px; font-weight: 600; cursor: pointer; }
    button:hover { background: #17305C; }
    .err { color: #B42318; font-size: 13px; margin-top: 10px; min-height: 18px; }
    .back { display: inline-block; margin-top: 14px; font-size: 13px; color: #0E1F3D; text-decoration: none; }
  </style>
</head>
<body>
  <main class="card">
    <div class="eyebrow">Ibhan Interiors · Staff Workspace</div>
    <h1>Staff Sign In</h1>
    <p>Enter the studio staff password to access CRM leads, automation, and the Blog CMS.</p>
    <form id="loginForm">
      <label for="pw">Staff Password</label>
      <input id="pw" name="password" type="password" autocomplete="current-password" required autofocus />
      <button type="submit">Sign In</button>
      <div id="err" class="err" role="alert"></div>
    </form>
    <a class="back" href="/">← Back to Ibhan Interiors</a>
  </main>
  <script>
    document.getElementById('loginForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const err = document.getElementById('err');
      err.textContent = '';
      const password = document.getElementById('pw').value;
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password }),
      });
      if (res.ok) {
        window.location.reload();
        return;
      }
      const data = await res.json().catch(() => ({}));
      err.textContent = data.error || 'Invalid password.';
    });
  </script>
</body>
</html>
"""


STATIC_CACHE_LOCK = threading.Lock()
# path_str -> (mtime_ns, size, etag, content_type, raw_bytes, gzip_bytes_or_None)
STATIC_ASSET_CACHE: dict[str, tuple[int, int, str, str, bytes, bytes | None]] = {}
STATIC_CACHE_MAX_ENTRIES = 1024
STATIC_CACHE_MAX_FILE_BYTES = 2 * 1024 * 1024

COMPRESSIBLE_PREFIXES = ("text/",)
COMPRESSIBLE_TYPES = {
    "application/javascript",
    "application/x-javascript",
    "application/json",
    "application/xml",
    "image/svg+xml",
}
STATIC_IMMUTABLE_EXTS = (
    ".css",
    ".js",
    ".mjs",
    ".webp",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".ico",
    ".woff2",
    ".woff",
    ".ttf",
    ".mp4",
    ".webm",
)
CONTENT_TYPE_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".xml": "application/xml; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
}


def _is_compressible_mime(ctype: str) -> bool:
    base = (ctype or "").split(";", 1)[0].strip().lower()
    return base.startswith(COMPRESSIBLE_PREFIXES) or base in COMPRESSIBLE_TYPES


def _get_cached_static_entry(candidate: Path, ctype: str) -> tuple[int, int, str, str, bytes, bytes | None] | None:
    try:
        st = candidate.stat()
    except OSError:
        return None
    if st.st_size > STATIC_CACHE_MAX_FILE_BYTES:
        return None
    key = str(candidate)
    with STATIC_CACHE_LOCK:
        hit = STATIC_ASSET_CACHE.get(key)
        if hit is not None and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return hit
    try:
        raw = candidate.read_bytes()
    except OSError:
        return None
    etag = f'"{st.st_mtime_ns:x}-{len(raw):x}"'
    gz: bytes | None = None
    if len(raw) >= 256 and _is_compressible_mime(ctype):
        gz = gzip.compress(raw, compresslevel=6)
        if len(gz) >= len(raw):
            gz = None
    entry = (st.st_mtime_ns, len(raw), etag, ctype, raw, gz)
    with STATIC_CACHE_LOCK:
        if len(STATIC_ASSET_CACHE) >= STATIC_CACHE_MAX_ENTRIES and key not in STATIC_ASSET_CACHE:
            oldest_key = next(iter(STATIC_ASSET_CACHE))
            STATIC_ASSET_CACHE.pop(oldest_key, None)
        STATIC_ASSET_CACHE[key] = entry
    return entry


class IbhanHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._explicit_cache_control: str | None = None
        super().__init__(*args, directory=str(SITE_DIR), **kwargs)

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def _compute_cache_control(self) -> str:
        if self._explicit_cache_control:
            return self._explicit_cache_control
        method = (getattr(self, "command", "GET") or "GET").upper()
        if method not in ("GET", "HEAD"):
            return "no-store"
        raw_req = getattr(self, "_orig_request_path", None) or self.path
        parsed = urlparse(raw_req)
        norm_path = self._normalized_path(parsed.path)
        has_version = "v=" in (parsed.query or "")

        if norm_path in ("/crm.html", "/cms.html", "/crm", "/cms", "/staff-login"):
            return "no-store"
        if norm_path.startswith("/api/"):
            if norm_path in ("/api/services", "/api/content") and not self._is_authenticated():
                return "public, no-cache"
            if norm_path == "/api/cms/posts" and not self._is_authenticated() and "preview=1" not in (parsed.query or ""):
                return "public, no-cache"
            return "no-store"
        if norm_path.startswith("/assets/uploads/"):
            return "public, max-age=2592000, immutable"
        if norm_path.endswith(STATIC_IMMUTABLE_EXTS):
            if has_version:
                return "public, max-age=31536000, immutable"
            return "public, max-age=604800, stale-while-revalidate=86400"
        if norm_path == "/" or norm_path.endswith((".html", ".xml", ".txt", ".webmanifest")):
            if "preview=1" in (parsed.query or ""):
                return "no-store"
            return "public, max-age=0, must-revalidate"
        return "no-store"

    def _accepts_gzip(self) -> bool:
        ae = (self.headers.get("Accept-Encoding") or "").lower()
        return "gzip" in ae

    def _etag_matches(self, etag: str) -> bool:
        inm = (self.headers.get("If-None-Match") or "").strip()
        if not inm or not etag:
            return False
        if inm == "*":
            return True
        target = etag[2:] if etag.startswith("W/") else etag
        for token in inm.split(","):
            tok = token.strip()
            if tok.startswith("W/"):
                tok = tok[2:].strip()
            if tok == target:
                return True
        return False

    def end_headers(self) -> None:
        raw_req = getattr(self, "_orig_request_path", None) or self.path
        clean_path = raw_req.split("?", 1)[0].lower()
        norm_clean = self._normalized_path(clean_path)
        self.send_header("Cache-Control", self._compute_cache_control())

        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        if (self.headers.get("X-Forwarded-Proto") or "").lower() == "https":
            self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

        if norm_clean.startswith("/api/crm/outbox/"):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data: https:; frame-ancestors 'self'",
            )
        elif norm_clean in ("/crm.html", "/cms.html", "/crm", "/cms", "/staff-login"):
            self.send_header("Content-Security-Policy", "frame-ancestors 'self'; object-src 'none'; base-uri 'self'")
        super().end_headers()
        self._explicit_cache_control = None

    def _send_bytes(
        self,
        status: int,
        content_type: str,
        raw: bytes,
        *,
        etag: str | None = None,
        gz_override: bytes | None = None,
        extra_headers: dict[str, str] | None = None,
        cache_control: str | None = None,
    ) -> None:
        if cache_control:
            self._explicit_cache_control = cache_control
        cc = self._compute_cache_control()
        method = (getattr(self, "command", "GET") or "GET").upper()
        is_compressible = _is_compressible_mime(content_type)

        if status == 200 and method in ("GET", "HEAD") and cc != "no-store":
            if etag is None:
                digest = hashlib.sha256(raw).hexdigest()[:20]
                etag = f'"{digest}-{len(raw):x}"'
            if self._etag_matches(etag):
                self.send_response(304)
                self.send_header("ETag", etag)
                if is_compressible:
                    self.send_header("Vary", "Accept-Encoding")
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                return

        body = raw
        use_gzip = False
        if status == 200 and is_compressible and len(raw) >= 256 and self._accepts_gzip():
            gz = gz_override if gz_override is not None else gzip.compress(raw, compresslevel=6)
            if len(gz) < len(raw):
                body = gz
                use_gzip = True

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if etag and cc != "no-store":
            self.send_header("ETag", etag)
        if is_compressible:
            self.send_header("Vary", "Accept-Encoding")
        if use_gzip:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if method != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, payload: Any, extra_headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, "application/json; charset=utf-8", raw, extra_headers=extra_headers)

    def _send_html(self, status: int, html_text: str, *, cache_control: str | None = None) -> None:
        raw = html_text.encode("utf-8")
        self._send_bytes(status, "text/html; charset=utf-8", raw, cache_control=cache_control)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    @staticmethod
    def _normalized_path(raw_path: str) -> str:
        norm = posixpath.normpath("/" + (raw_path or "/").lstrip("/"))
        if norm != "/" and norm.endswith("/"):
            norm = norm.rstrip("/")
        return norm.lower()

    def _client_ip(self) -> str:
        fwd = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return fwd or (self.client_address[0] if self.client_address else "unknown")

    def _is_bearer_authenticated(self) -> bool:
        auth_hdr = (self.headers.get("Authorization") or "").strip()
        if auth_hdr.lower().startswith("bearer "):
            token = auth_hdr[7:].strip()
            api_token = os.environ.get("IBHAN_API_TOKEN", "").strip()
            if api_token and hmac.compare_digest(token, api_token):
                return True
            if verify_staff_password(token):
                return True
            if verify_session_token(token):
                return True
        return False

    def _is_authenticated(self) -> bool:
        if self._is_bearer_authenticated():
            return True

        raw_cookie = self.headers.get("Cookie") or ""
        if raw_cookie:
            cookie: SimpleCookie = SimpleCookie()
            try:
                cookie.load(raw_cookie)
            except Exception:
                return False
            if SESSION_COOKIE_NAME in cookie:
                return verify_session_token(cookie[SESSION_COOKIE_NAME].value)
        return False

    def _check_csrf_origin(self) -> bool:
        if self._is_bearer_authenticated():
            return True
        host = (self.headers.get("Host") or "").strip().lower()
        origin = (self.headers.get("Origin") or "").strip()
        referer = (self.headers.get("Referer") or "").strip()
        if origin:
            orig_host = urlparse(origin).netloc.lower()
            if host and orig_host != host:
                return False
        elif referer:
            ref_host = urlparse(referer).netloc.lower()
            if host and ref_host != host:
                return False
        return True

    def _require_staff(self, *, check_csrf: bool = False) -> bool:
        if not self._is_authenticated():
            self._send_json(401, {"ok": False, "error": "Authentication required."})
            return False
        if check_csrf and not self._check_csrf_origin():
            self._send_json(403, {"ok": False, "error": "Cross-origin request blocked."})
            return False
        return True

    def _serve_file_with_caching_and_range(
        self,
        candidate: Path,
        ctype: str,
        *,
        cache_control: str | None = None,
    ) -> bool:
        if not candidate.is_file():
            return False
        if cache_control:
            self._explicit_cache_control = cache_control
        method = (getattr(self, "command", "GET") or "GET").upper()
        range_hdr = (self.headers.get("Range") or "").strip()

        # Byte-range support for video/media scrubbing and large files
        if range_hdr.startswith("bytes=") and not _is_compressible_mime(ctype):
            try:
                st = candidate.stat()
                total = st.st_size
                etag = f'"{st.st_mtime_ns:x}-{total:x}"'
                spec = range_hdr[6:].split(",", 1)[0].strip()
                start_s, end_s = spec.split("-", 1)
                if start_s == "":
                    suffix_len = int(end_s)
                    start = max(0, total - suffix_len)
                    end = total - 1
                else:
                    start = int(start_s)
                    end = int(end_s) if end_s else total - 1
                if 0 <= start <= end < total:
                    chunk_len = end - start + 1
                    self.send_response(206)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Accept-Ranges", "bytes")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                    self.send_header("Content-Length", str(chunk_len))
                    if self._compute_cache_control() != "no-store":
                        self.send_header("ETag", etag)
                    self.end_headers()
                    if method != "HEAD":
                        with candidate.open("rb") as fh:
                            fh.seek(start)
                            remaining = chunk_len
                            while remaining > 0:
                                buf = fh.read(min(65536, remaining))
                                if not buf:
                                    break
                                self.wfile.write(buf)
                                remaining -= len(buf)
                    return True
            except Exception:
                pass

        cached = _get_cached_static_entry(candidate, ctype)
        if cached is not None:
            _, _, etag, _, raw, gz = cached
            extra = {"Accept-Ranges": "bytes"} if not _is_compressible_mime(ctype) else None
            self._send_bytes(
                200,
                ctype,
                raw,
                etag=etag,
                gz_override=gz,
                extra_headers=extra,
                cache_control=cache_control,
            )
            return True

        # Fallback streaming for large files (> 2 MB)
        try:
            st = candidate.stat()
        except OSError:
            return False
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        cc = self._compute_cache_control()
        if method in ("GET", "HEAD") and cc != "no-store" and self._etag_matches(etag):
            self.send_response(304)
            self.send_header("ETag", etag)
            self.end_headers()
            return True
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        if cc != "no-store":
            self.send_header("ETag", etag)
        self.send_header("Content-Length", str(st.st_size))
        self.end_headers()
        if method != "HEAD":
            with candidate.open("rb") as fh:
                shutil.copyfileobj(fh, self.wfile, length=65536)
        return True

    def _serve_uploaded_file(self, rel_path: str) -> bool:
        clean = rel_path.lstrip("/")
        if not clean or ".." in clean or "/" in clean or "\\" in clean:
            return False
        for base_dir in (UPLOAD_DIR, LEGACY_UPLOAD_DIR):
            candidate = (base_dir / clean).resolve()
            try:
                candidate.relative_to(base_dir.resolve())
            except ValueError:
                continue
            if candidate.is_file():
                ext = candidate.suffix.lower()
                ctype = CONTENT_TYPE_OVERRIDES.get(ext, "application/octet-stream")
                return self._serve_file_with_caching_and_range(
                    candidate,
                    ctype,
                    cache_control="public, max-age=2592000, immutable",
                )
        return False

    def _serve_site_static(self, raw_url_path: str) -> None:
        rel = posixpath.normpath("/" + (raw_url_path or "/").lstrip("/")).lstrip("/")
        target = (SITE_DIR / rel).resolve()
        try:
            target.relative_to(SITE_DIR.resolve())
        except ValueError:
            self._send_json(404, {"error": "Not found"})
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            self._send_json(404, {"error": "Not found"})
            return
        ext = target.suffix.lower()
        ctype = CONTENT_TYPE_OVERRIDES.get(ext) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        self._serve_file_with_caching_and_range(target, ctype)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        self._orig_request_path = self.path
        parsed = urlparse(self.path)
        norm_path = self._normalized_path(parsed.path)

        # Block hidden dotfiles and raw data files from static serving
        if "/." in norm_path or norm_path.startswith("/data/"):
            self._send_json(404, {"error": "Not found"})
            return

        if norm_path in LEGACY_REDIRECTS:
            target = LEGACY_REDIRECTS[norm_path]
            if parsed.query:
                target = f"{target}?{parsed.query}"
            self.send_response(301)
            self.send_header("Location", target)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if norm_path in ("/crm.html", "/cms.html", "/crm", "/cms", "/staff-login"):
            if not self._is_authenticated():
                self._send_html(401, STAFF_LOGIN_HTML, cache_control="no-store")
                return
            if norm_path in ("/crm", "/staff-login"):
                self.path = "/crm.html"
            elif norm_path == "/cms":
                self.path = "/cms.html"
            elif norm_path in ("/crm.html", "/cms.html"):
                self.path = norm_path

        if parsed.path.startswith("/assets/uploads/"):
            rel = parsed.path[len("/assets/uploads/"):]
            if self._serve_uploaded_file(rel):
                return
            self._send_json(404, {"error": "Upload not found"})
            return

        if parsed.path == "/favicon.ico":
            ico_path = SITE_DIR / "assets" / "brand" / "favicon.ico"
            if ico_path.exists():
                data = ico_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/x-icon")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            svg = (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                '<rect width="32" height="32" rx="0" fill="#0E1F3D"/>'
                '<text x="16" y="21" text-anchor="middle" font-family="sans-serif" '
                'font-size="14" font-weight="600" fill="#F5F1E8">II</text></svg>'
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(svg)))
            self.end_headers()
            self.wfile.write(svg)
            return

        if parsed.path in ("/api/health", "/healthz"):
            try:
                with db_conn() as conn:
                    conn.execute("SELECT 1").fetchone()
                writable = DATA_DIR.exists() and os.access(DATA_DIR, os.W_OK)
                if not writable:
                    self._send_json(503, {"ok": False, "service": "ibhan-crm", "db": "ok", "storage": "not_writable", "time": utc_now()})
                    return
                self._send_json(200, {"ok": True, "service": "ibhan-crm", "db": "ok", "storage": "ok", "time": utc_now()})
            except Exception as exc:
                self._send_json(503, {"ok": False, "service": "ibhan-crm", "error": str(exc), "time": utc_now()})
            return

        if parsed.path == "/api/auth/session":
            self._send_json(200, {"authenticated": self._is_authenticated()})
            return

        if parsed.path == "/api/crm/leads":
            if not self._require_staff():
                return
            self._handle_get_leads(parsed.query)
            return

        if parsed.path == "/api/crm/analytics":
            if not self._require_staff():
                return
            self._handle_get_analytics()
            return

        if parsed.path == "/api/crm/automation":
            if not self._require_staff():
                return
            self._handle_get_automation()
            return

        m_outbox = re.match(r"^/api/crm/outbox/(\d+)$", parsed.path)
        if m_outbox:
            if not self._require_staff():
                return
            self._handle_get_outbox_email(int(m_outbox.group(1)))
            return

        if parsed.path == "/api/services":
            svc_path = SITE_DIR / "data" / "services.json"
            if svc_path.exists():
                self._send_json(200, json.loads(svc_path.read_text(encoding="utf-8")))
            else:
                self._send_json(200, {"services": []})
            return

        if parsed.path == "/api/content":
            if CONTENT_PATH.exists():
                data = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
            elif SEED_CONTENT_PATH.exists():
                data = json.loads(SEED_CONTENT_PATH.read_text(encoding="utf-8"))
            else:
                data = {"portfolio": [], "blog": []}
            with db_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM blog_posts WHERE status = 'published' ORDER BY published_at DESC, id DESC"
                ).fetchall()
                data["blog"] = [row_to_post(r) for r in rows]
            self._send_json(200, data)
            return

        if parsed.path == "/api/cms/newsletters":
            if not self._require_staff():
                return
            self._handle_get_cms_newsletters()
            return

        if parsed.path == "/api/newsletter/unsubscribe":
            self._handle_newsletter_unsubscribe(parsed.query)
            return

        if parsed.path == "/api/cms/posts":
            self._handle_get_cms_posts(parsed.query)
            return

        m_post = re.match(r"^/api/cms/posts/([^/]+)$", parsed.path)
        if m_post:
            self._handle_get_cms_post(m_post.group(1))
            return

        if norm_path == "/blog.html":
            self._handle_get_blog_html(parsed.query)
            return

        self._serve_site_static(urlparse(self.path).path)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/auth/login":
            ip = self._client_ip()
            now_ts = time.time()
            with LOGIN_RATE_LOCK:
                recent = [t for t in LOGIN_FAILURES.get(ip, []) if now_ts - t < LOGIN_WINDOW_SEC]
                LOGIN_FAILURES[ip] = recent
                if len(recent) >= LOGIN_MAX_ATTEMPTS:
                    retry_after = max(1, int(LOGIN_WINDOW_SEC - (now_ts - recent[0])))
                    self._send_json(
                        429,
                        {"ok": False, "error": "Too many failed sign-in attempts. Please wait and try again."},
                        extra_headers={"Retry-After": str(retry_after)},
                    )
                    return

            try:
                data = self._read_json_body()
            except Exception:
                self._send_json(400, {"ok": False, "error": "Invalid JSON body."})
                return
            password = str(data.get("password", ""))
            if not verify_staff_password(password):
                with LOGIN_RATE_LOCK:
                    LOGIN_FAILURES.setdefault(ip, []).append(now_ts)
                self._send_json(401, {"ok": False, "error": "Invalid staff password."})
                return

            with LOGIN_RATE_LOCK:
                LOGIN_FAILURES.pop(ip, None)

            token = create_session_token()
            is_https = (self.headers.get("X-Forwarded-Proto") or "").lower() == "https"
            secure_attr = "; Secure" if is_https else ""
            cookie_val = f"{SESSION_COOKIE_NAME}={token}; Path=/; Max-Age={SESSION_TTL_SECONDS}; HttpOnly; SameSite=Strict{secure_attr}"
            self._send_json(200, {"ok": True, "authenticated": True}, extra_headers={"Set-Cookie": cookie_val})
            return

        if parsed.path == "/api/auth/logout":
            if not self._check_csrf_origin():
                self._send_json(403, {"ok": False, "error": "Cross-origin request blocked."})
                return
            cookie_val = f"{SESSION_COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"
            self._send_json(200, {"ok": True, "authenticated": False}, extra_headers={"Set-Cookie": cookie_val})
            return

        if parsed.path == "/api/enquiries":
            self._handle_post_enquiry()
            return

        if parsed.path == "/api/events":
            self._handle_post_event()
            return

        if parsed.path == "/api/newsletter":
            self._handle_post_newsletter()
            return

        if parsed.path == "/api/newsletter/unsubscribe":
            self._handle_newsletter_unsubscribe_confirm()
            return

        if parsed.path == "/api/cms/newsletters":
            if not self._require_staff(check_csrf=True):
                return
            self._handle_create_cms_newsletter()
            return

        if parsed.path == "/api/cms/newsletters/auto-draft":
            if not self._require_staff(check_csrf=True):
                return
            self._handle_auto_draft_newsletter()
            return

        m_nl_prev = re.match(r"^/api/cms/newsletters/(\d+)/preview$", parsed.path)
        if m_nl_prev:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_preview_cms_newsletter(int(m_nl_prev.group(1)))
            return

        m_nl_send = re.match(r"^/api/cms/newsletters/(\d+)/send$", parsed.path)
        if m_nl_send:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_send_cms_newsletter(int(m_nl_send.group(1)))
            return

        if parsed.path == "/api/cms/posts":
            if not self._require_staff(check_csrf=True):
                return
            self._handle_create_cms_post()
            return

        if parsed.path == "/api/cms/upload":
            if not self._require_staff(check_csrf=True):
                return
            self._handle_cms_upload()
            return

        if parsed.path == "/api/crm/automation/run":
            if not self._require_staff(check_csrf=True):
                return
            self._handle_run_automation()
            return

        m_conv = re.match(r"^/api/crm/leads/(\d+)/convert$", parsed.path)
        if m_conv:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_convert_lead(int(m_conv.group(1)))
            return

        m_send = re.match(r"^/api/crm/leads/(\d+)/send-email$", parsed.path)
        if m_send:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_manual_lead_email(int(m_send.group(1)))
            return

        self._send_json(404, {"error": "Not found"})

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        m = re.match(r"^/api/crm/leads/(\d+)$", parsed.path)
        if m:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_patch_lead(int(m.group(1)))
            return
        m_rule = re.match(r"^/api/crm/automation/rules/([^/]+)$", parsed.path)
        if m_rule:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_patch_rule(m_rule.group(1))
            return
        self._send_json(404, {"error": "Not found"})

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/content":
            if not self._require_staff(check_csrf=True):
                return
            self._handle_put_content()
            return
        m_tpl = re.match(r"^/api/crm/automation/templates/(\d+)$", parsed.path)
        if m_tpl:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_put_template(int(m_tpl.group(1)))
            return
        m_nl = re.match(r"^/api/cms/newsletters/(\d+)$", parsed.path)
        if m_nl:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_update_cms_newsletter(int(m_nl.group(1)))
            return
        m_post = re.match(r"^/api/cms/posts/(\d+)$", parsed.path)
        if m_post:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_update_cms_post(int(m_post.group(1)))
            return
        self._send_json(404, {"error": "Not found"})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        m_nl = re.match(r"^/api/cms/newsletters/(\d+)$", parsed.path)
        if m_nl:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_delete_cms_newsletter(int(m_nl.group(1)))
            return
        m_post = re.match(r"^/api/cms/posts/(\d+)$", parsed.path)
        if m_post:
            if not self._require_staff(check_csrf=True):
                return
            self._handle_delete_cms_post(int(m_post.group(1)))
            return
        self._send_json(404, {"error": "Not found"})

    def _handle_post_enquiry(self) -> None:
        if (
            self.headers.get("X-Simulate-Failure") == "1"
            and os.environ.get("IBHAN_ENV", "").strip().lower() != "production"
        ):
            self._send_json(503, {"saved": False, "error": "Simulated CRM outage for retry verification."})
            return

        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"saved": False, "error": "Invalid JSON body."})
            return

        if not isinstance(data, dict):
            self._send_json(400, {"saved": False, "error": "Request body must be a JSON object."})
            return

        name = str(data.get("name", "")).strip()
        contact_input = str(data.get("contact", "")).strip()
        phone = str(data.get("phone", "")).strip()
        email = str(data.get("email", "")).strip()
        if contact_input and not (phone or email):
            if "@" in contact_input:
                email = contact_input
            else:
                phone = contact_input

        project_location = str(data.get("project_location", "")).strip()
        brief = str(data.get("brief", "")).strip()
        audience_tag = str(data.get("audience_tag", "Homeowner")).strip()
        if audience_tag not in VALID_AUDIENCES:
            audience_tag = "Homeowner"

        budget_range = str(data.get("budget_range", "")).strip()
        target_start_date = str(data.get("target_start_date", "")).strip()
        appointment_date = str(data.get("appointment_date", "")).strip()
        appointment_slot = str(data.get("appointment_slot", "")).strip()[:60]
        submission_id = str(data.get("submission_id", "")).strip() or str(uuid.uuid4())
        landing_page = str(data.get("landing_page", "/")).strip()
        cta_source = str(data.get("cta_source", "")).strip()
        utm_source = str(data.get("utm_source", "")).strip()
        utm_medium = str(data.get("utm_medium", "")).strip()
        utm_campaign = str(data.get("utm_campaign", "")).strip()
        referrer = str(data.get("referrer", "")).strip()
        source_channel = classify_source(utm_source, utm_medium, referrer, cta_source)

        field_errors: dict[str, str] = {}
        if len(name) < 2:
            field_errors["name"] = "Please enter your name."
        if not phone and not email:
            field_errors["contact"] = "Please share a phone number or email address."
        else:
            if phone and not is_valid_phone(phone):
                field_errors["phone"] = "Please enter a valid phone number (8 to 15 digits)."
            if email and not is_valid_email(email):
                field_errors["email"] = "Please enter a valid email address."
        if len(project_location) < 2:
            field_errors["project_location"] = "Please enter the project location (e.g., Behala, Joka, Amtala)."
        if len(brief) < 4:
            field_errors["brief"] = "Please share a short project brief."
        if budget_range and not is_valid_budget(budget_range):
            field_errors["budget_range"] = "Please enter a valid budget range."
        if target_start_date and not is_valid_date_str(target_start_date, allow_year_month=True):
            field_errors["target_start_date"] = "Target start date must be YYYY-MM-DD or YYYY-MM."
        if appointment_date and not is_valid_date_str(appointment_date, allow_year_month=False):
            field_errors["appointment_date"] = "Appointment date must be YYYY-MM-DD."

        if field_errors:
            self._send_json(
                400,
                {
                    "saved": False,
                    "error": " ".join(field_errors.values()),
                    "field_errors": field_errors,
                },
            )
            return

        now = utc_now()
        norm_phone = normalize_phone(phone)
        norm_email = normalize_email(email)
        lead_payload = {
            "name": name,
            "phone": norm_phone,
            "email": norm_email,
            "audience_tag": audience_tag,
            "project_location": project_location,
            "brief": brief,
            "budget_range": budget_range,
            "target_start_date": target_start_date,
            "appointment_date": appointment_date,
            "appointment_slot": appointment_slot,
            "source_channel": source_channel,
            "landing_page": landing_page,
            "utm_campaign": utm_campaign,
            "cta_source": cta_source,
        }

        welcome_email_id: int | None = None
        should_auto_advance = False
        with db_conn() as conn:
            existing = conn.execute(
                "SELECT id, contact_id, stage FROM enquiries WHERE submission_id = ?",
                (submission_id,),
            ).fetchone()
            if existing is not None:
                self._send_json(
                    200,
                    {
                        "saved": True,
                        "duplicate_prevented": True,
                        "lead_id": int(existing["id"]),
                        "contact_id": int(existing["contact_id"]),
                        "stage": existing["stage"],
                        "audience_tag": audience_tag,
                    },
                )
                return

            lead_score, priority, est_deal_value = compute_lead_score(
                phone, email, project_location, brief, budget_range, target_start_date
            )
            sla_date = ""
            if is_rule_enabled(conn, "auto_qualify_and_sla"):
                sla_date = now[:10] if priority == "Hot" else utc_offset(days=1)[:10]

            contact_id = upsert_contact(conn, name, phone, email, audience_tag, now)
            cur = conn.execute(
                """
                INSERT INTO enquiries (
                    submission_id, contact_id, audience_tag, project_location, brief,
                    budget_range, target_start_date, appointment_date, appointment_slot, stage, next_followup_date, notes,
                    landing_page, cta_source, utm_source, utm_medium, utm_campaign,
                    referrer, source_channel, lead_score, priority, assigned_step,
                    deal_value, submitted_name, submitted_phone, submitted_email,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'New', ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Welcome & Discovery', ?, ?, ?, ?, ?, ?)
                """,
                (
                    submission_id,
                    contact_id,
                    audience_tag,
                    project_location,
                    brief,
                    budget_range,
                    target_start_date,
                    appointment_date,
                    appointment_slot,
                    sla_date,
                    landing_page,
                    cta_source,
                    utm_source,
                    utm_medium,
                    utm_campaign,
                    referrer,
                    source_channel,
                    lead_score,
                    priority,
                    est_deal_value,
                    name,
                    norm_phone,
                    norm_email,
                    now,
                    now,
                ),
            )
            lead_id = int(cur.lastrowid)
            log_lead_activity(
                conn,
                lead_id,
                "created",
                f"Enquiry captured for {project_location} · Score {lead_score}/100 ({priority})",
                "system",
                now,
            )

            conn.execute(
                """
                INSERT INTO funnel_events (event_type, audience_tag, source_channel, landing_page, cta_source, meta_json, created_at)
                VALUES ('form_submit_success', ?, ?, ?, ?, ?, ?)
                """,
                (
                    audience_tag,
                    source_channel,
                    landing_page,
                    cta_source,
                    json.dumps({"lead_id": lead_id, "utm_campaign": utm_campaign, "lead_score": lead_score}),
                    now,
                ),
            )

            notif_id, owner_email, notif_subj, notif_body, notif_ts = queue_owner_notification(
                conn, lead_id, lead_payload
            )

            final_stage = "New"
            if norm_email and is_rule_enabled(conn, "instant_client_welcome"):
                ctx = {
                    "name": name,
                    "location": project_location,
                    "brief": brief,
                    "stage": "New",
                    "priority": priority,
                    "next_followup_date": sla_date or now[:10],
                    "phone": norm_phone or "+91 96119 87667",
                    "email": norm_email,
                }
                welcome_email_id = enqueue_template_email(
                    conn,
                    lead_id,
                    norm_email,
                    name,
                    "lead_instant_welcome",
                    ctx,
                    send_immediately=True,
                    defer_dispatch=True,
                )
                should_auto_advance = bool(welcome_email_id and is_rule_enabled(conn, "auto_advance_on_welcome"))

            if is_rule_enabled(conn, "auto_qualify_and_sla"):
                conn.execute(
                    "UPDATE automation_rules SET last_run_at = ?, runs_count = runs_count + 1 WHERE rule_key = 'auto_qualify_and_sla'",
                    (now,),
                )
            if welcome_email_id:
                conn.execute(
                    "UPDATE automation_rules SET last_run_at = ?, runs_count = runs_count + 1 WHERE rule_key = 'instant_client_welcome'",
                    (now,),
                )

        # Post-commit external notifications and email dispatch
        deliver_owner_notification(notif_id, lead_id, owner_email, notif_subj, notif_body, notif_ts, lead_payload)
        if welcome_email_id:
            dispatch_results = dispatch_email_ids([welcome_email_id])
            if should_auto_advance and dispatch_results and dispatch_results[0].get("status") == "sent":
                with db_conn() as conn:
                    apply_stage_transition(conn, lead_id, "Contacted", actor="automation")
                    final_stage = "Contacted"

        self._send_json(
            201,
            {
                "saved": True,
                "duplicate_prevented": False,
                "lead_id": lead_id,
                "contact_id": contact_id,
                "notification_id": notif_id,
                "welcome_email_id": welcome_email_id,
                "stage": final_stage,
                "lead_score": lead_score,
                "priority": priority,
                "audience_tag": audience_tag,
                "source_channel": source_channel,
                "appointment_date": appointment_date,
                "appointment_slot": appointment_slot,
            },
        )

    def _handle_post_event(self) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return

        event_type = str(data.get("event_type", "")).strip()
        if not event_type:
            self._send_json(400, {"ok": False, "error": "Missing event_type"})
            return

        audience_tag = str(data.get("audience_tag", "")).strip()
        landing_page = str(data.get("landing_page", "/")).strip()
        cta_source = str(data.get("cta_source", "")).strip()
        utm_source = str(data.get("utm_source", "")).strip()
        utm_medium = str(data.get("utm_medium", "")).strip()
        utm_campaign = str(data.get("utm_campaign", "")).strip()
        referrer = str(data.get("referrer", "")).strip()
        source_channel = str(data.get("source_channel", "")).strip() or classify_source(
            utm_source, utm_medium, referrer, cta_source
        )
        meta = dict(data.get("meta")) if isinstance(data.get("meta"), dict) else {}
        if utm_campaign and "utm_campaign" not in meta:
            meta["utm_campaign"] = utm_campaign

        with db_conn() as conn:
            conn.execute(
                """
                INSERT INTO funnel_events (event_type, audience_tag, source_channel, landing_page, cta_source, meta_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_type, audience_tag, source_channel, landing_page, cta_source, json.dumps(meta), utc_now()),
            )
        self._send_json(201, {"ok": True})

    @staticmethod
    def _parse_optional_deal_value(data: dict[str, Any]) -> tuple[bool, int | None]:
        if "deal_value" not in data or data["deal_value"] is None:
            return True, None
        raw = data["deal_value"]
        if isinstance(raw, bool):
            return False, None
        if isinstance(raw, (int, float)):
            if isinstance(raw, float) and not raw.is_integer():
                return False, None
            val = int(raw)
            return (val >= 0), (val if val >= 0 else None)
        s = str(raw).strip()
        if s == "":
            return True, None
        if not re.fullmatch(r"\d+", s):
            return False, None
        return True, int(s)

    def _handle_post_newsletter(self) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"subscribed": False, "error": "Invalid JSON body."})
            return

        email = normalize_email(str(data.get("email", "")))
        source_page = str(data.get("source_page", "/")).strip() or "/"
        utm_source = str(data.get("utm_source", "")).strip()
        utm_medium = str(data.get("utm_medium", "")).strip()
        utm_campaign = str(data.get("utm_campaign", "")).strip()
        referrer = str(data.get("referrer", "")).strip()
        source_channel = classify_source(utm_source, utm_medium, referrer, "newsletter_form")
        if not is_valid_email(email):
            self._send_json(400, {"subscribed": False, "error": "Please enter a valid email address."})
            return

        now = utc_now()
        welcome_qid: int | None = None
        with db_conn() as conn:
            existing = conn.execute(
                "SELECT id, COALESCE(status, 'active') AS status FROM newsletter_subscribers WHERE email = ?",
                (email,),
            ).fetchone()
            already = existing is not None and existing["status"] == "active"
            if existing is not None and existing["status"] != "active":
                unsub_tok = secrets.token_urlsafe(12)
                conn.execute(
                    "UPDATE newsletter_subscribers SET status = 'active', unsubscribe_token = ? WHERE id = ?",
                    (unsub_tok, existing["id"]),
                )
            elif existing is None:
                unsub_tok = secrets.token_urlsafe(12)
                conn.execute(
                    "INSERT INTO newsletter_subscribers (email, source_page, status, unsubscribe_token, created_at) VALUES (?, ?, 'active', ?, ?)",
                    (email, source_page, unsub_tok, now),
                )
                if is_rule_enabled(conn, "instant_client_welcome"):
                    welcome_qid = enqueue_template_email(
                        conn,
                        0,
                        email,
                        email.split("@")[0].title(),
                        "newsletter_welcome",
                        {
                            "name": "Friend",
                            "email": email,
                            "location": "South Kolkata corridor",
                            "unsubscribe_url": f"{PUBLIC_ORIGIN}/api/newsletter/unsubscribe?token={unsub_tok}",
                        },
                        send_immediately=True,
                        defer_dispatch=True,
                    )
            meta = {"email": email, "already": already}
            if utm_campaign:
                meta["utm_campaign"] = utm_campaign
            conn.execute(
                """
                INSERT INTO funnel_events (event_type, audience_tag, source_channel, landing_page, cta_source, meta_json, created_at)
                VALUES ('newsletter_subscribe', 'Homeowner', ?, ?, 'newsletter_form', ?, ?)
                """,
                (source_channel, source_page, json.dumps(meta), now),
            )

        if welcome_qid:
            dispatch_email_ids([welcome_qid])

        self._send_json(200 if already else 201, {"subscribed": True, "already_subscribed": already, "email": email})

    def _handle_get_leads(self, query_str: str) -> None:
        qs = parse_qs(query_str)
        stage = (qs.get("stage") or [""])[0].strip()
        audience = (qs.get("audience") or [""])[0].strip()
        search = (qs.get("q") or [""])[0].strip().lower()

        sql = """
            SELECT
                e.*,
                COALESCE(NULLIF(e.submitted_name, ''), c.name) AS contact_name,
                COALESCE(NULLIF(e.submitted_phone, ''), c.phone) AS contact_phone,
                COALESCE(NULLIF(e.submitted_email, ''), c.email) AS contact_email,
                c.name AS profile_name
            FROM enquiries e
            JOIN contacts c ON c.id = e.contact_id
            WHERE 1=1
        """
        params: list[Any] = []
        if stage in VALID_STAGES:
            sql += " AND e.stage = ?"
            params.append(stage)
        if audience in VALID_AUDIENCES:
            sql += " AND e.audience_tag = ?"
            params.append(audience)
        if search:
            sql += (
                " AND (LOWER(COALESCE(NULLIF(e.submitted_name, ''), c.name)) LIKE ?"
                " OR LOWER(e.project_location) LIKE ? OR LOWER(e.brief) LIKE ?"
                " OR LOWER(COALESCE(NULLIF(e.submitted_email, ''), c.email)) LIKE ?"
                " OR COALESCE(NULLIF(e.submitted_phone, ''), c.phone) LIKE ?)"
            )
            like = f"%{search}%"
            params.extend([like, like, like, like, like])
        sql += " ORDER BY e.id DESC"

        with db_conn() as conn:
            leads = [dict(r) for r in conn.execute(sql, params).fetchall()]
            notifications = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM owner_notifications ORDER BY id DESC LIMIT 30"
                ).fetchall()
            ]

        self._send_json(200, {"leads": leads, "notifications": notifications, "stages": list(VALID_STAGES)})

    def _handle_patch_lead(self, lead_id: int) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return

        ok_deal, deal_value = self._parse_optional_deal_value(data)
        if not ok_deal:
            self._send_json(400, {"ok": False, "error": "deal_value must be a non-negative integer."})
            return

        next_followup_date = str(data["next_followup_date"]).strip() if "next_followup_date" in data else None
        if next_followup_date and not is_valid_date_str(next_followup_date, allow_year_month=False):
            self._send_json(400, {"ok": False, "error": "next_followup_date must be YYYY-MM-DD."})
            return

        expected_stage = str(data["expected_stage"]).strip() if "expected_stage" in data and data["expected_stage"] is not None else None
        notes = str(data["notes"]) if "notes" in data else None
        auto_paused = int(bool(data["auto_followup_paused"])) if "auto_followup_paused" in data else None

        immediate_ids: list[int] = []
        with db_conn() as conn:
            row = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Lead not found"})
                return

            new_stage = str(data.get("stage", row["stage"])).strip()
            if new_stage not in VALID_STAGES:
                self._send_json(400, {"ok": False, "error": f"Invalid stage: {new_stage}"})
                return

            try:
                updated = apply_stage_transition(
                    conn,
                    lead_id,
                    new_stage,
                    expected_stage=expected_stage,
                    notes=notes,
                    next_followup_date=next_followup_date,
                    deal_value=deal_value,
                    auto_followup_paused=auto_paused,
                    actor="owner",
                    defer_dispatch=True,
                )
            except ValueError as exc:
                self._send_json(409, {"ok": False, "error": str(exc)})
                return
            immediate_ids = updated.pop("_immediate_email_ids", [])

        if immediate_ids:
            dispatch_email_ids(immediate_ids)

        self._send_json(200, {"ok": True, "lead_id": lead_id, "stage": updated["stage"], "lead": updated})

    def _handle_convert_lead(self, lead_id: int) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            data = {}

        ok_deal, deal_val = self._parse_optional_deal_value(data)
        if not ok_deal:
            self._send_json(400, {"ok": False, "error": "deal_value must be a non-negative integer."})
            return

        expected_stage = str(data["expected_stage"]).strip() if "expected_stage" in data and data["expected_stage"] is not None else ""
        if not expected_stage or expected_stage not in VALID_STAGES:
            self._send_json(400, {"ok": False, "error": "expected_stage is required to convert a lead."})
            return
        notes_val = str(data["notes"]) if "notes" in data else None

        immediate_ids: list[int] = []
        with db_conn() as conn:
            row = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Lead not found"})
                return

            current_stage = row["stage"]
            if expected_stage is not None and current_stage != expected_stage:
                self._send_json(
                    409,
                    {"ok": False, "error": f"Stage conflict: expected '{expected_stage}', current stage is '{current_stage}'."},
                )
                return

            target_stage = str(data.get("target_stage", "")).strip() or STAGE_TRANSITION_NEXT.get(current_stage, "")
            if not target_stage or target_stage not in VALID_STAGES:
                self._send_json(400, {"ok": False, "error": f"Lead is already in final stage ({current_stage})."})
                return

            try:
                updated = apply_stage_transition(
                    conn,
                    lead_id,
                    target_stage,
                    expected_stage=expected_stage,
                    notes=notes_val,
                    deal_value=deal_val,
                    actor="owner_convert",
                    defer_dispatch=True,
                )
            except ValueError as exc:
                self._send_json(409, {"ok": False, "error": str(exc)})
                return
            immediate_ids = updated.pop("_immediate_email_ids", [])

        if immediate_ids:
            dispatch_email_ids(immediate_ids)

        self._send_json(
            200,
            {
                "ok": True,
                "lead_id": lead_id,
                "from_stage": current_stage,
                "stage": updated["stage"],
                "lead": updated,
            },
        )

    def _handle_manual_lead_email(self, lead_id: int) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            data = {}

        qid: int | None = None
        template_key = ""
        with db_conn() as conn:
            lead = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
            if lead is None:
                self._send_json(404, {"ok": False, "error": "Lead not found"})
                return
            contact = conn.execute("SELECT * FROM contacts WHERE id = ?", (lead["contact_id"],)).fetchone()
            recip_email = normalize_email((lead["submitted_email"] if "submitted_email" in lead.keys() else "") or (contact["email"] if contact else ""))
            recip_name = (lead["submitted_name"] if "submitted_name" in lead.keys() else "") or (contact["name"] if contact else "Homeowner")
            if not is_valid_email(recip_email):
                self._send_json(400, {"ok": False, "error": "Lead has no valid email address for follow-up."})
                return

            template_key = str(data.get("template_key", "")).strip()
            if not template_key:
                stage_tpl = conn.execute(
                    "SELECT template_key FROM email_templates WHERE stage_trigger = ? AND is_active = 1 LIMIT 1",
                    (f"stage:{lead['stage']}",),
                ).fetchone()
                template_key = stage_tpl["template_key"] if stage_tpl else "lead_instant_welcome"

            ctx = build_lead_context(lead, contact)
            qid = enqueue_template_email(
                conn,
                lead_id,
                recip_email,
                recip_name,
                template_key,
                ctx,
                force_delay_hours=0,
                send_immediately=True,
                defer_dispatch=True,
            )
        dispatch_res = dispatch_email_ids([qid]) if qid else []
        status_info = dispatch_res[0] if dispatch_res else {"status": "scheduled"}
        self._send_json(200, {"ok": True, "email_id": qid, "template_key": template_key, **status_info})

    def _handle_get_automation(self) -> None:
        with db_conn() as conn:
            rules = [dict(r) for r in conn.execute("SELECT * FROM automation_rules ORDER BY rowid ASC").fetchall()]
            templates = [dict(r) for r in conn.execute("SELECT * FROM email_templates ORDER BY id ASC").fetchall()]
            queue_rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT q.id, q.enquiry_id, q.recipient_email, q.recipient_name,
                           q.template_key, q.subject, q.scheduled_for, q.sent_at,
                           q.status, q.delivery_channel, q.error_msg, q.created_at
                    FROM email_queue q
                    ORDER BY q.id DESC LIMIT 60
                    """
                ).fetchall()
            ]
            activities = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT a.*, e.project_location,
                           COALESCE(NULLIF(e.submitted_name, ''), c.name) AS contact_name
                    FROM lead_activities a
                    LEFT JOIN enquiries e ON e.id = a.enquiry_id
                    LEFT JOIN contacts c ON c.id = e.contact_id
                    ORDER BY a.id DESC LIMIT 40
                    """
                ).fetchall()
            ]
            stats_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_leads,
                    SUM(CASE WHEN (
                        e.stage IN ('Consultation', 'Proposal', 'Won')
                        OR EXISTS (
                            SELECT 1 FROM funnel_events fe
                            WHERE fe.event_type IN ('consultation_booked', 'proposal_sent', 'lead_won')
                              AND json_extract(fe.meta_json, '$.lead_id') = e.id
                        )
                    ) THEN 1 ELSE 0 END) AS converted_leads,
                    SUM(CASE WHEN e.stage = 'Won' THEN 1 ELSE 0 END) AS won_leads,
                    ROUND(COALESCE(AVG(e.lead_score), 0), 0) AS avg_score
                FROM enquiries e
                """
            ).fetchone()
            q_counts = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN status = 'sent' THEN 1 ELSE 0 END) AS sent_count,
                    SUM(CASE WHEN status = 'spooled' THEN 1 ELSE 0 END) AS spooled_count,
                    SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_count,
                    SUM(CASE WHEN status = 'scheduled' THEN 1 ELSE 0 END) AS scheduled_count
                FROM email_queue
                """
            ).fetchone()

        total_leads = int(stats_row["total_leads"] or 0) if stats_row else 0
        converted = int(stats_row["converted_leads"] or 0) if stats_row else 0
        conv_rate = round((converted / total_leads) * 100, 1) if total_leads else 0.0
        self._send_json(
            200,
            {
                "rules": rules,
                "templates": templates,
                "email_queue": queue_rows,
                "activities": activities,
                "stats": {
                    "total_leads": total_leads,
                    "converted_leads": converted,
                    "won_leads": int(stats_row["won_leads"] or 0) if stats_row else 0,
                    "conversion_rate": conv_rate,
                    "avg_lead_score": int(stats_row["avg_score"] or 0) if stats_row else 0,
                    "emails_sent": int(q_counts["sent_count"] or 0) if q_counts else 0,
                    "emails_spooled": int(q_counts["spooled_count"] or 0) if q_counts else 0,
                    "emails_failed": int(q_counts["failed_count"] or 0) if q_counts else 0,
                    "emails_scheduled": int(q_counts["scheduled_count"] or 0) if q_counts else 0,
                },
            },
        )

    def _handle_get_outbox_email(self, email_id: int) -> None:
        with db_conn() as conn:
            row = conn.execute("SELECT body_html FROM email_queue WHERE id = ?", (email_id,)).fetchone()
        if row is None:
            self._send_json(404, {"error": "Email not found"})
            return
        raw = str(row["body_html"] or "").encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _handle_run_automation(self) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            data = {}
        force_due = bool(data.get("force_due", False))
        retry_failed = bool(data.get("retry_failed", False))
        email_id = int(data["email_id"]) if "email_id" in data and str(data["email_id"]).isdigit() else None
        result = run_automation_cycle(force_due=force_due, email_id=email_id, retry_failed=retry_failed)
        self._send_json(200, {"ok": True, **result})

    def _handle_patch_rule(self, rule_key: str) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return
        enabled = 1 if data.get("is_enabled") else 0
        with db_conn() as conn:
            cur = conn.execute(
                "UPDATE automation_rules SET is_enabled = ? WHERE rule_key = ?",
                (enabled, rule_key),
            )
            if cur.rowcount == 0:
                self._send_json(404, {"ok": False, "error": "Rule not found"})
                return
        self._send_json(200, {"ok": True, "rule_key": rule_key, "is_enabled": bool(enabled)})

    def _handle_put_template(self, tpl_id: int) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return
        now = utc_now()
        with db_conn() as conn:
            row = conn.execute("SELECT * FROM email_templates WHERE id = ?", (tpl_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Template not found"})
                return
            subject = str(data.get("subject", row["subject"])).strip() or row["subject"]
            body_text = str(data.get("body_text", row["body_text"])).strip() or row["body_text"]
            delay_hours = int(data.get("delay_hours", row["delay_hours"]))
            is_active = 1 if data.get("is_active", row["is_active"]) else 0
            conn.execute(
                """
                UPDATE email_templates
                SET subject = ?, body_text = ?, delay_hours = ?, is_active = ?, updated_at = ?
                WHERE id = ?
                """,
                (subject, body_text, max(0, delay_hours), is_active, now, tpl_id),
            )
            updated = dict(conn.execute("SELECT * FROM email_templates WHERE id = ?", (tpl_id,)).fetchone())
        self._send_json(200, {"ok": True, "template": updated})

    def _handle_get_analytics(self) -> None:
        with db_conn() as conn:
            event_rows = conn.execute(
                "SELECT event_type, source_channel, COUNT(*) AS cnt FROM funnel_events GROUP BY event_type, source_channel"
            ).fetchall()
            stage_rows = conn.execute(
                "SELECT stage, COUNT(*) AS cnt FROM enquiries GROUP BY stage"
            ).fetchall()
            lead_source_rows = conn.execute(
                """
                SELECT
                    e.source_channel,
                    COUNT(*) AS enquiries,
                    SUM(CASE WHEN (
                        e.stage IN ('Consultation', 'Proposal', 'Won')
                        OR EXISTS (
                            SELECT 1 FROM funnel_events fe
                            WHERE fe.event_type = 'consultation_booked'
                              AND json_extract(fe.meta_json, '$.lead_id') = e.id
                        )
                    ) THEN 1 ELSE 0 END) AS consultations,
                    SUM(CASE WHEN (
                        e.stage IN ('Proposal', 'Won')
                        OR EXISTS (
                            SELECT 1 FROM funnel_events fe
                            WHERE fe.event_type = 'proposal_sent'
                              AND json_extract(fe.meta_json, '$.lead_id') = e.id
                        )
                    ) THEN 1 ELSE 0 END) AS proposals,
                    SUM(CASE WHEN e.stage = 'Won' THEN 1 ELSE 0 END) AS won
                FROM enquiries e
                GROUP BY e.source_channel
                """
            ).fetchall()

            sub_row = conn.execute("SELECT COUNT(*) AS cnt FROM newsletter_subscribers").fetchone()
            sub_count = int(sub_row["cnt"] or 0) if sub_row else 0

        totals = {
            "cta_clicks": 0,
            "enquiries_saved": 0,
            "whatsapp_clicks": 0,
            "consultations_booked": 0,
            "proposals_sent": 0,
            "won_leads": 0,
            "form_submit_errors": 0,
            "newsletter_subscribers": sub_count,
        }
        by_source: dict[str, dict[str, int]] = {}

        def ensure_src(src: str) -> dict[str, int]:
            if src not in by_source:
                by_source[src] = {
                    "cta_clicks": 0,
                    "enquiries_saved": 0,
                    "whatsapp_clicks": 0,
                    "consultations": 0,
                    "proposals": 0,
                    "won": 0,
                }
            return by_source[src]

        for r in event_rows:
            ev = r["event_type"]
            src = r["source_channel"] or "Direct"
            cnt = int(r["cnt"])
            bucket = ensure_src(src)
            if ev == "cta_click":
                totals["cta_clicks"] += cnt
                bucket["cta_clicks"] += cnt
            elif ev == "whatsapp_click":
                totals["whatsapp_clicks"] += cnt
                bucket["whatsapp_clicks"] += cnt
            elif ev == "form_submit_error":
                totals["form_submit_errors"] += cnt

        for r in lead_source_rows:
            src = r["source_channel"] or "Direct"
            bucket = ensure_src(src)
            enq = int(r["enquiries"] or 0)
            cons = int(r["consultations"] or 0)
            prop = int(r["proposals"] or 0)
            won = int(r["won"] or 0)
            totals["enquiries_saved"] += enq
            totals["consultations_booked"] += cons
            totals["proposals_sent"] += prop
            totals["won_leads"] += won
            bucket["enquiries_saved"] = enq
            bucket["consultations"] = cons
            bucket["proposals"] = prop
            bucket["won"] = won

        stages = {s: 0 for s in VALID_STAGES}
        for r in stage_rows:
            stages[r["stage"]] = int(r["cnt"])

        self._send_json(
            200,
            {
                "totals": totals,
                "stages": stages,
                "by_source": [{"source": k, **v} for k, v in sorted(by_source.items())],
            },
        )

    def _handle_put_content(self) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return

        if not isinstance(data, dict) or not isinstance(data.get("portfolio"), list):
            self._send_json(400, {"ok": False, "error": "portfolio must be an array"})
            return

        existing = {}
        if CONTENT_PATH.exists():
            try:
                existing = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
            except Exception:
                existing = {}
        out = {
            "portfolio": data["portfolio"],
            "blog": existing.get("blog", []),
        }
        CONTENT_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONTENT_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
        self._send_json(200, {"ok": True})

    def _handle_get_cms_posts(self, query_str: str) -> None:
        qs = parse_qs(query_str)
        requested_status = (qs.get("status") or ["published"])[0].strip().lower()
        is_staff = self._is_authenticated()
        if requested_status in ("draft", "all") and not is_staff:
            self._send_json(401, {"ok": False, "error": "Authentication required to view draft posts."})
            return
        status = requested_status if is_staff else "published"
        category = (qs.get("category") or [""])[0].strip()
        search = (qs.get("q") or [""])[0].strip().lower()

        sql = "SELECT * FROM blog_posts WHERE 1=1"
        params: list[Any] = []
        if status in ("published", "draft"):
            sql += " AND status = ?"
            params.append(status)
        if category:
            sql += " AND category = ?"
            params.append(category)
        if search:
            sql += " AND (LOWER(title) LIKE ? OR LOWER(excerpt) LIKE ? OR LOWER(tags_json) LIKE ?)"
            like = f"%{search}%"
            params.extend([like, like, like])
        sql += " ORDER BY published_at DESC, id DESC"

        with db_conn() as conn:
            posts = [row_to_post(r) for r in conn.execute(sql, params).fetchall()]
        self._send_json(200, {"posts": posts})

    def _handle_get_cms_post(self, key: str) -> None:
        is_staff = self._is_authenticated()
        with db_conn() as conn:
            if key.isdigit():
                row = conn.execute("SELECT * FROM blog_posts WHERE id = ?", (int(key),)).fetchone()
            else:
                row = conn.execute("SELECT * FROM blog_posts WHERE slug = ?", (key,)).fetchone()
        if row is None or (row["status"] != "published" and not is_staff):
            self._send_json(404, {"error": "Post not found"})
            return
        self._send_json(200, {"post": row_to_post(row)})

    def _render_blog_block_html(self, block: dict[str, Any], idx: int) -> str:
        btype = str(block.get("type") or "")
        if btype == "text":
            heading = html.escape(str(block.get("heading") or ""))
            paras = [
                f'<p style="color: var(--ink-muted); margin-top: 8px;">{html.escape(p.strip())}</p>'
                for p in str(block.get("body") or "").split("\n")
                if p.strip()
            ]
            return f'<section id="sec-{idx}"><h3>{heading}</h3>{"".join(paras)}</section>'
        if btype == "image":
            url = html.escape(str(block.get("url") or ""))
            cap = html.escape(str(block.get("caption") or ""))
            cap_html = f"<figcaption>{cap}</figcaption>" if cap else ""
            return (
                f'<figure class="blog-figure">'
                f'<img src="{url}" loading="lazy" decoding="async" alt="{cap or "Guide visual"}" />'
                f"{cap_html}</figure>"
            )
        if btype == "callout":
            title = html.escape(str(block.get("title") or "Planning Note"))
            body = html.escape(str(block.get("body") or ""))
            return f'<aside class="blog-callout"><h4>{title}</h4><p style="color: var(--ib-ink);">{body}</p></aside>'
        if btype == "checklist":
            heading = html.escape(str(block.get("heading") or "Checklist"))
            items = block.get("items") if isinstance(block.get("items"), list) else []
            li_html = "".join(
                f"<li><span>{html.escape(str(it))}</span></li>" for it in items
            )
            return (
                f'<div class="blog-callout" style="background: #fff; border-left-color: var(--ib-sapphire);">'
                f'<h4 style="color: var(--ib-sapphire);">{heading}</h4>'
                f'<ul style="list-style:none; display:grid; gap:8px; margin-top:10px;">{li_html}</ul></div>'
            )
        return ""

    def _handle_get_blog_html(self, query_str: str) -> None:
        tpl_path = SITE_DIR / "blog.html"
        if not tpl_path.exists():
            self._send_json(404, {"error": "blog.html not found"})
            return
        page_html = tpl_path.read_text(encoding="utf-8")
        qs = parse_qs(query_str)
        requested_slug = (qs.get("post") or [""])[0].strip()
        is_preview = (qs.get("preview") or [""])[0].strip() == "1"
        is_staff = self._is_authenticated()

        with db_conn() as conn:
            pub_rows = conn.execute(
                "SELECT * FROM blog_posts WHERE status = 'published' ORDER BY published_at DESC, id DESC"
            ).fetchall()
            pub_posts = [row_to_post(r) for r in pub_rows]
            target_post: dict[str, Any] | None = None
            if requested_slug:
                row = conn.execute("SELECT * FROM blog_posts WHERE slug = ?", (requested_slug,)).fetchone()
                if row is not None and (row["status"] == "published" or (is_preview and is_staff)):
                    target_post = row_to_post(row)

        if requested_slug and target_post is None:
            not_found_html = (
                "<!doctype html><html lang='en'><head><meta charset='utf-8'/>"
                "<meta name='viewport' content='width=device-width, initial-scale=1'/>"
                "<meta name='robots' content='noindex'/>"
                "<title>Guide Not Found | Ibhan Interiors</title>"
                "<link rel='stylesheet' href='/css/styles.css'/></head>"
                "<body><main class='section'><div class='container'><h1>Guide not found</h1>"
                "<p style='margin-top:10px;'>That planning guide does not exist or is not published.</p>"
                "<p style='margin-top:16px;'><a class='btn btn--solid btn--card' href='/blog.html'>Browse All Planning Guides</a></p>"
                "</div></main></body></html>"
            )
            self._send_html(404, not_found_html)
            return

        if target_post is not None:
            slug_enc = urllib.parse.quote(target_post["slug"], safe="")
            canonical_url = f"https://ibhaninteriors.com/blog.html?post={slug_enc}"
            full_title = f"{target_post['title']} | Ibhan Interiors"
            desc = target_post["excerpt"] or target_post["subtitle"] or target_post["title"]
            img_url = (
                f"https://ibhaninteriors.com{target_post['cover_image']}"
                if target_post.get("cover_image", "").startswith("/")
                else (target_post.get("cover_image") or "https://ibhaninteriors.com/assets/brand/share-image-1200x630.png")
            )
            page_html = re.sub(
                r"<title>.*?</title>",
                f"<title>{html.escape(full_title)}</title>",
                page_html,
                count=1,
                flags=re.DOTALL,
            )
            page_html = re.sub(
                r'<meta name="description" content="[^"]*"\s*/>',
                f'<meta name="description" content="{html.escape(desc, quote=True)}" />',
                page_html,
                count=1,
            )
            page_html = re.sub(
                r'<link rel="canonical" href="[^"]*"[^>]*/>',
                f'<link rel="canonical" href="{html.escape(canonical_url, quote=True)}" id="blogCanonical" />',
                page_html,
                count=1,
            )
            page_html = re.sub(
                r'<meta property="og:type" content="[^"]*"\s*/>',
                '<meta property="og:type" content="article" />',
                page_html,
                count=1,
            )
            page_html = re.sub(
                r'<meta property="og:title" content="[^"]*"\s*/>',
                f'<meta property="og:title" content="{html.escape(full_title, quote=True)}" />',
                page_html,
                count=1,
            )
            page_html = re.sub(
                r'<meta property="og:description" content="[^"]*"\s*/>',
                f'<meta property="og:description" content="{html.escape(desc, quote=True)}" />',
                page_html,
                count=1,
            )
            page_html = re.sub(
                r'<meta property="og:url" content="[^"]*"\s*/>',
                f'<meta property="og:url" content="{html.escape(canonical_url, quote=True)}" />',
                page_html,
                count=1,
            )
            page_html = re.sub(
                r'<meta property="og:image" content="[^"]*"\s*/>',
                f'<meta property="og:image" content="{html.escape(img_url, quote=True)}" />',
                page_html,
                count=1,
            )
            article_schema = json.dumps(
                {
                    "@context": "https://schema.org",
                    "@type": "Article",
                    "headline": target_post["title"],
                    "description": desc,
                    "datePublished": target_post["published"],
                    "dateModified": (target_post.get("updated_at") or target_post["published"])[:10],
                    "author": {
                        "@type": "Person",
                        "name": "Dipuraj Thapa",
                        "jobTitle": "Founder & Lead Project / Program Manager",
                    },
                    "mainEntityOfPage": canonical_url,
                    "image": img_url,
                    "publisher": {"@type": "Organization", "name": "Ibhan Interiors"},
                },
                ensure_ascii=False,
            )
            page_html = re.sub(
                r'<script type="application/ld\+json" id="blogSchema">.*?</script>',
                f'<script type="application/ld+json" id="blogSchema">{article_schema}</script>',
                page_html,
                count=1,
                flags=re.DOTALL,
            )
            page_html = re.sub(
                r'<h1 id="blogPageTitle">.*?</h1>',
                f'<h1 id="blogPageTitle">{html.escape(target_post["title"])}</h1>',
                page_html,
                count=1,
                flags=re.DOTALL,
            )
            lead_txt = target_post.get("subtitle") or desc
            page_html = re.sub(
                r'(<p class="section-head__lede" id="blogPageLead"[^>]*>).*?(</p>)',
                rf"\1{html.escape(lead_txt)}\2",
                page_html,
                count=1,
                flags=re.DOTALL,
            )

            blocks = target_post.get("blocks") if isinstance(target_post.get("blocks"), list) else []
            blocks_html = "".join(self._render_blog_block_html(b, i) for i, b in enumerate(blocks))
            service_url = (
                "/services/modular-kitchens.html"
                if target_post["slug"] == "bwp-plywood-modular-kitchen"
                else "/services/full-home-interiors.html"
            )
            service_label = (
                "Explore Modular Kitchen Design"
                if target_post["slug"] == "bwp-plywood-modular-kitchen"
                else "Explore Full-Home Interiors"
            )
            cover_html = ""
            if target_post.get("cover_image"):
                cap_html = (
                    f"<figcaption>{html.escape(target_post['cover_caption'])}</figcaption>"
                    if target_post.get("cover_caption")
                    else ""
                )
                cover_html = (
                    f'<figure class="blog-figure" style="margin-top: 24px;">'
                    f'<img src="{html.escape(target_post["cover_image"], quote=True)}" decoding="async" '
                    f'alt="{html.escape(target_post["title"], quote=True)}" style="max-height: 460px; object-fit: cover;" />'
                    f"{cap_html}</figure>"
                )
            sub_html = (
                f'<p class="blog-article__sub">{html.escape(target_post["subtitle"])}</p>'
                if target_post.get("subtitle")
                else ""
            )
            ssr_article = (
                f'<article class="blog-article" id="blogReader">'
                f'<div class="blog-article__head"><div>'
                f'<p class="eyebrow">{html.escape(target_post["category"])} · {html.escape(target_post["read_time"])} · Reviewed {html.escape(target_post["published"])} · By Dipuraj Thapa (Ibhan Interiors)</p>'
                f'<h2>{html.escape(target_post["title"])}</h2>'
                f"{sub_html}"
                f'</div><div class="lightbox-controls">'
                f'<a class="btn btn--outline btn--card" href="{service_url}"><span>{service_label}</span></a>'
                f'<a class="btn btn--outline btn--card" href="/blog.html"><span>All Guides</span></a>'
                f"</div></div>{cover_html}"
                f'<div class="blog-article__layout"><div></div><div class="blog-blocks">{blocks_html}</div></div>'
                f"</article>"
            )
            page_html = page_html.replace('<article class="blog-article" id="blogReader" hidden></article>', ssr_article, 1)
            page_html = page_html.replace('<div class="blog-toolbar" id="blogToolbar">', '<div class="blog-toolbar" id="blogToolbar" hidden>', 1)
        else:
            cards_ssr = "".join(
                f'<article class="card" style="overflow: hidden;">'
                f'<p class="eyebrow">{html.escape(p["category"])} · {html.escape(p["read_time"])}</p>'
                f'<h3 class="card__title">{html.escape(p["title"])}</h3>'
                f'<p class="card__body">{html.escape(p["excerpt"])}</p>'
                f'<div class="card__meta"><span class="card__spec">{html.escape(p["published"])}</span>'
                f'<a class="btn btn--outline btn--card" href="/blog.html?post={urllib.parse.quote(p["slug"], safe="")}">'
                f"<span>Read Guide: {html.escape(p['title'])}</span></a></div></article>"
                for p in pub_posts
            )
            page_html = page_html.replace('<div class="cards-3" id="blogList"></div>', f'<div class="cards-3" id="blogList">{cards_ssr}</div>', 1)

        self._send_html(200, page_html)

    def _handle_create_cms_post(self) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return

        title = str(data.get("title", "")).strip()
        if len(title) < 3:
            self._send_json(400, {"ok": False, "error": "Title must be at least 3 characters."})
            return

        base_slug = slugify(str(data.get("slug", "")).strip() or title)
        slug = base_slug
        now = utc_now()
        subtitle = str(data.get("subtitle", "")).strip()
        category = str(data.get("category", "Budget & Planning")).strip() or "Budget & Planning"
        tags = data.get("tags") if isinstance(data.get("tags"), list) else []
        status = str(data.get("status", "draft")).strip().lower()
        if status not in ("published", "draft"):
            status = "draft"
        read_time = str(data.get("read_time", "4 min read")).strip() or "4 min read"
        published_at = str(data.get("published_at", now[:10])).strip() or now[:10]
        cover_image = str(data.get("cover_image", "")).strip()
        cover_caption = str(data.get("cover_caption", "")).strip()
        excerpt = str(data.get("excerpt", "")).strip()
        blocks = data.get("blocks") if isinstance(data.get("blocks"), list) else []

        with db_conn() as conn:
            idx = 2
            while conn.execute("SELECT 1 FROM blog_posts WHERE slug = ?", (slug,)).fetchone() is not None:
                slug = f"{base_slug}-{idx}"
                idx += 1
            cur = conn.execute(
                """
                INSERT INTO blog_posts (
                    slug, title, subtitle, category, tags_json, status, read_time,
                    published_at, cover_image, cover_caption, excerpt, blocks_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    slug,
                    title,
                    subtitle,
                    category,
                    json.dumps(tags, ensure_ascii=False),
                    status,
                    read_time,
                    published_at,
                    cover_image,
                    cover_caption,
                    excerpt,
                    json.dumps(blocks, ensure_ascii=False),
                    now,
                ),
            )
            post_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM blog_posts WHERE id = ?", (post_id,)).fetchone()

        self._send_json(201, {"ok": True, "post": row_to_post(row)})

    def _handle_update_cms_post(self, post_id: int) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return

        with db_conn() as conn:
            row = conn.execute("SELECT * FROM blog_posts WHERE id = ?", (post_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Post not found"})
                return

            title = str(data.get("title", row["title"])).strip() or row["title"]
            new_slug = slugify(str(data.get("slug", row["slug"])).strip() or title)
            conflict = conn.execute(
                "SELECT 1 FROM blog_posts WHERE slug = ? AND id != ?",
                (new_slug, post_id),
            ).fetchone()
            if conflict is not None:
                new_slug = f"{new_slug}-{post_id}"

            subtitle = str(data.get("subtitle", row["subtitle"])).strip()
            category = str(data.get("category", row["category"])).strip() or row["category"]
            tags_json = (
                json.dumps(data["tags"], ensure_ascii=False)
                if isinstance(data.get("tags"), list)
                else row["tags_json"]
            )
            status = str(data.get("status", row["status"])).strip().lower()
            if status not in ("published", "draft"):
                status = row["status"]
            read_time = str(data.get("read_time", row["read_time"])).strip() or row["read_time"]
            published_at = str(data.get("published_at", row["published_at"])).strip() or row["published_at"]
            cover_image = str(data.get("cover_image", row["cover_image"])).strip()
            cover_caption = str(data.get("cover_caption", row["cover_caption"])).strip()
            excerpt = str(data.get("excerpt", row["excerpt"])).strip()
            blocks_json = (
                json.dumps(data["blocks"], ensure_ascii=False)
                if isinstance(data.get("blocks"), list)
                else row["blocks_json"]
            )
            now = utc_now()

            conn.execute(
                """
                UPDATE blog_posts
                SET slug = ?, title = ?, subtitle = ?, category = ?, tags_json = ?,
                    status = ?, read_time = ?, published_at = ?, cover_image = ?,
                    cover_caption = ?, excerpt = ?, blocks_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_slug,
                    title,
                    subtitle,
                    category,
                    tags_json,
                    status,
                    read_time,
                    published_at,
                    cover_image,
                    cover_caption,
                    excerpt,
                    blocks_json,
                    now,
                    post_id,
                ),
            )
            updated = conn.execute("SELECT * FROM blog_posts WHERE id = ?", (post_id,)).fetchone()

        self._send_json(200, {"ok": True, "post": row_to_post(updated)})

    def _handle_delete_cms_post(self, post_id: int) -> None:
        with db_conn() as conn:
            cur = conn.execute("DELETE FROM blog_posts WHERE id = ?", (post_id,))
        if cur.rowcount == 0:
            self._send_json(404, {"ok": False, "error": "Post not found"})
            return
        self._send_json(200, {"ok": True, "deleted_id": post_id})

    def _handle_cms_upload(self) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON upload payload"})
            return

        filename = str(data.get("filename", "")).strip()
        raw_b64 = str(data.get("data_base64", "")).strip()
        if "," in raw_b64 and raw_b64.startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]

        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_UPLOAD_EXTS:
            self._send_json(400, {"ok": False, "error": f"Unsupported file type: {ext or 'unknown'}"})
            return

        try:
            blob = base64.b64decode(raw_b64, validate=True)
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid base64 media payload"})
            return

        if len(blob) == 0 or len(blob) > MAX_UPLOAD_BYTES:
            self._send_json(400, {"ok": False, "error": "Media file must be between 1 byte and 25 MB"})
            return

        if not is_valid_media_magic(ext, blob):
            self._send_json(400, {"ok": False, "error": f"File contents do not match declared {ext} media format."})
            return

        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        safe_stem = slugify(Path(filename).stem)[:32]
        out_name = f"{safe_stem}-{uuid.uuid4().hex[:8]}{ext}"
        out_path = UPLOAD_DIR / out_name
        out_path.write_bytes(blob)

        self._send_json(
            201,
            {
                "ok": True,
                "url": f"/assets/uploads/{out_name}",
                "media_type": ALLOWED_UPLOAD_EXTS[ext],
                "bytes": len(blob),
            },
        )

    def _handle_newsletter_unsubscribe(self, query_str: str) -> None:
        token = (parse_qs(query_str).get("token") or [""])[0].strip()
        if not token:
            self._send_html(400, "<html><body><p>Invalid unsubscribe link.</p></body></html>")
            return
        with db_conn() as conn:
            row = conn.execute(
                "SELECT id, COALESCE(status, 'active') AS status FROM newsletter_subscribers WHERE unsubscribe_token = ?",
                (token,),
            ).fetchone()
        if row is None:
            self._send_html(404, "<html><body><p>Subscription not found.</p></body></html>")
            return
        if row["status"] == "unsubscribed":
            self._send_html(
                200,
                "<!doctype html><html><body style='font-family:sans-serif;padding:40px;background:#F5F1E8;color:#23252B;'>"
                "<h2>Already unsubscribed</h2>"
                "<p>You are already opted out of monthly planning notes from Ibhan Interiors.</p>"
                "<p><a href='/'>Return to Ibhan Interiors</a></p></body></html>",
            )
            return
        safe_tok = html.escape(token)
        self._send_html(
            200,
            "<!doctype html><html><body style='font-family:sans-serif;padding:40px;background:#F5F1E8;color:#23252B;'>"
            "<h2>Confirm Unsubscribe</h2>"
            "<p>Click below to opt out of monthly home planning notes from Ibhan Interiors.</p>"
            "<form method='POST' action='/api/newsletter/unsubscribe'>"
            f"<input type='hidden' name='token' value='{safe_tok}' />"
            "<button type='submit' style='padding:10px 18px;background:#0E1F3D;color:#F5F1E8;border:0;border-radius:8px;cursor:pointer;font-weight:600;'>Confirm Unsubscribe</button>"
            "</form></body></html>",
        )

    def _handle_newsletter_unsubscribe_confirm(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else ""
        ctype = (self.headers.get("Content-Type") or "").lower()
        token = ""
        if "application/json" in ctype:
            try:
                token = str(json.loads(raw).get("token", "")).strip()
            except Exception:
                token = ""
        else:
            token = (parse_qs(raw).get("token") or [""])[0].strip()
        if not token:
            self._send_html(400, "<html><body><p>Invalid unsubscribe token.</p></body></html>")
            return
        with db_conn() as conn:
            cur = conn.execute(
                "UPDATE newsletter_subscribers SET status = 'unsubscribed' WHERE unsubscribe_token = ?",
                (token,),
            )
        if cur.rowcount == 0:
            self._send_html(404, "<html><body><p>Subscription not found.</p></body></html>")
            return
        self._send_html(
            200,
            "<!doctype html><html><body style='font-family:sans-serif;padding:40px;background:#F5F1E8;color:#23252B;'>"
            "<h2>You have been unsubscribed</h2>"
            "<p>You will no longer receive monthly planning notes from Ibhan Interiors.</p>"
            "<p><a href='/'>Return to Ibhan Interiors</a></p></body></html>",
        )

    def _handle_get_cms_newsletters(self) -> None:
        with db_conn() as conn:
            campaigns = [
                row_to_campaign(r)
                for r in conn.execute(
                    "SELECT * FROM newsletter_campaigns ORDER BY issue_month DESC, id DESC"
                ).fetchall()
            ]
            subscribers = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, email, source_page, COALESCE(status, 'active') AS status, created_at FROM newsletter_subscribers ORDER BY id DESC LIMIT 200"
                ).fetchall()
            ]
            sub_counts = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_subs,
                    SUM(CASE WHEN COALESCE(status, 'active') = 'active' THEN 1 ELSE 0 END) AS active_subs
                FROM newsletter_subscribers
                """
            ).fetchone()
            rule_row = conn.execute(
                "SELECT * FROM automation_rules WHERE rule_key = 'monthly_newsletter_digest'"
            ).fetchone()
        active_subs = int(sub_counts["active_subs"] or 0) if sub_counts else 0
        total_subs = int(sub_counts["total_subs"] or 0) if sub_counts else 0
        self._send_json(
            200,
            {
                "campaigns": campaigns,
                "subscribers": subscribers,
                "automation_rule": dict(rule_row) if rule_row else None,
                "stats": {
                    "active_subscribers": active_subs,
                    "total_subscribers": total_subs,
                    "total_campaigns": len(campaigns),
                    "sent_campaigns": sum(1 for c in campaigns if c["status"] in ("sent", "partial")),
                    "spooled_campaigns": sum(1 for c in campaigns if c["status"] == "spooled"),
                    "scheduled_campaigns": sum(1 for c in campaigns if c["status"] == "scheduled"),
                },
            },
        )

    def _validate_campaign_fields(self, data: dict[str, Any], existing: sqlite3.Row | None = None) -> tuple[dict[str, Any] | None, str | None]:
        now = utc_now()
        issue_month = str(data.get("issue_month", existing["issue_month"] if existing else now[:7])).strip()
        if not re.fullmatch(r"\d{4}-\d{2}", issue_month):
            return None, "issue_month must be in YYYY-MM format."
        title = str(data.get("title", existing["title"] if existing else "")).strip()
        subject = str(data.get("subject", existing["subject"] if existing else "")).strip()
        if len(title) < 3 or len(subject) < 3:
            return None, "Campaign title and email subject must each be at least 3 characters."
        existing_status = (existing["status"] if existing else "draft") or "draft"
        if existing_status in ("sent", "spooled", "partial"):
            status = existing_status
        else:
            status = str(data.get("status", existing_status)).strip().lower()
            if status not in ("draft", "scheduled"):
                status = existing_status

        raw_sched = str(data.get("scheduled_for", existing["scheduled_for"] if existing else "")).strip()
        parsed_sched = parse_iso_utc(raw_sched)
        if parsed_sched is None:
            return None, "scheduled_for must be a valid ISO-8601 date/time."
        if status == "scheduled" and not parsed_sched:
            parsed_sched = now

        raw_ids = data.get("featured_post_ids")
        if isinstance(raw_ids, list):
            post_ids = [int(x) for x in raw_ids if str(x).isdigit()]
        elif existing is not None:
            post_ids = json.loads(existing["featured_post_ids_json"] or "[]")
        else:
            post_ids = []
        return {
            "issue_month": issue_month,
            "title": title,
            "subject": subject,
            "preheader": str(data.get("preheader", existing["preheader"] if existing else "")).strip(),
            "intro_text": str(data.get("intro_text", existing["intro_text"] if existing else "")).strip(),
            "featured_post_ids_json": json.dumps(post_ids),
            "cta_label": str(data.get("cta_label", existing["cta_label"] if existing else "Explore Services & Book Consultation")).strip() or "Explore Services & Book Consultation",
            "cta_url": str(data.get("cta_url", existing["cta_url"] if existing else "https://ibhaninteriors.com/services.html")).strip() or "https://ibhaninteriors.com/services.html",
            "status": status,
            "scheduled_for": parsed_sched,
        }, None

    def _handle_create_cms_newsletter(self) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return
        fields, err = self._validate_campaign_fields(data)
        if err or fields is None:
            self._send_json(400, {"ok": False, "error": err or "Invalid campaign payload"})
            return
        now = utc_now()
        with db_conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO newsletter_campaigns (
                    issue_month, title, subject, preheader, intro_text,
                    featured_post_ids_json, cta_label, cta_url, status,
                    scheduled_for, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fields["issue_month"],
                    fields["title"],
                    fields["subject"],
                    fields["preheader"],
                    fields["intro_text"],
                    fields["featured_post_ids_json"],
                    fields["cta_label"],
                    fields["cta_url"],
                    fields["status"],
                    fields["scheduled_for"],
                    now,
                    now,
                ),
            )
            cid = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM newsletter_campaigns WHERE id = ?", (cid,)).fetchone()
        self._send_json(201, {"ok": True, "campaign": row_to_campaign(row)})

    def _handle_auto_draft_newsletter(self) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            data = {}
        now = utc_now()
        issue_month = str(data.get("issue_month", now[:7])).strip() or now[:7]
        if not re.fullmatch(r"\d{4}-\d{2}", issue_month):
            self._send_json(400, {"ok": False, "error": "issue_month must be YYYY-MM."})
            return

        with db_conn() as conn:
            existing = conn.execute(
                "SELECT * FROM newsletter_campaigns WHERE issue_month = ? ORDER BY id DESC LIMIT 1",
                (issue_month,),
            ).fetchone()
            if existing is not None and not data.get("force_new"):
                self._send_json(200, {"ok": True, "reused": True, "campaign": row_to_campaign(existing)})
                return

            posts = conn.execute(
                "SELECT id, title FROM blog_posts WHERE status = 'published' ORDER BY published_at DESC, id DESC LIMIT 3"
            ).fetchall()
            post_ids = [int(p["id"]) for p in posts]
            month_label = datetime.strptime(issue_month + "-01", "%Y-%m-%d").strftime("%B %Y")
            title = f"{month_label} Home Planning Digest"
            subject = f"Ibhan Interiors · {month_label}: Practical Home Design & BOQ Notes"
            intro = (
                f"Hello,\n\n"
                f"Here are our curated residential interior planning notes for {month_label} — covering realistic 2-BHK/3-BHK budgets, "
                f"moisture-safe materials, and phased handover checklists.\n\n"
                f"Browse the guides below or reply to schedule a floor-plan walkthrough."
            )
            cur = conn.execute(
                """
                INSERT INTO newsletter_campaigns (
                    issue_month, title, subject, preheader, intro_text,
                    featured_post_ids_json, cta_label, cta_url, status,
                    scheduled_for, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'Book Floor-Plan Review', 'https://ibhaninteriors.com/#contact', 'draft', '', ?, ?)
                """,
                (
                    issue_month,
                    title,
                    subject,
                    f"{len(post_ids)} practical guides for homeowners in {month_label}",
                    intro,
                    json.dumps(post_ids),
                    now,
                    now,
                ),
            )
            cid = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM newsletter_campaigns WHERE id = ?", (cid,)).fetchone()
        self._send_json(201, {"ok": True, "reused": False, "campaign": row_to_campaign(row)})

    def _handle_update_cms_newsletter(self, campaign_id: int) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"ok": False, "error": "Invalid JSON"})
            return
        with db_conn() as conn:
            row = conn.execute("SELECT * FROM newsletter_campaigns WHERE id = ?", (campaign_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Campaign not found"})
                return
            fields, err = self._validate_campaign_fields(data, existing=row)
            if err or fields is None:
                self._send_json(400, {"ok": False, "error": err or "Invalid payload"})
                return
            now = utc_now()
            conn.execute(
                """
                UPDATE newsletter_campaigns
                SET issue_month = ?, title = ?, subject = ?, preheader = ?, intro_text = ?,
                    featured_post_ids_json = ?, cta_label = ?, cta_url = ?, status = ?,
                    scheduled_for = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    fields["issue_month"],
                    fields["title"],
                    fields["subject"],
                    fields["preheader"],
                    fields["intro_text"],
                    fields["featured_post_ids_json"],
                    fields["cta_label"],
                    fields["cta_url"],
                    fields["status"],
                    fields["scheduled_for"],
                    now,
                    campaign_id,
                ),
            )
            updated = conn.execute("SELECT * FROM newsletter_campaigns WHERE id = ?", (campaign_id,)).fetchone()
        self._send_json(200, {"ok": True, "campaign": row_to_campaign(updated)})

    def _handle_delete_cms_newsletter(self, campaign_id: int) -> None:
        with db_conn() as conn:
            row = conn.execute("SELECT status FROM newsletter_campaigns WHERE id = ?", (campaign_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Campaign not found"})
                return
            if row["status"] in ("sent", "partial"):
                self._send_json(400, {"ok": False, "error": "Sent campaigns cannot be deleted to preserve delivery history."})
                return
            conn.execute(
                "UPDATE email_queue SET status = 'cancelled', error_msg = 'Campaign deleted' WHERE template_key = ? AND status = 'scheduled'",
                (f"newsletter_campaign:{campaign_id}",),
            )
            conn.execute("DELETE FROM newsletter_campaigns WHERE id = ?", (campaign_id,))
        self._send_json(200, {"ok": True, "deleted_id": campaign_id})

    def _handle_preview_cms_newsletter(self, campaign_id: int) -> None:
        with db_conn() as conn:
            row = conn.execute("SELECT * FROM newsletter_campaigns WHERE id = ?", (campaign_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Campaign not found"})
                return
            camp = row_to_campaign(row)
            featured, omitted_ids = get_published_posts_by_ids(conn, camp["featured_post_ids"])
        subj, text_body, html_body = render_newsletter_campaign(camp, featured, "")
        self._send_json(200, {"ok": True, "subject": subj, "text": text_body, "html": html_body, "omitted_post_ids": omitted_ids})

    def _handle_send_cms_newsletter(self, campaign_id: int) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            data = {}
        mode = str(data.get("mode", "now")).strip().lower()
        raw_sched = str(data.get("scheduled_for", "")).strip()
        if mode == "schedule":
            parsed_sched = parse_iso_utc(raw_sched) if raw_sched else utc_now()
            if parsed_sched is None:
                self._send_json(400, {"ok": False, "error": "scheduled_for must be a valid ISO-8601 date/time."})
                return

        with db_conn() as conn:
            row = conn.execute("SELECT * FROM newsletter_campaigns WHERE id = ?", (campaign_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Campaign not found"})
                return
            if mode == "schedule":
                conn.execute(
                    "UPDATE newsletter_campaigns SET status = 'scheduled', scheduled_for = ?, updated_at = ? WHERE id = ?",
                    (parsed_sched, utc_now(), campaign_id),
                )
                updated = row_to_campaign(conn.execute("SELECT * FROM newsletter_campaigns WHERE id = ?", (campaign_id,)).fetchone())
                self._send_json(200, {"ok": True, "mode": "scheduled", "campaign": updated})
                return

            active_cnt = conn.execute(
                "SELECT COUNT(*) FROM newsletter_subscribers WHERE COALESCE(status, 'active') = 'active'"
            ).fetchone()[0]
            if active_cnt == 0:
                self._send_json(400, {"ok": False, "error": "No active subscribers to send to."})
                return

            qids = queue_newsletter_campaign(conn, campaign_id, scheduled_for=utc_now())

        if qids:
            dispatch_email_ids(qids)

        with db_conn() as conn:
            updated = sync_newsletter_campaign_stats(conn, campaign_id)
        self._send_json(200, {"ok": True, "mode": "now", "queued": len(qids), "campaign": updated})


class FastThreadingServer(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True
    allow_reuse_address = True


def main() -> None:
    init_db()
    worker = threading.Thread(target=automation_worker_loop, daemon=True)
    worker.start()
    host = os.environ.get("HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8090"))
    server = FastThreadingServer((host, port), IbhanHandler)
    print(f"Ibhan Interiors server running at http://{host}:{port} (CRM SQLite: {DB_PATH})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
