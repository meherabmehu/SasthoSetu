/* Boilerplate every page repeats: font preload, chrome, footer, i18n. */
import { i18n } from './i18n.js';
import { renderChrome, renderFooter } from './ui.js';

export function bootstrap(active) {
  renderChrome({ active });
  renderFooter();
  i18n.apply();
  registerServiceWorker();
  if (['index.html', 'about.html', 'verify.html'].includes(active)) return;

  const demo = document.createElement('aside');
  demo.className = 'demo-notice';
  demo.setAttribute('role', 'note');
  const renderNotice = () => {
    const description = i18n.lang === 'bn'
      ? 'ডেমো/স্যান্ডবক্স: কোনো আসল টাকা, SMS বা IVR পাঠানো হয় না। হাসপাতালের শয্যা/OT, ফার্মেসির মজুদ/দাম ও যাচাই-স্ট্যাটাস লাইভ যাচাইকৃত তথ্য নয়। AI ফল রোগ নির্ণয় নয়—জরুরি বিপদে এখনই নিকটস্থ হাসপাতালে যান বা ৯৯৯-এ কল করুন।'
      : 'Demo/sandbox: no real money, SMS or IVR is delivered. Hospital bed/OT capacity, pharmacy stock/prices and verification badges are not verified live data. AI is not a diagnosis; for an emergency, go to the nearest hospital or call 999.';
    const details = document.createElement('details');
    details.open = !document.body.classList.contains('care-page') &&
      !['index.html', 'index.html?view=care', 'login.html'].includes(active);
    const summary = document.createElement('summary');
    summary.textContent = i18n.lang === 'bn' ? 'ডেমোর সীমাবদ্ধতা' : 'Demo limitations';
    details.append(summary, description);
    const emergency = document.createElement('a');
    emergency.href = 'tel:999';
    emergency.textContent = i18n.t('emergency.short');
    demo.replaceChildren(details, emergency);
  };
  renderNotice();
  window.addEventListener('languagechange', renderNotice);
  document.querySelector('main')?.prepend(demo);
}

export function registerServiceWorker() {
  // Requires a secure context; skipped silently when opened over plain http
  // from a file server during development.
  if (!('serviceWorker' in navigator)) return;
  if (!window.isSecureContext) return;
  navigator.serviceWorker.register('service-worker.js', { updateViaCache: 'none' }).catch(() => {
    // Offline support is an enhancement; failing to register must not break
    // the page.
  });
}
