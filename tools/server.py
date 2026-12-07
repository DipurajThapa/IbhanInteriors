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
import html
import json
import os
import re
import smtplib
import sqlite3
import sys
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = ROOT / "site"
DATA_DIR = ROOT / "data"
NOTIF_DIR = DATA_DIR / "notifications"
EMAIL_OUTBOX_DIR = NOTIF_DIR / "emails"
UPLOAD_DIR = SITE_DIR / "assets" / "uploads"
DB_PATH = DATA_DIR / "crm.sqlite3"
CONTENT_PATH = SITE_DIR / "data" / "content.json"
AUTOMATION_LOCK = threading.Lock()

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


def classify_source(utm_source: str, utm_medium: str, referrer: str, cta_source: str) -> str:
    s = (utm_source or "").strip().lower()
    m = (utm_medium or "").strip().lower()
    r = (referrer or "").strip().lower()
    c = (cta_source or "").strip().lower()
    if "builder" in s or "outreach" in s or "outreach" in m:
        return "Builder Outreach"
    if "insta" in s or "instagram" in r or "fb" in s or "social" in m:
        return "Instagram"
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
                created_at TEXT NOT NULL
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
        ):
            _ensure_column(conn, "enquiries", col, col_def)
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        seed_blog_posts_if_empty(conn)
        seed_automation_if_empty(conn)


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


def seed_blog_posts_if_empty(conn: sqlite3.Connection) -> None:
    cnt = conn.execute("SELECT COUNT(*) FROM blog_posts").fetchone()[0]
    if cnt > 0:
        return
    now = utc_now()
    seeds = [
        {
            "slug": "3bhk-interior-cost-guide",
            "title": "What affects the cost of a 3-BHK home interior?",
            "subtitle": "How to read carpet area quotes, choose moisture-proof core materials, and lock an honest itemized budget before work begins.",
            "category": "Budget & Planning",
            "tags": ["3 BHK Interior Cost", "BOQ Planning", "Monsoon Materials"],
            "status": "published",
            "read_time": "5 min read",
            "published_at": "2026-12-01",
            "cover_image": "/assets/stills/01_living_dining.webp",
            "cover_caption": "Warm teak joinery, cream terrazzo floors, and breathable limewash inside a 3-BHK apartment concept.",
            "excerpt": "Clear, honest answers on carpet area vs super built-up area, monsoon-proof plywood, realistic budgets, and avoiding surprises.",
            "blocks": [
                {
                    "type": "text",
                    "heading": "1. Carpet Area vs Super Built-Up Area",
                    "body": "Most apartment brochures quote 1,450 to 1,750 sq ft Super Built-Up Area, while your usable floor area inside the walls is around 1,050 to 1,350 sq ft. Always ask for an itemized Bill of Quantities (BOQ) measured on actual wall, wardrobe, and kitchen elevations rather than vague per-sq-ft package guesses."
                },
                {
                    "type": "image",
                    "url": "/assets/stills/03_kitchen.webp",
                    "caption": "Parallel BWP marine plywood kitchen with non-porous white quartz counter built for daily Indian cooking."
                },
                {
                    "type": "text",
                    "heading": "2. Factory Finish vs Custom On-Site Woodwork",
                    "body": "Precision factory-finished modular kitchens and wardrobes offer crisp PUR edge-banding against coastal moisture. Custom on-site woodwork remains essential for living room TV walls, uneven structural beams, and pooja niches. Pairing both delivers clean aesthetics without inflating cost."
                },
                {
                    "type": "callout",
                    "title": "Monsoon Material Rule",
                    "body": "Specify certified IS:710 Boiling Water Proof (BWP) plywood around kitchen sinks, hob bases, and bathroom vanities with genuine Hettich or Hafele soft-close hinges. It adds roughly 10% upfront and prevents swollen shutters two monsoons later."
                },
                {
                    "type": "text",
                    "heading": "3. Realistic 3-BHK Budget Bands",
                    "body": "Essential woodwork (parallel or L-shaped kitchen, three wardrobes, TV unit, basic false ceiling, and painting) typically sits between ₹7.5L and ₹11L. Complete turnkey homes with fluted teak accents, quartz counters, layered warm 3000K lighting, and soft furnishings range from ₹12L to ₹20L+."
                },
                {
                    "type": "checklist",
                    "heading": "Before Paying Your First Token Amount",
                    "items": [
                        "Insist on an itemized BOQ naming ply grade, laminate brand, and hardware model numbers.",
                        "Confirm clear single-point accountability for schedule, quality checks, and final handover.",
                        "Match payment milestones to verifiable site progress rather than heavy upfront advances."
                    ]
                }
            ]
        },
        {
            "slug": "apartment-handover-checklist",
            "title": "6 Checks Before Starting Interiors in a Newly Handed-Over Flat",
            "subtitle": "Catch wet-area slopes, concealed pipe leaks, and electrical load gaps before bringing woodwork onto site.",
            "category": "Handover Prep",
            "tags": ["Flat Handover", "Waterproofing", "Apartment Checklist"],
            "status": "published",
            "read_time": "4 min read",
            "published_at": "2026-11-18",
            "cover_image": "/assets/stills/07_bathroom.webp",
            "cover_caption": "Dry-wet shower glass separation and floating teak vanity after checking wet-area slopes.",
            "excerpt": "Check bathroom tile slopes, AC drain lines, 16A kitchen points, and wall straightness before woodwork material enters your home.",
            "blocks": [
                {
                    "type": "text",
                    "heading": "1. Test Bathroom Slopes & Concealed Piping",
                    "body": "Run every tap and floor trap for ten minutes before bringing plywood or gypsum on site. Rectifying a backward floor slope or slow trap seepage after fitting vanity cabinets costs twice as much and delays move-in."
                },
                {
                    "type": "image",
                    "url": "/assets/godrej-se7en-3bhk-plan.webp",
                    "caption": "Mapping electrical, plumbing, and circulation paths on the floor plan before cabinet fabrication."
                },
                {
                    "type": "checklist",
                    "heading": "Day-One Handover Walkthrough List",
                    "items": [
                        "Pond bathrooms for 10 minutes to verify positive drainage toward floor traps.",
                        "Confirm dedicated 16A power points for chimney, hob, microwave, fridge, and RO purifier.",
                        "Check AC copper pipe sleeves and condensate drain outlets before false ceiling framing.",
                        "Test window sliding tracks and balcony parapet slopes for rainproofing."
                    ]
                }
            ]
        },
        {
            "slug": "bwp-plywood-modular-kitchen",
            "title": "BWP Plywood vs HDHMR & Particle Board for Humid Kitchens",
            "subtitle": "A practical guide to keeping shutters alignment-true and mould-free through Indian summers and heavy monsoon humidity.",
            "category": "Materials & Finishes",
            "tags": ["BWP Plywood", "Modular Kitchen", "Indian Climate"],
            "status": "published",
            "read_time": "4 min read",
            "published_at": "2026-11-05",
            "cover_image": "/assets/stills/05_second_bedroom.webp",
            "cover_caption": "Breathable rattan-inset teak wardrobes paired with moisture-resistant core boards.",
            "excerpt": "How coastal humidity affects under-sink cabinets, shutters, and tall pantry carcasses, and where IS:710 BWP marine ply pays off.",
            "blocks": [
                {
                    "type": "text",
                    "heading": "1. Why Particle Board Fails Near Wet Kitchen Sinks",
                    "body": "High ambient humidity and minor trap condensation swell particle board around wet counters within 18 months, loosening hinge screws and warping drawer alignment."
                },
                {
                    "type": "callout",
                    "title": "Smart Zone Split",
                    "body": "Use certified IS:710 BWP marine ply for under-sink carcasses, bottom cabinets, and bathroom vanities, while high-density HDHMR offers smooth paint or membrane finishes on dry overhead units."
                },
                {
                    "type": "text",
                    "heading": "2. Ventilation & Edge-Banding Details",
                    "body": "Specify 2mm PUR edge-banding on all exposed carcass panels and consider cane or louvered inserts in utility/bedroom shutters so stored linens stay fresh through damp months."
                }
            ]
        }
    ]
    for post in seeds:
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

SOUTH_CORRIDOR_KEYS = (
    "behala", "thakurpukur", "joka", "amtala", "pailan", "tollygunge",
    "bansdroni", "naktala", "garia", "sonarpur", "parnasree", "sakher bazar",
    "kudghat", "lake gardens", "godrej se7en", "se7en", "diamond harbour",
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
                "Ibhan Interiors · +91 96119 87667"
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
    if normalize_email(email):
        score += 20
    if budget_range.strip():
        score += 15
    if target_start_date.strip():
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
) -> int | None:
    email_addr = normalize_email(recipient_email)
    if not email_addr or "@" not in email_addr:
        return None
    tpl = conn.execute(
        "SELECT * FROM email_templates WHERE template_key = ? AND is_active = 1",
        (template_key,),
    ).fetchone()
    if tpl is None:
        return None

    if enquiry_id > 0:
        dup = conn.execute(
            "SELECT id FROM email_queue WHERE enquiry_id = ? AND template_key = ? AND status IN ('scheduled', 'sent')",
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
    if send_immediately or delay_h <= 0:
        q_row = conn.execute("SELECT * FROM email_queue WHERE id = ?", (qid,)).fetchone()
        if q_row is not None:
            dispatch_email_item(conn, q_row, now)
    return qid


def dispatch_email_item(conn: sqlite3.Connection, q_row: sqlite3.Row, now_iso: str | None = None) -> dict[str, Any]:
    now = now_iso or utc_now()
    qid = int(q_row["id"])
    recipient = q_row["recipient_email"]
    subject = q_row["subject"]
    body_text = q_row["body_text"]
    body_html = q_row["body_html"]

    channel = "local_outbox"
    err_msg = ""
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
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
        except Exception as exc:
            err_msg = f"smtp_fallback_local ({exc})"
            channel = "local_outbox"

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
                "delivery_channel": channel,
                "sent_at": now,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    conn.execute(
        """
        UPDATE email_queue
        SET status = 'sent', sent_at = ?, delivery_channel = ?, error_msg = ?
        WHERE id = ?
        """,
        (now, channel, err_msg, qid),
    )
    enq_id = int(q_row["enquiry_id"] or 0)
    if enq_id > 0:
        conn.execute(
            "UPDATE enquiries SET last_contacted_at = ?, updated_at = ? WHERE id = ?",
            (now, now, enq_id),
        )
        log_lead_activity(conn, enq_id, "email_sent", f"Sent '{subject}' to {recipient} ({channel})", "system", now)
    return {"id": qid, "status": "sent", "delivery_channel": channel}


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


def apply_stage_transition(
    conn: sqlite3.Connection,
    lead_id: int,
    target_stage: str,
    *,
    notes: str | None = None,
    next_followup_date: str | None = None,
    deal_value: int | None = None,
    auto_followup_paused: int | None = None,
    actor: str = "owner",
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
    if row is None:
        raise KeyError("Lead not found")

    old_stage = row["stage"]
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

    conn.execute(
        """
        UPDATE enquiries
        SET stage = ?, next_followup_date = ?, notes = ?, deal_value = ?,
            converted_at = ?, auto_followup_paused = ?, assigned_step = ?, updated_at = ?
        WHERE id = ?
        """,
        (target_stage, final_followup, final_notes, final_deal, converted_at, paused, assigned_step, now, lead_id),
    )

    if target_stage != old_stage:
        log_lead_activity(conn, lead_id, "stage_change", f"Stage converted: {old_stage} -> {target_stage}", actor, now)
        ev_map = {
            "Consultation": "consultation_booked",
            "Proposal": "proposal_sent",
            "Won": "lead_won",
        }
        if target_stage in ev_map:
            conn.execute(
                """
                INSERT INTO funnel_events (event_type, audience_tag, source_channel, landing_page, cta_source, meta_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ev_map[target_stage],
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
        if is_rule_enabled(conn, "drip_sequence_scheduler"):
            updated_row = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
            contact_row = conn.execute("SELECT * FROM contacts WHERE id = ?", (row["contact_id"],)).fetchone()
            if updated_row is not None and contact_row is not None and contact_row["email"]:
                ctx = build_lead_context(updated_row, contact_row)
                tpls = conn.execute(
                    "SELECT * FROM email_templates WHERE stage_trigger = ? AND is_active = 1",
                    (f"stage:{target_stage}",),
                ).fetchall()
                for tpl in tpls:
                    enqueue_template_email(
                        conn,
                        lead_id,
                        contact_row["email"],
                        contact_row["name"],
                        tpl["template_key"],
                        ctx,
                        send_immediately=(int(tpl["delay_hours"]) == 0),
                    )
    elif final_notes != (row["notes"] or ""):
        log_lead_activity(conn, lead_id, "note", f"Updated notes: {final_notes[:120]}", actor, now)

    latest = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
    return dict(latest) if latest else {"id": lead_id, "stage": target_stage}


def run_automation_cycle(force_due: bool = False, email_id: int | None = None) -> dict[str, Any]:
    with AUTOMATION_LOCK:
        now = utc_now()
        today_str = now[:10]
        summary = {"sent_emails": 0, "scheduled_drips": 0, "auto_advanced": 0, "escalated": 0, "run_at": now}

        with db_conn() as conn:
            # 1. Dispatch due (or targeted) emails
            if email_id is not None:
                due_rows = conn.execute(
                    "SELECT * FROM email_queue WHERE id = ? AND status = 'scheduled'",
                    (email_id,),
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
                dispatch_email_item(conn, q_row, now)
                summary["sent_emails"] += 1

            # 2. Auto-advance New leads whose instant welcome email was sent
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

        return summary


def automation_worker_loop() -> None:
    while True:
        time.sleep(30)
        try:
            run_automation_cycle(force_due=False)
        except Exception:
            pass


def db_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def dispatch_owner_notification(
    conn: sqlite3.Connection,
    enquiry_id: int,
    lead_payload: dict[str, Any],
) -> int:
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
        f"Brief: {lead_payload['brief']}\n"
        f"Source Channel: {lead_payload['source_channel']}\n"
        f"Landing Page: {lead_payload.get('landing_page') or '/'}\n"
        f"Campaign: {lead_payload.get('utm_campaign') or '-'}\n"
        f"CTA Source: {lead_payload.get('cta_source') or '-'}\n"
    )

    channel = "local_spool"
    status = "queued_local"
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
            channel = "local_spool"
            status = f"smtp_fallback_spooled ({exc})"

    now = utc_now()
    cur = conn.execute(
        """
        INSERT INTO owner_notifications (enquiry_id, channel, recipient, subject, body, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (enquiry_id, channel, owner_email, subject, body, status, now),
    )
    notif_id = int(cur.lastrowid)

    # Always write verifiable local spool artifact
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
                "created_at": now,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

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
        except Exception:
            pass

    return notif_id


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

    row = None
    if norm_phone:
        row = conn.execute("SELECT id, phone, email FROM contacts WHERE phone = ?", (norm_phone,)).fetchone()
    if row is None and norm_email:
        row = conn.execute("SELECT id, phone, email FROM contacts WHERE email = ?", (norm_email,)).fetchone()

    if row is not None:
        cid = int(row["id"])
        new_phone = norm_phone or row["phone"]
        new_email = norm_email or row["email"]
        conn.execute(
            """
            UPDATE contacts
            SET name = ?, phone = ?, email = ?, audience_tag = ?, updated_at = ?
            WHERE id = ?
            """,
            (name, new_phone, new_email, audience_tag, now, cid),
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


class IbhanHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(SITE_DIR), **kwargs)

    def log_message(self, fmt: str, *args: Any) -> None:
        pass

    def end_headers(self) -> None:
        clean_path = self.path.split("?", 1)[0]
        if clean_path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store")
        elif clean_path.endswith((".webp", ".png", ".jpg", ".mp4", ".svg")) and "?v=" in self.path:
            self.send_header("Cache-Control", "public, max-age=86400")
        else:
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def _send_json(self, status: int, payload: Any) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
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

        if parsed.path == "/api/health":
            self._send_json(200, {"ok": True, "service": "ibhan-crm", "time": utc_now()})
            return

        if parsed.path == "/api/crm/leads":
            self._handle_get_leads(parsed.query)
            return

        if parsed.path == "/api/crm/analytics":
            self._handle_get_analytics()
            return

        if parsed.path == "/api/crm/automation":
            self._handle_get_automation()
            return

        m_outbox = re.match(r"^/api/crm/outbox/(\d+)$", parsed.path)
        if m_outbox:
            self._handle_get_outbox_email(int(m_outbox.group(1)))
            return

        if parsed.path == "/api/content":
            if CONTENT_PATH.exists():
                data = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
            else:
                data = {"portfolio": [], "blog": []}
            with db_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM blog_posts WHERE status = 'published' ORDER BY published_at DESC, id DESC"
                ).fetchall()
                if rows:
                    data["blog"] = [row_to_post(r) for r in rows]
            self._send_json(200, data)
            return

        if parsed.path == "/api/cms/posts":
            self._handle_get_cms_posts(parsed.query)
            return

        m_post = re.match(r"^/api/cms/posts/([^/]+)$", parsed.path)
        if m_post:
            self._handle_get_cms_post(m_post.group(1))
            return

        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/enquiries":
            self._handle_post_enquiry()
            return

        if parsed.path == "/api/events":
            self._handle_post_event()
            return

        if parsed.path == "/api/newsletter":
            self._handle_post_newsletter()
            return

        if parsed.path == "/api/cms/posts":
            self._handle_create_cms_post()
            return

        if parsed.path == "/api/cms/upload":
            self._handle_cms_upload()
            return

        if parsed.path == "/api/crm/automation/run":
            self._handle_run_automation()
            return

        m_conv = re.match(r"^/api/crm/leads/(\d+)/convert$", parsed.path)
        if m_conv:
            self._handle_convert_lead(int(m_conv.group(1)))
            return

        m_send = re.match(r"^/api/crm/leads/(\d+)/send-email$", parsed.path)
        if m_send:
            self._handle_manual_lead_email(int(m_send.group(1)))
            return

        self._send_json(404, {"error": "Not found"})

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        m = re.match(r"^/api/crm/leads/(\d+)$", parsed.path)
        if m:
            self._handle_patch_lead(int(m.group(1)))
            return
        m_rule = re.match(r"^/api/crm/automation/rules/([^/]+)$", parsed.path)
        if m_rule:
            self._handle_patch_rule(m_rule.group(1))
            return
        self._send_json(404, {"error": "Not found"})

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/content":
            self._handle_put_content()
            return
        m_tpl = re.match(r"^/api/crm/automation/templates/(\d+)$", parsed.path)
        if m_tpl:
            self._handle_put_template(int(m_tpl.group(1)))
            return
        m_post = re.match(r"^/api/cms/posts/(\d+)$", parsed.path)
        if m_post:
            self._handle_update_cms_post(int(m_post.group(1)))
            return
        self._send_json(404, {"error": "Not found"})

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        m_post = re.match(r"^/api/cms/posts/(\d+)$", parsed.path)
        if m_post:
            self._handle_delete_cms_post(int(m_post.group(1)))
            return
        self._send_json(404, {"error": "Not found"})

    def _handle_post_enquiry(self) -> None:
        if self.headers.get("X-Simulate-Failure") == "1":
            self._send_json(503, {"saved": False, "error": "Simulated CRM outage for retry verification."})
            return

        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"saved": False, "error": "Invalid JSON body."})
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
        submission_id = str(data.get("submission_id", "")).strip() or str(uuid.uuid4())
        landing_page = str(data.get("landing_page", "/")).strip()
        cta_source = str(data.get("cta_source", "")).strip()
        utm_source = str(data.get("utm_source", "")).strip()
        utm_medium = str(data.get("utm_medium", "")).strip()
        utm_campaign = str(data.get("utm_campaign", "")).strip()
        referrer = str(data.get("referrer", "")).strip()
        source_channel = classify_source(utm_source, utm_medium, referrer, cta_source)

        errors: list[str] = []
        if len(name) < 2:
            errors.append("Please enter your name.")
        if not phone and not email:
            errors.append("Please share a phone number or email address.")
        elif phone and len(normalize_phone(phone)) < 8 and not email:
            errors.append("Please enter a valid phone number or email address.")
        if email and "@" not in email:
            errors.append("Please enter a valid email address.")
        if len(project_location) < 2:
            errors.append("Please enter the project location (e.g., Behala, Joka, Amtala).")
        if len(brief) < 4:
            errors.append("Please share a short project brief.")

        if errors:
            self._send_json(400, {"saved": False, "error": " ".join(errors)})
            return

        now = utc_now()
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
                    budget_range, target_start_date, stage, next_followup_date, notes,
                    landing_page, cta_source, utm_source, utm_medium, utm_campaign,
                    referrer, source_channel, lead_score, priority, assigned_step,
                    deal_value, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'New', ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Welcome & Discovery', ?, ?, ?)
                """,
                (
                    submission_id,
                    contact_id,
                    audience_tag,
                    project_location,
                    brief,
                    budget_range,
                    target_start_date,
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

            notif_id = dispatch_owner_notification(
                conn,
                lead_id,
                {
                    "name": name,
                    "phone": normalize_phone(phone),
                    "email": normalize_email(email),
                    "audience_tag": audience_tag,
                    "project_location": project_location,
                    "brief": brief,
                    "budget_range": budget_range,
                    "target_start_date": target_start_date,
                    "source_channel": source_channel,
                    "landing_page": landing_page,
                    "utm_campaign": utm_campaign,
                    "cta_source": cta_source,
                },
            )

            norm_email = normalize_email(email)
            final_stage = "New"
            welcome_email_id = None
            if norm_email and is_rule_enabled(conn, "instant_client_welcome"):
                ctx = {
                    "name": name,
                    "location": project_location,
                    "brief": brief,
                    "stage": "New",
                    "priority": priority,
                    "next_followup_date": sla_date or now[:10],
                    "phone": normalize_phone(phone) or "+91 96119 87667",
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
                )
                if welcome_email_id and is_rule_enabled(conn, "auto_advance_on_welcome"):
                    apply_stage_transition(conn, lead_id, "Contacted", actor="automation")
                    final_stage = "Contacted"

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
        referrer = str(data.get("referrer", "")).strip()
        source_channel = str(data.get("source_channel", "")).strip() or classify_source(
            utm_source, utm_medium, referrer, cta_source
        )
        meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}

        with db_conn() as conn:
            conn.execute(
                """
                INSERT INTO funnel_events (event_type, audience_tag, source_channel, landing_page, cta_source, meta_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_type, audience_tag, source_channel, landing_page, cta_source, json.dumps(meta), utc_now()),
            )
        self._send_json(201, {"ok": True})

    def _handle_post_newsletter(self) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            self._send_json(400, {"subscribed": False, "error": "Invalid JSON body."})
            return

        email = normalize_email(str(data.get("email", "")))
        source_page = str(data.get("source_page", "/")).strip() or "/"
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            self._send_json(400, {"subscribed": False, "error": "Please enter a valid email address."})
            return

        now = utc_now()
        with db_conn() as conn:
            existing = conn.execute(
                "SELECT id FROM newsletter_subscribers WHERE email = ?",
                (email,),
            ).fetchone()
            already = existing is not None
            if not already:
                conn.execute(
                    "INSERT INTO newsletter_subscribers (email, source_page, created_at) VALUES (?, ?, ?)",
                    (email, source_page, now),
                )
                if is_rule_enabled(conn, "instant_client_welcome"):
                    enqueue_template_email(
                        conn,
                        0,
                        email,
                        email.split("@")[0].title(),
                        "newsletter_welcome",
                        {"name": "Friend", "email": email, "location": "South Kolkata corridor"},
                        send_immediately=True,
                    )
            conn.execute(
                """
                INSERT INTO funnel_events (event_type, audience_tag, source_channel, landing_page, cta_source, meta_json, created_at)
                VALUES ('newsletter_subscribe', 'Homeowner', 'Direct', ?, 'newsletter_form', ?, ?)
                """,
                (source_page, json.dumps({"email": email, "already": already}), now),
            )

        self._send_json(200 if already else 201, {"subscribed": True, "already_subscribed": already, "email": email})

    def _handle_get_leads(self, query_str: str) -> None:
        qs = parse_qs(query_str)
        stage = (qs.get("stage") or [""])[0].strip()
        audience = (qs.get("audience") or [""])[0].strip()
        search = (qs.get("q") or [""])[0].strip().lower()

        sql = """
            SELECT
                e.*,
                c.name AS contact_name,
                c.phone AS contact_phone,
                c.email AS contact_email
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
            sql += " AND (LOWER(c.name) LIKE ? OR LOWER(e.project_location) LIKE ? OR LOWER(e.brief) LIKE ? OR LOWER(c.email) LIKE ? OR c.phone LIKE ?)"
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

        with db_conn() as conn:
            row = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Lead not found"})
                return

            new_stage = str(data.get("stage", row["stage"])).strip()
            if new_stage not in VALID_STAGES:
                self._send_json(400, {"ok": False, "error": f"Invalid stage: {new_stage}"})
                return

            next_followup_date = str(data["next_followup_date"]) if "next_followup_date" in data else None
            notes = str(data["notes"]) if "notes" in data else None
            deal_value = int(data["deal_value"]) if "deal_value" in data and str(data["deal_value"]).isdigit() else None
            auto_paused = int(bool(data["auto_followup_paused"])) if "auto_followup_paused" in data else None

            updated = apply_stage_transition(
                conn,
                lead_id,
                new_stage,
                notes=notes,
                next_followup_date=next_followup_date,
                deal_value=deal_value,
                auto_followup_paused=auto_paused,
                actor="owner",
            )

        self._send_json(200, {"ok": True, "lead_id": lead_id, "stage": updated["stage"], "lead": updated})

    def _handle_convert_lead(self, lead_id: int) -> None:
        try:
            data = self._read_json_body()
        except Exception:
            data = {}

        with db_conn() as conn:
            row = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
            if row is None:
                self._send_json(404, {"ok": False, "error": "Lead not found"})
                return

            current_stage = row["stage"]
            target_stage = str(data.get("target_stage", "")).strip() or STAGE_TRANSITION_NEXT.get(current_stage, "")
            if not target_stage or target_stage not in VALID_STAGES:
                self._send_json(400, {"ok": False, "error": f"Lead is already in final stage ({current_stage})."})
                return

            deal_val = int(data["deal_value"]) if "deal_value" in data and str(data["deal_value"]).isdigit() else None
            notes_val = str(data["notes"]) if "notes" in data else None
            updated = apply_stage_transition(
                conn,
                lead_id,
                target_stage,
                notes=notes_val,
                deal_value=deal_val,
                actor="owner_convert",
            )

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

        with db_conn() as conn:
            lead = conn.execute("SELECT * FROM enquiries WHERE id = ?", (lead_id,)).fetchone()
            if lead is None:
                self._send_json(404, {"ok": False, "error": "Lead not found"})
                return
            contact = conn.execute("SELECT * FROM contacts WHERE id = ?", (lead["contact_id"],)).fetchone()
            if contact is None or not contact["email"]:
                self._send_json(400, {"ok": False, "error": "Lead has no email address for follow-up."})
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
                contact["email"],
                contact["name"],
                template_key,
                ctx,
                force_delay_hours=0,
                send_immediately=True,
            )
        self._send_json(200, {"ok": True, "email_id": qid, "template_key": template_key})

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
                           q.status, q.delivery_channel, q.created_at
                    FROM email_queue q
                    ORDER BY q.id DESC LIMIT 60
                    """
                ).fetchall()
            ]
            activities = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT a.*, e.project_location, c.name AS contact_name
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
                    SUM(CASE WHEN stage IN ('Consultation', 'Proposal', 'Won') THEN 1 ELSE 0 END) AS converted_leads,
                    SUM(CASE WHEN stage = 'Won' THEN 1 ELSE 0 END) AS won_leads,
                    ROUND(COALESCE(AVG(lead_score), 0), 0) AS avg_score
                FROM enquiries
                """
            ).fetchone()
            q_counts = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN status = 'sent' THEN 1 ELSE 0 END) AS sent_count,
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
        email_id = int(data["email_id"]) if "email_id" in data and str(data["email_id"]).isdigit() else None
        result = run_automation_cycle(force_due=force_due, email_id=email_id)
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
                    source_channel,
                    COUNT(*) AS enquiries,
                    SUM(CASE WHEN stage IN ('Consultation', 'Proposal', 'Won') THEN 1 ELSE 0 END) AS consultations,
                    SUM(CASE WHEN stage IN ('Proposal', 'Won') THEN 1 ELSE 0 END) AS proposals,
                    SUM(CASE WHEN stage = 'Won' THEN 1 ELSE 0 END) AS won
                FROM enquiries
                GROUP BY source_channel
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
            elif ev == "consultation_booked":
                totals["consultations_booked"] += cnt
            elif ev == "proposal_sent":
                totals["proposals_sent"] += cnt

        for r in lead_source_rows:
            src = r["source_channel"] or "Direct"
            bucket = ensure_src(src)
            enq = int(r["enquiries"] or 0)
            cons = int(r["consultations"] or 0)
            prop = int(r["proposals"] or 0)
            won = int(r["won"] or 0)
            totals["enquiries_saved"] += enq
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

        if not isinstance(data.get("portfolio"), list) or not isinstance(data.get("blog"), list):
            self._send_json(400, {"ok": False, "error": "portfolio and blog must be arrays"})
            return

        CONTENT_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONTENT_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        self._send_json(200, {"ok": True})

    def _handle_get_cms_posts(self, query_str: str) -> None:
        qs = parse_qs(query_str)
        status = (qs.get("status") or ["all"])[0].strip().lower()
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
        with db_conn() as conn:
            if key.isdigit():
                row = conn.execute("SELECT * FROM blog_posts WHERE id = ?", (int(key),)).fetchone()
            else:
                row = conn.execute("SELECT * FROM blog_posts WHERE slug = ?", (key,)).fetchone()
        if row is None:
            self._send_json(404, {"error": "Post not found"})
            return
        self._send_json(200, {"post": row_to_post(row)})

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


class FastThreadingServer(ThreadingHTTPServer):
    request_queue_size = 64
    daemon_threads = True
    allow_reuse_address = True


def main() -> None:
    init_db()
    worker = threading.Thread(target=automation_worker_loop, daemon=True)
    worker.start()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8090
    server = FastThreadingServer(("127.0.0.1", port), IbhanHandler)
    print(f"Ibhan Interiors server running at http://127.0.0.1:{port} (CRM SQLite: {DB_PATH})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
