const APP_VERSION = '3.7.1';
const CACHE_NAME = `edumind-static-v${APP_VERSION}`;
const DATA_CACHE_NAME = `edumind-data-v${APP_VERSION}`;

const STATIC_ASSETS = [
  '/',
  '/static/index.html',
  '/static/css/style.css',
  '/static/js/lib/tailwindcss.js',
  '/static/js/lib/chart.js',
  '/static/js/lib/lucide.js',
  '/static/js/app.js',
  '/static/js/dashboard.js',
  '/static/js/qa.js',
  '/static/js/quiz.js',
  '/static/manifest.json'
];

self.addEventListener('install', (evt) => {
  evt.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(STATIC_ASSETS);
    })
  );
  self.skipWaiting();
});

self.addEventListener('activate', (evt) => {
  evt.waitUntil(
    caches.keys().then((keyList) => {
      return Promise.all(keyList.map((key) => {
        if (key !== CACHE_NAME && key !== DATA_CACHE_NAME) {
          return caches.delete(key);
        }
      }));
    })
  );
  self.clients.claim();
});

self.addEventListener('fetch', (evt) => {
  const url = new URL(evt.request.url);

  // API calls: Network first, fallback to cache (if any)
  if (url.pathname.startsWith('/api') || 
      url.pathname.startsWith('/dashboard') || 
      url.pathname.startsWith('/documents') || 
      url.pathname.startsWith('/quiz') || 
      url.pathname.startsWith('/review') || 
      url.pathname.startsWith('/tasks')) {
    evt.respondWith(
      fetch(evt.request)
        .then((response) => {
          // If it's a GET request, we can cache it
          if (evt.request.method === 'GET' && response.status === 200) {
            const clone = response.clone();
            caches.open(DATA_CACHE_NAME).then((cache) => {
              cache.put(evt.request, clone);
            });
          }
          return response;
        })
        .catch(() => {
          return caches.match(evt.request);
        })
    );
    return;
  }

  // Static assets: Cache first, fallback to network
  evt.respondWith(
    caches.match(evt.request).then((response) => {
      return response || fetch(evt.request);
    })
  );
});
