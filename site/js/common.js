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
    <a class="brand" href="/index.html#top">
      <img class="brand__logo" src="/assets/brand/header-logo-light-bg.svg" alt="Ibhan Interiors" />
    </a>
    <nav class="nav-capsule" aria-label="Primary navigation">
      <a class="nav-capsule__link${cls(isHome)}" href="/index.html#top">Home</a>
      <a class="nav-capsule__link${cls(isServices)}" href="/services.html">Services</a>
      <a class="nav-capsule__link${cls(isPortfolio)}" href="/portfolio/godrej-se7en-joka-3bhk.html">Portfolio</a>
      <a class="nav-capsule__link nav-capsule__link--desktop${cls(isBlog)}" href="/blog.html">Blog</a>
      <a class="nav-capsule__link nav-capsule__link--desktop" href="/index.html#contact">Contact</a>
      <a class="nav-capsule__link nav-capsule__link--desktop${cls(isAbout)}" href="/about.html">About</a>
    </nav>
    <div class="topbar__actions">
      <button type="button" class="menu-trigger" id="menuTrigger" aria-expanded="false" aria-controls="mobileDrawer">
        <i data-lucide="menu" class="icon icon--16"></i>
        <span>Menu</span>
      </button>
      <span class="topbar__divider" aria-hidden="true"></span>
      <button type="button" class="btn btn--contact" data-open-enquiry="Homeowner" data-cta-source="header_discuss_my_home">
        <span>Discuss My Home</span>
        <span class="btn__badge" aria-hidden="true"><i data-lucide="arrow-up-right" class="icon icon--16"></i></span>
      </button>
    </div>
    <span class="topbar__progress" aria-hidden="true"></span>
  </header>
  <div class="mobile-drawer" id="mobileDrawer" aria-label="Mobile navigation">
    <nav class="mobile-drawer__nav">
      <a class="mobile-drawer__link${cls(isHome)}" href="/index.html#top"><span>Home</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link${cls(isServices)}" href="/services.html"><span>Services &amp; Galleries</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link${cls(isPortfolio)}" href="/portfolio/godrej-se7en-joka-3bhk.html"><span>Portfolio: 3-BHK Concept</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link${cls(isBlog)}" href="/blog.html"><span>Blog &amp; Cost Guide</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link${cls(isAbout)}" href="/about.html"><span>About &amp; 4-Phase Process</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
      <a class="mobile-drawer__link" href="/index.html#contact"><span>Free Consultation</span><i data-lucide="chevron-right" class="icon icon--16"></i></a>
    </nav>
    <div class="mobile-drawer__ctas">
      <button type="button" class="btn btn--primary" data-open-enquiry="Homeowner" data-cta-source="drawer_discuss_my_home">
        <i data-lucide="home" class="icon icon--16"></i>
        <span>Book Free Consultation</span>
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
            <li><a href="/index.html#top">Home</a></li>
            <li><a href="/services.html">Services &amp; Galleries</a></li>
            <li><a href="/portfolio/godrej-se7en-joka-3bhk.html">Portfolio</a></li>
            <li><a href="/blog.html">Blog</a></li>
            <li><a href="/about.html">About &amp; Process</a></li>
            <li><a href="/cms.html">Blog CMS Studio</a></li>
          </ul>
        </div>
        <div>
          <p class="footer-title">Contact &amp; Studio</p>
          <ul class="footer-links">
            <li><a data-studio-phone href="tel:+919611987667">+91 96119 87667</a></li>
            <li><a data-studio-email href="mailto:ibhaninteriors@gmail.com">ibhaninteriors@gmail.com</a></li>
            <li><span data-studio-address style="color: var(--ib-platinum); font-size:0.875rem;">Studio 3B, Lake Gardens, Kolkata 700045</span></li>
            <li><a href="/crm.html">Studio CRM &amp; Analytics</a></li>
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
        <div class="field"><label for="${idPrefix}Location">Apartment / Neighbourhood *</label><input id="${idPrefix}Location" name="project_location" type="text" required placeholder="e.g., Behala, Joka, Amtala, Tollygunge" /></div>
        <div class="field"><label for="${idPrefix}Brief">Tell Us About Your Home *</label><textarea id="${idPrefix}Brief" name="brief" required placeholder="Flat size (2-BHK / 3-BHK), handover date, and what rooms matter most to your family..."></textarea></div>
        <div class="form-row-2">
          <div class="field">
            <label for="${idPrefix}Budget">Budget <span class="field__opt">(Optional)</span></label>
            <select id="${idPrefix}Budget" name="budget_range">
              <option value="">Discuss on call</option>
              <option value="Under ₹10L">Under ₹10 Lakhs</option>
              <option value="₹10L – ₹18L">₹10L – ₹18 Lakhs</option>
              <option value="₹18L – ₹28L">₹18L – ₹28 Lakhs</option>
              <option value="₹28L+">₹28 Lakhs+</option>
            </select>
          </div>
          <div class="field"><label for="${idPrefix}Start">Target Move-In <span class="field__opt">(Optional)</span></label><input id="${idPrefix}Start" name="target_start_date" type="month" /></div>
        </div>
        <p class="form-privacy">Zero third-party sharing · Protected under our <a href="/privacy.html">Privacy Policy</a>.</p>
        <div class="form-status" data-form-status role="status" aria-live="polite" hidden></div>
        <div class="form-actions">
          <button type="submit" class="btn btn--accent btn--card"><i data-lucide="send" class="icon icon--16"></i><span>Book Consult</span></button>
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
          <p class="eyebrow">Ibhan Interiors · 24-Hour Personal Callback</p>
          <h2 id="dialogTitle" data-dialog-title style="font-size: 1.5rem;">Tell Us About Your Home</h2>
        </div>
        <button type="button" class="dialog-close" data-close-dialog aria-label="Close enquiry modal">
          <i data-lucide="x" class="icon icon--16"></i>
          <span>Close</span>
        </button>
      </div>
      ${renderEnquiryFormHtml('modalEnquiryForm', 'modal', 'modal_enquiry_form', 'modal_whatsapp_secondary')}
    </div>
  </dialog>`;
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

    function showSuccess(data, payload) {
      if (!statusBox) return;
      statusBox.hidden = false;
      statusBox.className = 'form-status form-status--success';
      statusBox.innerHTML = '';
      const title = document.createElement('strong');
      title.textContent = `Enquiry saved (#${data.lead_id}) · ${payload.audience_tag}`;
      const body = document.createElement('p');
      body.textContent = `Thank you, ${payload.name}. Ibhan Interiors has received your enquiry notification and will follow up regarding ${payload.project_location}.`;
      statusBox.appendChild(title);
      statusBox.appendChild(body);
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
          submitBtn.textContent = submitBtn.dataset.origLabel || 'Submit Enquiry';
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

  // Expose helper for page-specific scripts
  window.IbhanApp = {
    API,
    trackEvent,
    attribution,
    initIcons,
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
