// macguffans player + sidebar logic.
// Plain DOM, no frameworks. Single-file, ~500 lines.
//
// Responsibilities:
//  - Parse ?film=<slug> from the URL and load metadata + annotations.
//  - Custom video player controls (play, seek, volume, fullscreen, auto-hide).
//  - Sidebar that matches the extension: scene-aware, closest-annotation-expanded.
//  - View mode toggle (pause / always) persisted to localStorage.
//  - Review mode with K/C/R/N/P shortcuts and export edits as edits.json.
//
// All persistent state is first-party localStorage; no tracking.

(function () {
  'use strict';

  // ----- helpers -----

  function $(id) { return document.getElementById(id); }
  function qs(sel, root) { return (root || document).querySelector(sel); }

  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function timecodeToSeconds(tc) {
    if (typeof tc !== 'string') return 0;
    var parts = tc.split(':').map(Number);
    if (parts.some(isNaN)) return 0;
    if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
    if (parts.length === 2) return parts[0] * 60 + parts[1];
    return parts[0] || 0;
  }

  function secondsToTimecode(s) {
    if (!isFinite(s) || s < 0) s = 0;
    s = Math.floor(s);
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    var sec = s % 60;
    var pad = function (n) { return n < 10 ? '0' + n : '' + n; };
    if (h > 0) return h + ':' + pad(m) + ':' + pad(sec);
    return m + ':' + pad(sec);
  }

  function getQueryParam(key) {
    var params = new URLSearchParams(window.location.search);
    return params.get(key);
  }

  function redirectToCatalog(reason) {
    var url = 'films.html' + (reason ? ('?error=' + encodeURIComponent(reason)) : '');
    window.location.replace(url);
  }

  // ----- state -----

  var state = {
    slug: null,
    filmMeta: null,
    annotations: null,      // parsed annotations.json
    flatAnns: [],           // [{sceneIdx, scene, annIdx, ann, tSec}]
    currentAnnIdx: -1,      // index into flatAnns of the "closest" annotation
    viewMode: 'always',     // 'pause' | 'always'
    reviewMode: false,
    reviewEdits: {},        // { "scene_id|idx": {action, rewrite_note} }
    // Two video flags with distinct meanings:
    //   videoAvailable: we have a real <video> element with src set; togglePlay
    //                   should drive video.play() instead of the synthetic clock.
    //                   Set true the moment we assign src (so the play button
    //                   works during initial buffering, before loadedmetadata).
    //   videoLoaded:    metadata has actually loaded (duration is real). Used to
    //                   distinguish "initial-load failure" from "mid-playback
    //                   transient error" in the error handler.
    videoAvailable: false,
    videoLoaded: false,
    spoilerRevealed: {}     // { "scene_id|idx": true }
  };

  // ----- URL and film loading -----

  var slug = getQueryParam('film');
  if (!slug) { redirectToCatalog('missing-slug'); return; }
  if (!/^[a-z0-9-]+$/.test(slug)) { redirectToCatalog('invalid-slug'); return; }
  state.slug = slug;

  var LS_VIEW_MODE = 'macguffans:view-mode';
  var LS_REVIEW_EDITS = 'macguffans:review-edits:' + slug;

  try {
    var savedMode = localStorage.getItem(LS_VIEW_MODE);
    if (savedMode === 'pause' || savedMode === 'always') state.viewMode = savedMode;
    var savedEdits = localStorage.getItem(LS_REVIEW_EDITS);
    if (savedEdits) state.reviewEdits = JSON.parse(savedEdits) || {};
  } catch (e) { /* localStorage unavailable; fall through */ }

  // ----- element refs -----

  var video = $('video');
  var playerWrap = $('player-wrap');
  var videoUnavailable = $('video-unavailable');
  var playerControls = $('player-controls');
  var playBtn = $('play-btn');
  var playIcon = $('play-icon');
  var currentTimeEl = $('current-time');
  var totalTimeEl = $('total-time');
  var scrubber = $('scrubber');
  var scrubberFill = $('scrubber-fill');
  var scrubberThumb = $('scrubber-thumb');
  var muteBtn = $('mute-btn');
  var volumeSlider = $('volume');
  var fullscreenBtn = $('fullscreen-btn');
  var viewModeBtn = $('view-mode-btn');
  var reviewModeBtn = $('review-mode-btn');
  var sidebar = $('sidebar');
  var sidebarScroll = $('sidebar-scroll');
  var filmTitleEl = $('film-title');
  var reviewLegend = $('review-legend');
  var exportBtn = $('export-btn');
  var recoveryToast = $('recovery-toast');
  var playOverlay = $('play-overlay');

  // Mobile single-annotation card refs. These are always present in the DOM
  // but hidden by CSS on desktop/tablet. On ≤600px viewports the watch page
  // shows one annotation at a time instead of the scrollable sidebar list.
  var mobileAnn = $('mobile-ann');
  var mobileAnnSceneLocation = $('mobile-ann-scene-location');
  var mobileAnnSceneTime = $('mobile-ann-scene-time');
  var mobileAnnSceneSummary = $('mobile-ann-scene-summary');
  var mobileAnnBody = $('mobile-ann-body');
  var mobileAnnNav = $('mobile-ann-nav');
  var mobileAnnPrev = $('mobile-ann-prev');
  var mobileAnnNext = $('mobile-ann-next');
  var mobileAnnCounter = $('mobile-ann-counter');
  var mobileMQ = window.matchMedia('(max-width: 600px)');
  var mobileAnnSceneIdxCache = -1;
  var mobileAnnLocalIdx = 0;

  // ----- video URL recovery: localStorage cache -----
  //
  // When the URL in catalog.json breaks (the archive.org item gets renamed,
  // moved, deleted, or replaced), the player rediscovers a working source by
  // querying archive.org's public search + metadata APIs at runtime. To avoid
  // re-running the discovery on every page load, successful results are
  // cached per-slug in localStorage with a timestamp. Entries older than the
  // TTL are ignored so films get periodically re-checked against the catalog.

  var LS_VIDEO_OVERRIDE_PREFIX = 'macguffans:video_url_overrides:';
  var VIDEO_OVERRIDE_TTL_MS = 30 * 24 * 60 * 60 * 1000; // 30 days
  var RECOVERY_MAX_CANDIDATES = 5;
  var RECOVERY_TRY_TIMEOUT_MS = 12000;

  function loadCachedOverride(forSlug) {
    try {
      var raw = localStorage.getItem(LS_VIDEO_OVERRIDE_PREFIX + forSlug);
      if (!raw) return null;
      var parsed = JSON.parse(raw);
      if (!parsed || !parsed.url || !parsed.timestamp) return null;
      if (Date.now() - parsed.timestamp > VIDEO_OVERRIDE_TTL_MS) {
        console.log('[recovery] cached override for ' + forSlug + ' expired, ignoring');
        localStorage.removeItem(LS_VIDEO_OVERRIDE_PREFIX + forSlug);
        return null;
      }
      return parsed.url;
    } catch (e) { return null; }
  }

  function saveCachedOverride(forSlug, url) {
    try {
      localStorage.setItem(
        LS_VIDEO_OVERRIDE_PREFIX + forSlug,
        JSON.stringify({ url: url, timestamp: Date.now() })
      );
    } catch (e) { /* localStorage unavailable; non-fatal */ }
  }

  // ----- catalog validation + loading -----
  //
  // Order matters: we load catalog.json FIRST and check availability before
  // even attempting to fetch the film's metadata/annotations. This keeps
  // unknown or unavailable slugs from producing 404 noise in the network
  // tab, and guarantees that everything past this block is operating on a
  // film that's genuinely available in the catalog.

  // `cache: 'no-cache'` forces the browser to revalidate these JSON files
  // with the server using If-Modified-Since, so edits to catalog.json etc.
  // show up on a normal refresh instead of requiring a hard refresh.
  var NO_CACHE = { cache: 'no-cache' };

  fetch('catalog.json', NO_CACHE)
    .then(function (r) { if (!r.ok) throw new Error('no-catalog'); return r.json(); })
    .then(function (catalog) {
      var catalogEntry = (catalog.films || []).find(function (f) { return f.slug === slug; });
      if (!catalogEntry) { redirectToCatalog('not-in-catalog'); return null; }
      if (catalogEntry.available === false) { redirectToCatalog('unavailable'); return null; }

      // Kick the video load off RIGHT NOW, before fetching metadata.json or
      // annotations.json. archive.org has multi-hundred-ms first-byte
      // latency on uncached items, so the earliest possible moment to set
      // video.src is the difference between "instant playback on click" and
      // "8 seconds of dead clicks". The metadata + annotations fetches run
      // in parallel against our own static origin and finish well before
      // the user has time to read the title and reach for the play button.
      initVideo(catalogEntry);

      return Promise.all([
        fetch('films/' + slug + '/metadata.json', NO_CACHE).then(function (r) { if (!r.ok) throw new Error('no-metadata'); return r.json(); }),
        fetch('films/' + slug + '/annotations.json', NO_CACHE).then(function (r) { if (!r.ok) throw new Error('no-annotations'); return r.json(); })
      ]).then(function (results) {
        return { catalogEntry: catalogEntry, metadata: results[0], annotations: results[1] };
      });
    })
    .then(function (loaded) {
      if (!loaded) return; // a redirect was issued above
      state.filmMeta = loaded.metadata;
      state.annotations = loaded.annotations;
      filmTitleEl.textContent = loaded.metadata.title + ' (' + loaded.metadata.year + ')';
      document.title = loaded.metadata.title + ' — macguffans';

      flattenAnnotations();
      applyViewMode();
      renderSidebar();
    })
    .catch(function (err) {
      renderFatalError(err && err.message);
    });

  function renderFatalError(reason) {
    var layout = $('watch-layout');
    layout.innerHTML =
      '<div class="watch-error">' +
      '<h2>couldn\'t load this film</h2>' +
      '<p>' + escapeHtml(reason || 'unknown error') + '. the film may have been removed from the catalog, or the annotation file is missing.</p>' +
      '<a href="films.html">&larr; back to the catalog</a>' +
      '</div>';
  }

  // ----- annotations flattening + scene matching -----

  function flattenAnnotations() {
    var flat = [];
    var scenes = state.annotations.scenes || [];
    scenes.forEach(function (scene, sceneIdx) {
      (scene.annotations || []).forEach(function (ann, annIdx) {
        flat.push({
          sceneIdx: sceneIdx,
          scene: scene,
          annIdx: annIdx,
          ann: ann,
          tSec: timecodeToSeconds(ann.timestamp)
        });
      });
    });
    flat.sort(function (a, b) { return a.tSec - b.tSec; });
    state.flatAnns = flat;
  }

  // Given playback time, return the index of the annotation
  // closest to but not after the current time, in the scene containing it.
  function computeCurrentAnn(tSec) {
    var scenes = state.annotations.scenes || [];
    var activeScene = null;
    for (var i = 0; i < scenes.length; i++) {
      var s = scenes[i];
      var start = timecodeToSeconds(s.start_time);
      var end = timecodeToSeconds(s.end_time);
      if (tSec >= start && tSec <= end) { activeScene = s; break; }
    }
    // Among the flat annotations, find the last one with tSec <= current time
    // that also belongs to the active scene (if any); otherwise fall back to
    // the last annotation at or before current time overall.
    var candidateIdx = -1;
    for (var j = 0; j < state.flatAnns.length; j++) {
      var entry = state.flatAnns[j];
      if (entry.tSec > tSec) break;
      if (activeScene && entry.scene === activeScene) candidateIdx = j;
      else if (!activeScene) candidateIdx = j;
    }
    // If we had an active scene but no annotation yet, still pick the nearest
    // upcoming annotation in that scene so the sidebar has context to show.
    if (candidateIdx < 0 && activeScene) {
      for (var k = 0; k < state.flatAnns.length; k++) {
        if (state.flatAnns[k].scene === activeScene) { candidateIdx = k; break; }
      }
    }
    return candidateIdx;
  }

  // ----- video initialization -----

  function initVideo(catalogEntry) {
    state.recoveryAttempted = false;
    state.recoveryInProgress = false;
    state.firstPlayHappened = false;

    // Set the poster frame BEFORE assigning src so the browser shows
    // the still image immediately on the first paint instead of a
    // black box. The 23 unreleased films have no poster_frame field
    // and just stay black until they get one. Use a relative path so
    // it works under any deploy origin.
    if (catalogEntry && catalogEntry.poster_frame) {
      video.setAttribute('poster', catalogEntry.poster_frame);
    } else {
      video.removeAttribute('poster');
    }

    // Show the big centered play overlay on top of the poster, but
    // only if the entry is actually marked available. For unavailable
    // films we go straight to the synthetic-clock fallback below and
    // never show the overlay at all.
    var canShowPlayOverlay = !!(playOverlay && catalogEntry && catalogEntry.available !== false);
    if (canShowPlayOverlay) {
      playOverlay.hidden = false;
      playOverlay.classList.remove('fading');
    } else if (playOverlay) {
      playOverlay.hidden = true;
    }

    // Resolution order:
    //   1. Cached working URL from a previous recovery (if not expired).
    //   2. catalogEntry.video_url from catalog.json (the catalog source of truth).
    //   3. Local file under films/<slug>/video.mp4 as a final fallback.
    var cachedOverride = loadCachedOverride(slug);
    var videoSrc;
    if (cachedOverride) {
      console.log('[recovery] using cached override for ' + slug + ': ' + cachedOverride);
      videoSrc = cachedOverride;
    } else if (catalogEntry && catalogEntry.video_url) {
      videoSrc = catalogEntry.video_url;
    } else {
      videoSrc = 'films/' + slug + '/video.mp4';
    }
    video.src = videoSrc;

    // Mark the video as the active playback target the moment we set src.
    // togglePlay() will now route clicks to video.play() (with the canplay
    // retry below as backup) instead of the synthetic clock fallback. The
    // error handler below flips this back to false via showUnavailable() if
    // the load actually fails.
    state.videoAvailable = true;

    var failed = false;
    var showUnavailable = function () {
      if (failed) return;
      failed = true;
      state.videoAvailable = false;
      video.style.display = 'none';
      videoUnavailable.hidden = false;
      // The play overlay is for the "click the poster to start the
      // film" flow, which doesn't make sense if there's no film to
      // play. Tear it down and let the user drive the synthetic
      // scrubber via the bottom controls instead.
      if (playOverlay) playOverlay.hidden = true;
      // provide a synthetic duration from the film runtime so the scrubber works.
      // initVideo can run before state.filmMeta is loaded (we kick the video
      // load off as soon as the catalog entry is known), so guard the lookup.
      var fakeDuration = ((state.filmMeta && state.filmMeta.runtime_minutes) || 60) * 60;
      syntheticDuration = fakeDuration;
      totalTimeEl.textContent = secondsToTimecode(fakeDuration);
      startSyntheticClock();
    };

    // Click anywhere on the play overlay (the button OR the
    // surrounding video frame, since the whole overlay element is
    // the click target) starts playback. Fade out immediately on
    // click for snappy feedback, then mark hidden after the CSS
    // transition completes so the overlay never returns this session.
    if (playOverlay && !playOverlay._wired) {
      playOverlay._wired = true;
      playOverlay.addEventListener('click', function (e) {
        e.preventDefault();
        if (state.firstPlayHappened) return;
        state.firstPlayHappened = true;
        playOverlay.classList.add('fading');
        // Hand off to the same toggle path the bottom-bar play
        // button uses so behavior stays consistent across both
        // playback entry points.
        togglePlay();
        setTimeout(function () { playOverlay.hidden = true; }, 280);
      });
    }

    video.addEventListener('loadedmetadata', function () {
      state.videoLoaded = true;
      totalTimeEl.textContent = secondsToTimecode(video.duration);
    });

    // Permanent error handler. Two cases it has to distinguish:
    //   - Initial-load failure (state.videoLoaded still false, i.e. metadata
    //     never arrived): trigger the recovery flow once per session, and
    //     only fall back to the unavailable overlay if recovery itself fails.
    //   - Mid-playback transient error (state.videoLoaded true): ignore;
    //     these are usually Safari quirks on cross-origin range requests.
    // While recovery is mid-flight, swallow errors here so failed candidate
    // attempts don't trigger a second recovery pass.
    video.addEventListener('error', function () {
      if (state.videoLoaded) return;
      if (state.recoveryInProgress) return;
      if (state.recoveryAttempted) {
        showUnavailable();
        return;
      }
      state.recoveryAttempted = true;
      state.recoveryInProgress = true;
      console.log('[recovery] initial URL failed, starting recovery: ' + video.src);
      runVideoRecovery(catalogEntry).then(function (success) {
        state.recoveryInProgress = false;
        if (!success) {
          console.log('[recovery] recovery failed, showing unavailable overlay');
          showUnavailable();
        }
      });
    });

    video.addEventListener('timeupdate', onTimeUpdate);
    video.addEventListener('play', onPlayStateChange);
    video.addEventListener('pause', onPlayStateChange);
    video.addEventListener('ended', onPlayStateChange);

    // If the entry is explicitly unavailable, don't even try to load
    if (catalogEntry && catalogEntry.available === false) {
      // clear src to prevent the 404 error from firing a console warning
      video.removeAttribute('src');
      video.load();
      showUnavailable();
    }
  }

  // ----- video URL recovery flow -----
  //
  // Triggered when the URL the player initially tried (catalog or cached)
  // fails to produce a 'loadedmetadata' event. Walks archive.org's public
  // search + metadata APIs to find a different working source for the same
  // film. All recovery happens in the browser; archive.org's APIs are
  // CORS-open so the requests work from any origin.
  //
  // Pipeline:
  //   1. searchArchiveOrgIdentifiers(title, year)  → list of item ids
  //   2. fetchPlayableMp4s(identifier)             → list of candidate URLs
  //   3. tryLoadVideoUrl(url)                      → loadedmetadata or error
  // Walks up to RECOVERY_MAX_CANDIDATES URLs across all identifiers before
  // giving up. The first URL that fires loadedmetadata wins.

  function searchArchiveOrgIdentifiers(title, year) {
    var safeTitle = String(title || '').replace(/"/g, '');
    var query = 'title:("' + safeTitle + '") AND year:' + year + ' AND mediatype:movies';
    var url = 'https://archive.org/advancedsearch.php'
      + '?q=' + encodeURIComponent(query)
      + '&fl%5B%5D=identifier'
      + '&rows=5'
      + '&page=1'
      + '&output=json'
      + '&sort%5B%5D=' + encodeURIComponent('downloads desc');
    console.log('[recovery] search query: ' + query);
    return fetch(url, { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('search HTTP ' + r.status); return r.json(); })
      .then(function (data) {
        var docs = (data && data.response && data.response.docs) || [];
        var ids = [];
        for (var i = 0; i < docs.length; i++) {
          if (docs[i] && docs[i].identifier) ids.push(docs[i].identifier);
        }
        console.log('[recovery] search returned ' + ids.length + ' identifier(s): ' + ids.join(', '));
        return ids;
      })
      .catch(function (e) {
        console.log('[recovery] search error: ' + (e && e.message));
        return [];
      });
  }

  function fetchPlayableMp4s(identifier) {
    var url = 'https://archive.org/metadata/' + encodeURIComponent(identifier);
    console.log('[recovery] fetching metadata for ' + identifier);
    return fetch(url, { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('metadata HTTP ' + r.status); return r.json(); })
      .then(function (data) {
        var files = (data && data.files) || [];
        var minSize = 5 * 1024 * 1024;          // 5 MB
        var maxSize = 5 * 1024 * 1024 * 1024;   // 5 GB
        var mp4s = [];
        for (var i = 0; i < files.length; i++) {
          var f = files[i];
          if (!f || !f.name) continue;
          if (!/\.mp4$/i.test(f.name)) continue;
          var lower = f.name.toLowerCase();
          if (lower.indexOf('512kb') !== -1) continue;
          if (lower.indexOf('sample') !== -1) continue;
          if (lower.indexOf('thumb') !== -1) continue;
          var sz = parseInt(f.size, 10);
          if (!isFinite(sz) || sz < minSize || sz > maxSize) continue;
          mp4s.push({ name: f.name, size: sz });
        }
        // Largest file first — usually the best-quality master upload.
        mp4s.sort(function (a, b) { return b.size - a.size; });
        var urls = mp4s.map(function (f) {
          return 'https://archive.org/download/' + encodeURIComponent(identifier) + '/' + encodeURIComponent(f.name);
        });
        console.log('[recovery] ' + identifier + ' has ' + urls.length + ' playable mp4 candidate(s)');
        return urls;
      })
      .catch(function (e) {
        console.log('[recovery] metadata error for ' + identifier + ': ' + (e && e.message));
        return [];
      });
  }

  // Attach one-shot listeners to the video element, set src, wait for
  // loadedmetadata or error or a hard timeout, then detach. Resolves true
  // on success, false on failure. Crucial that the listeners detach on
  // settle so they don't fire on the *next* candidate's load.
  function tryLoadVideoUrl(url, timeoutMs) {
    return new Promise(function (resolve) {
      var settled = false;
      var to = setTimeout(function () {
        if (settled) return;
        settled = true;
        cleanup();
        console.log('[recovery] timeout after ' + timeoutMs + 'ms for ' + url);
        resolve(false);
      }, timeoutMs);
      function onLoad() {
        if (settled) return;
        settled = true;
        cleanup();
        console.log('[recovery] loadedmetadata fired for ' + url);
        resolve(true);
      }
      function onError() {
        if (settled) return;
        settled = true;
        cleanup();
        console.log('[recovery] error event fired for ' + url);
        resolve(false);
      }
      function cleanup() {
        clearTimeout(to);
        video.removeEventListener('loadedmetadata', onLoad);
        video.removeEventListener('error', onError);
      }
      video.addEventListener('loadedmetadata', onLoad);
      video.addEventListener('error', onError);
      video.src = url;
      try { video.load(); } catch (e) {}
    });
  }

  function runVideoRecovery(catalogEntry) {
    var meta = state.filmMeta || {};
    var title = meta.title || (catalogEntry && catalogEntry.title) || '';
    var year = meta.year || (catalogEntry && catalogEntry.year) || '';
    if (!title || !year) {
      console.log('[recovery] missing title/year, cannot run recovery');
      return Promise.resolve(false);
    }
    console.log('[recovery] starting for "' + title + '" (' + year + ')');

    var triedCount = 0;
    var pendingIdentifiers = [];
    var pendingCandidates = [];

    return searchArchiveOrgIdentifiers(title, year).then(function (ids) {
      if (!ids.length) return false;
      pendingIdentifiers = ids.slice();
      return processNextCandidate();
    });

    function processNextCandidate() {
      if (triedCount >= RECOVERY_MAX_CANDIDATES) {
        console.log('[recovery] reached max candidates (' + RECOVERY_MAX_CANDIDATES + '), giving up');
        return false;
      }
      if (!pendingCandidates.length) {
        // exhausted current identifier's candidates; move to next identifier
        if (!pendingIdentifiers.length) {
          console.log('[recovery] exhausted all identifiers, giving up');
          return false;
        }
        var nextId = pendingIdentifiers.shift();
        return fetchPlayableMp4s(nextId).then(function (urls) {
          pendingCandidates = urls;
          return processNextCandidate();
        });
      }
      var candidate = pendingCandidates.shift();
      triedCount++;
      console.log('[recovery] trying candidate ' + triedCount + '/' + RECOVERY_MAX_CANDIDATES + ': ' + candidate);
      return tryLoadVideoUrl(candidate, RECOVERY_TRY_TIMEOUT_MS).then(function (ok) {
        if (ok) {
          console.log('[recovery] SUCCESS — playable URL: ' + candidate);
          saveCachedOverride(slug, candidate);
          // Mutate the in-memory catalog entry so the rest of the session
          // sees the recovered URL too. Never written back to disk — that's
          // a server-side concern. The localStorage cache picks up the slack
          // for subsequent visits.
          if (catalogEntry) catalogEntry.video_url = candidate;
          showRecoveryToast('found a working source.');
          return true;
        }
        return processNextCandidate();
      });
    }
  }

  // Small one-line toast at the bottom of the player. Auto-hides after 4s.
  // Used by the recovery flow to confirm a working source was found, without
  // popping a modal or otherwise interrupting playback.
  var recoveryToastTimer = null;
  function showRecoveryToast(text) {
    if (!recoveryToast) return;
    recoveryToast.textContent = text;
    recoveryToast.hidden = false;
    // double rAF so the transition runs from opacity:0 → 1
    requestAnimationFrame(function () {
      requestAnimationFrame(function () { recoveryToast.classList.add('visible'); });
    });
    if (recoveryToastTimer) clearTimeout(recoveryToastTimer);
    recoveryToastTimer = setTimeout(function () {
      recoveryToast.classList.remove('visible');
      setTimeout(function () { recoveryToast.hidden = true; }, 300);
    }, 4000);
  }

  // ----- synthetic clock (used when no video file is present) -----
  // Lets us test the scene-matching + sidebar with a dummy playhead.

  var syntheticDuration = 0;
  var syntheticTime = 0;
  var syntheticPlaying = false;
  var syntheticInterval = null;

  function startSyntheticClock() {
    if (syntheticInterval) return;
    syntheticInterval = setInterval(function () {
      if (syntheticPlaying) {
        syntheticTime += 0.25;
        if (syntheticTime >= syntheticDuration) {
          syntheticTime = syntheticDuration;
          syntheticPlaying = false;
          updatePlayIcon();
          onPlayStateChange();
        }
        onTimeUpdate();
      }
    }, 250);
  }

  function getCurrentTime() {
    return state.videoAvailable ? (video.currentTime || 0) : syntheticTime;
  }
  function getDuration() {
    return state.videoAvailable ? (video.duration || 0) : syntheticDuration;
  }
  function isPlaying() {
    return state.videoAvailable ? (!video.paused && !video.ended) : syntheticPlaying;
  }
  function setCurrentTime(t) {
    if (state.videoAvailable) video.currentTime = t;
    else { syntheticTime = t; onTimeUpdate(); }
  }
  // Track whether the user has asked us to play but the video wasn't ready
  // yet. play() returns a Promise that rejects when the video has nothing
  // buffered (HAVE_NOTHING). Without this, the click is silently swallowed
  // and the user has to keep mashing the play button.
  var pendingPlay = false;

  function attemptPlay() {
    pendingPlay = true;
    var p = video.play();
    if (p && typeof p.then === 'function') {
      p.then(function () {
        pendingPlay = false;
      }).catch(function () {
        // Stay in pendingPlay; the canplay listener below retries.
      });
    }
  }

  // When the video buffers enough to start, honour any pending play intent.
  video.addEventListener('canplay', function () {
    if (pendingPlay && video.paused) {
      var p = video.play();
      if (p && typeof p.then === 'function') {
        p.then(function () { pendingPlay = false; }).catch(function () {});
      }
    }
  });

  function togglePlay() {
    if (state.videoAvailable) {
      if (video.paused) attemptPlay();
      else { video.pause(); pendingPlay = false; }
    } else {
      syntheticPlaying = !syntheticPlaying;
      updatePlayIcon();
      onPlayStateChange();
    }
  }

  // ----- control wiring -----

  playBtn.addEventListener('click', togglePlay);

  function onTimeUpdate() {
    var t = getCurrentTime();
    var d = getDuration();
    currentTimeEl.textContent = secondsToTimecode(t);
    if (d > 0) {
      var pct = (t / d) * 100;
      scrubberFill.style.width = pct + '%';
      scrubberThumb.style.left = pct + '%';
      scrubber.setAttribute('aria-valuenow', String(Math.round(pct)));
    }
    updateCurrentAnnotation();
  }

  function onPlayStateChange() {
    updatePlayIcon();
    applyViewMode();
  }

  function updatePlayIcon() {
    if (isPlaying()) {
      playIcon.setAttribute('d', 'M6 19h4V5H6v14zm8-14v14h4V5h-4z');
      playBtn.setAttribute('aria-label', 'pause');
    } else {
      playIcon.setAttribute('d', 'M8 5v14l11-7z');
      playBtn.setAttribute('aria-label', 'play');
    }
  }

  // Scrubber interaction
  var scrubbing = false;
  function scrubberPct(evt) {
    var rect = scrubber.getBoundingClientRect();
    var x = (evt.touches ? evt.touches[0].clientX : evt.clientX) - rect.left;
    return Math.max(0, Math.min(1, x / rect.width));
  }
  scrubber.addEventListener('mousedown', function (e) {
    scrubbing = true;
    var d = getDuration();
    if (d > 0) setCurrentTime(scrubberPct(e) * d);
  });
  window.addEventListener('mousemove', function (e) {
    if (!scrubbing) return;
    var d = getDuration();
    if (d > 0) setCurrentTime(scrubberPct(e) * d);
  });
  window.addEventListener('mouseup', function () { scrubbing = false; });
  scrubber.addEventListener('touchstart', function (e) {
    scrubbing = true;
    var d = getDuration();
    if (d > 0) setCurrentTime(scrubberPct(e) * d);
  }, { passive: true });
  scrubber.addEventListener('touchmove', function (e) {
    if (!scrubbing) return;
    var d = getDuration();
    if (d > 0) setCurrentTime(scrubberPct(e) * d);
  }, { passive: true });
  scrubber.addEventListener('touchend', function () { scrubbing = false; });
  scrubber.addEventListener('keydown', function (e) {
    var d = getDuration();
    if (!d) return;
    if (e.key === 'ArrowLeft') setCurrentTime(Math.max(0, getCurrentTime() - 5));
    else if (e.key === 'ArrowRight') setCurrentTime(Math.min(d, getCurrentTime() + 5));
  });

  // Volume
  volumeSlider.addEventListener('input', function () {
    video.volume = parseFloat(volumeSlider.value);
    video.muted = video.volume === 0;
  });
  muteBtn.addEventListener('click', function () {
    video.muted = !video.muted;
    if (video.muted) volumeSlider.value = '0';
    else { video.volume = 1; volumeSlider.value = '1'; }
  });

  // Fullscreen. Three code paths in priority order:
  //   1. Standard Fullscreen API on the player wrap (desktop Chrome/Firefox,
  //      Safari 18+). Keeps our custom controls overlay on the fullscreen
  //      surface.
  //   2. -webkit-prefixed Fullscreen API on the wrap (older Safari desktop).
  //   3. video.webkitEnterFullscreen() — iOS Safari only, which refuses to
  //      fullscreen arbitrary elements but DOES fullscreen <video> elements
  //      directly using its native player (and auto-rotates to landscape).
  //      On iOS we lose our custom controls inside fullscreen, which is
  //      fine — iOS native video controls are what users expect there.
  fullscreenBtn.addEventListener('click', function () {
    var fsEl = document.fullscreenElement || document.webkitFullscreenElement;
    if (fsEl) {
      if (document.exitFullscreen) document.exitFullscreen();
      else if (document.webkitExitFullscreen) document.webkitExitFullscreen();
      return;
    }
    if (playerWrap.requestFullscreen) {
      playerWrap.requestFullscreen().catch(function () {});
      return;
    }
    if (playerWrap.webkitRequestFullscreen) {
      playerWrap.webkitRequestFullscreen();
      return;
    }
    // iOS Safari fallback: native video fullscreen
    if (video && video.webkitEnterFullscreen) {
      try { video.webkitEnterFullscreen(); } catch (e) {}
    }
  });

  // Mode toggles (bottom player controls bar only — the sidebar copies were
  // removed as duplicates of the wordmark/buttons that already live elsewhere).
  viewModeBtn.addEventListener('click', toggleViewMode);
  reviewModeBtn.addEventListener('click', toggleReviewMode);

  function toggleViewMode() {
    state.viewMode = state.viewMode === 'pause' ? 'always' : 'pause';
    try { localStorage.setItem(LS_VIEW_MODE, state.viewMode); } catch (e) {}
    applyViewMode();
  }

  function toggleReviewMode() {
    state.reviewMode = !state.reviewMode;
    applyReviewMode();
  }

  function applyViewMode() {
    viewModeBtn.textContent = state.viewMode;
    viewModeBtn.classList.toggle('active', state.viewMode === 'always');
    var hide = (state.viewMode === 'pause' && isPlaying());
    sidebar.classList.toggle('hidden-mode', hide);
  }

  function applyReviewMode() {
    reviewModeBtn.textContent = state.reviewMode ? 'review on' : 'review off';
    reviewModeBtn.classList.toggle('active', state.reviewMode);
    document.body.classList.toggle('review-mode', state.reviewMode);
    reviewLegend.hidden = !state.reviewMode;
  }

  // Controls auto-hide
  var hideTimer = null;
  function showControls() {
    playerControls.classList.remove('hidden');
    clearTimeout(hideTimer);
    hideTimer = setTimeout(function () {
      if (isPlaying()) playerControls.classList.add('hidden');
    }, 3000);
  }
  playerWrap.addEventListener('mousemove', showControls);
  playerWrap.addEventListener('mouseleave', function () {
    if (isPlaying()) playerControls.classList.add('hidden');
  });
  showControls();

  // ----- sidebar render -----

  function renderSidebar() {
    var scenes = (state.annotations && state.annotations.scenes) || [];
    if (!scenes.length) {
      sidebarScroll.innerHTML = '<div class="sidebar-empty">no annotations yet for this film.</div>';
      return;
    }

    var html = '';
    state.flatAnns.forEach(function (entry, flatIdx) {
      var scene = entry.scene;
      var ann = entry.ann;
      var key = scene.scene_id + '|' + entry.annIdx;
      var isFirstInScene = isFirstAnnInScene(flatIdx);
      if (isFirstInScene) {
        html +=
          '<div class="scene-header">' +
            '<span>' + escapeHtml(scene.location || 'scene') + '</span>' +
            '<span class="scene-time">' + escapeHtml(scene.start_time) + '</span>' +
          '</div>' +
          (scene.summary ? '<div class="scene-summary">' + escapeHtml(scene.summary) + '</div>' : '');
      }

      var edit = state.reviewEdits[key] || {};
      var reviewClass = '';
      if (edit.action === 'keep') reviewClass = ' review-keep';
      else if (edit.action === 'cut') reviewClass = ' review-cut';
      else if (edit.action === 'rewrite') reviewClass = ' review-rewrite';

      var catClass = ann.category ? ' cat-' + escapeHtml(ann.category) : '';
      var confClass = ann.confidence ? ' confidence-' + escapeHtml(ann.confidence) : '';
      var spoilerHidden = (ann.spoiler_safe === false && !state.spoilerRevealed[key]);

      html +=
        '<div class="annotation' + catClass + reviewClass + '" data-idx="' + flatIdx + '" data-key="' + escapeHtml(key) + '">' +
          '<div class="ann-header">' +
            '<span class="ann-title">' + escapeHtml(ann.title) + '</span>' +
            (ann.category ? '<span class="ann-label">' + escapeHtml(ann.category) + '</span>' : '') +
            (ann.confidence ? '<span class="ann-label' + confClass + '">' + escapeHtml(ann.confidence) + '</span>' : '') +
          '</div>' +
          '<div class="ann-body' + (spoilerHidden ? ' spoiler-hidden' : '') + '">' + escapeHtml(ann.body) + '</div>' +
          (spoilerHidden ? '<button type="button" class="spoiler-reveal" data-key="' + escapeHtml(key) + '">show spoiler</button>' : '') +
          '<div class="ann-footer">' +
            '<button type="button" class="review-btn" data-action="keep" data-key="' + escapeHtml(key) + '">keep</button>' +
            '<button type="button" class="review-btn" data-action="cut" data-key="' + escapeHtml(key) + '">cut</button>' +
            '<button type="button" class="review-btn" data-action="rewrite" data-key="' + escapeHtml(key) + '">rewrite</button>' +
            (edit.action === 'rewrite'
              ? '<textarea class="rewrite-field" data-key="' + escapeHtml(key) + '" placeholder="what should change?">' + escapeHtml(edit.rewrite_note || '') + '</textarea>'
              : '') +
          '</div>' +
        '</div>';
    });

    sidebarScroll.innerHTML = html;
    wireSidebarEvents();
    updateCurrentAnnotation();
  }

  function isFirstAnnInScene(flatIdx) {
    if (flatIdx === 0) return true;
    return state.flatAnns[flatIdx - 1].scene !== state.flatAnns[flatIdx].scene;
  }

  function wireSidebarEvents() {
    sidebarScroll.querySelectorAll('.spoiler-reveal').forEach(function (btn) {
      btn.addEventListener('click', function (e) {
        e.stopPropagation();
        state.spoilerRevealed[btn.dataset.key] = true;
        renderSidebar();
      });
    });
    sidebarScroll.querySelectorAll('.review-btn').forEach(function (btn) {
      btn.addEventListener('click', function (e) {
        e.stopPropagation();
        setReviewAction(btn.dataset.key, btn.dataset.action);
      });
    });
    sidebarScroll.querySelectorAll('.rewrite-field').forEach(function (tf) {
      tf.addEventListener('input', function () {
        var key = tf.dataset.key;
        if (!state.reviewEdits[key]) state.reviewEdits[key] = { action: 'rewrite' };
        state.reviewEdits[key].rewrite_note = tf.value;
        persistEdits();
      });
      tf.addEventListener('click', function (e) { e.stopPropagation(); });
      tf.addEventListener('keydown', function (e) { e.stopPropagation(); });
    });
    sidebarScroll.querySelectorAll('.annotation').forEach(function (el) {
      el.addEventListener('click', function () {
        if (!el.classList.contains('collapsed')) return;
        var idx = parseInt(el.dataset.idx, 10);
        var entry = state.flatAnns[idx];
        if (entry) setCurrentTime(entry.tSec);
      });
    });
  }

  function setReviewAction(key, action) {
    var existing = state.reviewEdits[key] || {};
    if (existing.action === action && action !== 'rewrite') {
      delete state.reviewEdits[key];
    } else {
      state.reviewEdits[key] = {
        action: action,
        rewrite_note: action === 'rewrite' ? (existing.rewrite_note || '') : null
      };
    }
    persistEdits();
    renderSidebar();
  }

  function persistEdits() {
    try { localStorage.setItem(LS_REVIEW_EDITS, JSON.stringify(state.reviewEdits)); } catch (e) {}
  }

  // ----- mobile single-annotation card -----
  //
  // On ≤600px viewports the sidebar shows ONE annotation at a time instead
  // of the scrollable list. The visible card tracks the current scene
  // automatically (via the playhead) and the user can step through multiple
  // annotations within a scene using the prev/next arrows below the card.
  //
  // This function is called from updateCurrentAnnotation() on every
  // onTimeUpdate and from renderSidebar() after the initial load. It bails
  // out if the viewport isn't mobile (matchMedia check), and further bails
  // out if the scene hasn't changed since the last call, so it's cheap to
  // call frequently.

  function renderMobileAnnotation() {
    if (!mobileAnn || !mobileMQ.matches) return;
    if (!state.annotations) return;
    var scenes = state.annotations.scenes || [];
    if (!scenes.length) return;

    // Find the scene whose time window contains the playhead
    var t = getCurrentTime();
    var sceneIdx = -1;
    for (var i = 0; i < scenes.length; i++) {
      var s = scenes[i];
      var start = timecodeToSeconds(s.start_time);
      var end = timecodeToSeconds(s.end_time);
      if (t >= start && t <= end) { sceneIdx = i; break; }
    }
    // Before first scene → scene 0; after last scene → last scene
    if (sceneIdx < 0) {
      sceneIdx = t < timecodeToSeconds(scenes[0].start_time) ? 0 : scenes.length - 1;
    }

    // If scene changed, reset the local annotation index to 0 and show card
    if (sceneIdx !== mobileAnnSceneIdxCache) {
      mobileAnnSceneIdxCache = sceneIdx;
      mobileAnnLocalIdx = 0;
      mobileAnn.hidden = false;
    }

    var scene = scenes[sceneIdx];
    mobileAnnSceneLocation.textContent = scene.location || 'scene';
    mobileAnnSceneTime.textContent = scene.start_time || '';
    mobileAnnSceneSummary.textContent = scene.summary || '';

    var anns = scene.annotations || [];
    if (anns.length === 0) {
      mobileAnnBody.innerHTML = '<div class="mobile-ann-empty">no annotations for this scene</div>';
      mobileAnnNav.hidden = true;
      return;
    }

    mobileAnnLocalIdx = Math.max(0, Math.min(mobileAnnLocalIdx, anns.length - 1));
    var ann = anns[mobileAnnLocalIdx];
    var catClass = ann.category ? ' cat-' + escapeHtml(ann.category) : '';
    var confClass = ann.confidence ? ' confidence-' + escapeHtml(ann.confidence) : '';
    mobileAnnBody.innerHTML =
      '<div class="annotation' + catClass + '">' +
        '<div class="ann-header">' +
          '<span class="ann-title">' + escapeHtml(ann.title) + '</span>' +
          (ann.category ? '<span class="ann-label">' + escapeHtml(ann.category) + '</span>' : '') +
          (ann.confidence ? '<span class="ann-label' + confClass + '">' + escapeHtml(ann.confidence) + '</span>' : '') +
        '</div>' +
        '<div class="ann-body">' + escapeHtml(ann.body) + '</div>' +
      '</div>';

    if (anns.length > 1) {
      mobileAnnNav.hidden = false;
      mobileAnnCounter.textContent = (mobileAnnLocalIdx + 1) + ' of ' + anns.length;
      mobileAnnPrev.disabled = mobileAnnLocalIdx === 0;
      mobileAnnNext.disabled = mobileAnnLocalIdx === anns.length - 1;
    } else {
      mobileAnnNav.hidden = true;
    }
  }

  // Prev/next just bump the local annotation index; render reuses the
  // cached scene so its "scene changed → reset index" branch doesn't fire.
  if (mobileAnnPrev) {
    mobileAnnPrev.addEventListener('click', function () {
      if (mobileAnnLocalIdx > 0) {
        mobileAnnLocalIdx--;
        renderMobileAnnotation();
      }
    });
  }
  if (mobileAnnNext) {
    mobileAnnNext.addEventListener('click', function () {
      mobileAnnLocalIdx++;
      renderMobileAnnotation();
    });
  }
  // Re-render on viewport resize across the 600px boundary (rotation, etc.)
  if (mobileMQ.addEventListener) {
    mobileMQ.addEventListener('change', function () {
      mobileAnnSceneIdxCache = -1; // force full re-render next tick
      renderMobileAnnotation();
    });
  }

  function updateCurrentAnnotation() {
    if (!state.flatAnns.length) return;
    renderMobileAnnotation(); // cheap no-op on desktop + scene-unchanged
    var t = getCurrentTime();
    var idx = computeCurrentAnn(t);
    if (idx === state.currentAnnIdx) return;
    state.currentAnnIdx = idx;

    var currentScene = idx >= 0 ? state.flatAnns[idx].scene : null;

    sidebarScroll.querySelectorAll('.annotation').forEach(function (el) {
      var i = parseInt(el.dataset.idx, 10);
      var entry = state.flatAnns[i];
      var sameScene = currentScene && entry.scene === currentScene;
      var isCurrent = (i === idx);
      el.classList.toggle('current', isCurrent);
      el.classList.toggle('collapsed', sameScene && !isCurrent);
      // annotations in other scenes remain expanded so the user can browse them.
    });

    if (idx >= 0) {
      var el = sidebarScroll.querySelector('.annotation[data-idx="' + idx + '"]');
      if (el) {
        var top = el.offsetTop - 12;
        sidebarScroll.scrollTo({ top: top, behavior: 'smooth' });
      }
    }
  }

  // ----- review-mode keyboard shortcuts -----

  document.addEventListener('keydown', function (e) {
    if (!state.reviewMode) return;
    var tag = (e.target && e.target.tagName) || '';
    if (tag === 'TEXTAREA' || tag === 'INPUT') return;
    var key = e.key.toLowerCase();
    if (['k', 'c', 'r', 'n', 'p'].indexOf(key) === -1) return;
    e.preventDefault();
    if (key === 'n') { jumpAnnotation(+1); return; }
    if (key === 'p') { jumpAnnotation(-1); return; }
    if (state.currentAnnIdx < 0) return;
    var entry = state.flatAnns[state.currentAnnIdx];
    var annKey = entry.scene.scene_id + '|' + entry.annIdx;
    if (key === 'k') setReviewAction(annKey, 'keep');
    else if (key === 'c') setReviewAction(annKey, 'cut');
    else if (key === 'r') setReviewAction(annKey, 'rewrite');
  });

  function jumpAnnotation(delta) {
    if (!state.flatAnns.length) return;
    var next = state.currentAnnIdx + delta;
    if (next < 0) next = 0;
    if (next >= state.flatAnns.length) next = state.flatAnns.length - 1;
    setCurrentTime(state.flatAnns[next].tSec);
  }

  // ----- export edits -----

  exportBtn.addEventListener('click', function () {
    var edits = [];
    Object.keys(state.reviewEdits).forEach(function (key) {
      var parts = key.split('|');
      var sceneId = parts[0];
      var annIdx = parseInt(parts[1], 10);
      var edit = state.reviewEdits[key];
      edits.push({
        scene_id: sceneId,
        annotation_index: annIdx,
        action: edit.action,
        rewrite_note: edit.rewrite_note == null ? null : edit.rewrite_note
      });
    });
    var payload = {
      exported_at: new Date().toISOString(),
      film_slug: state.slug,
      edits: edits
    };
    var blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'edits.json';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 0);
  });

  // initial render tick
  onTimeUpdate();
})();
