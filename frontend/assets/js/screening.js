import { i18n } from './i18n.js';
import { api, API_BASE, session } from './api.js';
import { bootstrap } from './page.js';
import { escapeHtml, requireAuth } from './ui.js';
import { icon } from './icons.js';

const kind = document.body.dataset.screen;
bootstrap(kind + '.html');
if (!requireAuth()) throw new Error('unauthenticated');

const path = '/ai/' + kind + '-check';
const t = (en, bn) => i18n.lang === 'bn' ? bn : en;
const get = id => document.getElementById(id);
const limit = kind === 'skin' ? 12 : 16;
const formats = ['image/jpeg', 'image/png', 'image/webp'];
get('screening').innerHTML = `
  <div id="modelNotice" role="status"></div>
  <div class="screen-layout">
    <form class="card" id="skinForm">
      <label class="upload-zone" for="photo">
        ${icon('scan')}
        <strong data-i18n="screen.choose"></strong>
        <span class="small muted">JPEG · PNG · WebP · ≤ ${limit} MB</span>
        <input id="photo" type="file" accept="${formats.join(',')}" aria-describedby="imageTips skinError" disabled>
      </label>
      <div id="preview" hidden>
        <img id="imagePreview" alt="">
        <div class="row-between">
          <span id="fileName" class="small"></span>
          <button class="btn btn-ghost" type="button" id="removeImage" data-i18n="screen.remove"></button>
        </div>
      </div>
      <p class="error-text" id="skinError" role="alert"></p>
      <div class="field mt-4">
        <label class="label" for="age" data-i18n="screen.age"></label>
        <input id="age" class="input" type="number" min="0" max="120" inputmode="numeric">
      </div>
      <p class="small muted" data-i18n="screen.privacy"></p>
      <button class="btn btn-block" type="submit" id="submitBtn" disabled></button>
    </form>
    <aside id="imageGuide" class="card">
      <h2 data-i18n="screen.guide"></h2>
      <p id="imageTips" data-i18n="${kind}.tips"></p>
      <p class="small" data-i18n="disclaimer"></p>
      <a href="index.html?view=care" data-i18n="nav.care"></a>
    </aside>
    <section id="result" tabindex="-1" aria-live="polite" hidden></section>
  </div>`;

const form = get('skinForm'), photo = get('photo'), preview = get('imagePreview');
const result = get('result'), notice = get('modelNotice'), submit = get('submitBtn');
let model, imageUrl, finding, errorKey, busy = false, ready = false;
function update() {
  document.title = i18n.t(kind + '.title') + ' · ' + i18n.t('app.name');
  photo.disabled = busy || model?.available === false;
  get('age').disabled = busy || model?.available === false;
  get('removeImage').disabled = busy;
  submit.disabled = busy || !ready || photo.disabled;
  submit.textContent = i18n.t(busy ? kind + '.analyzing' : 'screen.submit');
  get('skinError').textContent = errorKey === 'size'
    ? t('Maximum size', 'সর্বোচ্চ আকার') + ' ' + limit + ' MB' : errorKey ? i18n.t(errorKey) : '';
  preview.alt = i18n.t('screen.preview');
  notice.replaceChildren();
  if (model?.available === false) {
    notice.innerHTML = `<div class="alert alert-warning"><div>${escapeHtml(i18n.t('imaging.offline'))}
      <button class="btn btn-secondary" type="button">${i18n.t('action.retry')}</button></div></div>`;
    notice.querySelector('button').onclick = checkModel;
  } else if (kind === 'xray' && model?.available && !model.tuberculosis_available) {
    notice.innerHTML = `<p class="alert alert-warning">${t('TB screening is unavailable in this demo. Pneumonia screening is available.',
      'এই ডেমোতে টিবি স্ক্রিন বন্ধ আছে। নিউমোনিয়া স্ক্রিন চালু আছে।')}</p>`;
  }
  get('imageGuide').hidden = !!finding;
  result.hidden = !finding;
  if (finding) render(finding);
  else result.replaceChildren();
}

async function checkModel() {
  try {
    model = await api.get(path + '/status');
  } catch {
    // The status endpoint may be unavailable even when screening is working.
    model = undefined;
  }
  update();
}

function resetImage() {
  if (imageUrl) URL.revokeObjectURL(imageUrl);
  imageUrl = finding = errorKey = null;
  preview.removeAttribute('src');
  get('preview').hidden = true;
  get('fileName').textContent = '';
  ready = false;
  update();
}
get('removeImage').onclick = () => {
  photo.value = '';
  resetImage();
  photo.focus();
};
photo.onchange = async () => {
  resetImage();
  const file = photo.files[0];
  if (!file) return;
  if (!formats.includes(file.type)) errorKey = 'screen.format';
  else if (file.size > limit * 1024 * 1024) errorKey = 'size';
  else {
    const url = imageUrl = URL.createObjectURL(file);
    preview.src = url;
    try {
      await preview.decode();
      if (url !== imageUrl) return;
      ready = true;
      get('preview').hidden = false;
      get('fileName').textContent = file.name;
    } catch {
      if (url !== imageUrl) return;
      resetImage();
      errorKey = 'screen.invalid';
    }
  }
  if (errorKey) photo.value = '';
  update();
};
get('age').oninput = () => { finding = null; update(); };

form.onsubmit = async event => {
  event.preventDefault();
  if (submit.disabled || !ready) return;
  const token = session.token;
  const body = new FormData();
  body.append('image', photo.files[0]);
  if (get('age').value !== '') body.append('age_years', get('age').value);
  busy = true;
  finding = errorKey = null;
  update();
  try {
    const response = await fetch(API_BASE + path, {
      method: 'POST', headers: { Authorization: 'Bearer ' + token }, body,
    });
    const data = await response.json();
    if (token !== session.token) return;
    if (!response.ok || !data?.advice || !Array.isArray(kind === 'skin' ? data.differential : data.findings)) {
      errorKey = 'status.error';
      if (response.status === 503) await checkModel();
    } else finding = data;
  } catch {
    errorKey = 'status.retry';
  } finally {
    busy = false;
    update();
    if (finding) result.focus();
  }
};

function render(data) {
  const tone = data.urgent || ['see_doctor_soon', 'urgent_review'].includes(data.band)
    ? 'danger' : data.band === 'watch_it' ? 'info' : 'warning';
  const items = kind === 'skin' ? data.differential : data.findings;
  const next = new URLSearchParams({ specialty: data.recommended_specialty || '', urgent: String(!!data.urgent) });
  result.innerHTML = `<div class="card">
    <h2>${i18n.t('screen.result')}</h2>
    <div class="alert alert-${tone}"><strong>${escapeHtml(i18n.pick(data.advice, data.advice_bn))}</strong></div>
    <p class="small mt-4">${escapeHtml(i18n.pick(data.disclaimer, data.disclaimer_bn) || i18n.t('disclaimer'))}</p>
    ${data.recommended_specialty ? `<a href="recommend.html?${next}" class="btn btn-block">${i18n.t('doctor.find')}</a>` : ''}
    <h3 class="mt-4">${i18n.t(kind === 'skin' ? 'skin.possible' : kind + '.findings')}</h3>
    ${items.map(item => `<div class="row-between finding">
      <span>${escapeHtml(i18n.pick(item.name_en, item.name_bn))}</span>
      <strong>${Number(item.likelihood).toLocaleString(i18n.lang, {style:'percent'})}</strong></div>`).join('')}
  </div>`;
}
window.addEventListener('languagechange', update);
i18n.apply();
update();
checkModel();
