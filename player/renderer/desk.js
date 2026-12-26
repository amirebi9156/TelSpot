'use strict';
/* Desktop app 0.4+ has no system title bar (only the window buttons on top of the page): leave room and make the top strip draggable. */
(function () {
  const m = /TelSpotPlayer\/(\d+)\.(\d+)/.exec(navigator.userAgent);
  if (m && (+m[1] > 0 || +m[2] >= 4)) { document.documentElement.classList.add('desk'); const d = document.createElement('div'); d.id = 'drag'; document.body.prepend(d); }
})();
