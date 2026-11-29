// TriageFlow - Shared Client Logic, Auth State, WebSocket, and Navigation

const API = {
  async get(path) {
    const r = await fetch(path);
    if (!r.ok) throw new Error((await r.text()) || r.statusText);
    return r.json();
  },
  async post(path, body) {
    const r = await fetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    if (!r.ok) throw new Error((await r.text()) || r.statusText);
    return r.json();
  },
};

// Auth State Management
const AUTH = {
  getRole() {
    return localStorage.getItem('triageflow_role') || null;
  },
  getUser() {
    const raw = localStorage.getItem('triageflow_user');
    return raw ? JSON.parse(raw) : null;
  },
  login(role, user) {
    localStorage.setItem('triageflow_role', role);
    localStorage.setItem('triageflow_user', JSON.stringify(user));
    if (role === 'doctor') location.href = '/doctor.html';
    else if (role === 'staff') location.href = '/dashboard.html';
    else if (role === 'patient') location.href = '/patient.html';
  },
  logout() {
    localStorage.removeItem('triageflow_role');
    localStorage.removeItem('triageflow_user');
    location.href = '/index.html';
  }
};

// Single WebSocket, auto-reconnecting.
function liveQueue(onSnapshot, opts) {
  let ws;
  let retry = 800;
  let current = opts || {};

  function open() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const q = current.role === 'patient' && current.visit
      ? `?role=patient&visit=${current.visit}` : '';
    ws = new WebSocket(`${proto}://${location.host}/ws${q}`);
    ws.onopen = () => { retry = 800; setDot(true); };
    ws.onmessage = (e) => {
      const data = JSON.parse(e.data);
      markFresh(data.version);
      onSnapshot(data);
    };
    ws.onclose = () => { setDot(false); setTimeout(open, retry); retry = Math.min(retry * 1.6, 8000); };
    ws.onerror = () => ws.close();
  }
  open();
  return {
    close: () => ws && ws.close(),
    asPatient: (visit) => { current = { role: 'patient', visit }; ws && ws.close(); },
  };
}

const TRUTH = { lastMessageAt: 0, connected: false, version: null };
const FRESH_MS = 6000;
const STALE_MS = 20000;

function markFresh(version) {
  TRUTH.lastMessageAt = Date.now();
  TRUTH.connected = true;
  if (version !== undefined) TRUTH.version = version;
  paintTruth();
}

function setDot(live) {
  TRUTH.connected = live;
  paintTruth();
}

function truthAge() {
  return TRUTH.lastMessageAt ? Date.now() - TRUTH.lastMessageAt : Infinity;
}

function truthState() {
  const age = truthAge();
  if (!TRUTH.connected) return age > FRESH_MS ? 'offline' : 'stale';
  if (age > STALE_MS) return 'stale';
  if (age > FRESH_MS) return 'lagging';
  return 'live';
}

function ago(ms) {
  if (!isFinite(ms)) return 'never';
  const s = Math.round(ms / 1000);
  if (s < 60) return s + 's ago';
  const m = Math.floor(s / 60);
  return m + 'm ' + (s % 60) + 's ago';
}

function paintTruth() {
  const el = document.getElementById('livedot');
  if (!el) return;
  const state = truthState();
  const age = truthAge();
  const map = {
    live:    ['● LIVE',    'var(--ok)',     ''],
    lagging: ['● LIVE',    'var(--ok)',     ' · ' + ago(age)],
    stale:   ['▲ STALE',   'var(--warn)',   ' · last known ' + ago(age)],
    offline: ['✖ OFFLINE', 'var(--danger)', ' · showing data from ' + ago(age)],
  };
  const [label, colour, suffix] = map[state];
  el.textContent = label + suffix;
  el.style.color = colour;
  el.title = TRUTH.version !== null ? 'server version ' + TRUTH.version : '';
  document.body.classList.toggle('is-stale', state === 'stale' || state === 'offline');
}

setInterval(paintTruth, 1000);

function topbar(active) {
  const role = AUTH.getRole();
  const user = AUTH.getUser();
  
  let navItems = [
    ['index.html', 'Home'],
    ['doctor.html', 'Doctor Console'],
    ['dashboard.html', 'Staff Desk'],
    ['station.html', 'Workstations'],
  ];

  if (role === 'doctor') {
    navItems = [
      ['doctor.html', 'Doctor Console'],
      ['station.html', 'Workstations'],
      ['dashboard.html', 'Staff Queue'],
    ];
  } else if (role === 'staff') {
    navItems = [
      ['dashboard.html', 'Staff Dashboard'],
      ['station.html', 'Diagnostic Desks'],
      ['nfc.html', 'Hardware Simulator'],
    ];
  }

  const links = navItems.map(([href, label]) =>
    `<a href="${href}" class="${href === active ? 'active' : ''}">${label}</a>`).join('');

  let userChip = '';
  if (user) {
    const name = user.name || user.email || 'User';
    const roleLbl = role === 'doctor' ? 'Doctor' : 'Staff';
    userChip = `
      <div class="user-profile-chip">
        <div class="user-avatar">${name.charAt(0).toUpperCase()}</div>
        <div><b>${esc(name)}</b> <span class="pill ok" style="font-size:9px">${roleLbl}</span></div>
        <button class="sm" onclick="AUTH.logout()" style="margin-left:6px;padding:3px 8px;font-size:11px">Logout</button>
      </div>`;
  } else {
    userChip = `<button class="sm primary" onclick="location.href='#login-section'" style="margin-left:12px">Login Portal</button>`;
  }

  return `<div class="topbar">
      <a href="/index.html" class="brand">Triage<span>Flow</span> <span class="brand-badge">Healthcare</span></a>
      <span id="livedot" style="font-size:12px;color:var(--muted);margin-left:8px">● connecting</span>
      <nav>
        ${links}
        ${userChip}
      </nav>
    </div>`;
}

function mins(n) {
  n = Math.round(n);
  if (n < 60) return `${n} min`;
  return `${Math.floor(n / 60)}h ${n % 60}m`;
}

function clock(iso) {
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"]/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
}

function toast(msg, kind = 'info') {
  let box = document.getElementById('toastbox');
  if (!box) {
    box = document.createElement('div');
    box.id = 'toastbox';
    box.style.cssText = 'position:fixed;right:20px;bottom:20px;z-index:300;display:flex;flex-direction:column;gap:10px';
    document.body.appendChild(box);
  }
  const colors = { info: 'var(--accent)', ok: 'var(--ok)', nfc: 'var(--nfc)', err: 'var(--danger)' };
  const t = document.createElement('div');
  t.style.cssText = `background:var(--panel-solid);border:1px solid var(--line-bright);border-left:4px solid ${colors[kind] || colors.info};
    padding:14px 18px;border-radius:12px;font-size:14px;max-width:360px;box-shadow:0 12px 30px rgba(0,0,0,0.6);backdrop-filter:blur(10px)`;
  t.textContent = msg;
  box.appendChild(t);
  setTimeout(() => t.remove(), 3800);
}

function simulatedLogin(role, method) {
  const emailInput = document.getElementById(role === 'doctor' ? 'doc-email' : 'staff-email');
  const email = (emailInput && emailInput.value) ? emailInput.value : `${role}@triageflow.hospital`;
  const name = method === 'google' ? `Google User (${role.toUpperCase()})` : (role === 'doctor' ? 'Dr. On Duty' : 'Hospital Admin');
  
  AUTH.login(role, { name, email, role, method });
}
