'use strict';
const { contextBridge, ipcRenderer } = require('electron');
const call = (name) => (arg) => ipcRenderer.invoke('api:' + name, arg);
const local = location.protocol === 'file:';
if (local) { // the Telegram-account mode is only for the bundled pages, never for the remote server page
  contextBridge.exposeInMainWorld('desktop', {
    connect: (link, proxy) => ipcRenderer.invoke('desktop:connect', link, proxy), getProxy: () => ipcRenderer.invoke('desktop:getProxy'), local: () => ipcRenderer.invoke('desktop:local'), reset: () => ipcRenderer.invoke('desktop:reset'),
  });
  contextBridge.exposeInMainWorld('api', Object.fromEntries(
    ['state', 'saveKeys', 'sendCode', 'signIn', 'password', 'logout', 'groups', 'topics', 'tracks', 'cover', 'audio', 'cacheInfo', 'clearCache'].map((n) => [n, call(n)])));
}
