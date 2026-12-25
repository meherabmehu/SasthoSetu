/* SasthoSetu service worker.
 *
 * Strategy is chosen per request type, because the right trade-off differs:
 *
 *   App shell (HTML, CSS, JS)  revalidate online, use the shell cache offline.
 *
 *   API reads                  network only, never persisted by this worker.
 *     The app owns encrypted, expiring, account-scoped offline storage.
 *
 *   API writes                 never cached; the app queues them itself.
 */
/* Raising this discards the previous caches on activate. It must be raised
 * whenever the shell list or the caching rules change, otherwise a returning
 * visitor keeps being served the old app from their own disk. */
const VERSION = 'v53';
const SHELL_CACHE = `sasthosetu-shell-${VERSION}`;
const DATA_CACHE = `sasthosetu-data-${VERSION}`;

const SHELL_ASSETS = [
  'index.html',
  'business-impact.html',
  'about.html',
  'assets/css/public.css',
  'assets/js/home.js',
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
  'manifest.webmanifest',
  'assets/icons/apple-touch-icon.png',
  'assets/icons/icon-192.png',
  'assets/icons/icon-512.png',
  'assets/icons/icon-maskable-512.png',
  'assets/icons/sasthosetu.png',

  'assets/css/design-system.css',
  'assets/css/layout.css',
  'assets/css/verify.css',
  'assets/css/triage.css',
  'assets/images/home-voice.jpg',
  'assets/images/home-clinic.jpg',
  'assets/images/home-family.jpg',
  'assets/js/i18n.js',
  'assets/js/api.js',
  'assets/js/ui.js',
  'assets/js/page.js',
  'assets/js/page.js?v=51',
  'assets/js/local-search.js',
  'assets/js/voice-input.js',
  'assets/js/icons.js',
  'assets/js/booking.js',
  'assets/js/directory.js',
  'assets/js/prescription.js',
  'assets/js/screening.js',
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
            .filter((key) => /^sasthosetu-(?:shell|data)-/.test(key)
              && key !== SHELL_CACHE && key !== DATA_CACHE)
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
  if (url.origin === self.location.origin && ['/docs', '/docs.html', '/docs-admin.html'].includes(url.pathname)) {
    return; // Documentation publication and editing require an online check.
  }

  if (isApiRequest(url)) {
    // Sensitive responses are never persisted by the worker. The app owns
    // encrypted, expiring, session-scoped offline storage instead.
    event.respondWith(fetch(request, { cache: 'no-store' }));
    return;
  }

  if (url.origin !== self.location.origin) return;

  const navigation = request.mode === 'navigate';
  const revalidate = navigation || ['script', 'style', 'worker'].includes(request.destination);
  const cached = caches.open(SHELL_CACHE).then((cache) => cache.match(request));
  if (!revalidate) {
    event.respondWith(cached.then((hit) => hit || fetch(request)));
    return;
  }

  const network = fetch(request, { cache: 'no-cache' });
  event.waitUntil(network.then((response) => {
    if (!response.ok) return;
    const copy = response.clone();
    return caches.open(SHELL_CACHE).then((cache) => cache.put(request, copy));
  }).catch(() => {}));
  event.respondWith(network.catch(async () => {
    const hit = await cached;
    if (hit) return hit;
    if (navigation) return await caches.match('offline.html') || Response.error();
    return Response.error();
  }));
});
