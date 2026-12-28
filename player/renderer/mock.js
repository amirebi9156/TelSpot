/* Fake Telegram for developing and screenshotting the UI (?mock). Never shipped to users' real data. */
(function () {
  const names = [['Kendrick Lamar', 'Not Like Us'], ['Tiakola', 'Jet Lag'], ['Gazo', 'Sans Lui'], ['Daryush', 'Gole Yakh'], ['Matin Fattahi', 'L.S.D.'], ['BEAUZ', 'Ocho (Extended Mix)'], ['Eminem', 'Lose Yourself'], ['GUCCIFLAME', 'IRAQ'], ['The Weeknd', 'Blinding Lights'], ['Shadmehr Aghili', 'Dasht-e Tanhaee'], ['Big Shaggy', '1.6'], ['Travis Scott', 'SICKO MODE'], ['Dua Lipa', 'Levitating'], ['Post Malone', 'Circles'], ['Ed Sheeran', 'Shape of You'], ['Drake', "God's Plan"], ['Imagine Dragons', 'Believer'], ['Coldplay', 'Yellow'], ['Sirvan Khosravi', 'Bi Bargasht'], ['Hichkas', 'Bedoone Man']];
  const hue = (s) => { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
  const cover = (s) => { const h = hue(s); const svg = `<svg xmlns='http://www.w3.org/2000/svg' width='300' height='300'><defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'><stop offset='0' stop-color='hsl(${h},70%,52%)'/><stop offset='1' stop-color='hsl(${(h + 60) % 360},75%,28%)'/></linearGradient></defs><rect width='300' height='300' fill='url(#g)'/><circle cx='210' cy='90' r='70' fill='hsla(${h},90%,80%,.25)'/><text x='28' y='262' font-family='Arial' font-weight='800' font-size='54' fill='white' fill-opacity='.9'>${s.replace(/[^A-Za-z0-9 ]/g, '').slice(0, 2).toUpperCase()}</text></svg>`; return 'data:image/svg+xml;utf8,' + encodeURIComponent(svg); };
  const topics = [{ id: 1, title: 'General', emoji: '💬' }, { id: 11, title: 'mellow 🧘', emoji: '🧘', color: 0x2d6a4f }, { id: 12, title: 'Gym', emoji: '🔥', color: 0x7b2d8e }, { id: 13, title: 'New Releases', emoji: '🆕', color: 0xb5179e },
    { id: 14, title: 'Favorites', emoji: '❤️', color: 0x9d0208 }, { id: 15, title: 'Picks', emoji: '🎧', color: 0x1d4e89 }, { id: 16, title: 'پلی‌لیست فارسی', emoji: '🌙', color: 0x7a5c00 }];
  const mk = (tid) => { const n = { 11: 14, 12: 9, 13: 20, 14: 7, 15: 5, 16: 8, 1: 0 }[tid]; const out = []; for (let i = 0; i < n; i++) { const [a, t] = names[(i * 3 + tid) % names.length]; out.push({ id: 1000 * tid + i + 1, title: t, artist: a, duration: 150 + ((i * 37 + tid * 11) % 140), hasThumb: true }); } return out.reverse(); };
  const wav = (sec = 8) => { const sr = 8000, n = sr * sec, b = new DataView(new ArrayBuffer(44 + n)); const w = (o, s) => [...s].forEach((c, i) => b.setUint8(o + i, c.charCodeAt(0))); w(0, 'RIFF'); b.setUint32(4, 36 + n, true); w(8, 'WAVEfmt '); b.setUint32(16, 16, true); b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, sr, true); b.setUint32(28, sr, true); b.setUint16(32, 1, true); b.setUint16(34, 8, true); w(36, 'data'); b.setUint32(40, n, true); for (let i = 0; i < n; i++) b.setUint8(44 + i, 128 + Math.sin(i / 14) * 18 * (1 - (i % sr) / sr)); return URL.createObjectURL(new Blob([b], { type: 'audio/wav' })); };
  let logged = new URLSearchParams(location.search).get('mock') !== 'login';
  window.api = {
    state: async () => ({ hasKeys: logged, loggedIn: logged, me: '@amirreza', apiId: '', proxy: null }),
    saveKeys: async () => { }, sendCode: async () => { }, signIn: async () => ({ needPassword: false }), password: async () => { }, logout: async () => { },
    groups: async () => [{ id: 'g1', title: 'My Music', forum: true }, { id: 'g2', title: 'Friends Mix', forum: true }, { id: 'g3', title: 'Chat', forum: false }],
    topics: async (g) => (g === 'g1' ? topics : topics.slice(0, 3)),
    lyrics: async () => ({ lines: Array.from({ length: 24 }, (_, i) => ({ t: i * 4, x: i % 6 === 5 ? '' : ['I been walking through the night', 'Counting every light I see', 'قلبم هنوز با توئه', 'Hold me close and don\'t let go'][i % 4] + ' ' + i })), plain: '' }),
    perms: async () => ({ fav: true, coll: true, colls: [{ emoji: '🔥', name: 'Energy Music' }, { emoji: '✍', name: 'Ghadimi' }] }),
    react: async ({ on }) => { await new Promise((r) => setTimeout(r, 300)); return { on }; },
    tracks: async ({ topic, offsetId }) => { const all = mk(topic); const i = offsetId ? all.findIndex((t) => t.id === offsetId) + 1 : 0; await new Promise((r) => setTimeout(r, 150)); return all.slice(i, i + 100); },
    cover: async ({ id }) => cover(String(id)),
    audio: async () => { await new Promise((r) => setTimeout(r, 250)); return wav(); },
    cacheInfo: async () => ({ bytes: 183 * 1048576, files: 41 }), clearCache: async () => { },
  };
})();
