'use strict';
/* icons: inline SVG (the system emoji font drew coloured boxes for ⏮ ⏭ ⏸) */
const ICON = {
  play: ['f', '<path d="M8 5.2v13.6a1 1 0 0 0 1.5.86l11-6.8a1 1 0 0 0 0-1.72l-11-6.8A1 1 0 0 0 8 5.2z"/>'],
  pause: ['f', '<rect x="6" y="4.5" width="4.2" height="15" rx="1.3"/><rect x="13.8" y="4.5" width="4.2" height="15" rx="1.3"/>'],
  prev: ['f', '<rect x="5" y="5" width="2.4" height="14" rx="1.2"/><path d="M19 6.1v11.8a.9.9 0 0 1-1.4.74l-8.6-5.9a.9.9 0 0 1 0-1.48l8.6-5.9A.9.9 0 0 1 19 6.1z"/>'],
  next: ['f', '<rect x="16.6" y="5" width="2.4" height="14" rx="1.2"/><path d="M5 6.1v11.8a.9.9 0 0 0 1.4.74l8.6-5.9a.9.9 0 0 0 0-1.48l-8.6-5.9A.9.9 0 0 0 5 6.1z"/>'],
  shuffle: ['s', '<path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/>'],
  repeat: ['s', '<path d="m17 2 4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/>'],
  repeat1: ['s', '<path d="m17 2 4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/><path d="M11.2 10.2 12.6 9.4v5.6" stroke-width="1.7"/>'],
  queue: ['s', '<path d="M4 6h16M4 12h16M4 18h10"/>'],
  expand: ['s', '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>'],
  compress: ['s', '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>'],
  search: ['s', '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/>'],
  heart: ['s', '<path d="M12 20.3s-7.6-4.7-9.3-9.5C1.5 7.4 3.6 4.6 6.6 4.6c1.9 0 3.5 1 5.4 3 1.9-2 3.5-3 5.4-3 3 0 5.1 2.8 3.9 6.2-1.7 4.8-9.3 9.5-9.3 9.5z"/>'],
  heartOn: ['f', '<path d="M12 20.3s-7.6-4.7-9.3-9.5C1.5 7.4 3.6 4.6 6.6 4.6c1.9 0 3.5 1 5.4 3 1.9-2 3.5-3 5.4-3 3 0 5.1 2.8 3.9 6.2-1.7 4.8-9.3 9.5-9.3 9.5z"/>'],
  more: ['f', '<circle cx="5" cy="12" r="1.9"/><circle cx="12" cy="12" r="1.9"/><circle cx="19" cy="12" r="1.9"/>'],
  check: ['s', '<path d="m5 12.5 4.5 4.5L19 7.5"/>'],
  lyr: ['s', '<path d="M4 6h16M4 11h10M4 16h16M4 21h8"/>'],
  menu: ['s', '<path d="M4 7h16M4 12h16M4 17h16"/>'],
  down: ['s', '<path d="m6 9 6 6 6-6"/>'],
  close: ['s', '<path d="M6 6l12 12M18 6 6 18"/>'],
  vol: ['s', '<path d="M11 5 6 9H2v6h4l5 4V5z" fill="currentColor"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>'],
};
const svg = (n) => { const [k, d] = ICON[n]; return `<svg viewBox="0 0 24 24" class="ic ic-${n}" ${k === 'f' ? 'fill="currentColor"' : 'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'} aria-hidden="true">${d}</svg>`; };
const setIcon = (node, n) => { node.innerHTML = svg(n); node.dataset.i = n; };
document.querySelectorAll('[data-i]').forEach((n) => setIcon(n, n.dataset.i));

/* Tel Spot Player: renderer. Talks to Telegram only through window.api (see preload.js / mock.js). */
const $ = (s) => document.querySelector(s);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const fmt = (s) => { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
const audio = $('#audio');
const S = { group: null, topic: null, topics: [], tracks: [], view: [], newest: true, filter: '', loading: false, done: false,
            queue: [], order: [], pos: -1, playing: null, shuffle: false, repeat: 0, covers: new Map(), loadTok: 0 };
const LS = { get: (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} } };

function toast(msg, ms = 2600) { const t = $('#toast'); t.textContent = msg; t.classList.remove('hidden'); clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.add('hidden'), ms); }
const label = (t) => t.title || t.name || 'Unknown';

/* ---------------------------------------------------------------- login */
async function boot() {
  if (!window.api) { document.body.textContent = 'Open this with the desktop app.'; return; }
  const st = await api.state();
  if (st.web && !st.loggedIn) return webLogin();
  if (!st.hasKeys || !st.loggedIn) return loginFlow(st);
  startApp();
}

function webLogin() {
  const box = $('#login'); box.classList.remove('hidden'); $('#app').classList.add('hidden'); box.replaceChildren();
  const c = el('div', 'card'); c.append(el('h2', '', 'Sign in'), el('p', '', 'Open the Tel Spot bot in Telegram and send /player. It replies with a link that signs this browser in for 30 days. (Desktop app: press Ctrl+Shift+S and paste the link.)'));
  box.append(c);
}

function loginFlow(st) {
  const box = $('#login'); box.classList.remove('hidden'); $('#app').classList.add('hidden');
  const card = (title, sub) => { box.replaceChildren(); const c = el('div', 'card'); const lg = el('img', 'card-logo'); lg.src = 'logo.png'; c.append(lg, el('h2', '', title), el('p', '', sub)); box.append(c); return c; };
  const field = (c, lab, id, type = 'text', ph = '', val = '') => { c.append(el('label', '', lab)); const i = el('input'); i.id = id; i.type = type; i.placeholder = ph; i.value = val; c.append(i); return i; };
  const btn = (c, text, fn, sec) => { const b = el('button', 'btn' + (sec ? ' sec' : ''), text); b.onclick = fn; c.append(b); return b; };
  const err = (c) => { const e = el('div', 'err'); c.append(e); return (m) => { e.textContent = m || ''; }; };
  const run = async (b, setErr, fn) => { b.disabled = true; setErr(''); try { await fn(); } catch (e) { setErr(String(e.message || e).replace(/^Error: /, '')); } b.disabled = false; };

  const proxyBlock = (c) => {
    const d = el('details'); d.append(el('summary', '', 'Proxy (if Telegram is blocked)'));
    const p = st.proxy || {};
    const type = el('select'); [['socks5', 'SOCKS5'], ['mtproxy', 'MTProxy']].forEach(([v, n]) => { const o = el('option', '', n); o.value = v; type.append(o); }); type.value = p.type || 'socks5';
    const host = el('input'); host.placeholder = 'host'; host.value = p.host || '';
    const port = el('input'); port.placeholder = 'port'; port.value = p.port || '';
    const sec = el('input'); sec.placeholder = 'MTProxy secret (only for MTProxy)'; sec.value = p.secret || '';
    const un = el('input'); un.placeholder = 'username (optional)'; un.value = p.username || '';
    const pw = el('input'); pw.placeholder = 'password (optional)'; pw.type = 'password'; pw.value = p.password || '';
    d.append(type, host, port, sec, un, pw); d.querySelectorAll('input,select').forEach((x) => { x.style.marginTop = '6px'; });
    c.append(d);
    return () => host.value.trim() ? { type: type.value, host: host.value.trim(), port: +port.value, secret: sec.value.trim(), username: un.value, password: pw.value } : null;
  };

  const stepKeys = () => {
    const c = card('Connect to Telegram', 'One-time setup. Get your own API ID and hash at my.telegram.org → API development tools (free, takes a minute).');
    const id = field(c, 'API ID', 'apiId', 'text', '12345678', st.apiId || ''); const hash = field(c, 'API hash', 'apiHash', 'password', '0123456789abcdef…', '');
    const proxy = proxyBlock(c); const setErr = err(c);
    const b = btn(c, 'Continue', () => run(b, setErr, async () => {
      if (!/^\d+$/.test(id.value.trim()) || hash.value.trim().length < 10) throw new Error('Check the API ID (digits) and the hash.');
      await api.saveKeys({ apiId: +id.value.trim(), apiHash: hash.value.trim(), proxy: proxy() }); stepPhone();
    }));
    if (window.desktop) btn(c, '← Use my bot instead (no API key)', () => window.desktop.reset(), true);
  };
  const stepPhone = () => {
    const c = card('Sign in', 'Use the Telegram account that is in your music group. A code arrives inside Telegram.');
    const ph = field(c, 'Phone number', 'phone', 'tel', '+98 912 …'); const setErr = err(c);
    const b = btn(c, 'Send code', () => run(b, setErr, async () => { await api.sendCode(ph.value.trim()); stepCode(); }));
    btn(c, 'Back', stepKeys, true);
  };
  const stepCode = () => {
    const c = card('Enter the code', 'Telegram sent a login code to your other Telegram app (or SMS).');
    const cd = field(c, 'Code', 'code', 'text', '12345'); const setErr = err(c);
    const b = btn(c, 'Sign in', () => run(b, setErr, async () => { const r = await api.signIn(cd.value.trim()); r.needPassword ? stepPass() : startApp(); }));
  };
  const stepPass = () => {
    const c = card('Two-step password', 'This account has a cloud password.');
    const pw = field(c, 'Password', 'pw', 'password'); const setErr = err(c);
    const b = btn(c, 'Continue', () => run(b, setErr, async () => { await api.password(pw.value); startApp(); }));
  };
  st.hasKeys ? stepPhone() : stepKeys();
}

/* ---------------------------------------------------------------- app */
async function startApp() {
  $('#login').classList.add('hidden'); $('#app').classList.remove('hidden');
  $('#vol').value = $('#fVol').value = LS.get('vol', 80); audio.volume = $('#vol').value / 100; paintRange($('#vol')); paintRange($('#fVol'));
  let groups;
  try { groups = await api.groups(); } catch (e) { toast('Could not load groups: ' + e.message, 6000); groups = []; }
  const sel = $('#groupSel'); sel.replaceChildren();
  groups.forEach((g) => { const o = el('option', '', (g.forum ? '🗂 ' : '👥 ') + g.title); o.value = g.id; sel.append(o); });
  if (!groups.length) { showEmpty('No groups found. Join your music group with this account.'); return; }
  const last = LS.get('group', null); sel.value = groups.find((g) => g.id === last) ? last : (groups.find((g) => g.forum) || groups[0]).id;
  sel.onchange = () => openGroup(sel.value); openGroup(sel.value);
}

function showEmpty(msg) { $('#rows').replaceChildren(); const e = $('#empty'); e.textContent = msg; e.classList.toggle('hidden', !msg); }

function renderTopics() {
  const nav = $('#topics'); nav.replaceChildren(); const q = ($('#topicSearch').value || '').trim().toLowerCase();
  const list = S.topics.filter((t) => !q || String(t.title).toLowerCase().includes(q));
  const isSpecial = (t) => typeof t.id === 'string' && (t.id === 'fav' || t.id === 'picks' || t.id === 'rel' || t.id === 'feed' || t.id.startsWith('c:'));
  const groups = typeof (S.topics[0] || {}).id === 'string' ? [['Collections', list.filter(isSpecial)], ['Playlists', list.filter((t) => !isSpecial(t))]] : [['Topics', list]];
  for (const [name, items] of groups) {
    if (!items.length) continue; nav.append(el('div', 'side-h', name));
    items.forEach((t) => {
      const d = el('div', 'topic' + (t.id === S.topic ? ' sel' : '')); d.dataset.id = t.id;
      const ic = el('div', 'ic', t.emoji || '🎵'); if (t.color != null) ic.style.background = '#' + (t.color >>> 0).toString(16).padStart(6, '0').slice(-6) + 'cc';
      d.append(ic, el('div', 'nm', t.title)); d.onclick = () => { openTopic(t.id); $('#app').classList.remove('drawer'); }; nav.append(d);
    });
  }
}
$('#topicSearch').oninput = renderTopics;
async function openGroup(id) {
  S.group = id; LS.set('group', id); loadPerms(); $('#topics').replaceChildren(); S.topics = [];
  let topics = [];
  try { topics = await api.topics(id); } catch (e) { toast('Topics: ' + e.message, 6000); }
  S.topics = topics; renderTopics();
  if (topics.length) { const last = LS.get('topic:' + id, null); openTopic(topics.find((t) => t.id === last) ? last : (topics.find((t) => t.id !== 1) || topics[0]).id); }
  else showEmpty('Nothing here yet.');
}

async function openTopic(tid) {
  S.topic = tid; LS.set('topic:' + S.group, tid);
  document.querySelectorAll('.topic').forEach((d) => d.classList.toggle('sel', d.dataset.id === String(tid)));
  const t = S.topics.find((x) => x.id === tid) || {};
  $('#heroTitle').textContent = t.title || ''; $('#heroTitle').dir = 'auto';
  const hc = $('#heroCover'); hc.style.backgroundImage = ''; hc.textContent = t.emoji || '🎵';
  $('#heroSub').textContent = 'Loading…'; $('#filter').value = ''; S.filter = ''; setHero(null);
  S.tracks = []; S.done = false; const tok = ++S.loadTok; $('#main').scrollTop = 0;
  renderRows(); showSkeleton();
  await loadMore(tok); if (tok === S.loadTok) heroFromTracks();
}

function showSkeleton() { const r = $('#rows'); r.replaceChildren(); for (let i = 0; i < 8; i++) r.append(el('div', 'skel')); }

async function loadMore(tok) {
  if (S.loading || S.done) return; S.loading = true;
  try {
    const last = S.tracks.length ? S.tracks[S.tracks.length - 1].id : 0;
    const page = await api.tracks({ chat: S.group, topic: S.topic, offsetId: last, limit: 100 });
    if (tok !== S.loadTok) return;
    page.forEach((t) => { t.chat = S.group; }); S.tracks.push(...page); if (page.length < 100) S.done = true;
  } catch (e) { toast('Could not load songs: ' + e.message, 6000); S.done = true; }
  finally { S.loading = false; }
  if (tok !== S.loadTok) return;
  renderRows(); if (!S.done) loadMore(tok);
}

function computeView() {
  let v = S.tracks.slice(); if (!S.newest) v.reverse();
  const q = S.filter.trim().toLowerCase(); if (q) v = v.filter((t) => (label(t) + ' ' + (t.artist || '')).toLowerCase().includes(q));
  S.view = v; return v;
}

function renderRows() {
  const v = computeView(); const rows = $('#rows'); rows.replaceChildren();
  const total = S.tracks.reduce((a, t) => a + (t.duration || 0), 0);
  $('#heroSub').textContent = S.tracks.length ? `${S.tracks.length}${S.done ? '' : '+'} songs · ${Math.floor(total / 3600)} h ${Math.floor(total / 60) % 60} min` : (S.done ? 'No songs' : 'Loading…');
  $('#btnSort').textContent = S.newest ? 'Newest first' : 'Oldest first';
  showEmptyIf(v);
  const frag = document.createDocumentFragment();
  v.forEach((t, i) => frag.append(rowEl(t, i)));
  rows.append(frag); markCurrent(); lazyCovers();
}
function showEmptyIf(v) { const e = $('#empty'); const msg = !v.length && S.done ? (S.filter ? 'No match.' : 'No songs in this topic yet.') : ''; e.textContent = msg; e.classList.toggle('hidden', !msg); }

function rowEl(t, i) {
  const r = el('div', 'row'); r.dataset.id = t.id; r.dataset.i = i;
  const n = el('div', 'n'); n.append(el('span', '', String(i + 1)), eqEl());
  const c = el('div', 'c', '♪'); c.dataset.cover = t.id;
  const mid = el('div'); const tt = el('div', 't', label(t)); tt.dir = 'auto'; const aa = el('div', 'a', t.artist || ''); aa.dir = 'auto'; mid.append(tt, aa);
  const hb = el('button', 'ghost round hbtn'); hb.dataset.id = t.id; hb.title = 'Favorites'; hb.onclick = (e) => { e.stopPropagation(); toggleFav(t); };
  const mb = el('button', 'ghost round mbtn'); mb.title = 'Collections'; mb.onclick = (e) => { e.stopPropagation(); openCollMenu(t, mb); };
  setIcon(hb, t.fav ? 'heartOn' : 'heart'); hb.classList.toggle('on', !!t.fav); setIcon(mb, 'more');
  r.append(n, c, mid, hb, mb, el('div', 'd', fmt(t.duration)));
  r.onclick = () => playList(S.view, i);
  return r;
}
function eqEl() { const e = el('div', 'eq'); e.append(el('i'), el('i'), el('i')); return e; }

/* covers load lazily and are cached by the main process */
const io = new IntersectionObserver((ents) => ents.forEach((en) => { if (en.isIntersecting) { io.unobserve(en.target); loadCover(en.target); } }), { root: $('#main'), rootMargin: '300px' });
function lazyCovers() { document.querySelectorAll('#rows .c').forEach((c) => io.observe(c)); }
async function coverUrl(chat, id) {
  const k = chat + ':' + id; if (S.covers.has(k)) return S.covers.get(k);
  const p = api.cover({ chat, id }).then((u) => u || null).catch(() => null); S.covers.set(k, p); return p;
}
async function loadCover(node) { const u = await coverUrl(S.group, node.dataset.cover); if (u) { node.style.backgroundImage = `url("${u}")`; node.textContent = ''; } }

/* hero colour comes from the first cover that exists */
async function heroFromTracks() {
  for (const t of S.tracks.slice(0, 12)) { const u = await coverUrl(S.group, t.id); if (u) { $('#heroCover').style.backgroundImage = `url("${u}")`; $('#heroCover').textContent = ''; setHero(u); return; } }
}
function setHero(url) {
  if (!url) { document.documentElement.style.setProperty('--hero', '#2a3b4c'); setTintRGB(38,120,220); return; }
  const im = new Image(); im.onload = () => { try { const c = document.createElement('canvas'); c.width = c.height = 16; const x = c.getContext('2d'); x.drawImage(im, 0, 0, 16, 16);
    const d = x.getImageData(0, 0, 16, 16).data; let r = 0, g = 0, b = 0, n = 0; for (let i = 0; i < d.length; i += 4) { r += d[i]; g += d[i + 1]; b += d[i + 2]; n++; }
    r = r / n * .62; g = g / n * .62; b = b / n * .62; document.documentElement.style.setProperty('--hero', `rgb(${r | 0},${g | 0},${b | 0})`);
    if (!S.playing) setTint(r / .62, g / .62, b / .62); } catch {} }; im.src = url;
}
function setTintRGB(r, g, b) { const st = document.documentElement.style; st.setProperty('--tr', r); st.setProperty('--tg', g); st.setProperty('--tb', b); }
function setTint(r, g, b) { const mx = Math.max(r, g, b, 1), k = Math.min(2.2, 200 / mx); setTintRGB(Math.min(255, r * k) | 0, Math.min(255, g * k) | 0, Math.min(255, b * k) | 0); }
function tintFrom(url) {
  if (!url) return setTint(38, 120, 220);
  const im = new Image(); im.onload = () => { try { const c = document.createElement('canvas'); c.width = c.height = 16; const x = c.getContext('2d'); x.drawImage(im, 0, 0, 16, 16); const d = x.getImageData(0, 0, 16, 16).data; let r = 0, g = 0, b = 0, n = 0; for (let i = 0; i < d.length; i += 4) { r += d[i]; g += d[i + 1]; b += d[i + 2]; n++; } setTint(r / n, g / n, b / n); } catch {} }; im.src = url;
}
$('#main').addEventListener('scroll', () => { const m = $('#main'); if (!S.done && m.scrollTop + m.clientHeight > m.scrollHeight - 600) loadMore(S.loadTok); });

/* ---------------------------------------------------------------- playback */
function buildOrder(startIdx) {
  const n = S.queue.length; S.order = [...Array(n).keys()];
  if (S.shuffle) { for (let i = n - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [S.order[i], S.order[j]] = [S.order[j], S.order[i]]; }
    if (startIdx != null) { const k = S.order.indexOf(startIdx); [S.order[0], S.order[k]] = [S.order[k], S.order[0]]; S.pos = 0; return; } }
  S.pos = startIdx != null ? startIdx : 0;
}
function playList(list, idx) { S.queue = list.map((t) => ({ ...t, chat: S.group })); buildOrder(idx); playPos(S.pos); }

let playTok = 0;
async function playPos(pos) {
  if (pos < 0 || pos >= S.order.length) return;
  S.pos = pos; const t = S.queue[S.order[pos]]; S.playing = t; const tok = ++playTok;
  paintNow(t); markCurrent(); $('#bPlay').textContent = '…';
  let url;
  try { url = await api.audio({ chat: t.chat, id: t.id }); } catch (e) {
    if (tok !== playTok) return;
    if (/deleted from the group/.test(e.message)) { S.tracks = S.tracks.filter((x) => x.id !== t.id); renderRows(); toast('That song was deleted from the group, skipping it.'); next(false); return; }
    toast('Could not download: ' + e.message, 5000); setPlayIcon('▶'); return;
  }
  if (tok !== playTok) return;
  audio.src = url; try { await audio.play(); } catch (e) { toast('Cannot play this file.'); }
  prefetch(pos + 1);
}
function prefetch(pos) { const i = S.order[pos]; if (i != null) { const t = S.queue[i]; api.audio({ chat: t.chat, id: t.id }).catch(() => {}); } }
function next(auto) {
  if (!S.queue.length) return;
  if (auto && S.repeat === 2) { audio.currentTime = 0; audio.play(); return; }
  if (S.pos + 1 < S.order.length) return playPos(S.pos + 1);
  if (S.repeat === 1) { if (S.shuffle) buildOrder(null); return playPos(0); }
  if (auto) { setPlayIcon('▶'); markCurrent(); }
}
function prev() { if (audio.currentTime > 4) { audio.currentTime = 0; return; } if (S.pos > 0) playPos(S.pos - 1); }
function toggle() { if (!S.playing) { if (S.view.length) playList(S.view, 0); return; } audio.paused ? audio.play() : audio.pause(); }

function setPlayIcon(x) { const n = x === '⏸' ? 'pause' : 'play'; for (const id of ['#bPlay', '#fPlay', '#btnPlayAll']) { const b = $(id); if (b) setIcon(b, n); } }
function syncModes() {
  for (const [id, on] of [['#bShuffle', S.shuffle], ['#fShuffle', S.shuffle]]) $(id).classList.toggle('on', on);
  for (const id of ['#bRepeat', '#fRepeat']) { const b = $(id); b.classList.toggle('on', S.repeat > 0); setIcon(b, S.repeat === 2 ? 'repeat1' : 'repeat'); b.title = ['Repeat off', 'Repeat all', 'Repeat one'][S.repeat]; }
}
function paintPanel(t) {
  $('#rpTitle').textContent = label(t); $('#rpArtist').textContent = t.artist || '';
  $('#rpTopic').textContent = $('#heroTitle').textContent; $('#rpCount').textContent = $('#heroSub').textContent;
  coverUrl(t.chat, t.id).then((u) => { const c = $('#rpCover'); c.style.backgroundImage = u ? `url("${u}")` : ''; c.textContent = u ? '' : '♪'; $('#rpInfo').style.setProperty('--rpbg', u ? `url("${u}")` : 'none'); });
}
function paintNext() {
  const n = S.queue[S.order[S.pos + 1]]; $('#rpNTitle').textContent = n ? label(n) : '—'; $('#rpNArtist').textContent = n ? (n.artist || '') : '';
  const nc = $('#rpNCover'); nc.style.backgroundImage = ''; nc.textContent = '♪'; if (n) coverUrl(n.chat, n.id).then((u) => { if (u) { nc.style.backgroundImage = `url("${u}")`; nc.textContent = ''; } });
  paintNextFull();
}
function paintNextFull() {
  const n = S.queue[S.order[S.pos + 1]]; const box = $('#fullNext'); box.replaceChildren();
  if (n) { box.append('Up next · ', Object.assign(document.createElement('b'), { textContent: label(n) }), ' — ' + (n.artist || '')); }
}
async function paintNow(t) {
  paintNext(); paintPanel(t); paintHearts(t); $('#fullFrom').textContent = 'Now playing';
  $('#npTitle').textContent = label(t); $('#npArtist').textContent = t.artist || '';
  $('#fullTitle').textContent = label(t); $('#fullArtist').textContent = t.artist || '';
  const u = await coverUrl(t.chat, t.id);
  for (const id of ['#npCover', '#fullCover']) { const n = $(id); n.style.backgroundImage = u ? `url("${u}")` : ''; n.textContent = u ? '' : '♪'; }
  $('#fullBg').style.backgroundImage = u ? `url("${u}")` : ''; tintFrom(u);
  document.title = `${label(t)} · ${t.artist || ''}`;
  nativeSync();
  if ('mediaSession' in navigator) navigator.mediaSession.metadata = new MediaMetadata({ title: label(t), artist: t.artist || '', album: 'Tel Spot', artwork: u ? [{ src: u, sizes: '320x320' }] : [] });
}
function markCurrent() {
  const id = S.playing && S.playing.id; const playing = !audio.paused && S.playing;
  document.querySelectorAll('#rows .row').forEach((r) => { const cur = id != null && +r.dataset.id === id && S.playing.chat === S.group; r.classList.toggle('cur', cur); r.classList.toggle('playing', cur && !!playing); });
  renderQueue();
}
audio.onplay = () => { setPlayIcon('⏸'); markCurrent(); setPos(); };
audio.onpause = () => { setPlayIcon('▶'); markCurrent(); setPos(); };
audio.onended = () => next(true);
audio.ontimeupdate = () => { if (!seeking) { const v = audio.duration ? audio.currentTime / audio.duration * 1000 : 0; for (const id of ['#seek', '#fSeek']) { $(id).value = v; paintRange($(id)); } } $('#tCur').textContent = $('#fCur').textContent = fmt(audio.currentTime); if (audio.duration) $('#fDur').textContent = '-' + fmt(Math.max(0, audio.duration - audio.currentTime)); };
audio.onloadedmetadata = () => { $('#tDur').textContent = fmt(audio.duration); $('#fDur').textContent = '-' + fmt(audio.duration); };
audio.onerror = () => { if (audio.src) { toast('This file cannot be played.'); } };
function nativeSync() { try { if (window.TSNative && S.playing) TSNative.update(label(S.playing), S.playing.artist || '', !audio.paused); } catch {} }
window.tsBack = () => { if (fullOpen()) { openFull(false); return true; } const q = $('#queue'); if (!q.classList.contains('hidden')) { q.classList.add('hidden'); return true; } const a = $('#app'); if (a.classList.contains('drawer')) return false; if (mobileUI()) { a.classList.add('drawer'); return true; } return false; };
window.tsCmd = (c) => { if (c === 'play') audio.play(); else if (c === 'pause') audio.pause(); else if (c === 'next') next(false); else if (c === 'prev') prev(); };
function setPos() { nativeSync(); if ('mediaSession' in navigator) navigator.mediaSession.playbackState = audio.paused ? 'paused' : 'playing'; }
if ('mediaSession' in navigator) { const h = (a, f) => { try { navigator.mediaSession.setActionHandler(a, f); } catch {} }; h('play', () => audio.play()); h('pause', () => audio.pause()); h('nexttrack', () => next(false)); h('previoustrack', prev); h('seekto', (d) => { audio.currentTime = d.seekTime; }); }

function paintRange(r) { r.style.setProperty('--p', (r.value - r.min) / (r.max - r.min) * 100 + '%'); }
let seeking = false;
for (const id of ['#seek', '#fSeek']) {
  $(id).oninput = (e) => { seeking = true; paintRange(e.target); $('#tCur').textContent = $('#fCur').textContent = fmt(audio.duration * e.target.value / 1000); };
  $(id).onchange = (e) => { if (audio.duration) audio.currentTime = audio.duration * e.target.value / 1000; seeking = false; };
}
for (const id of ['#vol', '#fVol']) $(id).oninput = (e) => { audio.volume = e.target.value / 100; for (const o of ['#vol', '#fVol']) { $(o).value = e.target.value; paintRange($(o)); } LS.set('vol', +e.target.value); };

/* queue panel */
function renderQueue() {
  const q = $('#qRows'); if ($('#queue').classList.contains('hidden')) return; q.replaceChildren();
  S.order.slice(S.pos).forEach((qi, k) => { const t = S.queue[qi]; const r = el('div', 'row' + (k === 0 ? ' cur' : '')); const c = el('div', 'c', '♪');
    coverUrl(t.chat, t.id).then((u) => { if (u) { c.style.backgroundImage = `url("${u}")`; c.textContent = ''; } });
    const m = el('div'); const a = el('div', 't', label(t)); a.dir = 'auto'; m.append(a, el('div', 'a', t.artist || '')); r.append(c, m); r.onclick = () => playPos(S.pos + k); q.append(r); });
}

/* ---------------------------------------------------------------- controls */
$('#bPlay').onclick = $('#fPlay').onclick = toggle; $('#bNext').onclick = $('#fNext').onclick = () => next(false); $('#bPrev').onclick = $('#fPrev').onclick = prev;
$('#bShuffle').onclick = $('#fShuffle').onclick = () => { S.shuffle = !S.shuffle; syncModes(); if (S.queue.length) { const cur = S.order[S.pos]; buildOrder(cur); paintNext(); } };
$('#btnShuffleAll').onclick = () => { S.shuffle = true; syncModes(); if (S.view.length) playList(S.view, Math.floor(Math.random() * S.view.length)); };
$('#bRepeat').onclick = $('#fRepeat').onclick = () => { S.repeat = (S.repeat + 1) % 3; syncModes(); };
$('#btnPlayAll').onclick = () => (S.playing && S.queue.length && S.queue[S.order[S.pos]] && S.group === S.queue[0].chat && !audio.paused ? audio.pause() : (audio.paused && S.playing && S.view.length && S.queue.length ? audio.play() : (S.view.length && playList(S.view, 0))));
$('#btnSort').onclick = () => { S.newest = !S.newest; renderRows(); };
$('#filter').oninput = (e) => { S.filter = e.target.value; renderRows(); };
$('#rpOpenQ').onclick = () => { $('#queue').classList.remove('hidden'); renderQueue(); };
$('#bQueue').onclick = () => { $('#queue').classList.toggle('hidden'); renderQueue(); };
$('#btnQClose').onclick = () => $('#queue').classList.add('hidden');
const fullOpen = () => !$('#full').classList.contains('hidden');
async function screen(on) {
  try { if (window.TSNative && TSNative.immersive) TSNative.immersive(!!on); } catch {}
  try { if (on && !document.fullscreenElement) await document.documentElement.requestFullscreen(); else if (!on && document.fullscreenElement) await document.exitFullscreen(); } catch {}
}
let fullPushed = false;
const mobileUI = () => innerWidth <= 820;
function openFull(on) {
  const F = $('#full');
  if (!on && !F.classList.contains('hidden')) { F.classList.add('closing'); clearTimeout(openFull.t); openFull.t = setTimeout(() => { F.classList.remove('closing'); F.classList.add('hidden'); }, 800); }
  else if (on) { clearTimeout(openFull.t); F.classList.remove('closing', 'hidden'); }
  if (on) { paintNext(); if (window.TSNative) screen(true); if (mobileUI() && !fullPushed) { try { history.pushState({ f: 1 }, ''); fullPushed = true; } catch {} } }
  else { screen(false); if (fullPushed) { fullPushed = false; try { if (history.state && history.state.f) history.back(); } catch {} } }
}
window.addEventListener('popstate', () => { if (fullPushed) { fullPushed = false; openFull(false); } });
{ let sx = 0, sy = 0, ok = false; const f = $('#full');
  f.addEventListener('touchstart', (e) => { const t = e.touches[0]; sx = t.clientX; sy = t.clientY; ok = mobileUI() && !(e.target.closest && e.target.closest('input[type=range]')); }, { passive: true });
  f.addEventListener('touchend', (e) => { if (!ok) return; const t = e.changedTouches[0], dx = t.clientX - sx, dy = t.clientY - sy;
    if ((dy > 90 && Math.abs(dx) < dy * 0.7) || (sx < 40 && dx > 90 && Math.abs(dy) < dx * 0.7)) openFull(false); }, { passive: true }); }
$('#bFull').onclick = async () => { const o = !fullOpen(); openFull(o); if (o) screen(true); };
$('#npCover').onclick = () => { openFull(true); screen(true); };
$('#btnFullClose').onclick = () => openFull(false);
$('#bScreen').onclick = () => screen(!document.fullscreenElement);
$('#fullCover').ondblclick = () => screen(!document.fullscreenElement);
document.addEventListener('fullscreenchange', () => { setIcon($('#bScreen'), document.fullscreenElement ? 'compress' : 'expand'); $('#bScreen').title = document.fullscreenElement ? 'Exit full screen (F)' : 'Full screen (F)'; });
addEventListener('keydown', (e) => {
  if (/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName) && e.code !== 'Escape') return;
  if (e.code === 'Space') { e.preventDefault(); toggle(); }
  else if (e.code === 'ArrowRight') e.ctrlKey ? next(false) : (audio.currentTime += 5);
  else if (e.code === 'ArrowLeft') e.ctrlKey ? prev() : (audio.currentTime -= 5);
  else if (e.code === 'Escape') { if (fullOpen() && !document.fullscreenElement) openFull(false); }
  else if (e.code === 'KeyF') { if (!fullOpen()) openFull(true); screen(!document.fullscreenElement); }
});


/* ---------------------------------------------------------------- hearts and collections */
S.perm = { fav: false, coll: false, colls: [] };
async function loadPerms() {
  S.perm = { fav: false, coll: false, colls: [] };
  if (api.perms) { try { S.perm = await api.perms(S.group); } catch {} }
  $('#app').classList.toggle('nofav', !S.perm.fav); $('#app').classList.toggle('nocoll', !S.perm.coll);
}
function paintHearts(t) {
  const on = !!t.fav;
  document.querySelectorAll('.hbtn').forEach((b) => {
    const mine = b.dataset.id ? +b.dataset.id === t.id : (S.playing && S.playing.id === t.id && S.playing.chat === t.chat);
    if (!mine) return; setIcon(b, on ? 'heartOn' : 'heart'); b.classList.toggle('on', on); b.title = on ? 'Remove from Favorites' : 'Add to Favorites';
  });
}
function paintNowActs() { if (S.playing) paintHearts(S.playing); }
async function toggleFav(t) {
  if (!S.perm.fav) return toast('You cannot change Favorites in this group.');
  const was = !!t.fav; t.fav = !was; sync(t); paintHearts(t);
  try { const r = await api.react({ chat: t.chat, id: t.id, kind: 'fav', on: !was }); t.fav = r.on; sync(t); }
  catch (e) { t.fav = was; sync(t); toast('Favorites: ' + String(e.message || e).slice(0, 140), 7000); }
  paintHearts(t);
}
/* the same song can sit in the list, the queue and the now-playing box as different objects */
function sync(t) { for (const x of [...S.tracks, ...S.queue]) if (x !== t && x.id === t.id && x.chat === t.chat) { x.fav = t.fav; x.colls = t.colls; } }
function closeCollMenu() { $('#cmenu').classList.add('hidden'); }
function openCollMenu(t, anchor) {
  if (!S.perm.coll) return toast('You cannot change collections in this group.');
  const m = $('#cmenu'); m.replaceChildren(); m.append(el('div', 'cm-h', 'Add to collection'));
  t.colls = t.colls || [];
  for (const c of S.perm.colls) {
    const row = el('div', 'cm-row'); const has = () => t.colls.includes(c.emoji);
    const ck = el('span', 'cm-ck'); const paint = () => { setIcon(ck, 'check'); ck.style.opacity = has() ? 1 : 0; };
    paint(); row.append(el('span', 'cm-e', c.emoji), el('span', 'cm-n', c.name || c.emoji), ck);
    row.onclick = async () => {
      const was = has(); t.colls = was ? t.colls.filter((e) => e !== c.emoji) : [...t.colls, c.emoji]; paint(); sync(t); row.classList.add('busy');
      try { const r = await api.react({ chat: t.chat, id: t.id, kind: 'coll', emoji: c.emoji, on: !was }); t.colls = r.on ? [...new Set([...t.colls, c.emoji])] : t.colls.filter((e) => e !== c.emoji); toast(r.on ? `Added to ${c.name || c.emoji}` : `Removed from ${c.name || c.emoji}`); }
      catch (e) { t.colls = was ? [...t.colls, c.emoji] : t.colls.filter((x) => x !== c.emoji); toast(String(e.message || e).slice(0, 140), 5000); }
      sync(t); paint(); row.classList.remove('busy');
    };
    m.append(row);
  }
  if (!S.perm.colls.length) m.append(el('div', 'cm-n', 'No collections yet.'));
  m.classList.remove('hidden'); const r = anchor.getBoundingClientRect(); const w = 250, hgt = m.offsetHeight;
  m.style.left = Math.max(10, Math.min(innerWidth - w - 10, r.right - w)) + 'px'; m.style.top = Math.max(10, Math.min(innerHeight - hgt - 10, r.bottom + 6)) + 'px';
}
document.addEventListener('mousedown', (e) => { if (!e.target.closest('#cmenu') && !e.target.closest('.mbtn')) closeCollMenu(); });
for (const id of ['#bHeart', '#rpHeart', '#fHeart']) $(id).onclick = () => { if (S.playing) toggleFav(S.playing); };
for (const id of ['#rpMore', '#fMore']) $(id).onclick = (e) => { if (S.playing) openCollMenu(S.playing, e.currentTarget); };

/* ---------------------------------------------------------------- settings */
$('#btnMenu').onclick = () => $('#app').classList.toggle('drawer');
$('#scrim').onclick = () => $('#app').classList.remove('drawer');
$('#mQueue').onclick = () => { $('#queue').classList.remove('hidden'); renderQueue(); };
$('#bar .np').onclick = (e) => { if (matchMedia('(max-width:820px)').matches && !e.target.closest('.hbtn')) { openFull(true); screen(true); } };
$('#btnSettings').onclick = async () => {
  const m = $('#settings'); m.replaceChildren(); m.classList.remove('hidden');
  const st = await api.state(); const c = el('div', 'card');
  c.append(el('h2', '', 'Settings'), el('p', '', st.me ? `Signed in as ${st.me}` : ''));
  const info = el('p', '', ''); api.cacheInfo().then((i) => { info.textContent = `Offline cache: ${(i.bytes / 1048576).toFixed(0)} MB (${i.files} songs)`; });
  const clear = el('button', 'btn sec', 'Clear cache'); clear.onclick = async () => { await api.clearCache(); info.textContent = 'Offline cache: 0 MB'; toast('Cache cleared'); };
  const out = el('button', 'btn sec', 'Sign out'); out.onclick = async () => { await api.logout(); location.reload(); };
  const close = el('button', 'btn', 'Close'); close.onclick = () => m.classList.add('hidden');
  c.append(info, clear, out, close); m.append(c); m.onclick = (e) => { if (e.target === m) m.classList.add('hidden'); };
};

if (new URLSearchParams(location.search).has('mock') && !window.api) { const s = document.createElement('script'); s.src = 'mock.js'; s.onload = boot; document.head.append(s); } else boot();


/* ---------- synced lyrics ---------- */
const LY = { on: false, key: '', lines: [], plain: '', cur: -1, sc: 0 };
const lyrIn = () => $('#lyrIn');
function lyrMsg(t) { lyrIn().className = 'lyr-in msg'; lyrIn().textContent = t; LY.lines = []; LY.cur = -1; }
async function loadLyrics() {
  const t = S.playing; if (!t) return;
  const key = t.chat + ':' + t.id; if (key === LY.key) return; LY.key = key; lyrMsg('…');
  let d; try { d = await api.lyrics({ chat: t.chat, id: t.id }); } catch { d = { none: true }; }
  if (LY.key !== key) return;
  if (d.lines && d.lines.length) {
    LY.lines = d.lines; LY.cur = -1; const box = lyrIn(); box.className = 'lyr-in'; box.textContent = '';
    d.lines.forEach((l, i) => { const e = document.createElement('div'); e.className = 'll' + (l.x ? '' : ' gap'); e.dir = 'auto'; e.textContent = l.x || '♪'; e.onclick = () => { audio.currentTime = l.t; if (audio.paused) audio.play(); }; e.dataset.i = i; box.appendChild(e); });
    lyrSync(true);
  } else if (d.plain) { const box = lyrIn(); box.className = 'lyr-in plain'; box.textContent = d.plain; LY.lines = []; $('#lyr').scrollTop = 0; }
  else if (d.instrumental) lyrMsg('Instrumental ♪');
  else lyrMsg(d.error ? 'Could not load lyrics.' : 'No lyrics found for this song.');
}
function lyrSync(jump) {
  if (!LY.on || !LY.lines.length) return;
  const ct = audio.currentTime + 0.25; let lo = 0, hi = LY.lines.length - 1, i = -1;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (LY.lines[m].t <= ct) { i = m; lo = m + 1; } else hi = m - 1; }
  if (i === LY.cur) return; LY.cur = i;
  const kids = lyrIn().children; for (const k of kids) k.classList.remove('on', 'past');
  for (let j = 0; j < kids.length; j++) if (j < i) kids[j].classList.add('past');
  const el = kids[i]; if (!el) return; el.classList.add('on');
  const box = $('#lyr'); const target = el.offsetTop - box.clientHeight / 2 + el.offsetHeight / 2;
  box.scrollTo({ top: Math.max(0, target), behavior: jump ? 'auto' : 'smooth' });
}
function lyrToggle(on) {
  LY.on = on === undefined ? !LY.on : on; $('#full').classList.toggle('lyr-on', LY.on); $('#fLyr').classList.toggle('on', LY.on);
  LY.on ? (loadLyrics(), LY.cur = -1, lyrSync(true)) : 0;
  try { LS.set('lyr', LY.on ? 1 : 0); } catch {}
}
$('#fLyr').onclick = () => lyrToggle();
$('#bLyr').onclick = () => { openFull(true); if (!LY.on) lyrToggle(true); screen(true); };
audio.addEventListener('timeupdate', () => lyrSync(false));
audio.addEventListener('seeked', () => lyrSync(true));
const _pn = paintNow; paintNow = async function (t) { LY.key = ''; if (LY.on) loadLyrics(); return _pn.apply(this, arguments); };
document.addEventListener('keydown', (e) => { if (e.code === 'KeyL' && fullOpen() && !/INPUT|TEXTAREA/.test(document.activeElement.tagName)) lyrToggle(); });
try { if (LS.get('lyr', 0)) { LY.on = true; $('#full').classList.add('lyr-on'); $('#fLyr').classList.add('on'); } } catch {}
