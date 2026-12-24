import { i18n } from './i18n.js';
import { escapeHtml, formatBdt, skeletonList, errorState } from './ui.js';
import { icon } from './icons.js';
import { localDate, openBooking } from './booking.js';

const t = (en, bn) => i18n.lang === 'bn' ? bn : en;
const text = key => escapeHtml(i18n.t(key));
const specialtyNames = [
  'General Medicine', 'Cardiology', 'Pulmonology', 'Neurology',
  'Gastroenterology', 'Orthopedics', 'Gynaecology & Obstetrics',
  'Paediatrics', 'Dermatology', 'ENT', 'Urology', 'Ophthalmology',
  'Psychiatry', 'Endocrinology', 'Nephrology', 'Dentistry',
  'Emergency Medicine', 'Internal Medicine', 'Medicine',
];

function doctorCard(doctor, index) {
  const profile = 'doctor-profile.html?id=' + encodeURIComponent(doctor.doctor_id);
  const score = doctor.score_breakdown;
  const distance = doctor.distance_km == null ? '' : ' · ' + Number(doctor.distance_km) + ' km';
  const next = doctor.has_availability
    ? localDate(doctor.next_available_date) + ' · ' + escapeHtml(doctor.next_available_time)
    : t('No available times', 'খালি সময় নেই');
  const rating = doctor.review_count
    ? `★ ${Number(doctor.bayesian_rating).toFixed(1)} · ${Number(doctor.review_count)} ${text('rec.reviews')}
       ${doctor.verified_review_count ? ' · ' + Number(doctor.verified_review_count) + ' ' + text('rec.verified') : ''}`
    : text('rec.noReviews');
  return `<article class="doctor-row card">
    <div class="doctor-info">
      <div class="row">
        <h2><a href="${profile}">${escapeHtml(doctor.name || 'Doctor')}</a></h2>
        <span class="verified">${icon('verify')}${text('doctor.verified')}</span>
      </div>
      <p>${escapeHtml(doctor.specialization)} · ${Number(doctor.experience_years || 0)} ${text('doctor.years')}</p>
      <p class="muted">${escapeHtml(doctor.hospital_name)}${distance}</p>
      ${score ? `<p class="small">${rating}</p>` : ''}
      ${doctor.has_emergency ? `<p class="small">${text('hospital.emergency')}
        ${doctor.available_emergency_beds == null ? '' : ' · ' + t('Reported emergency beds','প্রতিবেদিত জরুরি শয্যা') + ' ' + Number(doctor.available_emergency_beds)}</p>` : ''}
      ${doctor.hospital_phone ? `<a class="small" href="tel:${escapeHtml(doctor.hospital_phone)}">${escapeHtml(doctor.hospital_phone)}</a>` : ''}
      ${score ? `<details class="small muted"><summary>${text('rec.whyRanked')}</summary>
        ${text('doctor.specialty')} ${Math.round(score.specialty * 100)}% ·
        ${text('hospital.distance')} ${Math.round(score.distance * 100)}% ·
        ${text('review.rating')} ${Math.round(score.rating * 100)}% ·
        ${text('doctor.nextSlot')} ${Math.round(score.availability * 100)}%
      </details>` : ''}
    </div>
    <div class="slot-summary">
      <strong>${text('doctor.fee')} · ${formatBdt(doctor.consultation_fee)}</strong>
      <div class="small muted">${text('doctor.nextSlot')} · ${t('Dhaka time','ঢাকা সময়')}</div>
      <div>${next}</div>
      <div class="row mt-4">
        <a class="btn btn-secondary" href="${profile}">${t('Profile','প্রোফাইল')}</a>
        <button type="button" class="btn bookBtn" data-index="${index}"
          data-doctor="${escapeHtml(doctor.doctor_id)}" ${doctor.has_availability ? '' : 'disabled'}>
          ${text('action.book')}</button>
      </div>
    </div>
  </article>`;
}

export function directory(fetchDoctors, preset = '') {
  const form = document.getElementById('filters');
  const specialty = form.querySelector('#specialty');
  const fee = form.querySelector('#maxFee');
  const district = form.querySelector('#district');
  const results = document.getElementById('results');
  const saved = history.state?.filters;
  const options = [...new Set([...specialtyNames, preset].filter(Boolean))];
  specialty.replaceChildren(new Option(t('All specialties','সব বিভাগ'), ''),
    ...options.map(value => new Option(value, value)));
  specialty.value = saved?.specialty ?? preset ?? '';
  fee.value = saved?.fee || '';
  if (district) district.value = saved?.district || '';
  form.querySelector('label[for=maxFee]').textContent = t('Maximum fee (৳)','সর্বোচ্চ ফি (৳)');
  let sequence = 0;
  let rows = [];
  async function search() {
    const request = ++sequence;
    const filters = { specialty: specialty.value, district: district?.value.trim(), fee: fee.value };
    history.replaceState({ ...history.state, filters }, '');
    results.innerHTML = skeletonList(3);
    results.setAttribute('aria-busy', 'true');
    const query = new URLSearchParams();
    if (filters.specialty) query.set('specialty', filters.specialty);
    if (filters.fee) query.set('max_fee', filters.fee);
    if (filters.district) query.set('district', filters.district);
    try {
      const list = await fetchDoctors(query);
      if (sequence !== request) return;
      rows = list;
      results.innerHTML = rows.length
        ? `<strong class="muted small">${t('Doctors shown','প্রদর্শিত ডাক্তার')} · ${rows.length.toLocaleString(i18n.lang)}</strong>` + rows.map(doctorCard).join('')
        : `<div class="card">${text('doctor.noneFound')} <button class="btn btn-secondary" data-clear>${t('Clear filters','ফিল্টার মুছুন')}</button></div>`;
    } catch (err) {
      if (sequence === request) results.innerHTML = errorState(err.message) +
        `<button class="btn btn-secondary" data-retry>${text('action.retry')}</button>`;
    } finally {
      if (sequence === request) results.removeAttribute('aria-busy');
    }
  }
  results.onclick = event => {
    const book = event.target.closest('.bookBtn');
    if (book) openBooking(rows[book.dataset.index], search);
    if (event.target.closest('[data-retry]')) search();
    if (event.target.closest('[data-clear]')) {
      specialty.value = fee.value = '';
      if (district) district.value = '';
      form.dispatchEvent(new Event('resetFilters'));
      search();
    }
  };
  form.onsubmit = event => { event.preventDefault(); search(); };
  return search;
}
