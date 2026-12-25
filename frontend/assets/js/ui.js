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
    ['index.html#features', 'nav.features'],
    ['index.html#updates', 'nav.updates'],
    ['about.html', 'nav.about'],
    ['index.html#contact', 'nav.contact'],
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
  ensureBanglaFont();
  theme.init();

  const user = session.user;
  const allLinks = navFor(user);
  const primaryCount = user?.role === 'PATIENT' ? 5
    : user?.role === 'DOCTOR' || user?.role === 'ADMIN' ? 4
      : allLinks.length;
  const renderLink = ([href, key]) => {
      const current = href === active;
      return `<a href="${href}" class="navlink${current ? ' navlink-active' : ''}"
        ${current ? 'aria-current="page"' : ''} data-i18n="${key}">${escapeHtml(i18n.t(key))}</a>`;
  };
  const links = allLinks.slice(0, primaryCount).map(renderLink).join('');
  const overflowLinks = allLinks.slice(primaryCount);
  const moreActive = overflowLinks.some(([href]) => href === active);
  const moreMenu = overflowLinks.length
    ? `<details class="nav-more${moreActive ? ' nav-more-current' : ''}">
         <summary data-i18n="nav.more">${escapeHtml(i18n.t('nav.more'))}</summary>
         <div class="nav-more-menu">${overflowLinks.map(renderLink).join('')}</div>
       </details>`
    : '';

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
        <img class="brand-mark" src="assets/icons/sasthosetu.png" width="44" height="44" alt="">
        <span class="brand-text">
          <strong data-i18n="app.name">${escapeHtml(i18n.t('app.name'))}</strong>
          <small data-i18n="app.tagline">${escapeHtml(i18n.t('app.tagline'))}</small>
        </span>
      </a>
      <button class="nav-toggle btn btn-ghost btn-sm" id="navToggle"
        aria-expanded="false" aria-controls="primaryNav" aria-label="Menu">☰</button>
      <nav class="primary-nav" id="primaryNav" aria-label="Primary">${links}${moreMenu}</nav>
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
  if (active === 'index.html' && !user) {
    const links = header.querySelectorAll('#primaryNav .navlink');
    const syncSection = () => {
      const section = location.hash === '#how' ? '#features' : location.hash;
      const target = active + section;
      const current = allLinks.some(([href]) => href === target) ? target : active;
      links.forEach(link => {
        const selected = link.getAttribute('href') === current;
        link.classList.toggle('navlink-active', selected);
        if (selected) link.setAttribute('aria-current', current === active ? 'page' : 'location');
        else link.removeAttribute('aria-current');
      });
    };
    syncSection();
    window.addEventListener('hashchange', syncSection);
  }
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
  header.querySelector('#primaryNav').addEventListener('click', event => {
    if (!event.target.closest('a')) return;
    event.currentTarget.classList.remove('open');
    header.querySelector('#navToggle').setAttribute('aria-expanded', 'false');
  });
  header.addEventListener('keydown', (event) => {
    const nav = header.querySelector('#primaryNav');
    if (event.key === 'Escape' && nav.classList.contains('open')) {
      nav.classList.remove('open');
      const toggle = header.querySelector('#navToggle');
      toggle.setAttribute('aria-expanded', 'false');
      toggle.focus();
    } else if (event.key === 'Escape') {
      const more = header.querySelector('.nav-more[open]');
      if (more) {
        more.open = false;
        more.querySelector('summary').focus();
      }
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
  ensureBanglaFont();
  const footer = document.createElement('footer');
  footer.className = 'site-footer no-print';
  const label = (bn, en) => i18n.lang === 'bn' ? bn : en;
  const name = escapeHtml(i18n.t('app.name'));
  const group = (title, links) => `
    <nav class="footer-links" aria-label="${title}">
      <strong>${title}</strong>
      ${links.map(([href, text]) => `<a href="${href}">${text}</a>`).join('')}
    </nav>`;
  footer.innerHTML = `
    <div class="container footer-layout">
      <div class="footer-brand">
        <a class="brand footer-logo" href="index.html">
          <img class="brand-mark" src="assets/icons/sasthosetu.png" width="44" height="44" alt="">
          <strong>${name}</strong>
        </a>
        <a class="footer-email" href="mailto:info@sasthosetu.org">
          <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <rect x="2" y="4" width="20" height="16" rx="3"/><path d="m3 6 9 7 9-7"/>
          </svg>
          info@sasthosetu.org
        </a>
        <nav class="footer-social" aria-label="${label('সামাজিক যোগাযোগমাধ্যম', 'Social media')}">
          <a href="https://www.facebook.com/sasthosetubd/" target="_blank" rel="noopener noreferrer" aria-label="Facebook @sasthosetubd" title="Facebook">
            <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M14 23V13h3.5l.6-4H14V6.6c0-1.2.4-2.1 2.2-2.1H18V1.2C17.4 1.1 16.2 1 15 1c-3.2 0-5.3 2-5.3 5.5V9H6v4h3.7v10Z"/></svg>
          </a>
          <a href="https://www.instagram.com/sasthosetubd/" target="_blank" rel="noopener noreferrer" aria-label="Instagram @sasthosetubd" title="Instagram">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="2.5" y="2.5" width="19" height="19" rx="5.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="17.7" cy="6.4" r="1.2" fill="currentColor" stroke="none"/></svg>
          </a>
          <a href="https://www.linkedin.com/company/sasthosetubd/" target="_blank" rel="noopener noreferrer" aria-label="LinkedIn SasthoSetu BD" title="LinkedIn">
            <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="4.5" cy="4.5" r="2.4"/><path d="M2.4 8.5h4.2V22H2.4zM9.3 8.5h4V10.4c.8-1.4 2.2-2.3 4.2-2.3 4 0 4.7 2.5 4.7 6.2V22H18v-6.9c0-1.7 0-3.4-2.2-3.4s-2.3 1.8-2.3 3.3v7H9.3z"/></svg>
          </a>
        </nav>
        <svg class="footer-bridge" viewBox="0 0 300 74" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true">
          <circle cx="214" cy="27" r="16" fill="currentColor" opacity=".22" stroke="none"/>
          <path d="M2 51H298M24 51Q62 48 92 12Q148 71 204 12Q234 48 273 51M92 7V58M204 7V58M72 31V51M112 30V51M130 39V51M148 42V51M166 39V51M184 30V51M224 31V51"/>
          <path opacity=".6" d="M12 59H112M184 59H287M57 66H140M156 66H244M116 72H180M132 13q6 -4 11 1q5 -5 11 -1M154 6q4 -3 8 1q4 -4 8 -1"/>
        </svg>
      </div>
      ${group(label('স্বাস্থ্যসেবা', 'Find care'), [
        ['triage.html', label('উপসর্গ যাচাই', 'Check symptoms')],
        ['doctors.html', label('ডাক্তার খুঁজুন', 'Find a doctor')],
        ['hospitals.html', label('হাসপাতাল খুঁজুন', 'Find a hospital')],
        ['pharmacy.html', label('ওষুধ খুঁজুন', 'Find medicine')],
      ])}
      ${group(label('স্বাস্থ্যসেতু সম্পর্কে', 'About SasthoSetu'), [
        ['index.html#features', label('আমাদের সেবা', 'Our services')],
        ['index.html#updates', label('স্বাস্থ্য সংবাদ', 'Health news')],
        ['about.html', label('আমাদের সম্পর্কে', 'About us')],
        ['index.html#how', label('ব্যবহারবিধি', 'How it works')],
        ['index.html#contact', label('যোগাযোগ', 'Contact')],
        ['docs.html', label('ডকুমেন্টেশন', 'Documentation')],
      ])}
      <div class="footer-emergency">
        <strong>${label('জরুরি সহায়তা', 'Emergency help')}</strong>
        <p>${label('জরুরি অবস্থায় সরাসরি জাতীয় জরুরি সেবায় কল করুন।', 'In an emergency, call Bangladesh’s national emergency service directly.')}</p>
        <a class="footer-call" href="tel:999">
          <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M4 3h4l2 5-3 2a16 16 0 0 0 7 7l2-3 5 2v4q0 2-3 1C10 20 4 14 3 6Q2 3 4 3Z"/></svg>
          ${label('৯৯৯-এ কল করুন', 'Call 999')}
        </a>
      </div>
    </div>
    <div class="container footer-note">
      <span data-i18n="disclaimer">${escapeHtml(i18n.t('disclaimer'))}</span>
      ${label('সেবার তথ্য সংশ্লিষ্ট প্রতিষ্ঠানে নিশ্চিত করুন।', 'Confirm service details with the provider.')}
    </div>
    <div class="footer-base">
      <div class="container footer-bottom">
        <span>© ${new Date().getFullYear()} ${name} · ${label('প্রোটোটাইপ', 'Prototype')}</span>
        ${session.isAuthenticated ? '' : `<a href="login.html">${label('লগইন', 'Sign in')}</a>`}
        <a href="#">${label('উপরে ফিরুন', 'Back to top')} <span aria-hidden="true">↑</span></a>
      </div>
    </div>`;
  document.body.appendChild(footer);
  return footer;
}

function ensureBanglaFont() {
  if (document.querySelector('link[href*="family=Noto+Sans+Bengali"]')) return;
  const preconnect = document.createElement('link');
  preconnect.rel = 'preconnect';
  preconnect.href = 'https://fonts.googleapis.com';
  document.head.appendChild(preconnect);
  const fontOrigin = document.createElement('link');
  fontOrigin.rel = 'preconnect';
  fontOrigin.href = 'https://fonts.gstatic.com';
  fontOrigin.crossOrigin = 'anonymous';
  document.head.appendChild(fontOrigin);
  const font = document.createElement('link');
  font.rel = 'stylesheet';
  font.href = 'https://fonts.googleapis.com/css2?family=Noto+Sans+Bengali:wght@400;500;600;700;800&display=swap';
  document.head.appendChild(font);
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
