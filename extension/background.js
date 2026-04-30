// macguffans background service worker
// v0.1.0 — local only, no network, no telemetry
//
// The content script does all the heavy lifting. This service worker
// exists to satisfy the manifest and to log install/update events.

chrome.runtime.onInstalled.addListener((details) => {
  console.log('[macguffans] installed:', details.reason);
});
