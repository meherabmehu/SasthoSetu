import { i18n } from './i18n.js';
import { escapeHtml } from './ui.js';

export function medicineDetails(rx, flags = []) {
  const items = (rx.items || []).map((item) => `
    <div class="rx-item">
      <strong>${escapeHtml(item.medicine_name)} ${escapeHtml(item.strength || '')}</strong>
      <div class="small muted">${escapeHtml(item.generic_name || '')}</div>
      <div class="row small mt-2">
        <span>${escapeHtml(i18n.t('prescription.frequency'))}: <b>${escapeHtml(item.frequency)}</b></span>
        <span>${escapeHtml(i18n.t('prescription.duration'))}: <b>${escapeHtml(item.duration)}</b></span>
        <span>${escapeHtml(item.dosage_form || '')}</span>
        <span>${escapeHtml(item.route || '')}</span>
      </div>
      ${item.instructions ? `<div class="small muted">${escapeHtml(item.instructions)}</div>` : ''}
    </div>`).join('');

  const interactions = (flags || []).length
    ? `<div class="alert alert-warning mt-4">
         <div>
           <strong>${i18n.lang === 'bn' ? 'ওষুধের মিথস্ক্রিয়া' : 'Drug interactions'}</strong>
           <ul class="interaction-list">
             ${flags.map((f) => `<li>
               <b>${escapeHtml(f.severity)}</b>: ${escapeHtml(f.effect)}<br>
               <span class="small">${escapeHtml(i18n.pick(f.advice?.en, f.advice?.bn) || '')}</span>
             </li>`).join('')}
           </ul>
         </div>
       </div>`
    : '';

  return interactions + items + (rx.advice ? `<p class="mt-4">${escapeHtml(rx.advice)}</p>` : '');
}
