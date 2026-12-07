# Ibhan Interiors

Full residential interior showcase, dedicated climate-focused services galleries, SQLite-backed Blog CMS, and Lead CRM application.

## Highlights

- **7-Room Interactive Walkthrough (`/`):** Frame-locked residential walkthrough with transparent glassmorphism room storytelling and a dedicated "Built for Indian Weather & Real Family Life" commitments strip.
- **Services Hub & Dedicated Concept Galleries (`/services.html`, `/services/*.html`):** Six residential service pages (`Full 2-BHK & 3-BHK Homes`, `Modular Kitchens`, `Wardrobes & Storage`, `False Ceiling & Lighting`, `Home Renovation & Bathrooms`, and `Living, Balcony & Pooja`) with Indian-climate engineering notes, deliverables, and interactive lightbox concept galleries.
- **Sectioned Editorial Blog (`/blog.html`):** Homeowner guides featuring category filters, search, auto-generated table of contents, rich text/image/video/checklist blocks, climate callouts, and `Article` structured data.
- **Blog CMS Studio (`/cms.html`):** Structured publishing editor backed by SQLite (`data/crm.sqlite3`) with local cover/inline image & video upload (`POST /api/cms/upload`) and YouTube/Vimeo embed support.
- **Lead Generation & CRM (`/crm.html`):** Homeowner enquiry capture, WhatsApp handoff tracking, newsletter subscription, and lead stage management.

## Local Setup

Start the Python backend and static server from the project root:

```bash
python tools/server.py 8090
```

Then open [http://127.0.0.1:8090/](http://127.0.0.1:8090/) in your browser. On first launch, `data/crm.sqlite3` and starter blog articles auto-initialize automatically.

- **Website:** `http://127.0.0.1:8090/`
- **Services:** `http://127.0.0.1:8090/services.html`
- **Blog Journal:** `http://127.0.0.1:8090/blog.html`
- **Blog CMS Studio:** `http://127.0.0.1:8090/cms.html`
- **CRM Dashboard:** `http://127.0.0.1:8090/crm.html`
