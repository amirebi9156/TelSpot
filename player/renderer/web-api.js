'use strict';
/* Browser version of window.api: talks to the bot's web server (same origin) instead of Electron. */
(function () {
  if (window.api) return;
  const j = async (url, opt) => { const r = await fetch(url, opt); if (r.status === 401) throw new Error('Not signed in'); if (!r.ok) throw new Error((await r.text()).slice(0, 120) || r.statusText); return r.json(); };
  const q = (o) => new URLSearchParams(Object.fromEntries(Object.entries(o).filter(([, v]) => v != null))).toString();
  let busy = 0; const wait = []; // covers load 3 at a time so they never starve a song request
  const limited = async (fn) => { if (busy >= 3) await new Promise((r) => wait.push(r)); busy++; try { return await fn(); } finally { busy--; const n = wait.shift(); if (n) n(); } };
  window.api = {
    state: () => j('/api/state'),
    groups: () => j('/api/groups'),
    topics: (chat) => j('/api/topics?' + q({ chat })),
    tracks: (a) => j('/api/tracks?' + q(a)),
    cover: ({ chat, id }) => limited(() => new Promise((res) => { const u = '/api/cover?' + q({ chat, id }); const im = new Image(); im.onload = () => res(u); im.onerror = () => res(null); im.src = u; })),
    audio: async ({ chat, id }) => {
      const u = '/api/audio?' + q({ chat, id }); const r = await fetch(u, { method: 'HEAD' });
      if (r.status === 413) throw new Error('This song is over 20 MB (Telegram bot limit).');
      if (!r.ok) { const g = await fetch(u, { headers: { Range: 'bytes=0-0' } }); throw new Error((await g.text()).slice(0, 160) || ('HTTP ' + r.status)); }
      return u;
    },
    lyrics: ({ chat, id }) => j('/api/lyrics?' + q({ chat, id })),
    perms: (chat) => j('/api/colls?' + q({ chat })),
    react: (a) => j('/api/react', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(a) }),
    logout: () => j('/api/logout', { method: 'POST' }),
    cacheInfo: async () => ({ bytes: 0, files: 0 }), clearCache: async () => {},
  };
})();
