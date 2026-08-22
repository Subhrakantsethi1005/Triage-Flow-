// Shared helpers: REST wrappers, the live queue socket, and the nav bar.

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

// Single WebSocket, auto-reconnecting. Every screen renders from the same
// snapshot, so the kiosk, the patient phone and the dashboard can never
// disagree about the queue.
// opts: {role: 'patient', visit: <id>} makes the server send ~160 bytes instead
// of the full 13 KB queue - it comes straight off the patient's data pack.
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
    // Switch to the slim patient feed once we know which visit is theirs.
    asPatient: (visit) => { current = { role: 'patient', visit }; ws && ws.close(); },
  };
}

// --- truth badge -----------------------------------------------------------
// The rule: never show stale data as if it were current. If we have not heard
// from the server recently, every screen must say so, plainly, without being
// asked. A number with an unknown age is not information, it is a guess.
const TRUTH = { lastMessageAt: 0, connected: false, version: null };

const FRESH_MS = 6000;    // within one broadcast cycle plus slack
const STALE_MS = 20000;   // beyond this we are openly unsure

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
  // A CONFIRMED failure downgrades immediately. Waiting out a timeout before
  // admitting we are disconnected would mean showing "LIVE" over data we
  // already know we cannot vouch for.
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

const NAV = [
  ['index.html', 'Home'],
  ['kiosk.html', 'Kiosk'],
  ['status.html', 'Where am I?'],
  ['doctor.html', 'Doctor'],
  ['station.html', 'Stations'],
  ['dashboard.html', 'Staff'],
  ['nfc.html', 'NFC / RFID'],
  ['resilience.html', 'Silicon'],
  ['budget.html', 'API Budget'],
  ['compare.html', 'Before / After'],
];

function topbar(active) {
  const links = NAV.map(([href, label]) =>
    `<a href="${href}" class="${href === active ? 'active' : ''}">${label}</a>`).join('');
  return `<div class="topbar">
      <div>
        <div class="brand">Aarogya<span>Q</span></div>
        <div class="tagline">AI triage &amp; dynamic OPD queue</div>
      </div>
      <span id="livedot" style="font-size:12px;color:var(--muted)">● connecting</span>
      <nav>${links}</nav>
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
    box.style.cssText = 'position:fixed;right:20px;bottom:20px;z-index:200;display:flex;flex-direction:column;gap:9px';
    document.body.appendChild(box);
  }
  const colors = { info: 'var(--accent)', ok: 'var(--ok)', nfc: 'var(--nfc)', err: 'var(--danger)' };
  const t = document.createElement('div');
  t.style.cssText = `background:var(--panel);border:1px solid var(--line);border-left:4px solid ${colors[kind] || colors.info};
    padding:12px 16px;border-radius:10px;font-size:14px;max-width:340px;box-shadow:0 8px 24px rgba(0,0,0,.4)`;
  t.textContent = msg;
  box.appendChild(t);
  setTimeout(() => t.remove(), 3800);
}
