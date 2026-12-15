import { api } from './api.js';
import { renderDocsText } from './docs-text.js';
import { renderChrome, renderFooter, requireAuth } from './ui.js';

renderChrome();
if (!requireAuth('ADMIN')) throw new Error('Unauthorized documentation administration');
renderFooter();

const form = document.getElementById('publicationForm');
const field = (name) => form.elements.namedItem(name);
const status = document.getElementById('publicationStatus');
const sectionFields = document.getElementById('sectionFields');
const sectionOrder = document.getElementById('sectionOrder');
const memberFields = document.getElementById('memberFields');
const preview = document.getElementById('preview');
const sections = {
  problem: 'Problem', solution: 'Solution', vision: 'Vision',
  audience: 'First users', pilot: 'Partner pilot', business: 'Business model',
  why_now: 'Why now', market: 'Market opportunity', traction: 'Traction and evidence',
  competition: 'Alternatives', advantage: 'Unique advantage', go_to_market: 'Go to market',
  stack: 'Technology stack', data_layer: 'Data layer', ai_layer: 'AI layer',
  security: 'Security', analytics: 'Analytics', performance: 'Performance',
  architecture_steps: 'Architecture diagram, one short step per line',
  data_flow_steps: 'AI data flow diagram, one short step per line',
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

function makeSection(key, label, value) {
  const field = makeField(label, key, { value, maxLength: 5000, multiline: true });
  if (key.endsWith('_steps')) return field;
  const editor = document.createElement('div');
  const input = field.querySelector('textarea');
  const toolbar = document.createElement('div');
  const formatted = document.createElement('p');
  toolbar.className = 'row';
  formatted.className = 'hint';
  const refresh = () => renderDocsText(formatted, input.value);
  for (const [action, marker] of [['Bold', '**'], ['Italic', '_']]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-secondary';
    button.textContent = action;
    button.setAttribute('aria-label', `${action} for ${label}`);
    button.addEventListener('click', () => {
      const { selectionStart, selectionEnd } = input;
      if (input.value.length + marker.length * 2 > input.maxLength) return;
      const selected = input.value.slice(selectionStart, selectionEnd);
      if (selected.includes('\n') || selected.includes(marker)) return;
      input.setRangeText(marker + selected + marker, selectionStart, selectionEnd, 'select');
      input.setSelectionRange(selectionStart + marker.length, selectionEnd + marker.length);
      input.focus();
      refresh();
    });
    toolbar.append(button);
  }
  input.addEventListener('input', refresh);
  editor.append(field, toolbar, formatted);
  refresh();
  return editor;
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
    sections: { ...(current.draft || current.content).sections, ...edits },
    section_order: [...sectionOrder.children].map((item) => item.dataset.sectionId),
  };
}

let draggedSection;

function moveSection(order, from, to) {
  const next = [...order];
  next.splice(to, 0, ...next.splice(from, 1));
  renderOrder(next);
  sectionOrder.children[to].querySelector('button:not([disabled])')?.focus();
}

function renderOrder(order) {
  sectionOrder.replaceChildren(...order.map((id, index) => {
    const item = document.createElement('li');
    item.dataset.sectionId = id;
    const name = id.replaceAll('-', ' ');
    const handle = document.createElement('span');
    handle.textContent = name + ' ';
    handle.draggable = true;
    handle.style.cursor = 'grab';
    handle.addEventListener('dragstart', (event) => {
      draggedSection = id;
      event.dataTransfer.effectAllowed = 'move';
      event.dataTransfer.setData('text/plain', id);
    });
    handle.addEventListener('dragend', () => { draggedSection = undefined; });
    item.addEventListener('dragover', (event) => {
      if (draggedSection && draggedSection !== id) event.preventDefault();
    });
    item.addEventListener('drop', (event) => {
      const from = order.indexOf(draggedSection);
      if (from < 0 || from === index) return;
      event.preventDefault();
      draggedSection = undefined;
      moveSection(order, from, index);
    });
    item.append(handle);
    for (const [offset, direction] of [[-1, 'up'], [1, 'down']]) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'btn btn-secondary';
      button.textContent = `Move ${direction}`;
      button.setAttribute('aria-label', `Move ${direction} (${name})`);
      const target = index + offset;
      button.disabled = target < 0 || target >= order.length;
      button.addEventListener('click', () => moveSection(order, index, target));
      item.append(button, ' ');
    }
    return item;
  }));
}

function render(config) {
  current = config;
  const content = config.draft || config.content;
  field('public_enabled').checked = config.public_enabled;
  field('starts_at').value = toDhakaInput(config.starts_at);
  field('ends_at').value = toDhakaInput(config.ends_at);
  field('team_name').value = content.team_name || '';
  const today = toDhakaInput(new Date()).slice(0, 10);
  const upcomingJudgingYear = Number(today.slice(0, 4)) + Number(today.slice(5) > '06-14');
  field('year').value = /^\d{4}/.exec(field('starts_at').value)?.[0] ?? upcomingJudgingYear;
  sectionFields.replaceChildren(...Object.entries(sections).map(([key, label]) =>
    makeSection(key, label, content.sections?.[key])));
  const options = config.section_order_options || [];
  const ordered = (content.section_order || []).filter((id) => options.includes(id));
  renderOrder([...ordered, ...options.filter((id) => !ordered.includes(id))]);
  memberFields.replaceChildren();
  (content.team || []).forEach(addMember);
  status.textContent = `Version ${config.version}. ${config.is_available ? 'Public now.' : 'Public access is closed.'}`;
  if (config.draft) status.textContent += ' Editing private draft.';
  form.hidden = false;
}

async function loadHistory() {
  const history = document.getElementById('history');
  history.replaceChildren();
  try {
    const versions = await api.get('/admin/docs/versions');
    for (const version of versions) {
      const item = document.createElement('li');
      item.textContent = `Version ${version.version}, ${dhakaDate.format(new Date(version.created_at))} Dhaka`;
      const restore = document.createElement('button');
      restore.type = 'button';
      restore.className = 'btn btn-secondary';
      restore.textContent = 'Load for editing';
      restore.setAttribute('aria-label', `Load for editing (version ${version.version})`);
      restore.addEventListener('click', async () => {
        restore.disabled = true;
        try {
          const snapshot = await api.get(`/admin/docs/versions/${version.version}`);
          render({ ...current, draft: snapshot.content });
          preview.hidden = true;
          status.textContent = `Version ${version.version} loaded into the editor. Review and save your changes.`;
        } catch (error) {
          status.textContent = error.message;
        } finally {
          restore.disabled = false;
        }
      });
      item.append(' ', restore);
      history.append(item);
    }
    if (!versions.length) {
      const item = document.createElement('li');
      item.textContent = 'No changes have been published yet.';
      history.append(item);
    }
  } catch {
    const item = document.createElement('li');
    item.textContent = 'Publication history is temporarily unavailable.';
    history.append(item);
  }
}

document.getElementById('addMember').addEventListener('click', () => addMember());
document.getElementById('saveDraft').addEventListener('click', async (event) => {
  if (!form.reportValidity()) return;
  const button = event.currentTarget;
  button.disabled = true;
  try {
    const content = readContent();
    await api.put('/admin/docs/draft', { expected_version: current.version, content });
    current.draft = content;
    status.textContent = 'Private draft saved. The published page is unchanged.';
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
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
    if (key.endsWith('_steps')) paragraph.textContent = content.sections[key];
    else renderDocsText(paragraph, content.sections[key]);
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
      expected_version: current.version,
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
