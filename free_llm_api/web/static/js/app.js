/* ==========================================================================
   Free LLM API — Shared frontend runtime
   Zero external dependencies. Exposes window.App for page scripts.
   ========================================================================== */
(function () {
  'use strict';

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function icon(name, cls) {
    return `<svg${cls ? ` class="${escapeHtml(cls)}"` : ''} aria-hidden="true"><use href="#i-${escapeHtml(name)}"></use></svg>`;
  }

  function formatNumber(num) {
    const n = Number(num);
    if (!Number.isFinite(n)) return '0';
    return n.toLocaleString('en-US');
  }

  function formatCompact(num) {
    const n = Number(num);
    if (!Number.isFinite(n)) return '0';
    if (n >= 1e6) return (n / 1e6).toFixed(1).replace(/\.0$/, '') + 'M';
    if (n >= 1e3) return (n / 1e3).toFixed(1).replace(/\.0$/, '') + 'k';
    return String(Math.round(n));
  }

  function formatLatency(ms) {
    const n = Number(ms);
    if (!Number.isFinite(n) || n <= 0) return '—';
    if (n < 1000) return `${Math.round(n)}ms`;
    return `${(n / 1000).toFixed(2)}s`;
  }

  function formatBytes(bytes) {
    const n = Number(bytes);
    if (!Number.isFinite(n) || n <= 0) return '0 B';
    const units = ['B', 'KB', 'MB', 'GB'];
    const i = Math.min(Math.floor(Math.log(n) / Math.log(1024)), units.length - 1);
    return `${(n / Math.pow(1024, i)).toFixed(i ? 1 : 0)} ${units[i]}`;
  }

  function formatRelative(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '—';
    const s = Math.floor((Date.now() - d.getTime()) / 1000);
    if (s < 60) return 'just now';
    if (s < 3600) return `${Math.floor(s / 60)}m ago`;
    if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
    return `${Math.floor(s / 86400)}d ago`;
  }

  function debounce(fn, wait) {
    let timer;
    return function (...args) {
      clearTimeout(timer);
      timer = setTimeout(() => fn.apply(this, args), wait);
    };
  }

  /* ------------------------------------------------------------------------
     Preferences
     ------------------------------------------------------------------------ */
  const prefs = {
    get(key, fallback) {
      try {
        const raw = localStorage.getItem('llm.' + key);
        return raw === null ? fallback : JSON.parse(raw);
      } catch (e) { return fallback; }
    },
    set(key, value) {
      try { localStorage.setItem('llm.' + key, JSON.stringify(value)); } catch (e) {}
    }
  };

  /* ------------------------------------------------------------------------
     API client
     ------------------------------------------------------------------------ */
  async function request(method, url, body, timeoutMs) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs || 30000);
    const opts = { method, signal: controller.signal, headers: { Accept: 'application/json' } };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    try {
      const res = await fetch(url, opts);
      const text = await res.text();
      let data = null;
      try { data = text ? JSON.parse(text) : null; } catch (e) { data = text; }
      if (!res.ok) {
        const detail = data && typeof data === 'object' ? (data.detail || data.error || data.message) : data;
        const msg = typeof detail === 'object' && detail ? (detail.error || detail.message || JSON.stringify(detail)) : detail;
        throw new Error(msg || `Request failed (${res.status})`);
      }
      return data;
    } catch (err) {
      if (err.name === 'AbortError') throw new Error('Request timed out');
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  const api = {
    get: (url, timeout) => request('GET', url, undefined, timeout),
    post: (url, body, timeout) => request('POST', url, body, timeout),
    del: (url, timeout) => request('DELETE', url, undefined, timeout),
  };

  /* ------------------------------------------------------------------------
     Toasts
     ------------------------------------------------------------------------ */
  const TOAST_ICONS = { success: 'check', error: 'alert', warning: 'alert', info: 'info' };

  function toast(message, type) {
    const kind = type || 'info';
    const region = $('#toast-region');
    if (!region) return;
    const el = document.createElement('div');
    el.className = 'toast toast-' + kind;
    el.innerHTML = `${icon(TOAST_ICONS[kind] || 'info')}<span>${escapeHtml(message)}</span>`;
    const close = document.createElement('button');
    close.className = 'toast-close';
    close.setAttribute('aria-label', 'Dismiss');
    close.innerHTML = icon('x');
    close.addEventListener('click', () => el.remove());
    el.appendChild(close);
    region.appendChild(el);
    setTimeout(() => { if (el.isConnected) el.remove(); }, 4200);
  }

  /* ------------------------------------------------------------------------
     Modal
     ------------------------------------------------------------------------ */
  function openModal(title, subtitle, html) {
    $('#modal-title').textContent = title || 'Details';
    $('#modal-subtitle').textContent = subtitle || '';
    $('#modal-body').innerHTML = html || '';
    $('#modal-overlay').classList.add('open');
    $('#modal-close').focus();
  }

  function closeModal() {
    $('#modal-overlay').classList.remove('open');
  }

  /* ------------------------------------------------------------------------
     Theme & density
     ------------------------------------------------------------------------ */
  function syncThemeButton() {
    const btn = $('#theme-toggle');
    if (!btn) return;
    const theme = document.documentElement.getAttribute('data-theme') || 'dark';
    const next = theme === 'dark' ? 'light' : 'dark';
    btn.innerHTML = icon(theme === 'dark' ? 'sun' : 'moon');
    btn.setAttribute('aria-label', `Switch to ${next} theme`);
    btn.title = `Switch to ${next} theme`;
    const meta = $('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', theme === 'dark' ? '#121417' : '#f4f2ec');
  }

  function setTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    prefs.set('theme', theme);
    syncThemeButton();
    document.dispatchEvent(new CustomEvent('llm:themechange', { detail: { theme } }));
  }

  function toggleTheme() {
    const current = document.documentElement.getAttribute('data-theme') || 'dark';
    setTheme(current === 'dark' ? 'light' : 'dark');
  }

  function setDensity(compact) {
    document.documentElement.classList.toggle('density-compact', !!compact);
    prefs.set('density', !!compact);
    document.dispatchEvent(new CustomEvent('llm:densitychange', { detail: { compact: !!compact } }));
  }

  /* ------------------------------------------------------------------------
     Sidebar drawer
     ------------------------------------------------------------------------ */
  function setDrawer(open) {
    const sidebar = $('#sidebar');
    const backdrop = $('#drawer-backdrop');
    const toggle = $('#menu-toggle');
    if (sidebar) sidebar.classList.toggle('open', !!open);
    if (backdrop) backdrop.classList.toggle('open', !!open);
    if (toggle) toggle.setAttribute('aria-expanded', String(!!open));
  }

  /* ------------------------------------------------------------------------
     Command palette
     ------------------------------------------------------------------------ */
  const PAGES = [
    { label: 'Overview', href: '/', icon: 'home', keywords: 'home landing start' },
    { label: 'Dashboard', href: '/dashboard', icon: 'grid', keywords: 'metrics telemetry stats' },
    { label: 'Chat Playground', href: '/chat', icon: 'chat', keywords: 'prompt stream conversation' },
    { label: 'Providers', href: '/providers', icon: 'plug', keywords: 'api keys credentials circuits' },
    { label: 'Models', href: '/models', icon: 'cube', keywords: 'catalog search' },
    { label: 'Benchmarks', href: '/benchmarks', icon: 'gauge', keywords: 'latency throughput comparison' },
    { label: 'Health & Circuits', href: '/health', icon: 'heart', keywords: 'status breakers uptime' },
    { label: 'Settings', href: '/settings', icon: 'settings', keywords: 'preferences theme key status' },
    { label: 'API Documentation', href: '/docs', icon: 'external', keywords: 'openapi swagger reference' },
  ];

  const COMMANDS = [
    { label: 'Toggle color theme', icon: 'sun', keywords: 'dark light mode', run: toggleTheme },
    { label: 'Toggle compact density', icon: 'sliders', keywords: 'spacing layout', run: () => setDensity(!document.documentElement.classList.contains('density-compact')) },
    { label: 'Copy API base URL', icon: 'copy', keywords: 'endpoint localhost', run: () => copyToClipboard(window.location.origin + '/api/v1', 'API base URL copied') },
  ];

  let paletteItems = [];
  let paletteIndex = 0;

  function renderPalette(query) {
    const q = (query || '').trim().toLowerCase();
    const box = $('#palette-results');
    if (!box) return;
    paletteItems = PAGES.concat(COMMANDS)
      .filter(item => !q || (item.label + ' ' + (item.keywords || '')).toLowerCase().includes(q))
      .slice(0, 12);
    paletteIndex = 0;
    if (!paletteItems.length) {
      box.innerHTML = `<div class="empty-state" style="padding:28px 16px">${icon('search')}<p>No matching pages or commands</p></div>`;
      return;
    }
    box.innerHTML = paletteItems.map((item, idx) => `
      <button class="palette-item ${idx === 0 ? 'selected' : ''}" data-idx="${idx}">
        ${icon(item.icon)}<span>${escapeHtml(item.label)}</span>
        <span class="kbd-hint">${item.href ? 'Page' : 'Command'}</span>
      </button>`).join('');
    $$('.palette-item', box).forEach(btn => {
      btn.addEventListener('click', () => activatePalette(Number(btn.dataset.idx)));
    });
  }

  function activatePalette(idx) {
    const item = paletteItems[idx];
    closePalette();
    if (!item) return;
    if (item.href) window.location.href = item.href;
    else if (item.run) item.run();
  }

  function openPalette() {
    $('#palette-overlay').classList.add('open');
    const input = $('#palette-input');
    input.value = '';
    renderPalette('');
    input.focus();
  }

  function closePalette() {
    $('#palette-overlay').classList.remove('open');
  }

  /* ------------------------------------------------------------------------
     Clipboard
     ------------------------------------------------------------------------ */
  async function copyToClipboard(text, message) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        ta.remove();
      }
      toast(message || 'Copied to clipboard', 'success');
      return true;
    } catch (e) {
      toast('Could not copy to clipboard', 'error');
      return false;
    }
  }

  /* ------------------------------------------------------------------------
     UI state helpers
     ------------------------------------------------------------------------ */
  function skeletonCards(count) {
    return Array.from({ length: count || 4 }, () =>
      `<div class="card"><div class="card-body"><div class="skeleton skeleton-line" style="width:45%"></div><div class="skeleton skeleton-line" style="width:80%;height:20px"></div><div class="skeleton skeleton-line" style="width:60%"></div></div></div>`
    ).join('');
  }

  function emptyState(title, message, actionHtml, iconName) {
    return `<div class="empty-state">
      <div class="empty-icon">${icon(iconName || 'search')}</div>
      <h3>${escapeHtml(title)}</h3>
      <p>${escapeHtml(message || '')}</p>
      ${actionHtml || ''}
    </div>`;
  }

  function errorBanner(message, retryLabel) {
    return `<div class="banner banner-danger">${icon('alert')}<div><strong>Something went wrong.</strong> ${escapeHtml(message || 'Unable to load data.')}${retryLabel ? ` <button class="btn btn-sm btn-secondary mt-2" onclick="location.reload()">${escapeHtml(retryLabel)}</button>` : ''}</div></div>`;
  }

  function statusBadge(status) {
    const s = String(status || 'unknown').toLowerCase();
    const map = {
      available: ['success', 'Available'], operational: ['success', 'Operational'],
      closed: ['success', 'Closed'], healthy: ['success', 'Healthy'],
      degraded: ['warning', 'Degraded'], half_open: ['warning', 'Half-open'],
      rate_limited: ['warning', 'Rate limited'], maintenance: ['info', 'Maintenance'],
      unavailable: ['danger', 'Unavailable'], open: ['danger', 'Open'],
      error: ['danger', 'Error'], failed: ['danger', 'Failed'],
    };
    const [kind, label] = map[s] || ['', status || 'Unknown'];
    return `<span class="badge ${kind ? 'badge-' + kind : ''}"><span class="dot"></span>${escapeHtml(label)}</span>`;
  }

  /* ------------------------------------------------------------------------
     SVG charts (theme-aware via CSS custom properties)
     ------------------------------------------------------------------------ */
  function sparkline(values) {
    const arr = (values || []).map(Number).filter(Number.isFinite);
    if (arr.length < 2) return '';
    const w = 88, h = 34, pad = 3;
    const min = Math.min.apply(null, arr), max = Math.max.apply(null, arr);
    const span = max - min || 1;
    const pts = arr.map((v, i) => [pad + (i / (arr.length - 1)) * (w - pad * 2), h - pad - ((v - min) / span) * (h - pad * 2)]);
    const line = pts.map(p => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ');
    const area = `${pad},${h} ${line} ${w - pad},${h}`;
    const uid = 'sp' + Math.random().toString(36).slice(2, 8);
    return `<svg class="stat-spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
      <defs><linearGradient id="${uid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="var(--accent)" stop-opacity="0.28"/><stop offset="100%" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>
      <polygon points="${area}" fill="url(#${uid})"/>
      <polyline points="${line}" fill="none" stroke="var(--accent)" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>`;
  }

  function barList(items, formatter) {
    if (!items || !items.length) return emptyState('No data yet', 'Metrics will appear once requests are made through the API.', '', 'bar-chart');
    const max = Math.max.apply(null, items.map(i => Number(i.value) || 0)) || 1;
    const fmt = formatter || formatNumber;
    return items.map(item => `
      <div class="bar-row">
        <div class="bar-label" title="${escapeHtml(item.label)}">${escapeHtml(item.label)}</div>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, ((Number(item.value) || 0) / max) * 100).toFixed(1)}%"></div></div>
        <div class="bar-value">${escapeHtml(fmt(item.value))}</div>
      </div>`).join('');
  }

  function donut(segments, centerLabel, centerValue) {
    const total = segments.reduce((sum, s) => sum + (Number(s.value) || 0), 0);
    if (!total) return `<div class="chart-empty">${icon('grid')}<span>No data yet</span></div>`;
    const r = 62, c = 2 * Math.PI * r;
    let offset = 0;
    const circles = segments.filter(s => s.value > 0).map(s => {
      const len = (s.value / total) * c;
      const html = `<circle cx="90" cy="90" r="${r}" fill="none" stroke="${s.color}" stroke-width="18" stroke-dasharray="${len.toFixed(2)} ${(c - len).toFixed(2)}" stroke-dashoffset="${(-offset).toFixed(2)}" transform="rotate(-90 90 90)"/>`;
      offset += len;
      return html;
    }).join('');
    const legend = segments.map(s => `<span class="legend-item"><span class="legend-swatch" style="background:${s.color}"></span>${escapeHtml(s.label)} <strong class="tabular">${formatNumber(s.value)}</strong></span>`).join('');
    return `<div style="display:flex;flex-direction:column;align-items:center;gap:12px">
      <svg viewBox="0 0 180 180" style="max-width:190px;height:190px" role="img" aria-label="${escapeHtml(centerLabel || 'Distribution')}">
        <circle cx="90" cy="90" r="${r}" fill="none" stroke="var(--surface-3)" stroke-width="18"/>
        ${circles}
        <text x="90" y="86" text-anchor="middle" fill="var(--text)" font-size="24" font-weight="700" font-family="var(--font-sans)">${escapeHtml(centerValue == null ? formatNumber(total) : centerValue)}</text>
        <text x="90" y="106" text-anchor="middle" fill="var(--text-muted)" font-size="11" font-family="var(--font-sans)">${escapeHtml(centerLabel || '')}</text>
      </svg>
      <div class="legend">${legend}</div>
    </div>`;
  }

  /* ------------------------------------------------------------------------
     Live shell status
     ------------------------------------------------------------------------ */
  async function refreshShellStatus() {
    const pill = $('#global-status');
    try {
      const health = await api.get('/api/v1/health/', 6000);
      const degraded = (health && (health.unavailable || health.degraded || 0)) || 0;
      if (pill) {
        pill.dataset.state = degraded ? 'warning' : 'ok';
        pill.innerHTML = `<span class="dot"></span><span>${degraded ? 'Degraded' : 'Operational'}</span>`;
      }
    } catch (e) {
      if (pill) {
        pill.dataset.state = 'error';
        pill.innerHTML = `<span class="dot"></span><span>Offline</span>`;
      }
    }
  }

  async function refreshShellCounts() {
    try {
      const [keysRes, providersRes, modelsRes] = await Promise.all([
        api.get('/api/v1/keys', 8000).catch(() => null),
        api.get('/api/v1/providers/', 8000).catch(() => null),
        api.get('/api/v1/models/', 8000).catch(() => null),
      ]);
      if (keysRes && keysRes.providers) {
        const configured = Object.values(keysRes.providers).filter(Boolean).length;
        const total = keysRes.total || Object.keys(keysRes.providers).length;
        const el = $('#sidebar-key-count');
        if (el) el.textContent = `${configured} / ${total}`;
        const bar = $('#sidebar-key-bar');
        if (bar) bar.style.width = total ? `${(configured / total) * 100}%` : '0%';
        const grid = $('#sidebar-key-grid');
        if (grid) {
          grid.innerHTML = Object.entries(keysRes.providers).map(([name, ok]) =>
            `<span class="key-cell${ok ? ' set' : ''}" title="${escapeHtml(name)}: ${ok ? 'configured' : 'not set'}"></span>`
          ).join('');
        }
      }
      if (providersRes) {
        const el = $('#nav-provider-count');
        if (el) el.textContent = providersRes.count != null ? providersRes.count : (providersRes.providers || []).length;
      }
      if (modelsRes) {
        const el = $('#nav-model-count');
        if (el) el.textContent = modelsRes.count != null ? modelsRes.count : (modelsRes.models || []).length;
      }
    } catch (e) { /* non-critical */ }
  }

  /* ------------------------------------------------------------------------
     Boot
     ------------------------------------------------------------------------ */
  function init() {
    syncThemeButton();
    setDrawer(false);

    const themeBtn = $('#theme-toggle');
    if (themeBtn) themeBtn.addEventListener('click', toggleTheme);

    const menuBtn = $('#menu-toggle');
    if (menuBtn) menuBtn.addEventListener('click', () => setDrawer(!$('#sidebar').classList.contains('open')));
    const backdrop = $('#drawer-backdrop');
    if (backdrop) backdrop.addEventListener('click', () => setDrawer(false));

    const paletteBtn = $('#open-palette');
    if (paletteBtn) paletteBtn.addEventListener('click', openPalette);
    const paletteInput = $('#palette-input');
    if (paletteInput) paletteInput.addEventListener('input', debounce(e => renderPalette(e.target.value), 60));
    $('#palette-overlay').addEventListener('click', e => { if (e.target.id === 'palette-overlay') closePalette(); });
    $('#modal-overlay').addEventListener('click', e => { if (e.target.id === 'modal-overlay') closeModal(); });
    $('#modal-close').addEventListener('click', closeModal);

    document.addEventListener('keydown', e => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if ($('#palette-overlay').classList.contains('open')) closePalette();
        else openPalette();
        return;
      }
      if (e.key === 'Escape') {
        closePalette();
        closeModal();
        setDrawer(false);
        return;
      }
      if ($('#palette-overlay').classList.contains('open')) {
        if (e.key === 'ArrowDown') {
          e.preventDefault();
          paletteIndex = Math.min(paletteIndex + 1, paletteItems.length - 1);
          $$('.palette-item').forEach((el, i) => el.classList.toggle('selected', i === paletteIndex));
        } else if (e.key === 'ArrowUp') {
          e.preventDefault();
          paletteIndex = Math.max(paletteIndex - 1, 0);
          $$('.palette-item').forEach((el, i) => el.classList.toggle('selected', i === paletteIndex));
        } else if (e.key === 'Enter') {
          e.preventDefault();
          activatePalette(paletteIndex);
        }
      }
    });

    // Delegated copy buttons
    document.addEventListener('click', e => {
      const btn = e.target.closest('[data-copy]');
      if (!btn) return;
      e.preventDefault();
      const val = btn.getAttribute('data-copy');
      copyToClipboard(val, btn.getAttribute('data-copy-label') || 'Copied');
      if (btn.classList.contains('code-copy')) {
        const span = btn.querySelector('span');
        if (span) {
          const old = span.textContent;
          span.textContent = 'Copied';
          setTimeout(() => { span.textContent = old; }, 1500);
        }
      }
    });

    // Delegated tabs
    document.addEventListener('click', e => {
      const tab = e.target.closest('.tab[data-tab]');
      if (!tab) return;
      const group = tab.parentElement;
      $$('.tab', group).forEach(t => t.classList.toggle('active', t === tab));
      const target = tab.getAttribute('data-tab');
      $$('[data-tab-panel]').forEach(p => p.classList.toggle('hidden', p.getAttribute('data-tab-panel') !== target));
    });

    refreshShellStatus();
    refreshShellCounts();
    setInterval(refreshShellStatus, 30000);
  }

  window.App = {
    $, $$, escapeHtml, icon, api, toast, prefs,
    formatNumber, formatCompact, formatLatency, formatBytes, formatRelative,
    debounce, copyToClipboard, openModal, closeModal,
    setTheme, toggleTheme, setDensity, setDrawer,
    skeletonCards, emptyState, errorBanner, statusBadge,
    sparkline, barList, donut, refreshShellStatus, refreshShellCounts,
  };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
