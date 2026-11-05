import {t} from './i18n.js';
// Small, framework-free interactions for the administrator workspace.
// Navigation always goes through the application's existing tab buttons.
const SVG_NS = 'http://www.w3.org/2000/svg';
const ICONS = {
  observe: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4"/><circle cx="12" cy="10.5" r="3"/>',
  people: '<circle cx="9" cy="8" r="3"/><path d="M3 21v-2a6 6 0 0 1 12 0v2m1-16a3 3 0 0 1 0 6m3 10v-2a6 6 0 0 0-3-5.2"/>',
  groups: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M8 9v11m-5-6h18"/>',
  events: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  cameras: '<rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/>',
  reports: '<path d="M14 3H5v18h14V8zM14 3v5h5M8 12h8m-8 4h5"/>',
  schedule: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18m-13 4h2m4 0h2m-8 3h2"/>',
  accounts: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2m-5-1 2 2 4-4"/>',
  register: '<path d="M8 3H5a2 2 0 0 0-2 2v3m13-5h3a2 2 0 0 1 2 2v3M3 16v3a2 2 0 0 0 2 2h3m13-5v3a2 2 0 0 1-2 2h-3"/><circle cx="12" cy="10" r="3"/><path d="M7 17a5 5 0 0 1 10 0"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  warning: '<path d="m12 3 10 18H2zM12 9v4m0 4h.01"/>',
};

let initialized = false;
let currentRole = '';
let mediaQuery;
let scrim;
let bottomNav;
let menuButton;
let previousMenuFocus;
let activeConfirmation;
let confirmQueue = Promise.resolve();

function icon(name) {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('width', '18');
  svg.setAttribute('height', '18');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('stroke', 'currentColor');
  svg.setAttribute('stroke-width', '1.7');
  svg.setAttribute('stroke-linecap', 'round');
  svg.setAttribute('stroke-linejoin', 'round');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('focusable', 'false');
  svg.classList.add('admin-ui-icon');
  // The markup above is a local, static icon set, never user-provided HTML.
  svg.innerHTML = ICONS[name] || ICONS.observe;
  return svg;
}

function tabButtons() {
  return [...document.querySelectorAll('#workspace .sidebar button[data-tab]')];
}

function scanIsActive() {
  const scan = document.getElementById('registration-scan');
  return Boolean(scan && !scan.hidden) || Boolean(document.getElementById('register-video')?.srcObject);
}

function setMenu(open, restoreFocus = true) {
  const allowed = currentRole === 'admin' && mediaQuery?.matches;
  const next = Boolean(open && allowed);
  const wasOpen = document.body.classList.contains('admin-menu-open');
  document.body.classList.toggle('admin-menu-open', next);
  const sidebar = document.querySelector('#workspace .sidebar');
  if (sidebar) sidebar.inert = Boolean(mediaQuery?.matches && !next);
  if (scrim) scrim.hidden = !next;
  if (menuButton) menuButton.setAttribute('aria-expanded', String(next));
  bottomNav?.querySelector('[data-destination="menu"]')?.setAttribute('aria-expanded', String(next));
  if (next && !wasOpen) {
    previousMenuFocus = document.activeElement;
    (tabButtons().find(button => button.classList.contains('active')) || tabButtons()[0])?.focus();
  } else if (wasOpen && !next && restoreFocus && previousMenuFocus?.isConnected) {
    previousMenuFocus.focus({preventScroll: true});
  }
}

function navigateTo(destination) {
  if (currentRole !== 'admin' || scanIsActive()) return;
  const target = tabButtons().find(button => button.dataset.tab === destination && !button.disabled);
  if (!target) return;
  setMenu(false, false);
  target.click();
}

function updateNavigation() {
  const active = tabButtons().find(button => button.classList.contains('active'))?.dataset.tab;
  for (const button of tabButtons()) {
    if (button.dataset.tab === active) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  bottomNav?.querySelectorAll('[data-destination]').forEach(button => {
    const destination = button.dataset.destination;
    const selected = destination === active || (destination === 'menu' && !['observe', 'people', 'events'].includes(active));
    button.classList.toggle('active', selected);
    if (selected) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  });
}

function installSwipeNavigation() {
  let start;
  const eligible = target => target instanceof Element && target.closest('.page-heading, #admin-mobile-nav, #workspace .sidebar nav') &&
    !target.closest('input, textarea, select, video, canvas, table, .table-scroll, [contenteditable="true"]');
  document.addEventListener('touchstart', event => {
    start = undefined;
    if (currentRole !== 'admin' || !mediaQuery.matches || scanIsActive() || document.querySelector('dialog[open]') || event.touches.length !== 1 || !eligible(event.target)) return;
    start = {x: event.touches[0].clientX, y: event.touches[0].clientY};
  }, {passive: true});
  document.addEventListener('touchend', event => {
    if (!start) return;
    const from = start;
    start = undefined;
    if (event.changedTouches.length !== 1 || scanIsActive()) return;
    const dx = event.changedTouches[0].clientX - from.x;
    const dy = event.changedTouches[0].clientY - from.y;
    if (Math.abs(dx) < 85 || Math.abs(dy) > 45 || Math.abs(dx) < Math.abs(dy) * 1.8) return;
    const buttons = tabButtons().filter(button => !button.disabled && !button.hidden);
    const current = buttons.findIndex(button => button.classList.contains('active'));
    const next = current + (dx < 0 ? 1 : -1);
    if (current >= 0 && next >= 0 && next < buttons.length) navigateTo(buttons[next].dataset.tab);
  }, {passive: true});
  document.addEventListener('touchcancel', () => {start = undefined;}, {passive: true});
}

export function initAdminUI() {
  if (initialized) return;
  initialized = true;
  mediaQuery = window.matchMedia('(max-width: 900px)');
  const sidebar = document.querySelector('#workspace .sidebar');
  if (sidebar && !sidebar.id) sidebar.id = 'admin-sidebar';
  for (const button of tabButtons()) {
    const placeholder = button.querySelector(':scope > span[aria-hidden="true"]');
    if (placeholder) placeholder.replaceWith(icon(button.dataset.tab));
    else if (!button.querySelector(':scope > svg.admin-ui-icon')) button.prepend(icon(button.dataset.tab));
    button.addEventListener('click', () => setMenu(false, false));
  }
  menuButton = document.getElementById('admin-menu-toggle');
  if (menuButton) {
    menuButton.type = 'button';
    menuButton.setAttribute('aria-controls', 'admin-sidebar');
    menuButton.setAttribute('aria-expanded', 'false');
    menuButton.setAttribute('aria-label', t('Открыть меню разделов'));
    if (!menuButton.querySelector('svg')) menuButton.prepend(icon('menu'));
    menuButton.addEventListener('click', () => setMenu(!document.body.classList.contains('admin-menu-open')));
  }
  scrim = document.createElement('button');
  scrim.type = 'button';
  scrim.className = 'admin-nav-scrim';
  scrim.hidden = true;
  scrim.tabIndex = -1;
  scrim.setAttribute('aria-label', t('Закрыть меню'));
  scrim.addEventListener('click', () => setMenu(false));
  document.body.append(scrim);

  bottomNav = document.createElement('nav');
  bottomNav.id = 'admin-mobile-nav';
  bottomNav.className = 'admin-mobile-nav';
  bottomNav.setAttribute('aria-label', t('Быстрая навигация'));
  bottomNav.hidden = currentRole !== 'admin';
  for (const [destination, label] of [['observe', 'Наблюдение'], ['people', 'Люди'], ['events', 'События'], ['menu', 'Ещё']]) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.destination = destination;
    const caption = document.createElement('span'); caption.dataset.i18n = label; caption.textContent = t(label); button.append(icon(destination), caption);
    if (destination === 'menu') {
      button.setAttribute('aria-controls', 'admin-sidebar');
      button.setAttribute('aria-expanded', 'false');
    }
    button.addEventListener('click', () => destination === 'menu' ? setMenu(!document.body.classList.contains('admin-menu-open')) : navigateTo(destination));
    bottomNav.append(button);
  }
  document.body.append(bottomNav);
  if (sidebar) new MutationObserver(updateNavigation).observe(sidebar, {subtree: true, attributes: true, attributeFilter: ['class']});
  mediaQuery.addEventListener('change', () => setMenu(false, false));
  document.addEventListener('keydown', event => {
    if (!document.body.classList.contains('admin-menu-open')) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      setMenu(false);
    } else if (event.key === 'Tab' && !document.querySelector('dialog[open]')) {
      const buttons = tabButtons().filter(button => !button.disabled && !button.hidden);
      if (!buttons.length) return;
      const first = buttons[0], last = buttons.at(-1);
      if (event.shiftKey && document.activeElement === first) {event.preventDefault(); last.focus();}
      else if (!event.shiftKey && document.activeElement === last) {event.preventDefault(); first.focus();}
    }
  });
  sidebar?.addEventListener('keydown', event => {
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key) || !event.target.matches('button[data-tab]')) return;
    const buttons = tabButtons().filter(button => !button.disabled && !button.hidden);
    const index = buttons.indexOf(event.target);
    let next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 : (index + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length;
    event.preventDefault();
    buttons[next]?.focus();
  });
  installSwipeNavigation();
  updateNavigation();
  setAdminRole(currentRole);
}

export function setAdminRole(role) {
  currentRole = role || '';
  document.body.dataset.role = currentRole || 'guest';
  if (bottomNav) bottomNav.hidden = currentRole !== 'admin';
  if (menuButton) menuButton.hidden = currentRole !== 'admin';
  if (currentRole !== 'admin') {
    setMenu(false, false);
    activeConfirmation?.(false);
  }
}

function openConfirmation(message, {danger = true, title = 'Подтвердите действие', confirmLabel = danger ? 'Удалить' : 'Подтвердить', cancelLabel = 'Отмена'} = {}) {
  return new Promise(resolve => {
    const previousFocus = document.activeElement;
    const dialog = document.createElement('dialog');
    dialog.className = 'admin-confirm-dialog';
    const id = 'admin-confirm-' + Math.random().toString(36).slice(2);
    const symbol = document.createElement('span');
    symbol.className = 'admin-confirm-icon';
    symbol.append(icon('warning'));
    const heading = document.createElement('h2');
    heading.className = 'admin-confirm-title';
    heading.id = id;
    heading.dataset.i18n = title; heading.textContent = t(title);
    const description = document.createElement('p');
    description.className = 'admin-confirm-message';
    description.id = id + '-description';
    description.dataset.i18n = message; description.textContent = t(message);
    const actions = document.createElement('div');
    actions.className = 'admin-confirm-actions';
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.className = 'secondary';
    cancel.dataset.i18n = cancelLabel; cancel.textContent = t(cancelLabel);
    const accept = document.createElement('button');
    accept.type = 'button';
    accept.className = danger ? 'danger' : 'primary';
    accept.dataset.i18n = confirmLabel; accept.textContent = t(confirmLabel);
    actions.append(cancel, accept);
    dialog.append(symbol, heading, description, actions);
    dialog.setAttribute('aria-labelledby', id);
    dialog.setAttribute('aria-describedby', description.id);
    document.body.append(dialog);
    let finished = false;
    const finish = result => {
      if (finished) return;
      finished = true;
      if (activeConfirmation === finish) activeConfirmation = undefined;
      if (dialog.open) dialog.close();
      dialog.remove();
      if (previousFocus?.isConnected) previousFocus.focus({preventScroll: true});
      resolve(Boolean(result));
    };
    activeConfirmation = finish;
    cancel.addEventListener('click', () => finish(false));
    accept.addEventListener('click', () => finish(true));
    dialog.addEventListener('cancel', event => {event.preventDefault(); finish(false);});
    dialog.addEventListener('close', () => finish(false));
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const bounds = dialog.getBoundingClientRect();
      if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) finish(false);
    });
    dialog.showModal();
    cancel.focus();
  });
}

export function confirmAction(message, options = {}) {
  // A second action never replaces an unanswered confirmation dialog.
  const result = confirmQueue.then(() => openConfirmation(message, options));
  confirmQueue = result.catch(() => false);
  return result;
}

export async function withButton(button, action) {
  if (!button) return action();
  if (button.disabled || button.getAttribute('aria-busy') === 'true') return;
  const wasDisabled = button.disabled;
  const previousBusy = button.getAttribute('aria-busy');
  button.disabled = true;
  button.setAttribute('aria-busy', 'true');
  button.classList.add('is-busy');
  try {
    return await action();
  } finally {
    button.disabled = wasDisabled;
    if (previousBusy === null) button.removeAttribute('aria-busy');
    else button.setAttribute('aria-busy', previousBusy);
    button.classList.remove('is-busy');
  }
}
