const CACHE_NAME = 'my-singing-nico-v3';

function isHtmlContentType(response) {
  const ct = (response.headers.get('content-type') || '').toLowerCase();
  return ct.includes('text/html');
}

const APP_SHELL_ASSETS = [
  './',
  './index.html',
  './manifest.webmanifest',
  './favicon.png',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './assets/fonts/fonts.css',
];

function isCacheFirstAsset(url) {
  const path = url.pathname;
  return (
    path.includes('/assets/fonts/') ||
    path.includes('/assets/sprites/') ||
    path.includes('/assets/island/') ||
    path.includes('/assets/audio/') ||
    path.includes('/icons/') ||
    /\.(?:png|jpg|jpeg|webp|svg|woff2?|ttf|otf|m4a|mp3|ogg|css|js)$/i.test(path)
  );
}

function isNetworkFirstRequest(request, url) {
  const accept = request.headers.get('accept') || '';
  return (
    request.mode === 'navigate' ||
    accept.includes('text/html') ||
    url.pathname.endsWith('.html') ||
    url.pathname.endsWith('manifest.webmanifest') ||
    url.pathname.endsWith('/')
  );
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then((cache) =>
        Promise.allSettled(
          APP_SHELL_ASSETS.map((asset) =>
            cache.add(new Request(asset, { cache: 'reload' })).catch(() => undefined)
          )
        )
      )
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== CACHE_NAME && key.startsWith('my-singing-nico-'))
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return;
  // Avoid caching partial byte-range audio requests directly
  if (request.headers.has('range')) return;

  if (isNetworkFirstRequest(request, url)) {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response && response.ok && response.type === 'basic') {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() =>
          caches.match(request).then(
            (cached) =>
              cached ||
              caches.match('./index.html') ||
              new Response('Offline — please reconnect to wake the island!', {
                status: 503,
                headers: { 'Content-Type': 'text/plain; charset=utf-8' },
              })
          )
        )
    );
    return;
  }

  if (isCacheFirstAsset(url)) {
    event.respondWith(
      caches.open(CACHE_NAME).then((cache) =>
        cache.match(request).then((cached) => {
          if (cached && !isHtmlContentType(cached)) {
            return cached;
          }
          if (cached && isHtmlContentType(cached)) {
            cache.delete(request).catch(() => undefined);
          }
          return fetch(request)
            .then((response) => {
              if (response && response.ok && response.type === 'basic' && !isHtmlContentType(response)) {
                const copy = response.clone();
                cache.put(request, copy);
                return response;
              }
              if (response && isHtmlContentType(response)) {
                return new Response('', { status: 404, statusText: 'Not Found' });
              }
              return response;
            })
            .catch(() => new Response('', { status: 504, statusText: 'Offline' }));
        })
      )
    );
  }
});
