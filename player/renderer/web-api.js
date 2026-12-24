'use strict';
/* Browser version of window.api: talks to the bot's web server (same origin) instead of Electron. */
(function () {
  if (window.api) return;
  const j = async (url, opt) => { const r = await fetch(url, opt); if (r.status === 401) throw new Error('Not signed in'); if (!r.ok) throw new Error((await r.text()).slice(0, 120) || r.statusText); return r.json(); };
  const q = (o) => new URLSearchParams(Object.fromEntries(Object.entries(o).filter(([, v]) => v != null))).toString();
  window.api = {
    state: () => j('/api/state'),
    groups: () => j('/api/groups'),
    topics: (chat) => j('/api/topics?' + q({ chat })),
    tracks: (a) => j('/api/tracks?' + q(a)),
    cover: async ({ chat, id }) => { const u = '/api/cover?' + q({ chat, id }); const r = await fetch(u, { method: 'HEAD' }); return r.ok ? u : null; },
    audio: async ({ chat, id }) => { const u = '/api/audio?' + q({ chat, id }); const r = await fetch(u, { method: 'HEAD' }); if (!r.ok) throw new Error(r.status === 413 ? 'This song is over 20 MB (Telegram bot limit).' : 'Could not load this song.'); return u; },
    logout: () => j('/api/logout', { method: 'POST' }),
    cacheInfo: async () => ({ bytes: 0, files: 0 }), clearCache: async () => {},
  };
})();
