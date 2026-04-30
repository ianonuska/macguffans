// macguffans popup — shows detection status for the active tab

(async function () {
  const statusEl = document.getElementById('status');
  const statsEl = document.getElementById('stats');
  const sceneCountEl = document.getElementById('sceneCount');
  const annotationCountEl = document.getElementById('annotationCount');
  const currentSceneEl = document.getElementById('currentScene');
  const openBtn = document.getElementById('openSidebar');

  function setStatus(html) {
    statusEl.innerHTML = html;
  }

  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.url) {
      setStatus('<div class="popup-status-label">no active tab</div>');
      return;
    }
    if (!/amazon\.com|primevideo\.com/.test(tab.url)) {
      setStatus('<div class="popup-status-label">not on prime video</div>'
        + '<div class="popup-status-hint">navigate to Interstellar on Prime Video</div>');
      return;
    }

    let response = null;
    try {
      response = await chrome.tabs.sendMessage(tab.id, { type: 'getState' });
    } catch (e) {
      // Content script not yet loaded or injected
    }

    if (!response) {
      setStatus('<div class="popup-status-label">content script not loaded</div>'
        + '<div class="popup-status-hint">reload the prime video tab</div>');
      return;
    }

    if (response.currentFilm === 'interstellar') {
      setStatus(
        '<div class="popup-status-label popup-status-active">watching</div>'
        + '<div class="popup-status-film">Interstellar (2014)</div>'
      );
      sceneCountEl.textContent = response.sceneCount || '—';
      annotationCountEl.textContent = response.totalAnnotations || '—';
      currentSceneEl.textContent = response.currentSceneIndex >= 0 ? (response.currentSceneIndex + 1) : '—';
      statsEl.hidden = false;
      openBtn.disabled = false;
      openBtn.addEventListener('click', async () => {
        try {
          await chrome.tabs.sendMessage(tab.id, { type: 'showSidebar' });
        } catch (e) {}
        window.close();
      });
    } else {
      setStatus('<div class="popup-status-label">no film detected</div>'
        + '<div class="popup-status-hint">navigate to Interstellar on prime video</div>');
    }
  } catch (e) {
    setStatus('<div class="popup-status-label">error</div>'
      + '<div class="popup-status-hint">' + String(e.message || e).slice(0, 80) + '</div>');
  }
})();
