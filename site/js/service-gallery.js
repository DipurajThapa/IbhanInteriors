/* ==========================================================================
   Ibhan Interiors · Service Gallery Hydration & Accessible Photo Lightbox
   ========================================================================== */
(() => {
  'use strict';

  const galleryRoot = document.getElementById('serviceGallery');
  if (!galleryRoot) return;

  const slug = galleryRoot.dataset.serviceSlug;
  const lightbox = document.getElementById('galleryLightbox');
  const lbImg = document.getElementById('lbImg');
  const lbCount = document.getElementById('lbCount');
  const lbTitle = document.getElementById('lbTitle');
  const lbClimate = document.getElementById('lbClimate');
  const lbPrev = document.getElementById('lbPrev');
  const lbNext = document.getElementById('lbNext');
  const lbDiscuss = document.getElementById('lbDiscuss');
  const lbClose = document.getElementById('lbClose');

  let activeItems = [];
  let activeServiceTitle = '';
  let currentIndex = 0;

  function showSlide(idx) {
    if (!activeItems.length || !lightbox) return;
    currentIndex = (idx + activeItems.length) % activeItems.length;
    const item = activeItems[currentIndex];
    if (lbImg) {
      lbImg.src = item.src;
      lbImg.alt = `${item.title} - ${activeServiceTitle}`;
    }
    if (lbCount) {
      lbCount.textContent = `${String(currentIndex + 1).padStart(2, '0')} / ${String(activeItems.length).padStart(2, '0')} · ${activeServiceTitle}`;
    }
    if (lbTitle) lbTitle.textContent = item.title;
    if (lbClimate) lbClimate.textContent = item.climate;
    if (lbDiscuss) {
      lbDiscuss.dataset.ctaSource = `gallery_${slug}_${String(currentIndex + 1).padStart(2, '0')}`;
      lbDiscuss.dataset.conceptTitle = `${activeServiceTitle}: ${item.title}`;
    }
  }

  function openLightbox(idx) {
    if (!lightbox || typeof lightbox.showModal !== 'function') return;
    showSlide(idx);
    lightbox.showModal();
  }

  if (lbPrev) lbPrev.addEventListener('click', () => showSlide(currentIndex - 1));
  if (lbNext) lbNext.addEventListener('click', () => showSlide(currentIndex + 1));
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

  fetch('/data/services.json', { cache: 'no-store' })
    .then((r) => r.json())
    .then((data) => {
      const svc = (data.services || []).find((s) => s.slug === slug);
      if (!svc) return;
      activeServiceTitle = svc.title;
      activeItems = svc.gallery || [];

      const countBadge = document.getElementById('galleryCountLabel');
      if (countBadge) {
        countBadge.textContent = `${activeItems.length} Climate-Ready Concept${activeItems.length === 1 ? '' : 's'}`;
      }

      galleryRoot.innerHTML = activeItems
        .map(
          (item, i) => `
          <article class="gallery-card">
            <button type="button" class="gallery-card__trigger" data-gallery-open="${i}" aria-label="Inspect concept ${i + 1}: ${item.title}">
              <div class="gallery-card__media">
                <img class="gallery-card__img" src="${item.src}" decoding="async" alt="${item.title} · ${activeServiceTitle}" />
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
