import { api } from './api.js';
import { renderChrome, renderFooter, requireAuth } from './ui.js';

renderChrome();
if (!requireAuth('ADMIN')) throw new Error('Unauthorized documentation administration');
renderFooter();

const form = document.getElementById('publicationForm');
const field = (name) => form.elements.namedItem(name);
const status = document.getElementById('publicationStatus');
const sectionFields = document.getElementById('sectionFields');
const memberFields = document.getElementById('memberFields');
const preview = document.getElementById('preview');
const sections = {
  problem: 'Problem', solution: 'Solution', vision: 'Vision',
  audience: 'First users', pilot: 'Partner pilot', business: 'Business model',
};
const dhakaOffsetHours = 6;
const hour = 3_600_000;
const toDhakaInput = (value) =>
  value ? new Date(new Date(value).getTime() + dhakaOffsetHours * hour).toISOString().slice(0, 16) : '';
const fromDhakaInput = (value) => value ? `${value}:00+06:00` : null;
const dhakaDate = new Intl.DateTimeFormat('en', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Dhaka' });
let current;

function makeField(labelText, name, options) {
  const label = document.createElement('label');
  label.className = 'field label';
  label.append(labelText);
  const input = document.createElement(options.multiline ? 'textarea' : 'input');
  input.className = options.multiline ? 'textarea' : 'input';
  if (!options.multiline) input.type = options.type || 'text';
  input.dataset.key = name;
  input.value = options.value ?? '';
  input.maxLength = options.maxLength;
  input.required = Boolean(options.required);
  label.append(input);
  return label;
}

function addMember(profile = {}) {
  if (memberFields.childElementCount >= 20) {
    status.textContent = 'The showcase supports up to 20 team profiles.';
    return;
  }
  const row = document.createElement('fieldset');
  row.className = 'card';
  const legend = document.createElement('legend');
  legend.textContent = 'Team member';
  row.append(
    legend,
    makeField('Full name', 'name', { value: profile.name, maxLength: 100, required: true }),
    makeField('Role and contribution', 'role', { value: profile.role, maxLength: 140, required: true }),
    makeField('Public email', 'email', { value: profile.email, maxLength: 254, type: 'email' }),
    makeField('HTTPS photo URL', 'photo', { value: profile.photo, maxLength: 400, type: 'url' }),
  );
  const remove = document.createElement('button');
  remove.type = 'button';
  remove.className = 'btn btn-secondary';
  remove.textContent = 'Remove profile';
  remove.addEventListener('click', () => row.remove());
  row.append(remove);
  memberFields.append(row);
}

function readContent() {
  const team = [...memberFields.children].map((row) => {
    const profile = Object.fromEntries([...row.querySelectorAll('[data-key]')]
      .map((input) => [input.dataset.key, input.value.trim()]));
    return { ...profile, photo: profile.photo || null };
  });
  const edits = Object.fromEntries([...sectionFields.querySelectorAll('[data-key]')]
    .map((input) => [input.dataset.key, input.value.trim()]));
  return {
    team_name: field('team_name').value.trim(),
    team,
    sections: { ...current.content.sections, ...edits },
  };
}

function render(config) {
  current = config;
  field('public_enabled').checked = config.public_enabled;
  field('starts_at').value = toDhakaInput(config.starts_at);
  field('ends_at').value = toDhakaInput(config.ends_at);
  field('team_name').value = config.content.team_name || '';
  const today = toDhakaInput(new Date()).slice(0, 10);
  const upcomingJudgingYear = Number(today.slice(0, 4)) + Number(today.slice(5) > '06-14');
  field('year').value = /^\d{4}/.exec(field('starts_at').value)?.[0] ?? upcomingJudgingYear;
  sectionFields.replaceChildren(...Object.entries(sections).map(([key, label]) =>
    makeField(label, key, { value: config.content.sections?.[key], maxLength: 5000, multiline: true })));
  memberFields.replaceChildren();
  (config.content.team || []).forEach(addMember);
  status.textContent = `Version ${config.version}. ${config.is_available ? 'Public now.' : 'Public access is closed.'}`;
  form.hidden = false;
}

async function loadHistory() {
  const history = document.getElementById('history');
  history.replaceChildren();
  const addEntry = (text) => {
    const item = document.createElement('li');
    item.textContent = text;
    history.append(item);
  };
  try {
    const versions = await api.get('/admin/docs/versions');
    for (const version of versions) {
      addEntry(`Version ${version.version}, ${dhakaDate.format(new Date(version.created_at))} Dhaka`);
    }
    if (!versions.length) addEntry('No changes have been published yet.');
  } catch {
    addEntry('Publication history is temporarily unavailable.');
  }
}

document.getElementById('addMember').addEventListener('click', () => addMember());
document.getElementById('applyDuration').addEventListener('click', () => {
  const duration = field('duration');
  if (!duration.value || !duration.reportValidity()) {
    duration.focus();
    return;
  }
  const start = fromDhakaInput(field('starts_at').value);
  const now = Math.floor(Date.now() / 60_000) * 60_000;
  const timestamp = start ? new Date(start).getTime() : now;
  field('starts_at').value = toDhakaInput(timestamp);
  field('ends_at').value = toDhakaInput(timestamp + Number(duration.value) * hour);
});
document.getElementById('applyJudgingWindow').addEventListener('click', () => {
  const year = field('year');
  if (!year.value || !year.reportValidity()) return;
  field('starts_at').value = `${year.value}-06-10T00:00`;
  field('ends_at').value = `${year.value}-06-14T23:59`;
});
document.getElementById('previewContent').addEventListener('click', () => {
  const content = readContent();
  const title = document.createElement('h2');
  title.textContent = content.team_name || 'SasthoSetu';
  preview.replaceChildren(title);
  for (const [key, label] of Object.entries(sections)) {
    if (!content.sections[key]) continue;
    const heading = document.createElement('h3');
    heading.textContent = label;
    const paragraph = document.createElement('p');
    paragraph.textContent = content.sections[key];
    preview.append(heading, paragraph);
  }
  for (const profile of content.team) {
    const paragraph = document.createElement('p');
    paragraph.textContent = [profile.name, profile.role, profile.email].filter(Boolean).join(' · ');
    preview.append(paragraph);
  }
  preview.hidden = false;
  preview.scrollIntoView({ block: 'nearest' });
});
form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = form.querySelector('[type="submit"]');
  button.disabled = true;
  status.textContent = 'Saving…';
  try {
    const updated = await api.put('/admin/docs/config', {
      public_enabled: field('public_enabled').checked,
      starts_at: fromDhakaInput(field('starts_at').value),
      ends_at: fromDhakaInput(field('ends_at').value),
      content: readContent(),
    });
    render(updated);
    preview.hidden = true;
    await loadHistory();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

try {
  render(await api.get('/admin/docs/config'));
  await loadHistory();
} catch {
  status.textContent = 'Could not load publication settings.';
}
