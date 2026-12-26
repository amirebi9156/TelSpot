'use strict';
/* Desktop app 0.4+ has no system title bar (only the window buttons on top of the page): leave room and make the top strip draggable. */
(function () {
  const m = /TelSpotPlayer\/(\d+)\.(\d+)/.exec(navigator.userAgent);
  if (m && (+m[1] > 0 || +m[2] >= 4)) { document.documentElement.classList.add('desk'); const d = document.createElement('div'); d.id = 'drag'; document.body.prepend(d); }
})();

/* light mode: no blur / heavy animation on phones and weak machines (override with ?lite=1 or ?lite=0) */
(function () {
  let v = new URLSearchParams(location.search).get('lite'); try { if (v == null) v = localStorage.getItem('lite'); else localStorage.setItem('lite', v); } catch {}
  const weak = matchMedia('(pointer:coarse)').matches || (navigator.deviceMemory && navigator.deviceMemory <= 4) || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4 && matchMedia('(max-width:900px)').matches);
  if (v === '1' || (v == null && weak)) document.documentElement.classList.add('lite');
})();
