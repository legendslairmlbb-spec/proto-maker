'use strict';
const info = document.getElementById('info');
const on = document.getElementById('on');
function show() {
  chrome.runtime.sendMessage('status', (s) => {
    if (!s) return;
    on.checked = s.enabled;
    const last = s.last ? `Terakhir: ${s.last.text}, ${new Date(s.last.at).toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit' })}.` : 'Belum ada halaman yang dibaca.';
    info.textContent = (s.busy ? 'Sedang membaca toko. ' : s.enabled ? 'Menunggu tugas. ' : 'Berhenti. ') + last;
  });
}
on.addEventListener('change', () => chrome.runtime.sendMessage({ toggle: on.checked }, show));
document.getElementById('open').addEventListener('click', () => chrome.tabs.create({ url: 'http://localhost:8787/toko' }));
show();
setInterval(show, 1500);
