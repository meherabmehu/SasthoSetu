import { i18n } from './i18n.js';

export function locateForSearch(status) {
  const bangla = i18n.lang === 'bn';
  const unavailable = () => {
    status.textContent = bangla ? 'অবস্থান পাওয়া যায়নি। জেলা দিয়ে খুঁজুন।' : 'Location unavailable. Search by district.';
    return null;
  };
  if (!navigator.geolocation) return Promise.resolve(unavailable());
  status.textContent = i18n.t('rec.locating');
  return new Promise((resolve) => navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      status.textContent = bangla ? 'অবস্থান পাওয়া গেছে। কাছের ফল দেখানো হবে।' : 'Location found. Results use the selected radius.';
      resolve({ latitude: coords.latitude, longitude: coords.longitude });
    },
    () => resolve(unavailable()),
    { timeout: 8000, maximumAge: 120000 },
  ));
}

export function mapLink({ latitude, longitude }) {
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return '';
  const params = new URLSearchParams({ mlat: latitude, mlon: longitude });
  return `https://www.openstreetmap.org/?${params}#map=17/${latitude}/${longitude}`;
}

export function telephoneLink(phone) {
  const dial = String(phone || '').replace(/[\s().-]/g, '');
  return /^\+?\d{4,15}$/.test(dial) ? `tel:${dial}` : '';
}
