// Network-first service worker: always try the network so updates are picked
// up immediately; fall back to the cache when offline.
const CACHE = "treewise-v11";
const SHELL = [
  "/",
  "/manifest.json",
  "/static/css/style.css",
  "/static/js/app.js",
  "/static/js/i18n.js",
  "/static/js/theme.js",
  "/static/i18n/languages.json",
  "/static/i18n/en.json",
  "/static/i18n/es.json",
  "/static/i18n/fr.json",
  "/static/js/pwa.js",
  "/static/js/api.js",
  "/static/js/ui.js",
  "/static/js/landing.js",
  "/static/js/ledger.js",
  "/static/js/recent.js",
  "/static/js/auth.js",
  "/static/js/settings.js",
  "/static/js/ledgers.js",
  "/static/js/admin.js",
  "/icons/icon-tree.svg",
  "/icons/icon-tree-192.png",
  "/icons/icon-tree-512.png",
  "/icons/icon-tree-maskable-192.png",
  "/icons/icon-tree-maskable-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL))
      .catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return; // never cache API calls

  event.respondWith(
    fetch(req)
      .then((res) => {
        if (res && res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((cache) => cache.put(req, copy)).catch(() => {});
        }
        return res;
      })
      .catch(async () => {
        const cached = await caches.match(req);
        if (cached) return cached;
        if (req.mode === "navigate") {
          const fallback = await caches.match("/");
          if (fallback) return fallback;
        }
        return Response.error();
      })
  );
});
