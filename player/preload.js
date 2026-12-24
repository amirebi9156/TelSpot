'use strict';
const { contextBridge, ipcRenderer } = require('electron');
const call = (name) => (arg) => ipcRenderer.invoke('api:' + name, arg);
contextBridge.exposeInMainWorld('api', Object.fromEntries(
  ['state', 'saveKeys', 'sendCode', 'signIn', 'password', 'logout', 'groups', 'topics', 'tracks', 'cover', 'audio', 'cacheInfo', 'clearCache'].map((n) => [n, call(n)])));
