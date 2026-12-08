/* ==========================================================================
   Ibhan Interiors · Full-Window Architectural Gallery Showcase & Lightbox
   ========================================================================== */
(() => {
  'use strict';

  const galleryRoot = document.getElementById('serviceGallery');
  if (!galleryRoot) return;

  const slug = galleryRoot.dataset.serviceSlug;
  const lightbox = document.getElementById('galleryLightbox');

  let activeItems = [];
  let activeServiceTitle = '';
  let currentIndex = 0;

  // Upgrade the dialog into a full-window split architectural showcase
  if (lightbox) {
    lightbox.innerHTML = `
      <div class="lightbox-inner">
        <div class="lightbox-media">
          <div class="lightbox-media__ambient" id="lbAmbient" aria-hidden="true"></div>
          <button type="button" class="lightbox-nav-btn lightbox-nav-btn--prev" id="lbPrevStage" aria-label="Previous concept">
            <i data-lucide="chevron-left" class="icon icon--20"></i>
          </button>
          <img id="lbImg" src="" alt="" decoding="async" />
          <button type="button" class="lightbox-nav-btn lightbox-nav-btn--next" id="lbNextStage" aria-label="Next concept">
            <i data-lucide="chevron-right" class="icon icon--20"></i>
          </button>
        </div>
        <aside class="lightbox-sidebar">
          <div class="lightbox-sidebar__top">
            <span class="lightbox-counter-pill" id="lbCount">01 / 01</span>
            <button type="button" class="lightbox-close-top" id="lbClose" aria-label="Close gallery viewer" title="Close (Esc)">
              <i data-lucide="x" class="icon icon--18"></i>
            </button>
          </div>
          <div class="lightbox-sidebar__body">
            <div>
              <p class="lightbox-service-kicker" id="lbServiceKicker"></p>
              <h3 class="lightbox-title" id="lbTitle"></h3>
            </div>
            <p class="lightbox-copy" id="lbClimate"></p>
            <div class="lightbox-note-box">
              Independent design concept · Dimensions, finishes, and itemized BOQ are tailored to your actual flat floor plan.
            </div>
            <div>
              <p class="lightbox-thumbs-head">All Concepts in This Service</p>
              <div class="lightbox-thumbs" id="lbThumbs"></div>
            </div>
          </div>
          <div class="lightbox-sidebar__foot">
            <button type="button" class="btn btn--accent btn--card" id="lbDiscuss" data-open-enquiry="Homeowner">
              <i data-lucide="calendar-check" class="icon icon--16"></i>
              <span>Discuss This Concept</span>
            </button>
            <div class="lightbox-step-row">
              <button type="button" class="btn btn--outline btn--card" id="lbPrev">
                <i data-lucide="arrow-left" class="icon icon--16"></i>
                <span>Previous</span>
              </button>
              <button type="button" class="btn btn--outline btn--card" id="lbNext">
                <span>Next</span>
                <i data-lucide="arrow-right" class="icon icon--16"></i>
              </button>
            </div>
          </div>
        </aside>
      </div>
    `;
  }

  const lbImg = document.getElementById('lbImg');
  const lbAmbient = document.getElementById('lbAmbient');
  const lbCount = document.getElementById('lbCount');
  const lbServiceKicker = document.getElementById('lbServiceKicker');
  const lbTitle = document.getElementById('lbTitle');
  const lbClimate = document.getElementById('lbClimate');
  const lbThumbs = document.getElementById('lbThumbs');
  const lbPrev = document.getElementById('lbPrev');
  const lbNext = document.getElementById('lbNext');
  const lbPrevStage = document.getElementById('lbPrevStage');
  const lbNextStage = document.getElementById('lbNextStage');
  const lbDiscuss = document.getElementById('lbDiscuss');
  const lbClose = document.getElementById('lbClose');

  function renderThumbs() {
    if (!lbThumbs) return;
    lbThumbs.innerHTML = activeItems
      .map(
        (it, idx) => `
        <button type="button" class="lightbox-thumb${idx === currentIndex ? ' is-active' : ''}" data-lb-thumb="${idx}" aria-label="View concept ${idx + 1}: ${it.title}">
          <img src="${it.src}" alt="${it.title}" loading="lazy" decoding="async" />
        </button>
      `
      )
      .join('');
    lbThumbs.querySelectorAll('[data-lb-thumb]').forEach((btn) => {
      btn.addEventListener('click', () => {
        showSlide(parseInt(btn.dataset.lbThumb, 10) || 0);
      });
    });
  }

  function showSlide(idx) {
    if (!activeItems.length || !lightbox) return;
    currentIndex = (idx + activeItems.length) % activeItems.length;
    const item = activeItems[currentIndex];
    if (lbImg) {
      lbImg.src = item.src;
      lbImg.alt = `${item.title} - ${activeServiceTitle}`;
    }
    if (lbAmbient) {
      lbAmbient.style.backgroundImage = `url("${item.src}")`;
    }
    if (lbCount) {
      lbCount.textContent = `Concept ${String(currentIndex + 1).padStart(2, '0')} of ${String(activeItems.length).padStart(2, '0')}`;
    }
    if (lbServiceKicker) {
      lbServiceKicker.textContent = activeServiceTitle;
    }
    if (lbTitle) lbTitle.textContent = item.title;
    if (lbClimate) lbClimate.textContent = item.climate;
    if (lbDiscuss) {
      lbDiscuss.dataset.ctaSource = `gallery_${slug}_${String(currentIndex + 1).padStart(2, '0')}`;
      lbDiscuss.dataset.conceptTitle = `${activeServiceTitle}: ${item.title}`;
    }
    if (lbThumbs) {
      lbThumbs.querySelectorAll('[data-lb-thumb]').forEach((btn, bIdx) => {
        btn.classList.toggle('is-active', bIdx === currentIndex);
      });
    }
  }

  function openLightbox(idx) {
    if (!lightbox || typeof lightbox.showModal !== 'function') return;
    showSlide(idx);
    if (window.IbhanApp) window.IbhanApp.initIcons();
    lightbox.showModal();
  }

  [lbPrev, lbPrevStage].forEach((b) => {
    if (b) b.addEventListener('click', () => showSlide(currentIndex - 1));
  });
  [lbNext, lbNextStage].forEach((b) => {
    if (b) b.addEventListener('click', () => showSlide(currentIndex + 1));
  });
  if (lbClose && lightbox) lbClose.addEventListener('click', () => lightbox.close());

  if (lightbox) {
    lightbox.addEventListener('click', (e) => {
      if (e.target === lightbox) lightbox.close();
    });
    lightbox.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowLeft') showSlide(currentIndex - 1);
      else if (e.key === 'ArrowRight') showSlide(currentIndex + 1);
    });
  }

  if (lbDiscuss) {
    lbDiscuss.addEventListener('click', () => {
      if (lightbox && lightbox.open) lightbox.close();
      const briefField = document.getElementById('modalBrief');
      const title = lbDiscuss.dataset.conceptTitle || activeServiceTitle;
      if (briefField && !briefField.value.trim()) {
        briefField.value = `Interested in "${title}" for our home.`;
      }
    });
  }

  function loadServicesJson() {
    return fetch('/api/services', { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error('api_fallback'))))
      .catch(() => fetch('/data/services.json', { cache: 'no-store' }).then((r) => r.json()));
  }

  loadServicesJson()
    .then((data) => {
      const svc = (data.services || []).find((s) => s.slug === slug);
      if (!svc) return;
      activeServiceTitle = svc.title;
      activeItems = svc.gallery || [];

      const countBadge = document.getElementById('galleryCountLabel');
      if (countBadge) {
        countBadge.textContent = `${activeItems.length} Independent Design Concept${activeItems.length === 1 ? '' : 's'}`;
      }

      renderThumbs();

      galleryRoot.innerHTML = activeItems
        .map(
          (item, i) => `
          <article class="gallery-card">
            <button type="button" class="gallery-card__trigger" data-gallery-open="${i}" aria-label="Inspect concept ${i + 1}: ${item.title}">
              <div class="gallery-card__media">
                <img class="gallery-card__img" src="${item.src}" loading="lazy" decoding="async" alt="${item.title} · ${activeServiceTitle}" />
                <span class="gallery-card__num">${String(i + 1).padStart(2, '0')}</span>
              </div>
              <div class="gallery-card__body">
                <h3 class="gallery-card__title">${item.title}</h3>
                <p class="gallery-card__copy">${item.climate}</p>
              </div>
            </button>
          </article>
        `
        )
        .join('');

      galleryRoot.querySelectorAll('[data-gallery-open]').forEach((btn) => {
        btn.addEventListener('click', () => {
          openLightbox(parseInt(btn.dataset.galleryOpen, 10) || 0);
        });
      });

      if (window.IbhanApp) window.IbhanApp.initIcons();
    })
    .catch(() => {
      galleryRoot.innerHTML = '<p style="color: var(--ink-muted);">Gallery concepts are loading. Please refresh to view.</p>';
    });
})();
