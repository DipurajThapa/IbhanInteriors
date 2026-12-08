/* ==========================================================================
   Ibhan Interiors · Shared UI, Navigation, Attribution, Lead Form & Content
   ========================================================================== */
(() => {
  'use strict';

  const CFG = window.IBHAN_CONFIG || {};
  const API = CFG.apiBase || '/api';

  // 0. Mount Global Header, Mobile Drawer, Newsletter, Footer & Enquiry Modal
  function mountGlobalChrome() {
    const path = (window.location.pathname || '/').toLowerCase();
    const isHome = path === '/' || path === '/index.html';
    const isServices = path === '/services.html' || path.startsWith('/services/');
    const isPortfolio = path.startsWith('/portfolio/');
    const isBlog = path === '/blog.html';
    const isAbout = path === '/about.html';
    const cls = (active) => (active ? ' is-active' : '');

    const hdrMount = document.querySelector('[data-global-header]');
    if (hdrMount) {
      hdrMount.outerHTML = `
  <header class="topbar" id="topbar">
    <a class="brand" href="/#top">
      <img class="brand__logo" src="/assets/brand/header-logo-light-bg.svg" alt="Ibhan Interiors" />
    </a>
    <nav class="nav-capsule" aria-label="Primary navigation">
      <a class="nav-capsule__link${cls(isHome)}" href="/#top">Home</a>
      <a class="nav-capsule__link${cls(isServices)}" href="/services.html">Services</a>
      <a class="nav-capsule__link${cls(isPortfolio)}" href="/portfolio/godrej-se7en-joka-3bhk.html">Design Concept</a>
      <a class="nav-capsule__link nav-capsule__link--desktop${cls(isAbout)}" href="/about.html">About</a>
      <a class="nav-capsule__link nav-capsule__link--desktop${cls(isBlog)}" href="/blog.html">Guides</a>
      <a class="nav-capsule__link nav-capsule__link--desktop" href="/#contact">Contact</a>
    </nav>
    <div class="topbar__actions">
      <button type="button" class="menu-trigger" id="menuTrigger" aria-expanded="false" aria-controls="mobileDrawer">
        <i data-lucide="menu" class="icon icon--16"></i>
        <span>Menu</span>
      </button>
      <span class="topbar__divider" aria-hidden="true"></span>
      <button type="button" class="btn btn--contact" data-open-enquiry="Homeowner" data-cta-source="header_discuss_my_home">
        <span>Request Free Consultation</span>
        <span class="btn__badge" aria-hidden="true"><i data-lucide="arrow-up-right" class="icon icon--16"></i></span>
      </button>
    </div>
    <span class="topbar__progress" aria-hidden="true"></span>
  </header>
  <div class="mobile-drawer" id="mobileDrawer" aria-label="Mobile navigation">
    <nav class="mobile-drawer__nav">
      <a class="mobile-drawer__link${cls(isHome)}" href="/#top"><span>Home</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link${cls(isServices)}" href="/services.html"><span>Services</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link${cls(isPortfolio)}" href="/portfolio/godrej-se7en-joka-3bhk.html"><span>Design Concept</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link${cls(isAbout)}" href="/about.html"><span>About</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link${cls(isBlog)}" href="/blog.html"><span>Guides</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link" href="/#contact"><span>Contact</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
    </nav>
    <div class="mobile-drawer__ctas">
      <button type="button" class="btn btn--primary" data-open-enquiry="Homeowner" data-cta-source="drawer_discuss_my_home">
        <i data-lucide="home" class="icon icon--16"></i>
        <span>Request Free Consultation</span>
      </button>
    </div>
  </div>`;
    }

    const nlMount = document.querySelector('[data-global-newsletter]');
    if (nlMount) {
      nlMount.outerHTML = `
    <section class="newsletter-section" id="newsletter" aria-label="Newsletter subscription">
      <div class="container">
        <div class="newsletter-card reveal is-revealed">
          <div>
            <p class="eyebrow">Homeowner Notes · Newsletter</p>
            <h2 class="newsletter-card__title">Quiet, Practical Interior Notes</h2>
            <p class="newsletter-card__copy">Receive monthly guides on realistic 2-BHK / 3-BHK budgeting, handover checklists, and material care. No spam, ever.</p>
          </div>
          <form class="newsletter-form" id="newsletterForm" data-newsletter-form novalidate>
            <label class="sr-only" for="newsletterEmail">Email address</label>
            <div class="newsletter-form__row">
              <input class="newsletter-form__input" id="newsletterEmail" name="email" type="email" required placeholder="Enter your email address" autocomplete="email" />
              <button type="submit" class="btn btn--accent btn--card">
                <i data-lucide="mail" class="icon icon--16"></i>
                <span>Subscribe</span>
              </button>
            </div>
            <p class="newsletter-form__note">One helpful email a month. Unsubscribe anytime.</p>
            <div class="form-status" data-form-status role="status" aria-live="polite" hidden></div>
          </form>
        </div>
      </div>
    </section>`;
    }

    const ftrMount = document.querySelector('[data-global-footer]');
    if (ftrMount) {
      ftrMount.outerHTML = `
  <footer class="site-footer">
    <div class="container">
      <div class="footer-grid">
        <div>
          <img class="footer-logo" src="/assets/brand/header-logo-dark-bg.svg" alt="Ibhan Interiors" loading="lazy" />
          <p style="color: var(--ib-platinum); max-width: 38ch;">Rooms that last. Calm, practical residential interiors delivered with transparent budgets and single-point accountability.</p>
          <p style="margin-top: 10px; color: var(--ib-platinum); font-size: 0.8125rem;">
            <strong style="color:#ffffff;">Service Areas:</strong> Behala, Parnasree, Sakher Bazar, Thakurpukur, Joka, Pailan, Amtala, Tollygunge, Lake Gardens, Kudghat, Bansdroni, Naktala, Garia &amp; Sonarpur.
          </p>
        </div>
        <div>
          <p class="footer-title">Navigation</p>
          <ul class="footer-links">
            <li><a href="/#top">Home</a></li>
            <li><a href="/services.html">Services</a></li>
            <li><a href="/portfolio/godrej-se7en-joka-3bhk.html">Design Concept</a></li>
            <li><a href="/about.html">About</a></li>
            <li><a href="/blog.html">Guides</a></li>
            <li><a href="/#contact">Request Free Consultation</a></li>
          </ul>
        </div>
        <div>
          <p class="footer-title">Contact &amp; Studio</p>
          <ul class="footer-links">
            <li><a data-studio-phone href="tel:+919611987667">+91 96119 87667</a></li>
            <li><a data-studio-email href="mailto:ibhaninteriors@gmail.com">ibhaninteriors@gmail.com</a></li>
            <li><span data-studio-address style="color: var(--ib-platinum); font-size:0.875rem;">Studio 3B, Lake Gardens, Kolkata 700045 (By Appointment)</span></li>
          </ul>
        </div>
      </div>
      <div class="footer-bottom">
        <span>&copy; 2026 Ibhan Interiors. Independent concept visuals clearly labelled.</span>
        <div class="footer-bottom__legal">
          <a href="/privacy.html" style="color: var(--ib-platinum);">Privacy Policy</a>
          <a href="/terms.html" style="color: var(--ib-platinum);">Terms of Engagement</a>
        </div>
      </div>
    </div>
  </footer>`;
    }

    function renderEnquiryFormHtml(formId, idPrefix, defaultCta, waCtaSource) {
      return `
      <form class="enquiry-form" id="${formId}" data-default-cta="${defaultCta}" novalidate>
        <input type="hidden" name="audience_tag" value="Homeowner" />
        <input type="hidden" name="cta_source" value="${defaultCta}" />
        <div class="form-row-2">
          <div class="field"><label for="${idPrefix}Name">Your Name *</label><input id="${idPrefix}Name" name="name" type="text" required placeholder="Full name" autocomplete="name" /></div>
          <div class="field"><label for="${idPrefix}Contact">Phone or Email *</label><input id="${idPrefix}Contact" name="contact" type="text" required placeholder="+91 96119... or email" /></div>
        </div>
        <div class="field"><label for="${idPrefix}Location">Property or Neighbourhood *</label><input id="${idPrefix}Location" name="project_location" type="text" required placeholder="e.g., Behala, Joka, Tollygunge, Lake Gardens, Garia" /></div>
        <div class="field"><label for="${idPrefix}Brief">What Would You Like Help With? *</label><textarea id="${idPrefix}Brief" name="brief" required placeholder="2-BHK / 3-BHK flat or single room (e.g. kitchen, wardrobes), design-only or full fit-out. You can share your floor plan when we reply."></textarea></div>
        <div class="form-row-2">
          <div class="field">
            <label for="${idPrefix}Budget">Your Budget, If You Have One <span class="field__opt">(Optional)</span></label>
            <select id="${idPrefix}Budget" name="budget_range">
              <option value="">I’d prefer to discuss it</option>
              <option value="Under ₹10L">Under ₹10 Lakhs</option>
              <option value="₹10L – ₹18L">₹10L – ₹18 Lakhs</option>
              <option value="₹18L – ₹28L">₹18L – ₹28 Lakhs</option>
              <option value="₹28L+">₹28 Lakhs+</option>
            </select>
          </div>
          <div class="field"><label for="${idPrefix}Start">When Would You Like to Move In? <span class="field__opt">(Optional)</span></label><input id="${idPrefix}Start" name="target_start_date" type="month" /></div>
        </div>
        <div class="form-row-2">
          <div class="field"><label for="${idPrefix}ApptDate">Preferred Consultation Date <span class="field__opt">(Optional)</span></label><input id="${idPrefix}ApptDate" name="appointment_date" type="date" /></div>
          <div class="field">
            <label for="${idPrefix}ApptSlot">Preferred Slot <span class="field__opt">(Confirmed by callback)</span></label>
            <select id="${idPrefix}ApptSlot" name="appointment_slot">
              <option value="">Flexible · Arrange on callback</option>
              <option value="10:30 AM – 11:30 AM">10:30 AM – 11:30 AM</option>
              <option value="12:30 PM – 01:30 PM">12:30 PM – 01:30 PM</option>
              <option value="04:00 PM – 05:00 PM">04:00 PM – 05:00 PM</option>
              <option value="06:00 PM – 07:00 PM">06:00 PM – 07:00 PM</option>
            </select>
          </div>
        </div>
        <p class="form-privacy">Your budget choice records your own planning range, not a quoted rate. We’ll use your details to respond to this request — read our <a href="/privacy.html">Privacy Policy</a>.</p>
        <div class="form-status" data-form-status role="status" aria-live="polite" hidden></div>
        <div class="form-actions">
          <button type="submit" class="btn btn--accent btn--card"><i data-lucide="calendar-check" class="icon icon--16"></i><span>Request Free Consultation</span></button>
          <a class="btn btn--outline btn--card" data-whatsapp-cta="Homeowner" data-cta-source="${waCtaSource}" target="_blank" rel="noopener noreferrer"><i data-lucide="message-circle" class="icon icon--16"></i><span>WhatsApp</span></a>
        </div>
      </form>`;
    }

    const inlineMount = document.querySelector('[data-global-inline-enquiry]');
    if (inlineMount) {
      inlineMount.outerHTML = renderEnquiryFormHtml('inlineEnquiryForm', 'inline', 'inline_enquiry_form', 'inline_whatsapp_secondary');
    }

    const dlgMount = document.querySelector('[data-global-enquiry]');
    if (dlgMount) {
      dlgMount.outerHTML = `
  <dialog class="enquiry-dialog" id="enquiryDialog" aria-labelledby="dialogTitle">
    <div class="dialog-inner">
      <div class="dialog-head">
        <div>
          <p class="eyebrow">Ibhan Interiors · Free Consultation</p>
          <h2 id="dialogTitle" data-dialog-title style="font-size: 1.5rem;">Tell Us About Your Home</h2>
        </div>
        <button type="button" class="dialog-close" data-close-dialog aria-label="Close enquiry modal">
          <i data-lucide="x" class="icon icon--16"></i>
          <span>Close</span>
        </button>
      </div>
      ${renderEnquiryFormHtml('modalEnquiryForm', 'modal', 'modal_enquiry_form', 'modal_whatsapp_secondary')}
    </div>
  </dialog>
  <div class="chat-widget" id="ibhanChatWidget" aria-live="polite">
    <section class="chat-panel" id="ibhanChatPanel" role="dialog" aria-label="Ibhan Interiors Studio Assistant" hidden>
      <div class="chat-panel__head">
        <div>
          <p class="chat-panel__eyebrow">Ibhan Studio Assistant</p>
          <h2 class="chat-panel__title">Instant Home Planning Answers</h2>
        </div>
        <button type="button" class="chat-panel__close" id="ibhanChatClose" aria-label="Close studio assistant">
          <i data-lucide="x" class="icon icon--16"></i>
        </button>
      </div>
      <div class="chat-panel__body" id="ibhanChatMessages"></div>
      <div class="chat-panel__chips" id="ibhanChatChips"></div>
      <form class="chat-panel__form" id="ibhanChatForm" novalidate>
        <label class="sr-only" for="ibhanChatInput">Ask a question about Ibhan Interiors</label>
        <input class="chat-panel__input" id="ibhanChatInput" type="text" placeholder="Ask about timeline, BOQ, materials, areas..." autocomplete="off" />
        <button type="submit" class="btn btn--accent btn--card chat-panel__send" aria-label="Send message">
          <i data-lucide="send" class="icon icon--16"></i>
        </button>
      </form>
    </section>
    <button type="button" class="chat-launcher" id="ibhanChatLauncher" aria-label="Open Ibhan Studio Assistant" title="Ask Studio Assistant" aria-expanded="false" aria-controls="ibhanChatPanel">
      <i data-lucide="message-square" class="icon icon--20"></i>
    </button>
  </div>`;
    }
  }
  mountGlobalChrome();

  // 1. Initialize Lucide icons (1.5px stroke)
  function initIcons() {
    if (window.lucide && typeof window.lucide.createIcons === 'function') {
      window.lucide.createIcons({
        attrs: { 'stroke-width': 1.5, 'aria-hidden': 'true' },
      });
    }
  }
  initIcons();

  // 2. Capture campaign/UTM attribution (last-touch per campaign visit)
  const ATTR_KEY = 'ibhan_attribution_v1';
  function getAttribution() {
    let saved = {};
    try {
      saved = JSON.parse(sessionStorage.getItem(ATTR_KEY) || '{}');
    } catch (_) {}

    const params = new URLSearchParams(window.location.search);
    const hasUtm = ['utm_source', 'utm_medium', 'utm_campaign'].some((k) => params.has(k));
    if (hasUtm) {
      saved = {
        landing_page: window.location.pathname + window.location.search,
        utm_source: params.get('utm_source') || '',
        utm_medium: params.get('utm_medium') || '',
        utm_campaign: params.get('utm_campaign') || '',
        referrer: document.referrer || '',
      };
      try {
        sessionStorage.setItem(ATTR_KEY, JSON.stringify(saved));
      } catch (_) {}
    } else if (!saved.landing_page) {
      saved = {
        landing_page: window.location.pathname + window.location.search,
        utm_source: '',
        utm_medium: '',
        utm_campaign: '',
        referrer: document.referrer || '',
      };
      try {
        sessionStorage.setItem(ATTR_KEY, JSON.stringify(saved));
      } catch (_) {}
    }
    return saved;
  }
  const attribution = getAttribution();

  // 3. Funnel Event Tracker (keeps whatsapp_click strictly separate from enquiries)
  function trackEvent(eventType, extra = {}) {
    const payload = {
      event_type: eventType,
      audience_tag: extra.audience_tag || '',
      cta_source: extra.cta_source || '',
      landing_page: attribution.landing_page || window.location.pathname,
      utm_source: attribution.utm_source || '',
      utm_medium: attribution.utm_medium || '',
      utm_campaign: attribution.utm_campaign || '',
      referrer: attribution.referrer || '',
      meta: extra.meta || {},
    };
    const body = JSON.stringify(payload);
    if (navigator.sendBeacon && eventType !== 'form_submit_error') {
      const blob = new Blob([body], { type: 'application/json' });
      navigator.sendBeacon(`${API}/events`, blob);
      return;
    }
    fetch(`${API}/events`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    }).catch(() => {});
  }

  // 4. Hydrate studio contact placeholders across pages
  document.querySelectorAll('[data-studio-phone]').forEach((el) => {
    el.textContent = CFG.phoneDisplay || el.textContent;
    if (el.tagName === 'A' && CFG.phoneHref) el.setAttribute('href', CFG.phoneHref);
  });
  document.querySelectorAll('[data-studio-email]').forEach((el) => {
    el.textContent = CFG.email || el.textContent;
    if (el.tagName === 'A' && CFG.email) el.setAttribute('href', `mailto:${CFG.email}`);
  });
  document.querySelectorAll('[data-studio-address]').forEach((el) => {
    el.textContent = CFG.address || el.textContent;
  });

  // 5. Configure & Track WhatsApp Secondary Links
  function buildWhatsAppUrl(audience) {
    const num = CFG.whatsappNumber || '919611987667';
    const msgs = CFG.whatsappMessages || {};
    const text = msgs[audience] || msgs.Homeowner || 'Hello Ibhan Interiors';
    return `https://wa.me/${num}?text=${encodeURIComponent(text)}`;
  }

  document.querySelectorAll('[data-whatsapp-cta]').forEach((el) => {
    const aud = el.dataset.whatsappCta || 'Homeowner';
    el.setAttribute('href', buildWhatsAppUrl(aud));
    el.addEventListener('click', () => {
      trackEvent('whatsapp_click', {
        audience_tag: aud,
        cta_source: el.dataset.ctaSource || `whatsapp_${aud.toLowerCase()}`,
      });
    });
  });

  // 6. Auto-hiding Slim Header + Scroll Hairline + Mobile Drawer
  const topbar = document.getElementById('topbar');
  const menuBtn = document.getElementById('menuTrigger');
  const drawer = document.getElementById('mobileDrawer');

  if (topbar) {
    let lastY = window.scrollY;
    let ticking = false;
    const onScrollHeader = () => {
      ticking = false;
      const y = window.scrollY;
      const docH = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
      const docP = Math.min(1, Math.max(0, y / docH));
      topbar.style.setProperty('--scroll-progress', docP.toFixed(4));

      const delta = y - lastY;
      if (y <= 48 || delta < -6) {
        topbar.classList.remove('is-hidden');
      } else if (delta > 8 && y > 80 && !(drawer && drawer.classList.contains('is-open'))) {
        topbar.classList.add('is-hidden');
      }
      lastY = y;
    };
    window.addEventListener('scroll', () => {
      if (!ticking) {
        ticking = true;
        requestAnimationFrame(onScrollHeader);
      }
    }, { passive: true });
    onScrollHeader();
  }

  if (menuBtn && drawer) {
    drawer.inert = true;
    const toggleDrawer = (open) => {
      const next = typeof open === 'boolean' ? open : !drawer.classList.contains('is-open');
      drawer.classList.toggle('is-open', next);
      drawer.inert = !next;
      menuBtn.setAttribute('aria-expanded', String(next));
      if (next && topbar) topbar.classList.remove('is-hidden');
    };
    menuBtn.addEventListener('click', () => toggleDrawer());
    drawer.querySelectorAll('a, button').forEach((item) => {
      item.addEventListener('click', () => toggleDrawer(false));
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && drawer.classList.contains('is-open')) {
        toggleDrawer(false);
        menuBtn.focus();
      }
    });
  }

  // 7. Scroll-Reactive Reveals (IntersectionObserver)
  const reveals = document.querySelectorAll('.reveal');
  if (reveals.length) {
    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-revealed');
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12, rootMargin: '0px 0px -24px 0px' }
    );
    reveals.forEach((el) => io.observe(el));
  }

  // 8. Unified Enquiry Form & Modal Controller
  function makeSubmissionId() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
      return window.crypto.randomUUID();
    }
    return `sub-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  }

  function wireEnquiryForm(form) {
    if (!form) return;
    let submissionId = makeSubmissionId();
    let lastPayload = null;

    const audienceInput = form.querySelector('input[name="audience_tag"]');
    const ctaSourceInput = form.querySelector('input[name="cta_source"]');
    const pills = form.querySelectorAll('[data-audience-choice]');
    const statusBox = form.querySelector('[data-form-status]');
    const submitBtn = form.querySelector('[type="submit"]');
    const waFallback = form.querySelector('[data-whatsapp-cta]');

    function setAudience(aud, ctaSource) {
      const normalized = aud === 'Homeowner' || !aud ? 'Homeowner' : aud;
      if (audienceInput) audienceInput.value = normalized;
      if (ctaSourceInput && ctaSource) ctaSourceInput.value = ctaSource;
      pills.forEach((pill) => {
        const active = pill.dataset.audienceChoice === normalized;
        pill.classList.toggle('is-active', active);
        pill.setAttribute('aria-pressed', String(active));
      });
      if (waFallback) {
        waFallback.dataset.whatsappCta = normalized;
        waFallback.setAttribute('href', buildWhatsAppUrl(normalized));
      }
    }

    pills.forEach((pill) => {
      pill.addEventListener('click', () => {
        setAudience(pill.dataset.audienceChoice, form.dataset.defaultCta || 'audience_toggle');
      });
    });

    form._setAudience = setAudience;

    function showError(msg, canRetry) {
      if (!statusBox) return;
      statusBox.hidden = false;
      statusBox.className = 'form-status form-status--error';
      statusBox.innerHTML = '';
      const p = document.createElement('p');
      p.textContent = msg;
      statusBox.appendChild(p);
      if (canRetry) {
        const row = document.createElement('div');
        row.className = 'form-actions';
        const retryBtn = document.createElement('button');
        retryBtn.type = 'button';
        retryBtn.className = 'btn btn--outline';
        retryBtn.textContent = 'Retry Submission';
        retryBtn.addEventListener('click', () => submitPayload(lastPayload, true));
        row.appendChild(retryBtn);
        statusBox.appendChild(row);
      }
    }

    function buildGoogleCalendarUrl(data, payload) {
      const slotMap = {
        '10:30 AM – 11:30 AM': [10, 30, 11, 30],
        '12:30 PM – 01:30 PM': [12, 30, 13, 30],
        '04:00 PM – 05:00 PM': [16, 0, 17, 0],
        '06:00 PM – 07:00 PM': [18, 0, 19, 0],
      };
      const dateStr = (payload && payload.appointment_date) || '';
      let baseDate;
      if (/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
        const parts = dateStr.split('-').map(Number);
        baseDate = { y: parts[0], m: parts[1], d: parts[2] };
      } else {
        const tomorrow = new Date(Date.now() + 24 * 60 * 60 * 1000);
        baseDate = { y: tomorrow.getUTCFullYear(), m: tomorrow.getUTCMonth() + 1, d: tomorrow.getUTCDate() };
      }
      const times = slotMap[(payload && payload.appointment_slot) || ''] || [11, 0, 11, 30];
      const pad = (n) => String(n).padStart(2, '0');
      const toUtcCal = (h, min) => {
        // Convert IST (+05:30) wall-clock time to UTC YYYYMMDDTHHMMSSZ
        const utcMs = Date.UTC(baseDate.y, baseDate.m - 1, baseDate.d, h - 5, min - 30, 0);
        const dt = new Date(utcMs);
        return (
          dt.getUTCFullYear() +
          pad(dt.getUTCMonth() + 1) +
          pad(dt.getUTCDate()) +
          'T' +
          pad(dt.getUTCHours()) +
          pad(dt.getUTCMinutes()) +
          '00Z'
        );
      };
      const dates = `${toUtcCal(times[0], times[1])}/${toUtcCal(times[2], times[3])}`;
      const title = `Ibhan Interiors Consultation (Preferred Slot) · ${(payload && payload.name) || 'Homeowner'}`;
      const details = [
        `Request Ref: #${(data && data.lead_id) || 'Pending'} (Preferred slot — confirmed via callback)`,
        `Location: ${(payload && payload.project_location) || '-'}`,
        `Brief: ${(payload && payload.brief) || '-'}`,
        'Studio Contact: +91 96119 87667 · ibhaninteriors@gmail.com',
      ].join('\n');
      const params = new URLSearchParams({
        action: 'TEMPLATE',
        text: title,
        dates,
        details,
        location: 'Phone / Video Call or Studio 3B, Lake Gardens, Kolkata 700045 (By Appointment)',
      });
      return `https://calendar.google.com/calendar/render?${params.toString()}`;
    }

    function showSuccess(data, payload) {
      if (!statusBox) return;
      statusBox.hidden = false;
      statusBox.className = 'form-status form-status--success';
      statusBox.innerHTML = '';
      const title = document.createElement('strong');
      title.textContent = `We’ve saved your consultation request (Ref #${data.lead_id})`;
      const body = document.createElement('p');
      const slotInfo = payload.appointment_date
        ? ` Your preferred slot (${payload.appointment_date}${payload.appointment_slot ? `, ${payload.appointment_slot} IST` : ''}) is noted and will be confirmed by callback.`
        : '';
      body.textContent = `Thank you, ${payload.name}. We’ll use the contact details you provided to arrange a call regarding ${payload.project_location}, and you can share your floor plan when we reply.${slotInfo}`;
      const calRow = document.createElement('div');
      calRow.className = 'form-actions';
      calRow.style.marginTop = '10px';
      const calLink = document.createElement('a');
      calLink.className = 'btn btn--accent btn--card';
      calLink.href = buildGoogleCalendarUrl(data, payload);
      calLink.target = '_blank';
      calLink.rel = 'noopener noreferrer';
      calLink.textContent = 'Add Preferred Slot to Google Calendar';
      calRow.appendChild(calLink);
      statusBox.appendChild(title);
      statusBox.appendChild(body);
      statusBox.appendChild(calRow);
    }

    async function submitPayload(payload, isRetry = false) {
      if (!payload) return;
      lastPayload = payload;
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.dataset.origLabel = submitBtn.dataset.origLabel || submitBtn.textContent;
        submitBtn.textContent = isRetry ? 'Retrying...' : 'Saving enquiry...';
      }

      const headers = { 'Content-Type': 'application/json' };
      // Support deterministic failure/retry verification when QA toggle or ?simulate_fail=1 is armed
      const simulateToggle = form.querySelector('[data-simulate-fail]');
      const urlFail = new URLSearchParams(window.location.search).get('simulate_fail') === '1';
      if ((simulateToggle && simulateToggle.checked) || (urlFail && !isRetry)) {
        headers['X-Simulate-Failure'] = '1';
      }

      try {
        const res = await fetch(`${API}/enquiries`, {
          method: 'POST',
          headers,
          body: JSON.stringify(payload),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || data.saved !== true) {
          trackEvent('form_submit_error', {
            audience_tag: payload.audience_tag,
            cta_source: payload.cta_source,
            meta: { status: res.status },
          });
          showError(
            data.error || 'We could not save your enquiry right now. Your details are preserved, so please retry or message us on WhatsApp.',
            true
          );
          if (simulateToggle) simulateToggle.checked = false;
          return;
        }

        // Confirmed saved in CRM: show confirmation and rotate submissionId for any future distinct enquiry
        showSuccess(data, payload);
        form.reset();
        setAudience(payload.audience_tag, payload.cta_source);
        submissionId = makeSubmissionId();
        lastPayload = null;
      } catch (_) {
        trackEvent('form_submit_error', {
          audience_tag: payload.audience_tag,
          cta_source: payload.cta_source,
        });
        showError(
          'Network error while saving your enquiry. Nothing was lost. Click Retry Submission or message us on WhatsApp.',
          true
        );
      } finally {
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = submitBtn.dataset.origLabel || 'Request Free Consultation';
        }
      }
    }

    form.addEventListener('submit', (e) => {
      e.preventDefault();
      if (statusBox) statusBox.hidden = true;

      const fd = new FormData(form);
      const name = String(fd.get('name') || '').trim();
      const contact = String(fd.get('contact') || '').trim();
      const project_location = String(fd.get('project_location') || '').trim();
      const brief = String(fd.get('brief') || '').trim();
      const audience_tag = String(fd.get('audience_tag') || 'Homeowner').trim();

      if (name.length < 2 || !contact || project_location.length < 2 || brief.length < 4) {
        showError('Please fill in your name, phone or email, project location, and a short brief.', false);
        return;
      }

      const payload = {
        submission_id: submissionId,
        audience_tag,
        name,
        contact,
        project_location,
        brief,
        budget_range: String(fd.get('budget_range') || '').trim(),
        target_start_date: String(fd.get('target_start_date') || '').trim(),
        appointment_date: String(fd.get('appointment_date') || '').trim(),
        appointment_slot: String(fd.get('appointment_slot') || '').trim(),
        cta_source: String(fd.get('cta_source') || form.dataset.defaultCta || 'contact_form'),
        landing_page: attribution.landing_page || window.location.pathname,
        utm_source: attribution.utm_source || '',
        utm_medium: attribution.utm_medium || '',
        utm_campaign: attribution.utm_campaign || '',
        referrer: attribution.referrer || '',
      };

      submitPayload(payload, false);
    });
  }

  const inlineForm = document.getElementById('inlineEnquiryForm');
  const modalDialog = document.getElementById('enquiryDialog');
  const modalForm = document.getElementById('modalEnquiryForm');
  wireEnquiryForm(inlineForm);
  wireEnquiryForm(modalForm);

  // 8b. Newsletter Subscription Controller
  document.querySelectorAll('[data-newsletter-form]').forEach((nForm) => {
    const emailInput = nForm.querySelector('input[type="email"]');
    const statusBox = nForm.querySelector('[data-form-status]');
    const submitBtn = nForm.querySelector('[type="submit"]');

    nForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (!emailInput) return;
      const email = emailInput.value.trim();
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
        if (statusBox) {
          statusBox.hidden = false;
          statusBox.className = 'form-status form-status--error';
          statusBox.textContent = 'Please enter a valid email address.';
        }
        return;
      }

      if (submitBtn) submitBtn.disabled = true;
      try {
        const res = await fetch(`${API}/newsletter`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            email,
            source_page: window.location.pathname,
            utm_source: attribution.utm_source || '',
            utm_medium: attribution.utm_medium || '',
            utm_campaign: attribution.utm_campaign || '',
            referrer: attribution.referrer || '',
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || data.subscribed !== true) {
          if (statusBox) {
            statusBox.hidden = false;
            statusBox.className = 'form-status form-status--error';
            statusBox.textContent = data.error || 'Could not subscribe right now. Please try again.';
          }
          return;
        }
        if (statusBox) {
          statusBox.hidden = false;
          statusBox.className = 'form-status form-status--success';
          statusBox.textContent = data.already_subscribed
            ? `You are already subscribed (${data.email}). Thank you for reading with Ibhan Interiors.`
            : `Subscribed (${data.email}). Expect seasonal home planning notes from Ibhan Interiors.`;
        }
        nForm.reset();
      } catch (_) {
        if (statusBox) {
          statusBox.hidden = false;
          statusBox.className = 'form-status form-status--error';
          statusBox.textContent = 'Network error while subscribing. Please try again.';
        }
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  });

  // Wire all enquiry CTAs (open modal or preselect inline form + track cta_click)
  document.querySelectorAll('[data-open-enquiry]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      const aud = 'Homeowner';
      const ctaSource = btn.dataset.ctaSource || 'discuss_my_home';
      trackEvent('cta_click', { audience_tag: aud, cta_source: ctaSource });

      if (inlineForm && inlineForm._setAudience) {
        inlineForm._setAudience(aud, ctaSource);
      }

      if (modalDialog && modalForm && !btn.hasAttribute('data-inline-only')) {
        e.preventDefault();
        if (modalForm._setAudience) modalForm._setAudience(aud, ctaSource);
        const titleEl = modalDialog.querySelector('[data-dialog-title]');
        if (titleEl) {
          titleEl.textContent = 'Tell Us About Your Home';
        }
        if (typeof modalDialog.showModal === 'function') {
          modalDialog.showModal();
        }
      }
    });
  });

  if (modalDialog) {
    modalDialog.querySelectorAll('[data-close-dialog]').forEach((btn) => {
      btn.addEventListener('click', () => modalDialog.close());
    });
    modalDialog.addEventListener('click', (e) => {
      if (e.target === modalDialog) modalDialog.close();
    });
  }

  // 9. Deterministic Studio AI Chat Agent (grounded, zero external API dependency)
  const CHAT_KB = [
    {
      intent: 'timeline',
      keywords: ['time', 'timeline', 'week', 'weeks', 'duration', 'long', 'schedule', 'phase', 'phases', 'move-in', 'handover', 'days', 'month'],
      answer: 'Scope-based indicative timelines:\n• Design & Itemized BOQ: 2–4 weeks\n• Execution after BOQ sign-off: 2–3 wks (false ceiling & lighting), 4–5 wks (wardrobes), 4–6 wks (modular kitchen), 3–6 wks (living/balcony/pooja), 6–10 wks (phased renovation), or 10–12 wks for a full 2/3-BHK fit-out (12–16 weeks total).\nDisclaimer: Timelines are subjective and vary with project scope, material availability, society permissions, and site readiness.',
      actions: [
        { type: 'link', label: 'How We Work', href: '/about.html#process' },
        { type: 'enquiry', label: 'Request Free Consultation', cta: 'chat_timeline_consult' },
      ],
    },
    {
      intent: 'pricing_boq',
      keywords: ['cost', 'price', 'pricing', 'budget', 'boq', 'hidden', 'surprise', 'quote', 'rate', 'lakh', 'lakhs', 'estimate', '2bhk', '3bhk', '2-bhk', '3-bhk', 'expensive', 'cheap'],
      answer: 'Every home is priced from your floor plan and written room-by-room Bill of Quantities (BOQ), listing board grades, hardware, inclusions, and exclusions before work starts.\nIllustrative Kolkata market ballparks: ~₹3.2L–₹5.5L+ for modular kitchens, ~₹2.4L–₹4.5L+ for bedroom wardrobes, ~₹8.5L–₹14L+ for 2-BHK essentials, and ~₹12.5L–₹25L+ for full 3-BHK interiors.\nDisclaimer: All figures are non-binding, subjective, and change with room scope, material choices, and flat condition.',
      actions: [
        { type: 'link', label: 'Read 3-BHK Cost Guide', href: '/blog.html?post=3bhk-interior-cost-guide' },
        { type: 'enquiry', label: 'Request Free Consultation', cta: 'chat_boq_consult' },
      ],
    },
    {
      intent: 'blueprint_vs_turnkey',
      keywords: ['blueprint', 'drawing', 'drawings', 'design only', '3d', 'turnkey', 'end-to-end', 'execution', 'contractor', 'track'],
      answer: 'We offer two engagement options:\n1. Design-Only Drawings & BOQ (indicative 2–4 weeks): Layouts, 3D views, working drawings, and an itemized BOQ for your own contractor.\n2. Full Design & Build (indicative 12–16 weeks total, scope-dependent): Design, supply, factory joinery, and site coordination through handover.',
      actions: [
        { type: 'link', label: 'Full-Home Interiors', href: '/services/full-home-interiors.html' },
        { type: 'enquiry', label: 'Discuss Scope', cta: 'chat_track_consult' },
      ],
    },
    {
      intent: 'team_founder',
      keywords: ['who', 'founder', 'owner', 'lead', 'manager', 'designer', 'dipuraj', 'thapa', 'team', 'supervise', 'accountable', 'person'],
      answer: 'Ibhan Interiors is led by Dipuraj Thapa (Founder & Lead Project / Program Manager), providing single-point oversight across floor-plan review, itemized BOQ preparation, vendor and site coordination, and final handover checks.',
      actions: [
        { type: 'link', label: 'About Ibhan Interiors', href: '/about.html' },
        { type: 'enquiry', label: 'Request Free Consultation', cta: 'chat_founder_consult' },
      ],
    },
    {
      intent: 'materials_monsoon',
      keywords: ['material', 'materials', 'ply', 'plywood', 'bwp', 'hdhmr', 'particle', 'moisture', 'monsoon', 'humid', 'humidity', 'waterproof', 'hettich', 'blum', 'quartz', 'edge', 'pur', 'termite'],
      answer: 'For humid kitchens and wet zones, we specify IS:710 BWP marine plywood around sink and vanity carcasses with machine-sealed edge-banding, soft-close Hettich or Blum hardware, and quartz or granite worktops, alongside practical sealing and plumbing-access planning.',
      actions: [
        { type: 'link', label: 'Kitchen Materials Guide', href: '/blog.html?post=bwp-plywood-modular-kitchen' },
        { type: 'link', label: 'Modular Kitchens', href: '/services/modular-kitchens.html' },
      ],
    },
    {
      intent: 'services_scope',
      keywords: ['service', 'services', 'kitchen', 'wardrobe', 'wardrobes', 'ceiling', 'lighting', 'renovation', 'bathroom', 'balcony', 'pooja', 'single room', 'room'],
      answer: 'You can enquire for a whole 2-BHK / 3-BHK flat or work on one or two rooms: Modular Kitchens, Custom Wardrobes & Storage, False Ceiling & Lighting, Home & Bathroom Renovation, or Living, Balcony & Pooja Units.',
      actions: [
        { type: 'link', label: 'Explore Services', href: '/services.html' },
        { type: 'enquiry', label: 'Discuss Your Room', cta: 'chat_services_consult' },
      ],
    },
    {
      intent: 'areas_location',
      keywords: ['where', 'location', 'area', 'areas', 'serve', 'kolkata', 'south', 'behala', 'joka', 'tollygunge', 'lake gardens', 'amtala', 'thakurpukur', 'garia', 'sonarpur', 'parnasree', 'bansdroni', 'naktala', 'kudghat', 'pailan', 'address', 'studio', 'visit', 'villa', 'house'],
      answer: 'Our studio base is at Studio 3B, Lake Gardens, Kolkata 700045 (visits by appointment). We primarily serve 2 & 3 BHK flats across South Kolkata: Behala, Parnasree, Sakher Bazar, Thakurpukur, Joka, Pailan, Amtala, Tollygunge, Lake Gardens, Kudghat, Bansdroni, Naktala, Garia, and Sonarpur. For independent houses or other localities, share your floor plan for a fit check.',
      actions: [
        { type: 'enquiry', label: 'Check Locality Fit', cta: 'chat_site_visit' },
        { type: 'whatsapp', label: 'WhatsApp Studio', cta: 'chat_location_wa' },
      ],
    },
    {
      intent: 'concept_visuals',
      keywords: ['real', 'actual', 'completed', 'concept', 'walkthrough', 'render', 'visual', 'visuals', 'photo', 'photos'],
      answer: 'The 3-BHK walkthrough and room visuals on this site are an independent design concept study for Joka, South Kolkata. They illustrate proposed layouts and material choices rather than a completed client site or official developer project.',
      actions: [
        { type: 'link', label: 'View Joka 3-BHK Concept', href: '/portfolio/godrej-se7en-joka-3bhk.html' },
      ],
    },
    {
      intent: 'warranty_handover',
      keywords: ['warranty', 'snag', 'quality', 'check', 'checklist', 'after', 'support'],
      answer: 'Before handover, we run a room-by-room check of doors, drawers, electrical points, and plumbing clearances, and share applicable hardware/material warranty documents as agreed in your written quote.',
      actions: [
        { type: 'link', label: 'Flat Handover Checklist', href: '/blog.html?post=apartment-handover-checklist' },
      ],
    },
    {
      intent: 'consultation_booking',
      keywords: ['book', 'consult', 'consultation', 'call', 'callback', 'contact', 'appointment', 'enquiry', 'whatsapp', 'phone', 'email', 'number', 'talk'],
      answer: 'Use our consultation form to share your locality, brief, and optional preferred date/slot (confirmed by callback), or reach us on WhatsApp (+91 96119 87667) or ibhaninteriors@gmail.com.',
      actions: [
        { type: 'enquiry', label: 'Request Free Consultation', cta: 'chat_book_consult' },
        { type: 'whatsapp', label: 'Message on WhatsApp', cta: 'chat_book_wa' },
      ],
    },
    {
      intent: 'greeting',
      keywords: ['hi', 'hello', 'hey', 'namaste', 'help', 'start'],
      answer: 'Hello! I am the Ibhan Interiors Studio Assistant. Ask me about South Kolkata areas served, scope-based timelines, illustrative 3-BHK cost factors, kitchen materials, or requesting a free consultation.',
      actions: [
        { type: 'enquiry', label: 'Request Free Consultation', cta: 'chat_greet_consult' },
      ],
    },
  ];

  const CHAT_DEFAULT_CHIPS = [
    'Scope-based timelines?',
    'What affects 3-BHK cost?',
    'Kitchen cabinet materials?',
    'South Kolkata areas served?',
    'Design-only vs full fit-out?',
  ];

  function answerStudioQuery(rawText) {
    const clean = String(rawText || '').trim().toLowerCase();
    if (!clean) {
      return {
        intent: 'greeting',
        answer: CHAT_KB.find((x) => x.intent === 'greeting').answer,
        actions: [],
        suggestions: CHAT_DEFAULT_CHIPS,
      };
    }
    const tokens = clean.replace(/[^a-z0-9\s-]/g, ' ').split(/\s+/).filter(Boolean);
    let best = null;
    let bestScore = 0;

    for (const item of CHAT_KB) {
      let score = 0;
      for (const kw of item.keywords) {
        if (kw.includes(' ')) {
          if (clean.includes(kw)) score += 3;
        } else if (tokens.includes(kw)) {
          score += 2;
        } else if (clean.includes(kw) && kw.length >= 4) {
          score += 1;
        }
      }
      if (score > bestScore) {
        bestScore = score;
        best = item;
      }
    }

    if (!best || bestScore === 0) {
      return {
        intent: 'fallback',
        answer: 'I can help with South Kolkata service areas, scope-based timelines, illustrative BOQ cost factors, kitchen cabinet materials, single-room vs. full-home options, and consultation requests.',
        actions: [
          { type: 'enquiry', label: 'Request Free Consultation', cta: 'chat_fallback_consult' },
          { type: 'whatsapp', label: 'WhatsApp Studio', cta: 'chat_fallback_wa' },
        ],
        suggestions: CHAT_DEFAULT_CHIPS,
      };
    }

    return {
      intent: best.intent,
      answer: best.answer,
      actions: best.actions || [],
      suggestions: CHAT_DEFAULT_CHIPS.slice(0, 3),
    };
  }

  const chatLauncher = document.getElementById('ibhanChatLauncher');
  const chatPanel = document.getElementById('ibhanChatPanel');
  const chatClose = document.getElementById('ibhanChatClose');
  const chatMessages = document.getElementById('ibhanChatMessages');
  const chatChips = document.getElementById('ibhanChatChips');
  const chatForm = document.getElementById('ibhanChatForm');
  const chatInput = document.getElementById('ibhanChatInput');

  if (chatLauncher && chatPanel && chatMessages && chatForm && chatInput) {
    let chatInitialized = false;

    const appendChatMsg = (role, text, actions = []) => {
      const bubble = document.createElement('div');
      bubble.className = `chat-msg chat-msg--${role}`;
      const p = document.createElement('p');
      p.textContent = text;
      p.style.whiteSpace = 'pre-line';
      bubble.appendChild(p);

      if (actions.length) {
        const actRow = document.createElement('div');
        actRow.className = 'chat-msg__actions';
        actions.forEach((act) => {
          if (act.type === 'enquiry') {
            const b = document.createElement('button');
            b.type = 'button';
            b.className = 'btn btn--accent btn--card';
            b.textContent = act.label;
            b.addEventListener('click', () => {
              toggleChat(false);
              if (modalDialog && typeof modalDialog.showModal === 'function') {
                if (modalForm && modalForm._setAudience) modalForm._setAudience('Homeowner', act.cta || 'chat_agent');
                modalDialog.showModal();
              }
            });
            actRow.appendChild(b);
          } else if (act.type === 'whatsapp') {
            const a = document.createElement('a');
            a.className = 'btn btn--outline btn--card';
            a.href = buildWhatsAppUrl('Homeowner');
            a.target = '_blank';
            a.rel = 'noopener noreferrer';
            a.textContent = act.label;
            a.addEventListener('click', () => trackEvent('whatsapp_click', { audience_tag: 'Homeowner', cta_source: act.cta || 'chat_whatsapp' }));
            actRow.appendChild(a);
          } else if (act.type === 'link') {
            const a = document.createElement('a');
            a.className = 'btn btn--outline btn--card';
            a.href = act.href;
            a.textContent = act.label;
            actRow.appendChild(a);
          }
        });
        bubble.appendChild(actRow);
      }

      chatMessages.appendChild(bubble);
      chatMessages.scrollTop = chatMessages.scrollHeight;
    };

    const renderChips = (items) => {
      if (!chatChips) return;
      chatChips.innerHTML = '';
      items.forEach((label) => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'chat-chip';
        chip.textContent = label;
        chip.addEventListener('click', () => handleUserQuery(label));
        chatChips.appendChild(chip);
      });
    };

    const handleUserQuery = (q) => {
      const text = String(q || '').trim();
      if (!text) return;
      appendChatMsg('user', text);
      const reply = answerStudioQuery(text);
      appendChatMsg('bot', reply.answer, reply.actions);
      renderChips(reply.suggestions || CHAT_DEFAULT_CHIPS);
      trackEvent('chat_agent_query', { audience_tag: 'Homeowner', cta_source: 'studio_chat_agent', meta: { intent: reply.intent } });
    };

    const toggleChat = (open) => {
      const next = typeof open === 'boolean' ? open : chatPanel.hidden;
      chatPanel.hidden = !next;
      chatLauncher.setAttribute('aria-expanded', String(next));
      if (next) {
        if (!chatInitialized) {
          chatInitialized = true;
          const intro = answerStudioQuery('hello');
          appendChatMsg('bot', intro.answer, intro.actions);
          renderChips(CHAT_DEFAULT_CHIPS);
          trackEvent('chat_agent_open', { audience_tag: 'Homeowner', cta_source: 'studio_chat_launcher' });
        }
        chatInput.focus();
      }
    };

    chatLauncher.addEventListener('click', () => toggleChat());
    if (chatClose) chatClose.addEventListener('click', () => { toggleChat(false); chatLauncher.focus(); });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !chatPanel.hidden) {
        toggleChat(false);
        chatLauncher.focus();
      }
    });
    chatForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const val = chatInput.value.trim();
      if (!val) return;
      chatInput.value = '';
      handleUserQuery(val);
    });
  }

  // Expose helper for page-specific scripts
  window.IbhanApp = {
    API,
    trackEvent,
    attribution,
    initIcons,
    answerStudioQuery,
    async fetchContent() {
      try {
        const res = await fetch(`${API}/content`, { cache: 'no-store' });
        if (res.ok) return await res.json();
      } catch (_) {}
      const fallback = await fetch('/data/content.json', { cache: 'no-store' });
      return await fallback.json();
    },
  };
})();
