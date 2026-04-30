// macguffans content script — Interstellar on Prime Video
// v0.1.0 — local only, no network, no telemetry

(function () {
  'use strict';

  // Prevent double-injection if the script re-runs on SPA navigation
  if (window.__macguffansInstalled) return;
  window.__macguffansInstalled = true;

  const LOG = '[macguffans]';
  const log = (...args) => console.log(LOG, ...args);

  // ============================================================
  // STATE
  // ============================================================
  const state = {
    currentFilm: null,            // 'interstellar' or null
    annotations: null,            // parsed interstellar.json
    videoElement: null,
    currentScene: null,           // scene object the playhead is in
    currentSceneIndex: -1,
    currentSeconds: 0,
    expandedAnnotationIdx: 0,
    viewMode: 'always',           // 'pause' | 'always'
    reviewMode: false,
    sidebarInstalled: false,
    sidebarVisible: false,
    decisions: {},                // { "scene_017:1": { action, note } }
  };

  const els = {}; // cached DOM references

  // ============================================================
  // FILM DETECTION
  // ============================================================
  function detectFilm() {
    const url = location.href.toLowerCase();
    const title = (document.title || '').toLowerCase();

    const titleMatch = title.includes('interstellar');
    const urlSlugMatch = /\/interstellar[\/\-\?]/.test(url) || /\/dp\/b00r0e5prc/i.test(url);
    const looksLikeVideoPage = /\/gp\/video|\/dp\/|\/detail\//.test(url);
    const isPrimeHost = /amazon\.com|primevideo\.com/.test(location.hostname);

    if (!isPrimeHost) return null;
    if (urlSlugMatch && titleMatch) return 'interstellar';
    if (titleMatch && looksLikeVideoPage) return 'interstellar';
    return null;
  }

  // ============================================================
  // ANNOTATION LOADING
  // ============================================================
  async function loadAnnotations() {
    if (state.annotations) return state.annotations;
    try {
      const resp = await fetch(chrome.runtime.getURL('interstellar.json'));
      state.annotations = await resp.json();
      log('loaded', state.annotations.scenes.length, 'scenes');
      return state.annotations;
    } catch (e) {
      log('failed to load annotations:', e);
      return null;
    }
  }

  // ============================================================
  // TIME HELPERS
  // ============================================================
  function hmsToSeconds(hms) {
    if (!hms) return 0;
    const parts = hms.split(':').map(Number);
    if (parts.length !== 3) return 0;
    return parts[0] * 3600 + parts[1] * 60 + parts[2];
  }

  function getSceneForTime(seconds) {
    if (!state.annotations) return null;
    const scenes = state.annotations.scenes;
    for (let i = 0; i < scenes.length; i++) {
      const s = scenes[i];
      const start = hmsToSeconds(s.start_time);
      const end = hmsToSeconds(s.end_time);
      if (seconds >= start && seconds <= end) {
        return { scene: s, index: i };
      }
    }
    return null;
  }

  function getClosestAnnotationIdx(scene, seconds) {
    if (!scene || !scene.annotations || scene.annotations.length === 0) return -1;
    let closest = 0;
    let closestDiff = Infinity;
    for (let i = 0; i < scene.annotations.length; i++) {
      const ts = hmsToSeconds(scene.annotations[i].timestamp);
      const diff = seconds - ts;
      // Prefer the most recent annotation that isn't in the future
      if (diff >= 0 && diff < closestDiff) {
        closestDiff = diff;
        closest = i;
      }
    }
    // If no annotation has been reached yet, use the first one
    if (closestDiff === Infinity) closest = 0;
    return closest;
  }

  function updateCurrentScene() {
    const result = getSceneForTime(state.currentSeconds);
    if (result) {
      const sceneChanged = result.index !== state.currentSceneIndex;
      state.currentScene = result.scene;
      state.currentSceneIndex = result.index;
      if (sceneChanged) {
        state.expandedAnnotationIdx = getClosestAnnotationIdx(result.scene, state.currentSeconds);
      }
      return sceneChanged;
    }
    return false;
  }

  // ============================================================
  // VIDEO ELEMENT
  // ============================================================
  let videoPollTimer = null;

  function findVideoElement() {
    const videos = document.querySelectorAll('video');
    for (const v of videos) {
      if (v.duration > 0 || v.readyState >= 1) return v;
    }
    return videos[0] || null;
  }

  function attachVideoListeners() {
    const video = findVideoElement();
    if (!video) return false;
    if (video === state.videoElement && document.body.contains(video)) return true;

    // Detach from old video if it's been replaced
    if (state.videoElement && state.videoElement !== video) {
      try {
        state.videoElement.removeEventListener('pause', onVideoPause);
        state.videoElement.removeEventListener('play', onVideoPlay);
        state.videoElement.removeEventListener('timeupdate', onVideoTimeUpdate);
      } catch (e) {}
    }

    state.videoElement = video;
    video.addEventListener('pause', onVideoPause);
    video.addEventListener('play', onVideoPlay);
    video.addEventListener('timeupdate', onVideoTimeUpdate);
    log('attached to video element', video);

    // Initial render
    state.currentSeconds = video.currentTime || 0;
    updateCurrentScene();
    renderSidebar();

    if (state.viewMode === 'always' || video.paused) {
      showSidebar();
    }
    return true;
  }

  function detachVideoListeners() {
    if (!state.videoElement) return;
    try {
      state.videoElement.removeEventListener('pause', onVideoPause);
      state.videoElement.removeEventListener('play', onVideoPlay);
      state.videoElement.removeEventListener('timeupdate', onVideoTimeUpdate);
    } catch (e) {}
    state.videoElement = null;
  }

  function startVideoPoll() {
    if (videoPollTimer) return;
    videoPollTimer = setInterval(() => {
      // Only try to attach if we don't have a valid video yet
      if (!state.videoElement || !document.body.contains(state.videoElement)) {
        attachVideoListeners();
      }
    }, 1000);
  }

  function stopVideoPoll() {
    if (videoPollTimer) {
      clearInterval(videoPollTimer);
      videoPollTimer = null;
    }
  }

  function onVideoPause() {
    if (state.viewMode === 'pause') showSidebar();
  }

  function onVideoPlay() {
    if (state.viewMode === 'pause') hideSidebar();
  }

  let lastTimeUpdateRender = 0;
  function onVideoTimeUpdate() {
    if (!state.videoElement) return;
    state.currentSeconds = state.videoElement.currentTime;
    const sceneChanged = updateCurrentScene();

    if (sceneChanged) {
      fadeRerender();
      return;
    }

    // Throttle in-scene re-renders to avoid thrashing
    const now = Date.now();
    if (now - lastTimeUpdateRender < 500) return;
    lastTimeUpdateRender = now;

    if (state.viewMode === 'always' || state.sidebarVisible) {
      if (state.currentScene) {
        const newClosest = getClosestAnnotationIdx(state.currentScene, state.currentSeconds);
        if (newClosest !== state.expandedAnnotationIdx) {
          state.expandedAnnotationIdx = newClosest;
          renderAnnotations();
        }
      }
    }
  }

  // ============================================================
  // SIDEBAR INSTALL
  // ============================================================
  async function installSidebar() {
    if (state.sidebarInstalled) return;

    let html;
    try {
      const resp = await fetch(chrome.runtime.getURL('sidebar.html'));
      html = await resp.text();
    } catch (e) {
      log('failed to load sidebar template:', e);
      return;
    }

    const container = document.createElement('div');
    container.id = 'macguffans-root';
    container.innerHTML = html;
    document.body.appendChild(container);

    els.root = container;
    els.sidebar = container.querySelector('.macguffans-sidebar');
    els.wordmark = container.querySelector('.macguffans-wordmark');
    els.sceneHeader = container.querySelector('.macguffans-scene-header');
    els.annotations = container.querySelector('.macguffans-annotations');
    els.toggleView = container.querySelector('[data-action="toggle-view"]');
    els.toggleReview = container.querySelector('[data-action="toggle-review"]');
    els.settingsBtn = container.querySelector('[data-action="settings"]');
    els.legend = container.querySelector('.macguffans-legend');
    els.settingsOverlay = container.querySelector('.macguffans-settings-overlay');

    els.toggleView.addEventListener('click', () => {
      setViewMode(state.viewMode === 'pause' ? 'always' : 'pause');
    });
    els.toggleReview.addEventListener('click', () => {
      setReviewMode(!state.reviewMode);
    });
    els.settingsBtn.addEventListener('click', toggleSettings);

    state.sidebarInstalled = true;
    updateToggleButtons();
    log('sidebar installed');
  }

  function uninstallSidebar() {
    if (!state.sidebarInstalled) return;
    if (els.root && els.root.parentNode) {
      els.root.parentNode.removeChild(els.root);
    }
    state.sidebarInstalled = false;
    state.sidebarVisible = false;
    for (const k of Object.keys(els)) delete els[k];
  }

  function showSidebar() {
    if (!state.sidebarInstalled || !els.sidebar) return;
    els.sidebar.classList.add('macguffans-visible');
    state.sidebarVisible = true;
  }

  function hideSidebar() {
    if (!state.sidebarInstalled || !els.sidebar) return;
    els.sidebar.classList.remove('macguffans-visible');
    state.sidebarVisible = false;
  }

  // ============================================================
  // RENDERING
  // ============================================================
  function fadeRerender() {
    if (!state.sidebarInstalled) return;
    if (els.sceneHeader) els.sceneHeader.style.opacity = '0';
    if (els.annotations) els.annotations.style.opacity = '0';
    setTimeout(() => {
      renderSidebar();
      if (els.sceneHeader) els.sceneHeader.style.opacity = '1';
      if (els.annotations) els.annotations.style.opacity = '1';
    }, 200);
  }

  function renderSidebar() {
    if (!state.sidebarInstalled) return;
    if (!state.currentScene) {
      if (els.sceneHeader) els.sceneHeader.innerHTML = '';
      if (els.annotations) els.annotations.innerHTML = '<div class="macguffans-empty">waiting for playback…</div>';
      return;
    }
    renderSceneHeader();
    renderAnnotations();
  }

  function renderSceneHeader() {
    const s = state.currentScene;
    els.sceneHeader.innerHTML =
      '<div class="macguffans-scene-time">' + escapeHtml(s.start_time) + ' — ' + escapeHtml(s.end_time) + '</div>' +
      '<div class="macguffans-scene-location">' + escapeHtml(s.location || '') + '</div>' +
      '<div class="macguffans-scene-summary">' + escapeHtml(s.summary || '') + '</div>';
  }

  function renderAnnotations() {
    if (!els.annotations || !state.currentScene) return;
    const anns = state.currentScene.annotations || [];
    if (anns.length === 0) {
      els.annotations.innerHTML = '<div class="macguffans-empty">no notes for this scene.</div>';
      return;
    }

    const html = anns.map((a, idx) => renderAnnotationCard(a, idx)).join('');
    els.annotations.innerHTML = html;
    attachAnnotationHandlers();
  }

  function renderAnnotationCard(a, idx) {
    const expanded = idx === state.expandedAnnotationIdx;
    const decisionKey = state.currentScene.scene_id + ':' + idx;
    const decision = state.decisions[decisionKey];
    const decisionClass = decision ? 'macguffans-decision-' + decision.action : '';
    const expandedClass = expanded ? 'macguffans-expanded' : 'macguffans-collapsed';
    const catClass = 'macguffans-cat-' + (a.category || 'unknown');

    const confidenceLabel = a.confidence === 'low'
      ? '<span class="macguffans-confidence-low">low</span>'
      : '';

    const spoilerHidden = a.spoiler_safe === false;
    const spoilerCover = spoilerHidden
      ? '<div class="macguffans-spoiler-cover"><div class="macguffans-spoiler-reveal">tap to reveal spoiler</div></div>'
      : '';

    let bodyHtml = '';
    if (expanded) {
      bodyHtml =
        '<div class="macguffans-annotation-body-wrap">' +
        '<div class="macguffans-annotation-body">' + escapeHtml(a.body) + '</div>' +
        spoilerCover +
        '</div>';
    }

    let reviewHtml = '';
    if (expanded && state.reviewMode) {
      reviewHtml =
        '<div class="macguffans-review-actions">' +
        '<button class="macguffans-review-btn" data-review="keep">keep (k)</button>' +
        '<button class="macguffans-review-btn" data-review="cut">cut (c)</button>' +
        '<button class="macguffans-review-btn" data-review="rewrite">rewrite (r)</button>' +
        '</div>';

      if (decision && decision.action === 'rewrite') {
        reviewHtml +=
          '<div class="macguffans-rewrite-field">' +
          '<textarea placeholder="what should change?">' + escapeHtml(decision.note || '') + '</textarea>' +
          '<button class="macguffans-rewrite-save">save</button>' +
          '</div>';
      }
    }

    return (
      '<div class="macguffans-annotation ' + catClass + ' ' + expandedClass + ' ' + decisionClass + '" data-idx="' + idx + '">' +
      '<div class="macguffans-annotation-header">' +
      '<div class="macguffans-annotation-title">' + escapeHtml(a.title) + '</div>' +
      '<div class="macguffans-annotation-meta">' +
      '<span class="macguffans-category-label">' + escapeHtml(a.category || '') + '</span>' +
      confidenceLabel +
      (spoilerHidden ? '<span class="macguffans-spoiler-label">spoiler</span>' : '') +
      '<span class="macguffans-annotation-time">' + escapeHtml(a.timestamp || '') + '</span>' +
      '</div>' +
      '</div>' +
      bodyHtml +
      reviewHtml +
      '</div>'
    );
  }

  function attachAnnotationHandlers() {
    els.annotations.querySelectorAll('.macguffans-annotation').forEach((card) => {
      const idx = parseInt(card.dataset.idx, 10);

      // Card-level click: expand/collapse
      card.addEventListener('click', (e) => {
        if (e.target.closest('.macguffans-review-actions')) return;
        if (e.target.closest('.macguffans-rewrite-field')) return;
        if (e.target.closest('.macguffans-spoiler-cover')) return;
        if (idx === state.expandedAnnotationIdx) {
          // Don't collapse the closest annotation — that one stays expanded
          const closest = getClosestAnnotationIdx(state.currentScene, state.currentSeconds);
          if (idx !== closest) {
            state.expandedAnnotationIdx = -1;
            renderAnnotations();
          }
        } else {
          state.expandedAnnotationIdx = idx;
          renderAnnotations();
        }
      });

      // Review action buttons
      const keepBtn = card.querySelector('[data-review="keep"]');
      const cutBtn = card.querySelector('[data-review="cut"]');
      const rewriteBtn = card.querySelector('[data-review="rewrite"]');
      if (keepBtn) keepBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        markDecision(idx, 'keep');
      });
      if (cutBtn) cutBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        markDecision(idx, 'cut');
      });
      if (rewriteBtn) rewriteBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        openRewriteField(idx);
      });

      const rewriteSave = card.querySelector('.macguffans-rewrite-save');
      const rewriteTextarea = card.querySelector('.macguffans-rewrite-field textarea');
      if (rewriteSave && rewriteTextarea) {
        rewriteSave.addEventListener('click', (e) => {
          e.stopPropagation();
          markDecision(idx, 'rewrite', rewriteTextarea.value);
        });
        rewriteTextarea.addEventListener('keydown', (e) => {
          if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) {
            markDecision(idx, 'rewrite', rewriteTextarea.value);
          }
        });
      }

      // Spoiler reveal
      const reveal = card.querySelector('.macguffans-spoiler-reveal');
      if (reveal) {
        reveal.addEventListener('click', (e) => {
          e.stopPropagation();
          card.classList.add('macguffans-spoiler-revealed');
        });
      }
    });
  }

  function escapeHtml(s) {
    if (s == null) return '';
    return String(s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // ============================================================
  // VIEW MODE
  // ============================================================
  function setViewMode(mode) {
    state.viewMode = mode;
    try { chrome.storage.local.set({ viewMode: mode }); } catch (e) {}
    updateToggleButtons();
    if (mode === 'always') {
      showSidebar();
    } else {
      if (state.videoElement && !state.videoElement.paused) {
        hideSidebar();
      } else {
        showSidebar();
      }
    }
  }

  function updateToggleButtons() {
    if (!state.sidebarInstalled) return;
    if (els.toggleView) els.toggleView.textContent = state.viewMode;
    if (els.toggleReview) els.toggleReview.textContent = state.reviewMode ? 'review on' : 'review off';
    if (els.sidebar) {
      els.sidebar.classList.toggle('macguffans-review-mode', state.reviewMode);
    }
  }

  // ============================================================
  // REVIEW MODE
  // ============================================================
  function setReviewMode(on) {
    state.reviewMode = on;
    try { chrome.storage.local.set({ reviewMode: on }); } catch (e) {}
    updateToggleButtons();
    renderAnnotations();
    if (on) showLegend();
    else hideLegend();
  }

  function markDecision(idx, action, note) {
    if (!state.currentScene || idx < 0) return;
    const key = state.currentScene.scene_id + ':' + idx;
    state.decisions[key] = {
      action: action,
      note: note != null ? note : null,
    };
    try { chrome.storage.local.set({ decisions: state.decisions }); } catch (e) {}
    renderAnnotations();
  }

  function openRewriteField(idx) {
    const key = state.currentScene.scene_id + ':' + idx;
    const existing = state.decisions[key];
    const existingNote = existing && existing.action === 'rewrite' ? existing.note : '';
    markDecision(idx, 'rewrite', existingNote || '');
    setTimeout(() => {
      const card = els.annotations.querySelector('.macguffans-annotation[data-idx="' + idx + '"]');
      if (card) {
        const ta = card.querySelector('.macguffans-rewrite-field textarea');
        if (ta) ta.focus();
      }
    }, 0);
  }

  // ============================================================
  // KEYBOARD SHORTCUTS
  // ============================================================
  function handleKeyboard(e) {
    if (!state.reviewMode) return;
    if (!state.sidebarInstalled) return;
    const tag = (e.target.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || e.target.isContentEditable) return;
    if (!state.currentScene) return;
    const anns = state.currentScene.annotations || [];
    if (anns.length === 0) return;

    const key = e.key.toLowerCase();
    const idx = state.expandedAnnotationIdx;

    if (key === 'k') {
      e.preventDefault();
      if (idx >= 0) markDecision(idx, 'keep');
    } else if (key === 'c') {
      e.preventDefault();
      if (idx >= 0) markDecision(idx, 'cut');
    } else if (key === 'r') {
      e.preventDefault();
      if (idx >= 0) openRewriteField(idx);
    } else if (key === 'n') {
      e.preventDefault();
      const next = Math.min(anns.length - 1, (idx < 0 ? 0 : idx + 1));
      state.expandedAnnotationIdx = next;
      renderAnnotations();
    } else if (key === 'p') {
      e.preventDefault();
      const prev = Math.max(0, (idx < 0 ? 0 : idx - 1));
      state.expandedAnnotationIdx = prev;
      renderAnnotations();
    }
  }

  // ============================================================
  // LEGEND
  // ============================================================
  function showLegend() {
    if (!els.legend) return;
    els.legend.hidden = false;
    els.legend.innerHTML =
      '<div class="macguffans-legend-header"><span>review shortcuts</span>' +
      '<button class="macguffans-legend-close" type="button">×</button></div>' +
      '<dl>' +
      '<dt>K</dt><dd>keep</dd>' +
      '<dt>C</dt><dd>cut</dd>' +
      '<dt>R</dt><dd>rewrite</dd>' +
      '<dt>N</dt><dd>next</dd>' +
      '<dt>P</dt><dd>previous</dd>' +
      '</dl>';
    const closeBtn = els.legend.querySelector('.macguffans-legend-close');
    if (closeBtn) closeBtn.addEventListener('click', () => {
      els.legend.hidden = true;
    });
  }

  function hideLegend() {
    if (!els.legend) return;
    els.legend.hidden = true;
  }

  // ============================================================
  // SETTINGS OVERLAY
  // ============================================================
  function toggleSettings() {
    if (!els.settingsOverlay) return;
    if (!els.settingsOverlay.hidden) {
      els.settingsOverlay.hidden = true;
      return;
    }
    els.settingsOverlay.innerHTML =
      '<div class="macguffans-settings-content">' +
        '<div class="macguffans-settings-header">' +
          '<h3>settings</h3>' +
          '<button class="macguffans-settings-close" type="button">×</button>' +
        '</div>' +
        '<div class="macguffans-settings-section">' +
          '<h4>review shortcuts</h4>' +
          '<dl>' +
            '<dt>K</dt><dd>keep annotation</dd>' +
            '<dt>C</dt><dd>cut annotation</dd>' +
            '<dt>R</dt><dd>rewrite (opens note field)</dd>' +
            '<dt>N</dt><dd>next annotation in scene</dd>' +
            '<dt>P</dt><dd>previous annotation in scene</dd>' +
          '</dl>' +
        '</div>' +
        '<div class="macguffans-settings-section">' +
          '<button class="macguffans-export-btn" type="button">export edits</button>' +
          '<div class="macguffans-settings-hint">downloads edits.json — drop it in ~/macguffans/ and run apply_review_edits.py</div>' +
        '</div>' +
        '<div class="macguffans-settings-footer">macguffans v0.1.0 · all local · no network</div>' +
      '</div>';
    els.settingsOverlay.hidden = false;
    const closeBtn = els.settingsOverlay.querySelector('.macguffans-settings-close');
    if (closeBtn) closeBtn.addEventListener('click', () => {
      els.settingsOverlay.hidden = true;
    });
    const exportBtn = els.settingsOverlay.querySelector('.macguffans-export-btn');
    if (exportBtn) exportBtn.addEventListener('click', exportEdits);
  }

  // ============================================================
  // EXPORT EDITS
  // ============================================================
  function exportEdits() {
    const edits = [];
    for (const key in state.decisions) {
      const parts = key.split(':');
      if (parts.length !== 2) continue;
      const sceneId = parts[0];
      const annIdx = parseInt(parts[1], 10);
      const d = state.decisions[key];
      edits.push({
        scene_id: sceneId,
        annotation_index: annIdx,
        action: d.action,
        rewrite_note: d.action === 'rewrite' ? (d.note || '') : null,
      });
    }
    const out = {
      exported_at: new Date().toISOString(),
      film: 'interstellar',
      edits: edits,
    };
    const blob = new Blob([JSON.stringify(out, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'edits.json';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    log('exported', edits.length, 'edits');
  }

  // ============================================================
  // NAVIGATION / SPA HANDLING
  // ============================================================
  let lastUrl = location.href;
  const navObserver = new MutationObserver(() => {
    if (location.href !== lastUrl) {
      lastUrl = location.href;
      onNavigate();
    }
  });

  function startNavObserver() {
    navObserver.observe(document.documentElement, {
      childList: true,
      subtree: true,
    });
    window.addEventListener('popstate', onNavigate);
  }

  async function onNavigate() {
    const film = detectFilm();
    if (film === state.currentFilm && state.sidebarInstalled) {
      // Same film, just make sure we're still attached
      attachVideoListeners();
      return;
    }
    log('navigation: film =', film);
    state.currentFilm = film;
    if (film === 'interstellar') {
      await loadAnnotations();
      if (!state.sidebarInstalled) await installSidebar();
      renderSidebar();
      attachVideoListeners();
      startVideoPoll();
    } else {
      detachVideoListeners();
      stopVideoPoll();
      uninstallSidebar();
    }
  }

  // ============================================================
  // MESSAGES (from popup)
  // ============================================================
  chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    if (!msg || !msg.type) return;
    if (msg.type === 'getState') {
      const total = state.annotations
        ? state.annotations.scenes.reduce((n, s) => n + (s.annotations || []).length, 0)
        : 0;
      sendResponse({
        currentFilm: state.currentFilm,
        sceneCount: state.annotations ? state.annotations.scenes.length : 0,
        totalAnnotations: total,
        currentSceneId: state.currentScene ? state.currentScene.scene_id : null,
        currentSceneIndex: state.currentSceneIndex,
        viewMode: state.viewMode,
        reviewMode: state.reviewMode,
      });
      return true;
    }
    if (msg.type === 'showSidebar') {
      if (state.currentFilm === 'interstellar') showSidebar();
      sendResponse({ ok: true });
      return true;
    }
  });

  // ============================================================
  // INIT
  // ============================================================
  async function init() {
    // Restore persisted state
    try {
      const stored = await chrome.storage.local.get(['viewMode', 'reviewMode', 'decisions']);
      if (stored.viewMode) state.viewMode = stored.viewMode;
      if (stored.reviewMode != null) state.reviewMode = stored.reviewMode;
      if (stored.decisions) state.decisions = stored.decisions;
    } catch (e) {
      log('failed to load stored state:', e);
    }

    document.addEventListener('keydown', handleKeyboard, true);
    startNavObserver();
    await onNavigate();
  }

  init();
})();
