'use strict';
const { app, BrowserWindow, ipcMain, safeStorage, shell, session } = require('electron');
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
function createWindow() {
  win = new BrowserWindow({ width: 1280, height: 800, minWidth: 900, minHeight: 600, backgroundColor: '#0b0d10', autoHideMenuBar: true, title: 'Tel Spot Player',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: false } });
  win.loadFile(path.join(__dirname, 'renderer', 'index.html'));
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https:\/\//.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith('file://')) e.preventDefault(); });
}

app.whenReady().then(() => {
  session.defaultSession.setPermissionRequestHandler((_w, _p, cb) => cb(false));
  tg = new TG(path.join(app.getPath('userData'), 'cache'), store);
  const h = (name, fn) => ipcMain.handle('api:' + name, async (_e, arg) => { try { return await fn(arg); } catch (e) { throw new Error(String(e.errorMessage || e.message || e)); } });
  h('state', () => tg.state()); h('saveKeys', (a) => tg.saveKeys(a)); h('sendCode', (p) => tg.sendCode(p)); h('signIn', (c) => tg.signIn(c)); h('password', (p) => tg.password(p));
  h('logout', () => tg.logout()); h('groups', () => tg.groups()); h('topics', (c) => tg.topics(c)); h('tracks', (a) => tg.tracks(a));
  h('cover', (a) => tg.cover(a)); h('audio', (a) => tg.audio(a)); h('cacheInfo', () => tg.cacheInfo()); h('clearCache', () => tg.clearCache());
  createWindow();
});
app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
app.on('window-all-closed', () => app.quit());
