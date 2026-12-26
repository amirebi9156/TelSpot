'use strict';
const { app, BrowserWindow, ipcMain, safeStorage, shell, session, Menu } = require('electron');
const fs = require('fs');
const path = require('path');
const { TG } = require('./tg');

app.commandLine.appendSwitch('enable-features', 'HardwareMediaKeyHandling,MediaSessionService');
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');
if (!app.requestSingleInstanceLock()) app.quit();

/* the API keys and the login session are stored encrypted with the OS (Windows DPAPI) */
const cfgFile = () => path.join(app.getPath('userData'), 'config.bin');
const store = {
  get() { try { const raw = fs.readFileSync(cfgFile()); return JSON.parse(safeStorage.isEncryptionAvailable() ? safeStorage.decryptString(raw) : raw.toString()); } catch { return {}; } },
  set(o) { const s = JSON.stringify(o); fs.writeFileSync(cfgFile(), safeStorage.isEncryptionAvailable() ? safeStorage.encryptString(s) : Buffer.from(s)); },
};

let win, tg;
const page = (f, query) => path.join(__dirname, 'renderer', f) + (query || '');

/* Two modes. "Server" (default): the window shows the web player of your own Tel Spot bot (no Telegram API key).
   "Local": the bundled UI talks to Telegram with your own account (needs an API key). */
async function applyProxy() {
  const p = (store.get().proxy || '').trim();
  await session.defaultSession.setProxy(p ? { proxyRules: p, proxyBypassRules: '<local>' } : { mode: 'system' });
}
function start() {
  const c = store.get();
  if (c.mode === 'local') return win.loadFile(page('index.html'));
  if (c.server) return win.loadURL(c.server + '/');
  return win.loadFile(page('setup.html'));
}
function toSetup(err) { win.loadFile(path.join(__dirname, 'renderer', 'setup.html'), err ? { query: { err } } : undefined); }

function createWindow() {
  win = new BrowserWindow({ width: 1280, height: 800, minWidth: 900, minHeight: 600, backgroundColor: '#070b13', icon: path.join(__dirname, 'renderer', 'icon.png'), autoHideMenuBar: true, titleBarStyle: 'hidden', titleBarOverlay: { color: '#00000000', symbolColor: '#ffffff', height: 38 }, title: 'Tel Spot Player',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: false } });
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https:\/\//.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  win.webContents.on('will-navigate', (e, url) => { const s = store.get().server; if (!(url.startsWith('file://') || (s && url.startsWith(s + '/')))) e.preventDefault(); });
  win.webContents.on('did-fail-load', (_e, code, desc, url, isMain) => { if (isMain && code !== -3 && !url.startsWith('file://')) toSetup(`Cannot reach the server (${desc}). Check the address or your connection.`); });
  Menu.setApplicationMenu(Menu.buildFromTemplate([{ label: 'Player', submenu: [
    { label: 'Reload', accelerator: 'CmdOrCtrl+R', click: () => win.webContents.reload() },
    { label: 'Change server / sign in again', accelerator: 'CmdOrCtrl+Shift+S', click: () => resetServer() },
    { type: 'separator' }, { role: 'quit' }] }]));
  start();
}
async function resetServer() { store.set({ ...store.get(), server: '', mode: '' }); await session.defaultSession.clearStorageData({ storages: ['cookies'] }); toSetup(); }
const fromBundled = (e) => String((e.senderFrame && e.senderFrame.url) || '').startsWith('file://');

app.whenReady().then(() => {
  session.defaultSession.setPermissionRequestHandler((_w, p, cb) => cb(p === 'fullscreen'));
  tg = new TG(path.join(app.getPath('userData'), 'cache'), store);
  ipcMain.handle('desktop:getProxy', (e) => { if (!fromBundled(e)) throw new Error('not allowed'); return store.get().proxy || ''; });
  ipcMain.handle('desktop:connect', async (e, link, proxy) => {
    if (!fromBundled(e)) throw new Error('not allowed');
    proxy = String(proxy || '').trim();
    if (proxy && !/^(socks5h?|socks4|https?):\/\/[^\s\/]+:\d{1,5}$/i.test(proxy)) throw new Error('Proxy must look like socks5://127.0.0.1:10808 or http://127.0.0.1:10809');
    store.set({ ...store.get(), proxy }); await applyProxy();
    let u; try { u = new URL(String(link).trim()); } catch { throw new Error('That is not a link. Paste the whole address.'); }
    if (!/^https?:$/.test(u.protocol) || !u.searchParams.get('t')) throw new Error('This is not a player link. Send /player to the bot and copy the "Open the player" link.');
    store.set({ ...store.get(), server: u.origin, mode: 'server' });
    await win.loadURL(u.toString());
  });
  ipcMain.handle('desktop:local', (e) => { if (!fromBundled(e)) throw new Error('not allowed'); store.set({ ...store.get(), mode: 'local' }); win.loadFile(page('index.html')); });
  ipcMain.handle('desktop:reset', (e) => { if (!fromBundled(e)) throw new Error('not allowed'); return resetServer(); });
  const h = (name, fn) => ipcMain.handle('api:' + name, async (e, arg) => { if (!fromBundled(e)) throw new Error('not allowed'); try { return await fn(arg); } catch (err) { throw new Error(String(err.errorMessage || err.message || err)); } });
  h('state', () => tg.state()); h('saveKeys', (a) => tg.saveKeys(a)); h('sendCode', (p) => tg.sendCode(p)); h('signIn', (c) => tg.signIn(c)); h('password', (p) => tg.password(p));
  h('logout', () => tg.logout()); h('groups', () => tg.groups()); h('topics', (c) => tg.topics(c)); h('tracks', (a) => tg.tracks(a));
  h('cover', (a) => tg.cover(a)); h('audio', (a) => tg.audio(a)); h('cacheInfo', () => tg.cacheInfo()); h('clearCache', () => tg.clearCache());
  applyProxy().finally(createWindow);
});
app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
app.on('window-all-closed', () => app.quit());
