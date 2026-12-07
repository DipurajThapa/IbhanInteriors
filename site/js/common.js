/* ==========================================================================
   Ibhan Interiors · Shared UI, Navigation, Attribution, Lead Form & Content
   ========================================================================== */
(() => {
  'use strict';

  const CFG = window.IBHAN_CONFIG || {};
  const API = CFG.apiBase || '/api';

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
        referrer: document.referrer || saved.referrer || '',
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
