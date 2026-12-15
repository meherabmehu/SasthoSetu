import { api } from './api.js';
import { renderDocsText } from './docs-text.js';

const byId = (id) => document.getElementById(id);
const element = (tag, text, className) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
};

function link(text, href) {
  const anchor = element('a', text);
  anchor.href = href;
  return anchor;
}

function httpsLink(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}

function renderTeam(content) {
  const grid = byId('teamGrid');
  if (!Array.isArray(content.team) || !content.team.length) return;
  grid.replaceChildren();
  for (const member of content.team) {
    if (typeof member?.name !== 'string') continue;
    const card = element('article', undefined, 'person');
    const initials = member.name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join('');
    const avatar = element('div', initials || 'SS', 'avatar');
    const photo = httpsLink(member.photo);
    if (photo) {
      const img = element('img');
      img.alt = '';
      img.loading = 'lazy';
      img.referrerPolicy = 'no-referrer';
      img.addEventListener('error', () => { avatar.textContent = initials || 'SS'; }, { once: true });
      img.src = photo;
      avatar.replaceChildren(img);
    }
    card.append(avatar, element('h3', member.name), element('p', member.role || 'Contributor'));
    if (member.email) card.append(element('p', member.email));
    grid.append(card);
  }
}

function renderFeatures(features) {
  const table = document.querySelector('#product .table');
  const wrap = element('div', undefined, 'table-wrap');
  wrap.tabIndex = 0;
  wrap.setAttribute('role', 'region');
  wrap.setAttribute('aria-label', 'Feature inventory');
  table.before(wrap);
  wrap.append(table);
  table.tHead.rows[0].cells[1].textContent = 'Try it';
  table.tBodies[0].replaceChildren();
  for (const [name, status, href] of features) {
    const row = table.tBodies[0].insertRow();
    row.insertCell().textContent = name;
    row.insertCell().append(link(status === 'Planned' ? 'Roadmap' : 'Open feature', href));
    row.insertCell().append(element('span', status, 'status'));
  }
}

function renderApiInventory(apis) {
  if (!Array.isArray(apis) || !apis.length) return;
  const container = byId('apiInventory') || element('div');
  const snapshot = JSON.stringify(apis);
  if (container.dataset.snapshot === snapshot) return;
  container.dataset.snapshot = snapshot;
  if (!container.id) {
    container.id = 'apiInventory';
    document.querySelector('#product .table-wrap').after(container);
  }
  const list = element('ul');
  for (const api of apis) {
    const item = element('li');
    item.append(element('code', `${api.method} ${api.path}`), ` · ${api.status}`);
    list.append(item);
  }
  container.replaceChildren(
    element('h3', 'API availability'),
    element('p', 'Registration and configuration reflect the current release. See the readiness check for service health.'),
    list,
    link('Service readiness', '/ready'),
  );
}

function renderEvaluation(metrics) {
  const card = byId('evaluationCard');
  card.replaceChildren();
  if (!metrics) {
    card.textContent = 'This build has no packaged model evaluation artifact.';
    return;
  }
  const table = element('table', undefined, 'table');
  const rows = [
    ['Held-out cases', metrics.test_size],
    ['Macro F1', metrics.macro_f1],
    ['Emergency recall on the benchmark', `${(100 * metrics.emergency_recall).toFixed(1)}%`],
    ['Predictions below the reference urgency', metrics.under_triage_count],
    ['Errors spanning three or more urgency levels', metrics.severe_band_errors],
  ];
  table.createCaption().textContent = `Offline triage classifier evaluation (${metrics.model})`;
  const body = table.createTBody();
  for (const [label, value] of rows) {
    const row = body.insertRow();
    const header = element('th', label);
    header.scope = 'row';
    row.append(header);
    row.insertCell().textContent = value;
  }
  card.append(table, element('p', `${metrics.scope} ${metrics.limitations}`));
}

function renderInterviewReport(report) {
  const card = byId('interviewReport');
  if (!report) return;
  const columns = ['Input', 'Language', 'Cases passed', 'Median questions', 'Missed emergencies'];
  const languages = { en: 'English', bn: 'Bangla', bl: 'Banglish' };
  const channelNames = { text: 'Typed text', voice: 'Voice transcript', record: 'Record notes', form: 'Form', image: 'Image intake' };
  const table = element('table', undefined, 'table');
  table.createCaption().textContent = `Synthetic interview regression · ${report.passed} of ${report.cases} passed`;
  const head = table.createTHead().insertRow();
  for (const label of columns) {
    const heading = element('th', label);
    heading.scope = 'col';
    head.append(heading);
  }
  const body = table.createTBody();
  for (const group of report.groups) {
    const row = body.insertRow();
    const values = [
      channelNames[group.modality], languages[group.language], `${group.passed} / ${group.cases}`,
      group.median_questions, group.expected_emergencies
        ? `${group.emergencies_missed} / ${group.expected_emergencies}` : 'No urgent examples',
    ];
    for (const value of values) row.insertCell().textContent = value;
  }
  card.replaceChildren(table, element('p', report.scope));
}

async function runCase(id) {
  const result = byId('caseResult');
  const buttons = [...byId('caseButtons').querySelectorAll('button')];
  buttons.forEach((button) => { button.disabled = true; });
  result.textContent = 'Running the synthetic case…';
  try {
    const demo = await api.get(`/docs/cases/${id}`, { auth: false });
    const details = element('dl');
    const facts = [
      ['Input', demo.note],
      ['Recognized symptoms', demo.detected.map((symptom) => symptom.replaceAll('_', ' ')).join(', ') || 'None'],
      ['Interview status', demo.status.replaceAll('_', ' ')],
      ['Urgency before answers', demo.baseline_urgency.replaceAll('_', ' ')],
      ['Urgency after answers', demo.final_urgency.replaceAll('_', ' ')],
      ['Handoff', demo.handoff],
    ];
    if (demo.image_category) facts.splice(1, 0, ['Image category', demo.image_category]);
    if (demo.safety_flags.length) facts.push(['Safety rule', demo.safety_flags.join(', ')]);
    for (const [label, value] of facts) details.append(element('dt', label), element('dd', value));
    const questions = element('ol');
    for (const step of demo.steps) {
      questions.append(element('li', `${step.question} Answer: ${step.answer ?? 'Pending'}. Basis: ${step.basis.replaceAll('_', ' ')}.`));
    }
    const sources = element('ul', undefined, 'evidence-list');
    for (const source of demo.evidence) {
      const url = httpsLink(source.url);
      if (!url) continue;
      const item = element('li');
      item.append(link(source.title_en || source.title || url, url));
      sources.append(item);
    }
    result.replaceChildren(element('h3', demo.title), element('p', demo.scope), details);
    if (questions.childElementCount) result.append(element('h4', 'Questions and answers'), questions);
    if (sources.childElementCount) result.append(element('h4', 'Retrieved references'), sources);
    const actions = element('div', undefined, 'actions');
    actions.append(
      link('Open the product flow', demo.link),
      link('Open the suggested care route', demo.handoff_link),
    );
    result.append(actions);
  } catch {
    result.textContent = 'This case could not be loaded. Please try again.';
  } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

function renderSyntheticReadiness(report) {
  const card = byId('syntheticReadiness');
  const ranker = report?.ranker;
  const holdout = ranker?.trained_holdout;
  const partner = report?.partner_intake;
  const recovery = report?.recovery;
  if (!holdout || !partner || !recovery) return;
  const number = new Intl.NumberFormat('en');
  const checks = Object.values(partner.adversarial_checks);
  const summaries = [
    `Passage reranker · ${holdout.answer_matches}/${holdout.q} held-out cases passed. Baseline and trained recall at one both reached ${Math.round(holdout.recall_at_1 * 100)}%.`,
    `Synthetic partner intake · ${number.format(partner.updates_delivered)} updates, ${partner.replays_checked} replays and ${checks.filter(Boolean).length}/${checks.length} adverse cases passed.`,
    `Local PostgreSQL restore · ${number.format(recovery.event_rows)} events, verified checkpoint, ${recovery.restore_seconds} seconds to restore the archive.`,
  ];
  byId('syntheticReadinessResults').replaceChildren(...summaries.map(line => element('li', line)));
  byId('syntheticReadinessScope').textContent = report.scope;
  card.hidden = false;
}

function renderDiagram(selector, source) {
  if (!source) return;
  const container = document.querySelector(selector);
  const steps = source.split('\n').map((step) => step.trim()).filter(Boolean);
  if (!container || steps.length < 2) return;
  const svgNode = (name, attributes) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg', name);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    return node;
  };
  const height = steps.length * 66 - 16;
  const diagram = svgNode('svg', { viewBox: `0 0 360 ${height}`, width: '360',
    style: 'display:block;max-width:100%;height:auto;margin:auto', role: 'img' });
  diagram.setAttribute('aria-label', steps.join(' → '));
  for (const [index, step] of steps.entries()) {
    const y = index * 66;
    diagram.append(svgNode('rect', { x: 4, y, width: 352, height: 45, rx: 8,
      fill: '#0c4e59', stroke: '#518e8a' }));
    const label = svgNode('text', { x: 180, y: y + 28, 'text-anchor': 'middle',
      fill: '#eaf8f6', 'font-size': 12 });
    label.textContent = step;
    diagram.append(label);
    if (index < steps.length - 1) {
      diagram.append(svgNode('path', { d: `M180 ${y + 47} v15 m-4 -4 l4 4 l4 -4`,
        fill: 'none', stroke: '#9bd4cd' }));
    }
  }
  container.replaceChildren(diagram);
}

function renderMetrics(live) {
  const metrics = { users: 'users', hospitals: 'hospitals', doctors: 'doctors', events: 'ai_events' };
  for (const [id, key] of Object.entries(metrics)) byId(id).textContent = live[key];
  byId('updated').textContent = new Date(live.updated_at).toLocaleString('en', { timeZone: 'Asia/Dhaka' }) + ' Dhaka';
}

function watchStatus() {
  let refreshing = false;
  const timer = setInterval(async () => {
    if (document.hidden || refreshing) return;
    refreshing = true;
    try {
      const data = await api.get('/docs/status', { auth: false });
      renderMetrics(data.live);
      renderApiInventory(data.api_inventory);
    } catch (error) {
      if (error.status === 404) {
        clearInterval(timer);
        location.reload();
      }
    } finally {
      refreshing = false;
    }
  }, 60_000);
}

async function load() {
  try {
    const data = await api.get('/docs/public', { auth: false });
    renderMetrics(data.live);
    const revision = data.release?.git_commit;
    if (/^[a-f0-9]{40}$/i.test(revision || '')) {
      byId('showcaseRelease').replaceChildren(' · Deployed revision ',
        link(revision.slice(0, 7), `https://github.com/meherabmehu/SasthoSetu/commit/${revision}`));
    }
    document.querySelectorAll('[data-content]').forEach((node) => {
      const value = data.content.sections?.[node.dataset.content];
      if (value) renderDocsText(node, value);
    });
    renderDiagram('#architecture .flow', data.content.sections?.architecture_steps);
    renderDiagram('#ai .flow', data.content.sections?.data_flow_steps);
    const main = document.querySelector('main');
    const sections = [...main.querySelectorAll(':scope > section')];
    const order = data.content.section_order || [];
    if (order.length) {
      const ordered = order.map((id) => sections.find((section) => section.id === id)).filter(Boolean);
      main.append(...ordered, ...sections.filter((section) => !ordered.includes(section)));
    }
    renderTeam(data.content);
    renderFeatures(data.features);
    renderApiInventory(data.api_inventory);
    renderEvaluation(data.evaluation);
    renderInterviewReport(data.interview_evaluation);
    renderSyntheticReadiness(data.synthetic_readiness);
    for (const [id, title] of Object.entries(data.cases)) {
      const button = element('button', title, 'button secondary');
      button.type = 'button';
      button.addEventListener('click', () => runCase(id));
      byId('caseButtons').append(button);
    }
    watchStatus();
  } catch {
    document.querySelector('main').replaceChildren(element('p', 'Documentation is currently unavailable.', 'wrap'));
  }
}

const search = byId('search');
byId('referenceSearch').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector('button');
  const results = byId('referenceResults');
  const evidence = byId('projectEvidence');
  const evidenceResults = byId('projectEvidenceResults');
  const status = byId('referenceStatus');
  const query = form.elements.query.value.trim();
  results.replaceChildren();
  evidence.hidden = true;
  evidenceResults.replaceChildren();
  if (query.length < 2) {
    status.textContent = 'Enter a topic with at least two characters.';
    return;
  }
  button.disabled = true;
  status.textContent = 'Searching references and project documentation…';
  try {
    const { sources, related_publications = [], project_evidence = [] } = await api.post(
      '/docs/references/search', { query }, { auth: false }
    );
    for (const source of sources) {
      const url = httpsLink(source.url);
      if (!url) continue;
      const item = element('li');
      item.append(link(source.title, url), element('p', source.scope));
      for (const relation of related_publications) {
        const other = relation.from.id === source.id ? relation.to
          : relation.to.id === source.id ? relation.from : null;
        const otherUrl = httpsLink(other?.url);
        if (otherUrl) {
          const related = element('p', relation.relationship + ' · ');
          related.append(link(other.title, otherUrl));
          item.append(related);
        }
      }
      results.append(item);
    }
    for (const passage of project_evidence) {
      const url = httpsLink(passage.url);
      if (!url) continue;
      const item = element('li');
      item.append(link(`${passage.document} · ${passage.heading}`, url), element('p', passage.excerpt));
      evidenceResults.append(item);
    }
    evidence.hidden = !evidenceResults.childElementCount;
    status.textContent = results.childElementCount || !evidence.hidden
      ? 'Search results are available.'
      : 'No matching references or project passages.';
  } catch {
    status.textContent = 'The reference catalog could not be searched.';
  } finally {
    button.disabled = false;
  }
});

byId('searchBtn').addEventListener('click', () => {
  search.classList.remove('hidden-search');
  search.focus();
});
search.addEventListener('input', () => {
  const query = search.value.trim().toLowerCase();
  document.querySelectorAll('main > section').forEach((section) => {
    section.hidden = query !== '' && !section.textContent.toLowerCase().includes(query);
  });
});
byId('exportBtn').addEventListener('click', async () => {
  const status = byId('exportStatus');
  try {
    const result = await api.get('/docs/export?format=markdown', { auth: false });
    const url = URL.createObjectURL(new Blob([result.content], { type: 'text/markdown' }));
    const download = link('', url);
    download.download = 'sasthosetu-documentation.md';
    download.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    status.textContent = '';
  } catch {
    status.textContent = 'Markdown could not be exported.';
  }
});
byId('printBtn').addEventListener('click', () => window.print());
document.querySelectorAll('.flow[aria-label]').forEach((flow) => { flow.tabIndex = 0; });
load();
