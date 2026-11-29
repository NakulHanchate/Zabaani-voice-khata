/* Zabaani Service Worker: offline app shell cache + latest GET /api/ledger snapshot */

const STATIC_CACHE = 'zabaani-static-v1';
const API_CACHE = 'zabaani-api-v1';
const FONT_CACHE = 'zabaani-fonts-v1';

const APP_SHELL_URLS = [
  '/',
  '/manifest.json',
  '/manifest.webmanifest',
  '/static/zabaani-icon.png',
  '/static/tailwind.css',
  '/static/styles.css',
  '/static/app.js',
  '/static/qr.js',
  '/static/vendor/qrcode.mjs',
  '/static/vendor/qrcode_UTF8.mjs',
  '/static/icons/logo.svg',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then((cache) => cache.addAll(APP_SHELL_URLS)).catch(() => undefined),
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((k) => k !== STATIC_CACHE && k !== API_CACHE && k !== FONT_CACHE)
            .map((k) => caches.delete(k)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin === 'https://fonts.googleapis.com' || url.origin === 'https://fonts.gstatic.com') {
    event.respondWith(
      caches.open(FONT_CACHE).then(async (cache) => {
        const cached = await cache.match(request);
        if (cached) {
          fetch(request)
            .then((fresh) => {
              if (fresh && (fresh.ok || fresh.type === 'opaque')) {
                cache.put(request, fresh).catch(() => undefined);
              }
            })
            .catch(() => undefined);
          return cached;
        }
        try {
          const fresh = await fetch(request);
          if (fresh && (fresh.ok || fresh.type === 'opaque')) {
            cache.put(request, fresh.clone()).catch(() => undefined);
          }
          return fresh;
        } catch {
          return new Response('', { status: 504, statusText: 'Font offline' });
        }
      }),
    );
    return;
  }

  if (url.origin !== self.location.origin) return;

  // Network-first for GET /api/ledger so fresh data caches and works offline
  if (url.pathname === '/api/ledger') {
    event.respondWith(
      fetch(request)
        .then((res) => {
          if (res.ok) {
            const copy = res.clone();
            caches.open(API_CACHE).then((cache) => cache.put(request, copy)).catch(() => undefined);
          } else if (res.status === 401) {
            caches.delete(API_CACHE).catch(() => undefined);
          }
          return res;
        })
        .catch(() => caches.open(API_CACHE).then((cache) => cache.match(request))),
    );
    return;
  }

  // Skip other /api/* requests (status, auth, recovery, etc.) from caching stale responses
  if (url.pathname.startsWith('/api/')) return;

  // Cache-first for static assets & app shell navigation
  if (request.mode === 'navigate' || url.pathname === '/' || url.pathname.startsWith('/static/') || url.pathname === '/manifest.webmanifest') {
    event.respondWith(
      caches.match(request).then((cached) => {
        if (cached) {
          // Background refresh static asset silently when online
          fetch(request)
            .then((fresh) => {
              if (fresh && fresh.ok) {
                caches.open(STATIC_CACHE).then((cache) => cache.put(request, fresh)).catch(() => undefined);
              }
            })
            .catch(() => undefined);
          return cached;
        }
        return fetch(request)
          .then((res) => {
            if (res && res.ok) {
              const copy = res.clone();
              caches.open(STATIC_CACHE).then((cache) => cache.put(request, copy)).catch(() => undefined);
            }
            return res;
          })
          .catch(() => (request.mode === 'navigate' ? caches.match('/') : Response.error()));
      }),
    );
  }
});
