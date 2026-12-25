/* Shared UI helpers: layout chrome, toasts, formatting and severity display. */
import { i18n } from './i18n.js';
import { api, session, queue, flushQueue } from './api.js';

const THEME_KEY = 'sasthosetu.theme';

/* Keyboard behavior shared by page tabs and modal forms. */
function enhanceTabs() {
  document.querySelectorAll('[role="tablist"]').forEach((list) => {
    const tabs = () => [...list.querySelectorAll('[role="tab"]')];
    const sync = () => tabs().forEach((tab) => {
      tab.tabIndex = tab.getAttribute('aria-selected') === 'true' ? 0 : -1;
    });
    sync();
    list.addEventListener('click', sync);
    list.addEventListener('keydown', (event) => {
      const items = tabs();
      const index = items.indexOf(document.activeElement);
      if (index < 0 || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1
        : (index + (event.key === 'ArrowRight' ? 1 : -1) + items.length) % items.length;
      items[next].focus();
      items[next].click();
      sync();
    });
  });
}

export function bindDialog(dialog, dismiss, initialSelector) {
  const previous = document.activeElement;
  const focusable = () => [...dialog.querySelectorAll(
    'button, a[href], input, select, textarea, [tabindex]')].filter((element) =>
    !element.disabled && element.tabIndex >= 0 && element.getClientRects().length);
  dialog.tabIndex = -1;
  const onKey = (event) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      dismiss();
    } else if (event.key === 'Tab') {
      const items = focusable();
      const first = items[0], last = items[items.length - 1];
      if (!items.length) { event.preventDefault(); dialog.focus(); }
      else if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog)) {
        event.preventDefault(); last.focus();
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialog)) {
        event.preventDefault(); first.focus();
      }
    }
  };
  document.addEventListener('keydown', onKey, true);
  queueMicrotask(() => {
    if (dialog.isConnected) (dialog.querySelector(initialSelector || '[autofocus]') || focusable()[0] || dialog).focus();
  });
  return () => {
    document.removeEventListener('keydown', onKey, true);
    if (previous?.isConnected) previous.focus();
  };
}

/* ---------------------------------------------------------------- escaping */

export function escapeHtml(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/* ------------------------------------------------------------------ theme */

export const theme = {
  get current() {
    return localStorage.getItem(THEME_KEY) || 'light';
  },
  apply(value) {
    document.documentElement.dataset.theme = value;
    localStorage.setItem(THEME_KEY, value);
  },
  toggle() {
    this.apply(this.current === 'dark' ? 'light' : 'dark');
  },
  init() {
    this.apply(this.current);
  },
};

/* ------------------------------------------------------------------ toasts */

let toastRegion;

export function toast(message, variant = '') {
  if (!toastRegion) {
    toastRegion = document.createElement('div');
    toastRegion.className = 'toast-region';
    toastRegion.setAttribute('role', 'status');
    toastRegion.setAttribute('aria-live', 'polite');
    document.body.appendChild(toastRegion);
  }
  const node = document.createElement('div');
  node.className = `toast ${variant ? `toast-${variant}` : ''}`;
  node.textContent = message;
  toastRegion.appendChild(node);
  setTimeout(() => node.remove(), 4500);
}

/* -------------------------------------------------------------- formatting */

export function formatBdt(amount) {
  if (amount === null || amount === undefined) return '-';
  return `৳ ${Number(amount).toLocaleString('en-BD', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`;
}

export function formatDate(value) {
  if (!value) return '-';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleDateString(i18n.lang === 'bn' ? 'bn-BD' : 'en-GB', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

export function formatDateTime(value) {
  if (!value) return '-';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString(i18n.lang === 'bn' ? 'bn-BD' : 'en-GB', {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

/* -------------------------------------------------------------- severity */

export const SEVERITY_LEVELS = {
  SELF_CARE: 1,
  TELECONSULT: 2,
  GP_VISIT: 3,
  SPECIALIST: 4,
  EMERGENCY: 5,
};

// Icons back up the colour so severity survives colour blindness, greyscale
// printing and forced-colours mode.
const SEVERITY_ICONS = { 1: '🏠', 2: '💬', 3: '🩺', 4: '🏥', 5: '🚨' };

export function severityNumber(triageLevel, severityLevel) {
  if (severityLevel) return Number(severityLevel);
  return SEVERITY_LEVELS[triageLevel] || 3;
}

export function severityChip(level) {
  const n = Number(level) || 3;
  return `<span class="severity severity-${n}">
    <span aria-hidden="true">${SEVERITY_ICONS[n]}</span>
    <span>${escapeHtml(i18n.t(`severity.${n}`))}</span>
  </span>`;
}

/* ------------------------------------------------------------------ chrome */

// How many links stay in the header row; the rest go behind "More".
const NAV_PRIMARY = 6;

const NAV_BY_ROLE = {
  // Signed out, only what actually works without an account is offered.
  // Listing gated pages here would send a visitor straight to a login bounce.
  guest: [
    ['index.html', 'nav.home'],
    ['verify.html', 'nav.verify'],
  ],
  PATIENT: [
    ['index.html', 'nav.home'],
    ['triage.html', 'nav.triage'],
    ['recommend.html', 'nav.doctors'],
    ['appointments.html', 'nav.appointments'],
    ['records.html', 'nav.records'],
    ['hospitals.html', 'nav.hospitals'],
    ['triage.html?image=1', 'nav.imaging'],
    ['consultations.html', 'consult.title'],
    ['review.html', 'review.title'],
    ['labs.html', 'nav.labs'],
    ['provider.html', 'nav.provider'],
    ['map.html', 'nav.map'],
    ['pharmacy.html', 'nav.pharmacy'],
    ['account.html', 'nav.account'],
    ['notifications.html', 'notif.title'],
  ],
  DOCTOR: [
    ['doctor.html', 'nav.dashboard'],
    ['consultations.html', 'consult.title'],
    ['doctor-schedule.html', 'nav.schedule'],
    ['verify.html', 'nav.verify'],
    ['triage.html', 'nav.triage'],
    ['account.html', 'nav.account'],
    ['notifications.html', 'notif.title'],
  ],
  ADMIN: [
    ['admin.html', 'nav.dashboard'],
    ['hospitals.html', 'nav.hospitals'],
    ['doctors.html', 'nav.doctors'],
    ['verify.html', 'nav.verify'],
    ['account.html', 'nav.account'],
    ['notifications.html', 'notif.title'],
  ],
};

function navFor(user) {
  if (!user) return NAV_BY_ROLE.guest;
  return NAV_BY_ROLE[user.role] || NAV_BY_ROLE.PATIENT;
}

/* Count the reader's unread notifications and show them on the header bell.
 * Failure is silent: the bell is an ambient indicator, and an offline moment
 * or a hiccup must not throw errors onto every page. */
function updateNotificationBadge(badgeEl, userId) {
  api.get(`/notifications/${userId}`)
    .then((items) => {
      const unread = Array.isArray(items)
        ? items.filter((n) => !n.is_read).length
        : 0;
      if (unread > 0) {
        badgeEl.textContent = unread > 9 ? '9+' : String(unread);
        badgeEl.classList.remove('hidden');
        badgeEl.parentElement.setAttribute(
          'aria-label',
          `${i18n.t('notif.title')}: ${unread}`
        );
      } else {
        badgeEl.classList.add('hidden');
      }
    })
    .catch(() => {});
}

/* Switching language reloads the page. What the reader typed is carried over
 * once, in this tab only, and removed as soon as it is put back. Passwords,
 * files and hidden values are never kept. */
const TYPED_KEY = 'sasthosetu.typed';
const TYPED_FIELDS = 'main textarea[id], main input[id]:not([type=password]):not([type=file])'
  + ':not([type=hidden]):not([type=checkbox]):not([type=radio])';

function keepTypedText() {
  const values = {};
  document.querySelectorAll(TYPED_FIELDS).forEach((field) => {
    if (field.value && field.value !== field.defaultValue) values[field.id] = field.value;
  });
  try {
    sessionStorage.setItem(TYPED_KEY, JSON.stringify({ page: location.pathname + location.search, values }));
  } catch { /* storage unavailable: the page still switches language */ }
}

function restoreTypedText() {
  let kept;
  try {
    kept = JSON.parse(sessionStorage.getItem(TYPED_KEY));
    sessionStorage.removeItem(TYPED_KEY);
  } catch { return; }
  if (!kept || kept.page !== location.pathname + location.search) return;
  Object.entries(kept.values).forEach(([id, value]) => {
    const field = document.getElementById(id);
    if (field && !field.value) field.value = value;
  });
}

export function renderChrome({ active = '' } = {}) {
  theme.init();

  const user = session.user;
  const navLink = ([href, key]) => {
    const current = href === active;
    return `<a href="${href}" class="navlink${current ? ' navlink-active' : ''}"
        ${current ? 'aria-current="page"' : ''} data-i18n="${key}">${escapeHtml(i18n.t(key))}</a>`;
  };
  const destinations = navFor(user);
  const primary = destinations.slice(0, NAV_PRIMARY);
  const extra = destinations.slice(NAV_PRIMARY);
  const extraActive = extra.some(([href]) => href === active);
  const links = primary.map(navLink).join('') + (extra.length ? `
    <div class="nav-more" id="navMore">
      <button type="button" class="navlink nav-more-btn${extraActive ? ' navlink-active' : ''}" id="navMoreBtn"
        aria-expanded="false" aria-controls="navMoreList">${i18n.lang === 'bn' ? 'আরও' : 'More'} ▾</button>
      <div class="nav-more-list" id="navMoreList">${extra.map(navLink).join('')}</div>
    </div>` : '');

  const authArea = session.isAuthenticated
    ? `<button class="btn btn-ghost btn-sm" id="logoutBtn" data-i18n="nav.logout">${escapeHtml(i18n.t('nav.logout'))}</button>`
    : `<a href="login.html" class="btn btn-sm" data-i18n="nav.login">${escapeHtml(i18n.t('nav.login'))}</a>`;

  // The bell only appears for someone signed in, and carries the count of
  // unread notifications so the rest of the app's events (a confirmed
  // appointment, a ready prescription) are visible from every page.
  const bell = session.isAuthenticated
    ? `<a href="notifications.html" class="btn btn-ghost btn-sm notif-bell"
         id="notifBell" aria-label="${escapeHtml(i18n.t('notif.title'))}">
         <span aria-hidden="true">🔔</span>
         <span class="notif-badge hidden" id="notifBadge"></span>
       </a>`
    : '';

  const header = document.createElement('header');
  header.className = 'site-header no-print';
  header.innerHTML = `
    <a class="skip-link" href="#main">${i18n.lang === 'bn' ? 'মূল অংশে যান' : 'Skip to content'}</a>
    <div class="header-inner container">
      <a class="brand" href="index.html" aria-label="${escapeHtml(i18n.t('app.name') + ' ' + i18n.t('app.tagline'))}">
        <span class="brand-mark" aria-hidden="true">✚</span>
        <span class="brand-text">
          <strong data-i18n="app.name">${escapeHtml(i18n.t('app.name'))}</strong>
          <small data-i18n="app.tagline">${escapeHtml(i18n.t('app.tagline'))}</small>
        </span>
      </a>
      <button class="nav-toggle btn btn-ghost btn-sm" id="navToggle"
        aria-expanded="false" aria-controls="primaryNav" aria-label="Menu">☰</button>
      <nav class="primary-nav" id="primaryNav" aria-label="Primary">${links}</nav>
      <div class="header-actions">
        ${bell}
        <button class="btn btn-ghost btn-sm" id="langBtn" aria-label="${i18n.lang === 'bn' ? 'EN: Switch to English' : 'বাং: বাংলায় পরিবর্তন'}">
          ${i18n.lang === 'bn' ? 'EN' : 'বাং'}
        </button>
        <button class="btn btn-ghost btn-sm" id="themeBtn" aria-label="Toggle dark mode">
          ${theme.current === 'dark' ? '☀' : '☾'}
        </button>
        ${authArea}
      </div>
    </div>
    <div class="offline-banner hidden" id="offlineBanner" role="status">
      ${escapeHtml(i18n.t('status.offline'))}
    </div>`;

  document.body.prepend(header);
  enhanceTabs();
  const main = document.getElementById('main');
  if (main) {
    if (!main.hasAttribute('tabindex')) main.setAttribute('tabindex', '-1');
    header.querySelector('.skip-link').addEventListener('click', () => main.focus());
  }

  const badge = header.querySelector('#notifBadge');
  if (badge && session.user?.user_id) {
    updateNotificationBadge(badge, session.user.user_id);
  }

  header.querySelector('#langBtn').addEventListener('click', () => {
    i18n.toggle();
    keepTypedText();
    window.location.reload();
  });
  restoreTypedText();
  const more = header.querySelector('#navMore');
  if (more) {
    const moreBtn = more.querySelector('#navMoreBtn');
    const setMore = (open) => {
      more.classList.toggle('open', open);
      moreBtn.setAttribute('aria-expanded', String(open));
    };
    moreBtn.addEventListener('click', () => setMore(!more.classList.contains('open')));
    document.addEventListener('click', (event) => {
      if (!more.contains(event.target)) setMore(false);
    });
    // Letter widths differ between computers. Links that do not fit the row
    // move behind "More" rather than squeezing or covering one another.
    const nav = header.querySelector('#primaryNav');
    const list = more.querySelector('#navMoreList');
    const fitRow = () => {
      while (list.firstElementChild?.dataset.moved) more.before(list.firstElementChild);
      nav.querySelectorAll(':scope > [data-moved]').forEach((link) => delete link.dataset.moved);
      if (getComputedStyle(moreBtn).display !== 'none') {
        while (nav.scrollWidth > nav.clientWidth && more.previousElementSibling) {
          const link = more.previousElementSibling;
          link.dataset.moved = 'true';
          list.prepend(link);
        }
      }
      moreBtn.classList.toggle('navlink-active', Boolean(
        getComputedStyle(moreBtn).display !== 'none' && list.querySelector('.navlink-active'),
      ));
    };
    fitRow();
    window.addEventListener('resize', fitRow);
    document.fonts?.ready.then(fitRow);
    more.addEventListener('focusout', (event) => {
      if (event.relatedTarget && !more.contains(event.relatedTarget)) setMore(false);
    });
    more.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && more.classList.contains('open')) {
        setMore(false);
        moreBtn.focus();
      }
    });
  }
  header.querySelector('#themeBtn').addEventListener('click', () => {
    theme.toggle();
    header.querySelector('#themeBtn').textContent =
      theme.current === 'dark' ? '☀' : '☾';
  });
  header.querySelector('#navToggle').addEventListener('click', (event) => {
    const nav = header.querySelector('#primaryNav');
    const open = nav.classList.toggle('open');
    event.currentTarget.setAttribute('aria-expanded', String(open));
  });
  header.addEventListener('keydown', (event) => {
    const nav = header.querySelector('#primaryNav');
    if (event.key === 'Escape' && nav.classList.contains('open')) {
      nav.classList.remove('open');
      const toggle = header.querySelector('#navToggle');
      toggle.setAttribute('aria-expanded', 'false');
      toggle.focus();
    }
  });
  const logout = header.querySelector('#logoutBtn');
  if (logout) {
    logout.addEventListener('click', async () => {
      // Read before the session is cleared: after signing out there is no
      // role left to decide where to go, and an administrator should not be
      // dropped onto the public site.
      const role = session.user?.role;
      // Awaited: leaving the page before the cached records are deleted
      // would abandon the deletion and leave them readable.
      await api.logout();
      window.location.href = role === 'ADMIN'
        ? 'staff-portal.html'
        : role === 'DOCTOR'
          ? 'doctor-login.html'
          : 'login.html';
    });
  }

  const banner = header.querySelector('#offlineBanner');
  const syncBanner = () => banner.classList.toggle('hidden', navigator.onLine);
  window.addEventListener('online', syncBanner);
  window.addEventListener('offline', syncBanner);
  syncBanner();

  window.addEventListener('unauthorized', () => {
    toast(i18n.t('auth.needLogin'), 'danger');
    // The session is already gone by the time this fires, so the page being
    // viewed is the only clue about which portal to return to.
    const page = window.location.pathname.split('/').pop();
    setTimeout(() => {
      window.location.href = PORTAL_FOR_PAGE[page] || 'login.html';
    }, 1200);
  });

  window.addEventListener('queueflushed', (event) => {
    toast(`${event.detail.sent} ${i18n.t('status.saved')}`, 'success');
  });

  if (navigator.onLine && queue.size > 0) flushQueue();

  i18n.apply();
  return header;
}

export function renderFooter() {
  const footer = document.createElement('footer');
  footer.className = 'site-footer no-print';
  footer.innerHTML = `
    <div class="container">
      <p class="small muted mb-0">
        <strong data-i18n="app.name">${escapeHtml(i18n.t('app.name'))}</strong> ·
        <span data-i18n="disclaimer">${escapeHtml(i18n.t('disclaimer'))}</span>
      </p>
      <p class="tiny subtle mb-0">
        <span data-i18n="emergency.call">${escapeHtml(i18n.t('emergency.call'))}</span>
      </p>
    </div>`;
  document.body.appendChild(footer);
  return footer;
}

/* ------------------------------------------------------------- guards etc */

/* Which sign-in page a visitor should be sent to when they are not signed
 * in. Decided from the page they asked for, since a page's own role guard is
 * what knows who belongs there. doctors.html is deliberately absent: it is
 * the patient-facing doctor directory, not the administration list.
 */
const PORTAL_FOR_PAGE = {
  'admin.html': 'staff-portal.html',
  'docs-admin.html': 'staff-portal.html',
  'doctor.html': 'doctor-login.html',
  'doctor-schedule.html': 'doctor-login.html',
};

export function requireAuth(...roles) {
  if (!session.isAuthenticated) {
    const page = window.location.pathname.split('/').pop();
    const portal = PORTAL_FOR_PAGE[page]
      || (roles.includes('ADMIN') && roles.length === 1
        ? 'staff-portal.html'
        : 'login.html');
    const image = page === 'triage.html'
      ? new URLSearchParams(location.search).get('image') : null;
    const destination = ['1', 'skin', 'xray', 'eye', 'oral'].includes(image)
      ? `${page}?image=${image}` : page;
    window.location.href = `${portal}?next=${encodeURIComponent(destination)}`;
    return false;
  }
  if (roles.length && !session.hasRole(...roles)) {
    document.body.innerHTML =
      `<div class="container"><div class="alert alert-danger mt-4">
        ${escapeHtml(i18n.t('auth.needLogin'))}</div></div>`;
    return false;
  }
  return true;
}

export function skeletonList(count = 3) {
  return Array.from({ length: count })
    .map(
      () => `<div class="card"><div class="skeleton" style="height:16px;width:60%"></div>
      <div class="skeleton mt-4" style="height:12px;width:90%"></div></div>`
    )
    .join('');
}

export function emptyState(messageKey = 'status.none', icon = '🔍') {
  return `<div class="empty">
    <div class="empty-icon" aria-hidden="true">${icon}</div>
    <p class="mb-0">${escapeHtml(i18n.t(messageKey))}</p>
  </div>`;
}

export function errorState(message) {
  return `<div class="alert alert-danger">${escapeHtml(message)}</div>`;
}

export function setBusy(button, busy, label) {
  if (!button) return;
  button.disabled = busy;
  if (busy) {
    button.dataset.originalLabel = button.innerHTML;
    button.innerHTML = `<span class="spinner" aria-hidden="true"></span> ${escapeHtml(
      label || i18n.t('status.loading')
    )}`;
  } else if (button.dataset.originalLabel) {
    button.innerHTML = button.dataset.originalLabel;
  }
}
