/* SasthoSetu service worker.
 *
 * Strategy is chosen per request type, because the right trade-off differs:
 *
 *   App shell (HTML, CSS, JS)  cache first, revalidate in background.
 *     On 2G, waiting on the network before painting anything is the difference
 *     between a usable app and an abandoned one.
 *
 *   API reads                  network only, never persisted by this worker.
 *     The app owns encrypted, expiring, account-scoped offline storage.
 *
 *   API writes                 never cached; the app queues them itself.
 */
/* Raising this discards the previous caches on activate. It must be raised
 * whenever the shell list or the caching rules change, otherwise a returning
 * visitor keeps being served the old app from their own disk. */
const VERSION = 'v20';
const SHELL_CACHE = `sasthosetu-shell-${VERSION}`;
const DATA_CACHE = `sasthosetu-data-${VERSION}`;

const SHELL_ASSETS = [
  'index.html',
  'triage.html',
  'doctors.html',
  'recommend.html',
  'doctor-profile.html',
  'review.html',
  'hospitals.html',
  'hospital-detail.html',
  'map.html',
  'skin.html',
  'xray.html',
  'eye.html',
  'oral.html',
  'pharmacy.html',
  'verify.html',
  'appointments.html',
  'records.html',
  'login.html',
  'account.html',
  'account-action.html',
  'labs.html',
  'provider.html',
  'notifications.html',
  'consultations.html',
  'doctor-login.html',
  'staff-portal.html',
  'doctor.html',
  'doctor-schedule.html',
  'admin.html',
  'offline.html',
  'aibc-video.html',
  'aibc-ai-flow.html',
  'aibc-ai-governance.html',
  'aibc-ai-animated.html',
  'aibc-future-impact.html',
  'aibc-cartoon-problem.html',
  'aibc-cartoon-problem-v2.html',
  'aibc-cartoon-problem-v3.html',
  'aibc-cartoon-problem-v4.html',
  'aibc-cartoon-problem-v5.html',
  'aibc-cartoon-solution.html',
  'aibc-cartoon-solution-v2.html',
  'aibc-cartoon-solution-v3.html',
  'aibc-cartoon-solution-v4.html',
  'aibc-cartoon-solution-v5.html',
  'manifest.webmanifest',
  'assets/css/design-system.css',
  'assets/css/layout.css',
  'assets/js/i18n.js',
  'assets/js/api.js',
  'assets/js/ui.js',
  'assets/js/page.js',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      // A single missing asset must not abort the whole install, so each is
      // added independently.
      .then((cache) =>
        Promise.allSettled(SHELL_ASSETS.map((asset) => cache.add(asset)))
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
            .filter((key) => key !== SHELL_CACHE && key !== DATA_CACHE)
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

function isApiRequest(url) {
  return url.pathname.includes('/api/v1/');
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin === self.location.origin && ['/docs', '/docs.html'].includes(url.pathname)) {
    return; // Scheduled documentation must always use the server's publication decision.
  }

  if (isApiRequest(url)) {
    // Sensitive responses are never persisted by the worker. The app owns
    // encrypted, expiring, session-scoped offline storage instead.
    event.respondWith(fetch(request, { cache: 'no-store' }));
    return;
  }

  if (url.origin !== self.location.origin) return;

  event.respondWith(
    caches.match(request).then((cached) => {
      const network = fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(SHELL_CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => cached || caches.match('offline.html'));

      return cached || network;
    })
  );
});
