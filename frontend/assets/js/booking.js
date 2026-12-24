import { i18n } from './i18n.js';
import { api, session } from './api.js';
import { bindDialog, escapeHtml, formatBdt, setBusy } from './ui.js';

const t = (en, bn) => i18n.lang === 'bn' ? bn : en;
const text = key => escapeHtml(i18n.t(key));
const zone = () => t('Dhaka time', 'ঢাকা সময়');
const future = (date, time) => Date.parse(date + 'T' + time + '+06:00') > Date.now();
export const localDate = date => new Date(date + 'T00:00:00+06:00')
  .toLocaleDateString(t('en-GB', 'bn-BD'), { dateStyle: 'medium', timeZone: 'Asia/Dhaka' });

export function openBooking(doctor, refreshDirectory) {
  if (document.querySelector('#bookingDialog')) return;
  const id = encodeURIComponent(doctor.doctor_id || doctor.id);
  const dialog = document.createElement('dialog');
  dialog.id = 'bookingDialog';
  dialog.setAttribute('role', 'dialog');
  dialog.setAttribute('aria-labelledby', 'bookTitle');
  dialog.innerHTML = `
    <h2 id="bookTitle">${text('appointment.book')}</h2>
    <div class="booking-summary">
      <strong>${escapeHtml(doctor.name)}</strong>
      <div class="small">${escapeHtml(doctor.hospital_name)}</div>
      <div>${t('Consultation fee','পরামর্শ ফি')} · ${formatBdt(doctor.consultation_fee)}</div>
    </div>
    <p role="status" id="slotStatus"></p>
    <form id="bookForm" hidden>
      <div id="selection">
        <div class="slot-fields">
          <div class="field">
            <label for="bDate" class="label">${text('appointment.date')}</label>
            <select class="select" id="bDate" required></select>
          </div>
          <div class="field">
            <label for="bTime" class="label">${text('appointment.time')} · ${zone()}</label>
            <select class="select" id="bTime" required></select>
          </div>
        </div>
        <label for="bReason" class="label">${text('appointment.reason')}</label>
        <textarea id="bReason" class="textarea" required minlength="5" maxlength="500" aria-describedby="reasonHint"></textarea>
        <p class="hint" id="reasonHint">${t('5 to 500 characters','৫ থেকে ৫০০ অক্ষর')}</p>
      </div>
      <section id="reviewBooking" hidden>
        <h3>${t('Review your request','অনুরোধটি যাচাই করুন')}</h3>
        <strong id="chosenSlot"></strong>
        <p id="chosenReason"></p>
        <p class="small">${t('The appointment will be pending until confirmed.','নিশ্চিত না হওয়া পর্যন্ত অ্যাপয়েন্টমেন্টটি অপেক্ষমাণ থাকবে।')}</p>
      </section>
      <p class="error-text" role="alert" id="bookError"></p>
      <div class="row">
        <button class="btn" type="submit" id="confirmBtn"></button>
        <button class="btn btn-secondary" type="button" id="editBtn" hidden>${t('Edit','পরিবর্তন')}</button>
      </div>
    </form>
    <div class="row mt-4">
      <button class="btn btn-secondary" id="retrySlots" hidden>${text('action.retry')}</button>
      <a class="btn" href="appointments.html" hidden>${t('View visits','ভিজিট দেখুন')}</a>
      <button class="btn btn-ghost" id="cancelBtn">${text('action.cancel')}</button>
    </div>`;
  document.body.append(dialog);
  const get = selector => dialog.querySelector(selector);
  const form = get('form'), date = get('#bDate'), time = get('#bTime'), reason = get('#bReason');
  const confirm = get('#confirmBtn'), edit = get('#editBtn'), cancel = get('#cancelBtn');
  const retry = get('#retrySlots'), status = get('#slotStatus'), error = get('#bookError');
  const release = bindDialog(dialog, () => { if (!sending) dialog.close(); }, '#cancelBtn');
  let slots = [], sending = false, booked = false;
  dialog.oncancel = event => { if (sending) event.preventDefault(); };
  dialog.onclose = () => {
    dialog.remove();
    release();
    if (booked) refreshDirectory?.();
  };
  cancel.onclick = () => dialog.close();
  dialog.onclick = event => {
    if (event.target !== dialog || sending) return;
    const box = dialog.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  };
  function review(show) {
    get('#selection').hidden = show;
    get('#reviewBooking').hidden = edit.hidden = !show;
    confirm.textContent = show ? t('Request appointment','অনুরোধ পাঠান') : t('Review request','যাচাই করুন');
    error.textContent = '';
  }
  edit.onclick = () => { review(false); date.focus(); };
  function times() {
    time.replaceChildren(...slots.filter(s => s.available_date === date.value)
      .map(s => new Option(s.start_time, s.start_time)));
  }
  date.onchange = times;
  async function loadSlots(message = '', exclude = '') {
    review(false);
    form.hidden = retry.hidden = true;
    status.textContent = i18n.t('status.loading');
    try {
      const data = await api.get('/doctor-availability/' + id);
      if (!dialog.open) return;
      slots = data.filter(s => !s.is_booked && future(s.available_date, s.start_time)
        && s.available_date + s.start_time !== exclude);
      if (!slots.length) {
        status.textContent = t('No upcoming times available. Try another doctor.', 'আপাতত সময় খালি নেই। অন্য ডাক্তার দেখুন।');
        retry.hidden = false;
        retry.focus();
        return;
      }
      const dates = [...new Set(slots.map(s => s.available_date))];
      date.replaceChildren(...dates.map(d => new Option(localDate(d), d)));
      times();
      status.textContent = message;
      form.hidden = false;
      (message ? date : reason).focus();
    } catch {
      status.textContent = t('Unable to load available times.', 'খালি সময় লোড করা যায়নি।');
      retry.hidden = false;
      retry.focus();
    }
  }
  retry.onclick = () => loadSlots();
  function receipt(message) {
    form.hidden = true;
    status.textContent = message;
    cancel.textContent = i18n.t('action.close');
    get('a').hidden = false;
    get('a').focus();
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (sending) return;
    const slot = localDate(date.value) + ' · ' + time.value + ' · ' + zone();
    const conflict = t('That time is unavailable. Choose another time.', 'এই সময়টি খালি নেই। অন্য সময় বেছে নিন।');
    if (!future(date.value, time.value)) return loadSlots(conflict);
    if (reason.value.trim().length < 5) {
      error.textContent = get('#reasonHint').textContent;
      reason.focus();
      return;
    }
    if (edit.hidden) {
      get('#chosenSlot').textContent = slot;
      get('#chosenReason').textContent = reason.value.trim();
      review(true);
      get('#reviewBooking').tabIndex = -1;
      get('#reviewBooking').focus();
      return;
    }
    sending = edit.disabled = cancel.disabled = true;
    setBusy(confirm, true);
    let refresh = false;
    const unknown = t('Request status unknown. Check Visits before trying again.',
      'অনুরোধের অবস্থা জানা যায়নি। আবার চেষ্টা করার আগে ভিজিট দেখুন।');
    try {
      const response = await api.post('/appointments/' + session.user.user_id, {
        doctor_id: doctor.doctor_id || doctor.id,
        appointment_date: date.value,
        appointment_time: time.value,
        reason: reason.value.trim(),
      });
      booked = ['PENDING', 'CONFIRMED'].includes(response?.status);
      if (response?.status === 'PENDING') {
        receipt(t('Request received · Pending','অনুরোধ গৃহীত · অপেক্ষমাণ') + ' · ' + slot);
      } else if (response?.status === 'CONFIRMED') {
        receipt(i18n.t('appointment.booked') + ' · ' + slot);
      } else receipt(unknown);
    } catch (err) {
      if (err.status === 409 || err.status === 400) refresh = true;
      else if (!err.status || err.status >= 500) receipt(unknown);
      else error.textContent = err.message;
    } finally {
      sending = edit.disabled = cancel.disabled = false;
      setBusy(confirm, false);
    }
    if (refresh) loadSlots(conflict, date.value + time.value);
  };
  dialog.showModal();
  loadSlots();
}
