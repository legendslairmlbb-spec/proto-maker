// Memberi tahu halaman Proto Maker bahwa ekstensi terpasang, dan meneruskan perintah "mulai sekarang".
'use strict';
document.documentElement.dataset.pembacaToko = chrome.runtime.getManifest().version;
window.addEventListener('message', (e) => {
  if (e.source === window && e.origin === location.origin && e.data === 'proto-maker:kerja') {
    try { chrome.runtime.sendMessage('kerja'); } catch (err) { /* ekstensi baru dimuat ulang */ }
  }
});
