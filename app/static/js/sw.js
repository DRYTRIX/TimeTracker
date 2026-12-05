/* TimeTracker service worker — cache static assets; never intercept /api/* (session + token auth). */
const CACHE_NAME = 'timetracker-v1-ui2';

const PRECACHE_URLS = [
  '/offline',
  '/static/manifest.json',
  '/static/dist/output.css',
  '/static/enhanced-ui.js',
  '/static/charts.js',
  '/static/interactions.js',
  '/static/images/timetracker-logo.svg',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE_NAME);
      try {
        await cache.addAll(PRECACHE_URLS);
      } catch (e) {
        console.warn('[SW] precache partial failure', e);
      }
      self.skipWaiting();
    })()
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys.map((k) => {
          if (k !== CACHE_NAME) return caches.delete(k);
          return undefined;
        })
      );
      await self.clients.claim();
    })()
  );
});

function isSameOrigin(url) {
  return url.origin === self.location.origin;
}

async function cacheFirst(request) {
  const cache = await caches.open(CACHE_NAME);
  const cached = await cache.match(request);
  if (cached) return cached;
  try {
    const response = await fetch(request);
    if (response.ok && request.method === 'GET') {
      const clone = response.clone();
      try {
        await cache.put(request, clone);
      } catch (_) {}
    }
    return response;
  } catch (e) {
    // Real network error (not a fake 503) so callers / reconnect logic can recover.
    return Response.error();
  }
}

// Script/style URLs are not content-hashed, so cache-first would pin old code next to new templates.
async function networkFirstAsset(request) {
  const cache = await caches.open(CACHE_NAME);
  try {
    const response = await fetch(request);
    if (response.ok) {
      try {
        await cache.put(request, response.clone());
      } catch (_) {}
    }
    return response;
  } catch (e) {
    const cached = await cache.match(request);
    return cached || Response.error();
  }
}

async function networkFirstDocument(request) {
  try {
    return await fetch(request);
  } catch (_) {
    const fallback = await caches.match('/offline');
    if (fallback) return fallback;
    return new Response(
      '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Offline</title></head><body><p>You are offline.</p></body></html>',
      { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } }
    );
  }
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') {
    return;
  }
  let url;
  try {
    url = new URL(request.url);
  } catch (_) {
    return;
  }
  if (!isSameOrigin(url)) {
    return;
  }

  const path = url.pathname;

  // Never intercept API or health probes — let the browser surface genuine network
  // failures (stale keep-alive after tab idle) instead of synthesizing 503 offline.
  // Covers /api/*, /api/v1/*, /api/health, and /_health.
  if (path.startsWith('/api/') || path === '/_health') {
    return;
  }

  if (path.startsWith('/static/')) {
    const isCode = /\.(?:js|mjs|css)$/.test(path);
    event.respondWith(isCode ? networkFirstAsset(request) : cacheFirst(request));
    return;
  }

  if (request.mode === 'navigate' || request.destination === 'document') {
    event.respondWith(networkFirstDocument(request));
    return;
  }
});

// ---------------------------------------------------------------------------
// Web Push (idle "Still working?" alerts + smart reminders)
// ---------------------------------------------------------------------------
self.addEventListener('push', (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (e) {
    data = { title: 'TimeTracker', message: event.data ? event.data.text() : '' };
  }
  const isIdle = data.kind === 'idle_timeout' || data.kind === 'idle_needs_review';
  const title = data.title || 'TimeTracker';
  const options = {
    body: data.message || '',
    tag: 'tt-' + (data.kind || 'note'),
    requireInteraction: isIdle,
    renotify: true,
    data: {
      url: (data.action && data.action.url) || '/',
      kind: data.kind || 'note',
      idle_notified_at: data.idle_notified_at || null,
    },
  };
  if (isIdle) {
    options.actions = [
      { action: 'still-working', title: 'I\'m still working' },
      { action: 'stop-timer', title: 'Stop timer' },
    ];
  }
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const info = event.notification.data || {};
  const base = info.url || '/';

  const resolveReview = (action) =>
    fetch('/api/timer/review', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ action }),
    }).catch(() => {});

  // Answer the idle check through the same idempotent endpoint as every other
  // client; the payload carries the check token so first-answer-wins applies.
  const resolveIdle = (answer, notifiedAt) =>
    fetch('/api/timer/idle-response', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ answer, notified_at: notifiedAt }),
    }).catch(() => {});

  if (info.kind === 'idle_timeout') {
    if (event.action === 'still-working') {
      event.waitUntil(resolveIdle('yes', info.idle_notified_at));
      return;
    }
    if (event.action === 'stop-timer') {
      event.waitUntil(resolveIdle('stop', info.idle_notified_at));
      return;
    }
  }

  if (info.kind === 'idle_needs_review') {
    if (event.action === 'still-working') {
      event.waitUntil(resolveReview('continue'));
      return;
    }
    if (event.action === 'stop-timer') {
      event.waitUntil(resolveReview('keep'));
      return;
    }
  }

  event.waitUntil(
    (async () => {
      const clientList = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
      for (const client of clientList) {
        try {
          const cUrl = new URL(client.url);
          if (cUrl.origin === self.location.origin && 'focus' in client) {
            await client.focus();
            if ('navigate' in client) {
              try { await client.navigate(base); } catch (e) {}
            }
            return;
          }
        } catch (e) {}
      }
      await self.clients.openWindow(base);
    })()
  );
});
