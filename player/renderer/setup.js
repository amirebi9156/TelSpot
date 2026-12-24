'use strict';
const $ = (s) => document.querySelector(s);
const q = new URLSearchParams(location.search); if (q.get('err')) $('#err').textContent = q.get('err');
$('#go').onclick = async () => { $('#err').textContent = ''; const b = $('#go'); b.disabled = true; try { await desktop.connect($('#link').value.trim()); } catch (e) { $('#err').textContent = String(e.message || e).replace(/^Error: /, ''); b.disabled = false; } };
$('#link').onkeydown = (e) => { if (e.key === 'Enter') $('#go').click(); };
$('#local').onclick = () => desktop.local();
