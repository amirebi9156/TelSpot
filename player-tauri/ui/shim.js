'use strict';
/* Same `window.desktop` API the Electron preload gave the setup page. */
(function () {
  const { invoke } = window.__TAURI__.core;
  window.desktop = {
    connect: (link, proxy) => invoke('connect', { link, proxy }),
    getProxy: () => invoke('get_proxy'),
  };
})();
