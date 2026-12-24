'use strict';
/* Telegram side of the player (MTProto through gramjs), used by main.js only.
   Everything is read-only: it lists groups/topics and downloads songs and covers. */
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const bigInt = require('big-integer');
const { TelegramClient, Api } = require('telegram');
const { StringSession } = require('telegram/sessions');

const EXT = { 'audio/mpeg': 'mp3', 'audio/mp3': 'mp3', 'audio/mp4': 'm4a', 'audio/x-m4a': 'm4a', 'audio/m4a': 'm4a', 'audio/ogg': 'ogg', 'audio/opus': 'ogg', 'audio/flac': 'flac', 'audio/x-flac': 'flac', 'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/aac': 'aac' };

class TG {
  constructor(dir, store) {
    this.dir = dir; this.store = store;            // store: {get(), set(obj)} for the encrypted config
    this.audioDir = path.join(dir, 'audio'); this.coverDir = path.join(dir, 'covers');
    fs.mkdirSync(this.audioDir, { recursive: true }); fs.mkdirSync(this.coverDir, { recursive: true });
    this.client = null; this.entities = new Map(); this.msgs = new Map(); this.pending = new Map(); this.login = null;
  }
  cfg() { return this.store.get(); }

  proxyOpts(p) {
    if (!p || !p.host) return undefined;
    if (p.type === 'mtproxy') return { ip: p.host, port: +p.port, MTProxy: true, secret: p.secret };
    return { ip: p.host, port: +p.port, socksType: 5, username: p.username || undefined, password: p.password || undefined, timeout: 8 };
  }

  async connect() {
    const c = this.cfg();
    if (!c.apiId || !c.apiHash) throw new Error('API keys are missing.');
    if (this.client) { try { await this.client.destroy(); } catch {} }
    this.client = new TelegramClient(new StringSession(c.session || ''), +c.apiId, c.apiHash, {
      connectionRetries: 6, retryDelay: 1500, useWSS: false, deviceModel: 'Tel Spot Player', appVersion: '0.1.0', proxy: this.proxyOpts(c.proxy),
    });
    this.client.setLogLevel('none');
    await this.client.connect();
  }

  async state() {
    const c = this.cfg(); let loggedIn = false, me = '';
    if (c.apiId && c.apiHash && c.session) {
      try {
        if (!this.client) await this.connect();
        if (await this.client.checkAuthorization()) { loggedIn = true; const u = await this.client.getMe(); me = u.username ? '@' + u.username : (u.firstName || ''); }
      } catch (e) { /* offline: the UI shows login/proxy */ }
    }
    return { hasKeys: !!(c.apiId && c.apiHash), loggedIn, me, apiId: c.apiId || '', proxy: c.proxy || null };
  }

  async saveKeys({ apiId, apiHash, proxy }) { this.store.set({ ...this.cfg(), apiId, apiHash, proxy: proxy || null, session: '' }); this.client = null; await this.connect(); }

  async sendCode(phone) {
    if (!this.client) await this.connect();
    const c = this.cfg(); const r = await this.client.sendCode({ apiId: +c.apiId, apiHash: c.apiHash }, phone);
    this.login = { phone, hash: r.phoneCodeHash };
  }
  async signIn(code) {
    if (!this.login) throw new Error('Request a code first.');
    try {
      await this.client.invoke(new Api.auth.SignIn({ phoneNumber: this.login.phone, phoneCodeHash: this.login.hash, phoneCode: code }));
    } catch (e) {
      if (e.errorMessage === 'SESSION_PASSWORD_NEEDED') return { needPassword: true };
      if (e.errorMessage === 'PHONE_CODE_INVALID') throw new Error('That code is wrong.');
      if (e.errorMessage === 'PHONE_CODE_EXPIRED') throw new Error('The code expired. Go back and request a new one.');
      throw e;
    }
    this.saveSession(); return { needPassword: false };
  }
  async password(pw) {
    const c = this.cfg();
    await this.client.signInWithPassword({ apiId: +c.apiId, apiHash: c.apiHash }, { password: async () => pw, onError: async (e) => { throw e; } });
    this.saveSession();
  }
  saveSession() { this.store.set({ ...this.cfg(), session: this.client.session.save() }); }
  async logout() {
    try { if (this.client) await this.client.invoke(new Api.auth.LogOut()); } catch {}
    this.store.set({ ...this.cfg(), session: '' }); this.entities.clear(); this.msgs.clear(); this.client = null;
  }

  /* ----------------------------------------------------------- groups & topics */
  async groups() {
    if (!this.client) await this.connect();
    const out = [];
    for (const d of await this.client.getDialogs({ limit: 300 })) {
      const e = d.entity; if (!(e instanceof Api.Channel) || !e.megagroup) continue;
      const id = String(e.id); this.entities.set(id, d.inputEntity); out.push({ id, title: e.title, forum: !!e.forum });
    }
    out.sort((a, b) => (b.forum - a.forum));
    return out;
  }
  peer(id) { const p = this.entities.get(String(id)); if (!p) throw new Error('Open the group list again.'); return p; }

  async topics(chat) {
    const peer = this.peer(chat);
    let forum = true; const out = [];
    try {
      const r = await this.client.invoke(new Api.channels.GetForumTopics({ channel: peer, offsetDate: 0, offsetId: 0, offsetTopic: 0, limit: 100 }));
      const ids = r.topics.filter((t) => t.iconEmojiId).map((t) => t.iconEmojiId);
      const emoji = await this.customEmoji(ids);
      for (const t of r.topics) if (t.className === 'ForumTopic') out.push({ id: t.id, title: t.title, emoji: t.iconEmojiId ? emoji.get(String(t.iconEmojiId)) : (t.id === 1 ? '💬' : null), color: t.iconColor });
    } catch (e) {
      if (!/CHANNEL_FORUM_MISSING|forum/i.test(String(e.errorMessage || e.message))) throw e;
      forum = false;
    }
    if (!forum) return [{ id: 0, title: 'All songs', emoji: '🎵' }];
    return out;
  }
  async customEmoji(ids) {
    const m = new Map(); if (!ids.length) return m;
    try {
      const docs = await this.client.invoke(new Api.messages.GetCustomEmojiDocuments({ documentId: ids }));
      for (const d of docs) { const a = d.attributes.find((x) => x.className === 'DocumentAttributeCustomEmoji'); if (a) m.set(String(d.id), a.alt); }
    } catch {}
    return m;
  }

  /* ----------------------------------------------------------- songs */
  async tracks({ chat, topic, offsetId = 0, limit = 100 }) {
    const peer = this.peer(chat);
    const r = await this.client.invoke(new Api.messages.Search({
      peer, q: '', filter: new Api.InputMessagesFilterMusic(), minDate: 0, maxDate: 0, offsetId: +offsetId || 0, addOffset: 0,
      limit, maxId: 0, minId: 0, hash: bigInt(0), topMsgId: topic ? +topic : undefined,
    }));
    const out = [];
    for (const m of r.messages || []) {
      if (!(m instanceof Api.Message) || !m.media || !m.media.document) continue;
      const doc = m.media.document; const au = (doc.attributes || []).find((a) => a.className === 'DocumentAttributeAudio');
      const fn = (doc.attributes || []).find((a) => a.className === 'DocumentAttributeFilename');
      if (au && au.voice) continue;
      this.remember(chat, m);
      out.push({ id: m.id, title: (au && au.title) || (fn && fn.fileName ? fn.fileName.replace(/\.[^.]+$/, '') : ''), artist: (au && au.performer) || '', duration: (au && au.duration) || 0, size: Number(doc.size), hasThumb: !!(doc.thumbs && doc.thumbs.length) });
    }
    return out;
  }
  remember(chat, m) { const k = chat + ':' + m.id; this.msgs.set(k, m); if (this.msgs.size > 3000) this.msgs.delete(this.msgs.keys().next().value); }
  async message(chat, id) {
    const k = chat + ':' + id; if (this.msgs.has(k)) return this.msgs.get(k);
    const [m] = await this.client.getMessages(this.peer(chat), { ids: [+id] });
    if (!m || !m.media) throw new Error('That song is gone from the group.'); this.remember(chat, m); return m;
  }
  once(key, fn) { if (!this.pending.has(key)) this.pending.set(key, fn().finally(() => this.pending.delete(key))); return this.pending.get(key); }

  cover({ chat, id }) {
    const file = path.join(this.coverDir, `${chat}_${id}.jpg`), none = file + '.none';
    if (fs.existsSync(file)) return Promise.resolve(pathToFileURL(file).href);
    if (fs.existsSync(none)) return Promise.resolve(null);
    return this.once('c' + file, async () => {
      const m = await this.message(chat, id); const doc = m.media.document; const thumbs = (doc.thumbs || []).filter((t) => t.className !== 'PhotoPathSize');
      if (!thumbs.length) { fs.writeFileSync(none, ''); return null; }
      const rank = (t) => (t.className === 'PhotoStrippedSize' ? t.bytes.length : t.className === 'PhotoCachedSize' ? t.bytes.length : t.size || Math.max(...(t.sizes || [0])));
      const best = thumbs.sort((a, b) => rank(b) - rank(a))[0];
      const buf = await this.client.downloadMedia(m, { thumb: best });
      if (!buf || !buf.length) { fs.writeFileSync(none, ''); return null; }
      fs.writeFileSync(file, buf); return pathToFileURL(file).href;
    });
  }

  audio({ chat, id }, onProgress) {
    return this.once('a' + chat + id, async () => {
      const m = await this.message(chat, id); const doc = m.media.document;
      const ext = EXT[doc.mimeType] || (doc.mimeType || '').split('/')[1] || 'mp3';
      const file = path.join(this.audioDir, `${chat}_${id}.${ext}`);
      if (fs.existsSync(file)) { const now = new Date(); try { fs.utimesSync(file, now, now); } catch {} return pathToFileURL(file).href; }
      const tmp = file + '.part';
      await this.client.downloadMedia(m, { outputFile: tmp, progressCallback: onProgress ? (d, t) => onProgress(Number(d), Number(t)) : undefined });
      fs.renameSync(tmp, file); this.trim(); return pathToFileURL(file).href;
    });
  }

  /* ----------------------------------------------------------- cache */
  cacheInfo() { let bytes = 0, files = 0; for (const f of fs.readdirSync(this.audioDir)) { try { bytes += fs.statSync(path.join(this.audioDir, f)).size; files++; } catch {} } return { bytes, files }; }
  clearCache() { for (const d of [this.audioDir, this.coverDir]) for (const f of fs.readdirSync(d)) { try { fs.unlinkSync(path.join(d, f)); } catch {} } }
  trim(maxBytes = 2 * 1024 ** 3) { // keep the audio cache under ~2 GB: delete the least recently played first
    const files = fs.readdirSync(this.audioDir).filter((f) => !f.endsWith('.part')).map((f) => { const p = path.join(this.audioDir, f); const s = fs.statSync(p); return { p, size: s.size, t: s.atimeMs }; });
    let total = files.reduce((a, f) => a + f.size, 0); files.sort((a, b) => a.t - b.t);
    for (const f of files) { if (total <= maxBytes) break; try { fs.unlinkSync(f.p); total -= f.size; } catch {} }
  }
}
module.exports = { TG };
