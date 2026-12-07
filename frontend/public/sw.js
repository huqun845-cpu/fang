/* Offline support: the app shell and the last saved favourites stay readable without a connection.
   Nothing is ever sent from here; only GET requests are cached. */
const CACHE = 'fang-v1';
const OFFLINE_API = ['/api/backend/api/v1/stays/favorites', '/api/backend/api/v1/stays/jobs', '/api/backend/api/v1/admin/features', '/api/backend/api/v1/auth/me'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(['/stays', '/manifest.webmanifest', '/icons/icon-192.png'])).catch(() => undefined));
  self.skipWaiting();
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

async function networkFirst(req) {
  const cache = await caches.open(CACHE);
  try {
    const res = await fetch(req);
    if (res.ok) cache.put(req, res.clone());
    return res;
  } catch (err) {
    const hit = await cache.match(req, {ignoreSearch: req.mode === 'navigate'});
    if (hit) return hit;
    if (req.mode === 'navigate') { const shell = await cache.match('/stays'); if (shell) return shell; }
    throw err;
  }
}
async function cacheFirst(req) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(req);
  if (hit) return hit;
  const res = await fetch(req);
  if (res.ok) cache.put(req, res.clone());
  return res;
}

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/_next/static/') || url.pathname.startsWith('/icons/')) { e.respondWith(cacheFirst(req)); return; }
  if (req.mode === 'navigate' || OFFLINE_API.some(p => url.pathname.startsWith(p))) { e.respondWith(networkFirst(req)); return; }
});
