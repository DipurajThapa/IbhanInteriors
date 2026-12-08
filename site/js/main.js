/* ==========================================================================
   Ibhan Interiors · Homepage Act I Scroll-Scrubbed Canvas + 01/08 Counter
   + Still-Image Tour + Editable Index Hydration
   Pure native passive scrolling (zero scroll-jacking, zero overflow locks).
   ========================================================================== */
(() => {
  'use strict';

  const film = document.getElementById('film');
  const canvas = document.getElementById('filmCanvas');
  if (!film || !canvas) return;

  const CFG = window.FRAMES_CONFIG;
  const ctx = canvas.getContext('2d', { alpha: false });
  const IS_PORTRAIT_MOBILE = window.matchMedia('(max-width: 767px)').matches;
  const IS_COMPACT_DPR = window.matchMedia('(max-width: 768px)').matches;
  const REDUCED_MOTION = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const CONN = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
  const SLOW_CONN = Boolean(CONN && (CONN.saveData || /2g/.test(CONN.effectiveType || '')));

  const SET = CFG ? (IS_PORTRAIT_MOBILE ? CFG.mobile : CFG.desktop) : null;
  const TOTAL_FRAMES = SET ? SET.total : 0;
  const FRAME_PATH = SET ? SET.path : '';
  const VERSION_QS = CFG && CFG.version ? `?v=${encodeURIComponent(CFG.version)}` : '';
  const DPR_CAP = IS_COMPACT_DPR ? 1.5 : 2;
  const CONCURRENCY = IS_COMPACT_DPR ? 2 : 4;

  const CHAPTERS = [
    { name: 'Living & Balcony', start: 0.0 },
    { name: 'Balcony & Kitchen', start: 0.25 },
    { name: 'Master & 2nd Bed', start: 0.50 },
    { name: 'Study & Bathroom', start: 0.75 },
  ];
  const STOPS = [...CHAPTERS.map((c) => c.start), 1];
  const SEAMS = SET && Array.isArray(SET.seams) && SET.seams.length === CHAPTERS.length
    ? [...SET.seams, TOTAL_FRAMES - 1]
    : null;

  const calloutsWrap = document.querySelector('.callouts');
  const callouts = Array.from(document.querySelectorAll('.callout[data-frame-start][data-frame-end]')).map((el, idx) => ({
    el,
    idx,
    frameStart: parseInt(el.dataset.frameStart, 10),
    frameEnd: parseInt(el.dataset.frameEnd, 10),
    visible: el.classList.contains('is-visible'),
  }));

  const stageIndexEl = document.getElementById('stageIndex');
  const stillToggleBtns = document.querySelectorAll('[data-toggle-still]');
  const skipTourBtn = document.querySelector('[data-skip-tour]');
  let stillMode = REDUCED_MOTION || SLOW_CONN || !CFG || TOTAL_FRAMES === 0;

  function applyStillMode(next) {
    stillMode = Boolean(next);
    film.classList.toggle('is-still-mode', stillMode);
    stillToggleBtns.forEach((btn) => {
      btn.setAttribute('aria-pressed', String(stillMode));
      const label = btn.querySelector('[data-still-label]');
      if (label) {
        label.textContent = btn.closest('#stillTour')
          ? (stillMode ? 'Resume Scroll Tour' : 'Stills')
          : (stillMode ? 'Tour' : 'Stills');
      }
    });
  }

  stillToggleBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      applyStillMode(!stillMode);
      if (window.IbhanApp) {
        window.IbhanApp.trackEvent('tour_still_toggle', { meta: { stillMode } });
      }
      if (!stillMode) {
        resizeCanvas();
        syncScroll();
      }
    });
  });

  if (skipTourBtn) {
    skipTourBtn.addEventListener('click', () => {
      if (window.IbhanApp) window.IbhanApp.trackEvent('tour_skip');
      const target = document.getElementById('promises') || document.getElementById('areas') || document.getElementById('contact');
      if (target) target.scrollIntoView({ behavior: REDUCED_MOTION ? 'auto' : 'smooth' });
    });
  }

  applyStillMode(stillMode);

  // Canvas Setup & 3-Stage Progressive Frame Preloader
  canvas.width = IS_PORTRAIT_MOBILE ? 720 : 1600;
  canvas.height = IS_PORTRAIT_MOBILE ? 1280 : 900;

  const images = new Array(TOTAL_FRAMES);
  const loaded = new Uint8Array(TOTAL_FRAMES);
  const requested = new Uint8Array(TOTAL_FRAMES);
  const pending = new Map();

  let cw = 0;
  let ch = 0;
  let targetFrame = 0;
  let drawnFrame = -1;
  let needsDraw = true;
  let forceRedraw = true;
  let drawRaf = 0;

  const frameUrl = (i) => `${FRAME_PATH}frame_${String(i + 1).padStart(4, '0')}.webp${VERSION_QS}`;

  function scheduleDraw() {
    if (!drawRaf) {
      drawRaf = requestAnimationFrame(() => {
        drawRaf = 0;
        draw();
      });
    }
  }

  function loadFrame(i, priority = 'auto') {
    if (i < 0 || i >= TOTAL_FRAMES) return Promise.resolve(false);
    if (loaded[i]) return Promise.resolve(true);
    if (pending.has(i)) return pending.get(i);
    requested[i] = 1;
    const p = new Promise((resolve) => {
      const img = new Image();
      img.decoding = 'async';
      if ('fetchPriority' in img) img.fetchPriority = priority;
      img.onload = () => {
        images[i] = img;
        loaded[i] = 1;
        pending.delete(i);
        if (drawnFrame < 0 || Math.abs(i - targetFrame) <= Math.abs(drawnFrame - targetFrame)) {
          needsDraw = true;
          scheduleDraw();
        }
        resolve(true);
      };
      img.onerror = () => {
        pending.delete(i);
        requested[i] = 0;
        resolve(false);
      };
      img.src = frameUrl(i);
    });
    pending.set(i, p);
    return p;
  }

  async function loadQueue(indices, priority) {
    let cursor = 0;
    const worker = async () => {
      while (cursor < indices.length) {
        const i = indices[cursor++];
        await loadFrame(i, priority);
      }
    };
    await Promise.all(Array.from({ length: Math.min(CONCURRENCY, indices.length) }, worker));
  }

  function nearestLoaded(i) {
    if (loaded[i]) return i;
    for (let d = 1; d < TOTAL_FRAMES; d++) {
      const a = i - d;
      const b = i + d;
      if (a >= 0 && loaded[a]) return a;
      if (b < TOTAL_FRAMES && loaded[b]) return b;
      if (a < 0 && b >= TOTAL_FRAMES) break;
    }
    return -1;
  }

  function resizeCanvas() {
    if (stillMode) return;
    const dpr = Math.min(window.devicePixelRatio || 1, DPR_CAP);
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    cw = Math.max(1, Math.round(rect.width * dpr));
    ch = Math.max(1, Math.round(rect.height * dpr));
    if (canvas.width !== cw || canvas.height !== ch) {
      canvas.width = cw;
      canvas.height = ch;
      ctx.imageSmoothingEnabled = true;
      ctx.imageSmoothingQuality = 'high';
      forceRedraw = true;
    }
    needsDraw = true;
    scheduleDraw();
  }

  function drawCover(img) {
    const iw = img.naturalWidth;
    const ih = img.naturalHeight;
    if (!iw || !ih || !cw || !ch) return;
    const scale = Math.max(cw / iw, ch / ih);
    const dw = iw * scale;
    const dh = ih * scale;
    const dx = (cw - dw) / 2;
    const dy = (ch - dh) / 2;
    ctx.drawImage(img, dx, dy, dw, dh);
  }

  function draw() {
    if (!needsDraw || stillMode || TOTAL_FRAMES === 0) return;
    const idx = nearestLoaded(targetFrame);
    if (idx < 0) return;
    if (!loaded[targetFrame] && !requested[targetFrame]) loadFrame(targetFrame, 'high');
    if (idx === drawnFrame && !forceRedraw) {
      needsDraw = false;
      return;
    }
    drawCover(images[idx]);
    drawnFrame = idx;
    forceRedraw = false;
    needsDraw = idx !== targetFrame;
  }

  function progressToFrame(p) {
    const clamped = Math.min(1, Math.max(0, p));
    if (!SEAMS) return clamped * Math.max(0, TOTAL_FRAMES - 1);
    for (let k = 0; k < CHAPTERS.length; k++) {
      if (clamped <= STOPS[k + 1]) {
        const local = (clamped - STOPS[k]) / Math.max(0.0001, STOPS[k + 1] - STOPS[k]);
        return SEAMS[k] + local * (SEAMS[k + 1] - SEAMS[k]);
      }
    }
    return Math.max(0, TOTAL_FRAMES - 1);
  }

  let scrollTicking = false;
  let lastStageIdx = -1;

  function syncScroll() {
    scrollTicking = false;
    if (stillMode || TOTAL_FRAMES === 0) return;

    const rect = film.getBoundingClientRect();
    const scrollable = Math.max(1, film.offsetHeight - window.innerHeight);
    const p = Math.min(1, Math.max(0, -rect.top / scrollable));

    const f = Math.round(progressToFrame(p));
    if (f !== targetFrame) {
      targetFrame = f;
      needsDraw = true;
      draw();
    }

    const refTotal = (CFG && CFG.desktop && (CFG.desktop.referenceTotal || CFG.desktop.total)) || 452;
    const refMaxFrame = Math.max(1, refTotal - 1);
    const eqFrame = TOTAL_FRAMES > 1 ? Math.round((f / (TOTAL_FRAMES - 1)) * refMaxFrame) : 0;
    let activeIdx = -1;
    for (const c of callouts) {
      const show = eqFrame >= c.frameStart && eqFrame <= c.frameEnd;
      if (show) activeIdx = c.idx;
      if (show !== c.visible) {
        c.visible = show;
        c.el.classList.toggle('is-visible', show);
      }
    }
    if (calloutsWrap) {
      calloutsWrap.classList.toggle('is-transitioning', activeIdx === -1);
    }
    film.dataset.activeCallout = String(activeIdx);
    film.dataset.eqFrame = String(eqFrame);
    if (stageIndexEl && activeIdx >= 0 && activeIdx !== lastStageIdx) {
      lastStageIdx = activeIdx;
      stageIndexEl.textContent = `${String(activeIdx + 1).padStart(2, '0')} / ${String(callouts.length).padStart(2, '0')}`;
    }
  }

  window.addEventListener('scroll', () => {
    if (!scrollTicking) {
      scrollTicking = true;
      requestAnimationFrame(syncScroll);
    }
  }, { passive: true });
  window.addEventListener('resize', resizeCanvas);

  // Start non-blocking progressive frame preloader:
  // 1) Frame 0 solo first for instant first paint (LCP)
  // 2) Sparse room-anchor keyframes + opening 16 frames for instant scrub readiness
  // 3) Deferred idle background fill (stride-4 -> stride-2 -> odd) at low priority
  if (!stillMode && TOTAL_FRAMES > 0) {
    resizeCanvas();
    syncScroll();
    const waitForIdle = () =>
      new Promise((resolve) => {
        const schedule = () => {
          if ('requestIdleCallback' in window) {
            window.requestIdleCallback(() => resolve(), { timeout: 400 });
          } else {
            setTimeout(resolve, 60);
          }
        };
        if (document.readyState === 'complete') schedule();
        else window.addEventListener('load', schedule, { once: true });
      });

    (async () => {
      await loadFrame(0, 'high');
      const anchorRatios = [0.06, 0.12, 0.21, 0.39, 0.56, 0.69, 0.82, 0.95];
      const anchors = anchorRatios
        .map((r) => Math.min(TOTAL_FRAMES - 1, Math.max(1, Math.round(r * (TOTAL_FRAMES - 1)))))
        .filter((v, idx, a) => a.indexOf(v) === idx);
      const opening = Array.from({ length: Math.min(18, TOTAL_FRAMES) }, (_, i) => i).filter((i) => i > 0);
      await loadQueue([...opening, ...anchors], 'auto');

      await waitForIdle();
      const stride4 = [];
      const stride2 = [];
      const odd = [];
      for (let i = 1; i < TOTAL_FRAMES; i++) {
        if (loaded[i] || requested[i]) continue;
        if (i % 4 === 0) stride4.push(i);
        else if (i % 2 === 0) stride2.push(i);
        else odd.push(i);
      }
      await loadQueue(stride4, 'low');
      await loadQueue(stride2, 'low');
      await loadQueue(odd, 'low');
    })();
  }

  // Hydrate editable featured Portfolio & Blog rows from /api/content
  if (window.IbhanApp) {
    window.IbhanApp.fetchContent().then((content) => {
      const p = Array.isArray(content.portfolio) && content.portfolio[0];
      if (p) {
        const pt = document.getElementById('featuredPortfolioTitle');
        const pc = document.getElementById('featuredPortfolioCopy');
        const pl = document.getElementById('featuredPortfolioLink');
        if (pt) pt.textContent = p.title;
        if (pc) pc.textContent = p.summary;
        if (pl && p.url) pl.setAttribute('href', p.url);
      }
      const b = Array.isArray(content.blog) && content.blog[0];
      if (b) {
        const bt = document.getElementById('featuredBlogTitle');
        const bc = document.getElementById('featuredBlogCopy');
        const bl = document.getElementById('featuredBlogLink');
        if (bt) bt.textContent = b.title;
        if (bc) bc.textContent = b.excerpt;
        if (bl && b.slug) bl.setAttribute('href', `/blog.html?post=${encodeURIComponent(b.slug)}`);
      }
    }).catch(() => {});
  }
})();
