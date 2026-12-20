'use strict';

const artwork = {
  overview: 'M3 4h7v7H3zM14 4h7v4h-7zM3 15h7v5H3zM14 12h7v8h-7z',
  monitor: 'M4 5h16q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V7q0-2 2-2zm4 16h8m-4-3v3M6 12h3l2-4 2 7 2-4h3',
  motion: 'M21 3 3 10.5l7.5 3L14 21z',
  tasks: 'M8 5H5v16h14V5h-3M9 3h6v4H9zM8 12h8m-8 4h5',
  maintenance: 'M21 7a6 6 0 0 1-7.6 7.2l-6.3 6.2a2.6 2.6 0 0 1-3.6-3.6l6.3-6.3A6 6 0 0 1 17 3l-4 4 4 4z',
  data: 'M4 6a8 3 0 1 1 16 0 8 3 0 1 1-16 0m0 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0',
  pin: 'M19 10q0 5-7 12-7-7-7-12a7 7 0 0 1 14 0M9.5 10a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0',
  expand: 'M3 9V4h5m8 0h5v5m0 6v5h-5m-8 0H3v-5',
  external: 'M6 18 18 6M7 6h11v11',
  next: 'm9 5 7 7-7 7',
  check: 'm5 12 5 5 9-10',
  timer: 'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M12 7v5l4 2',
  speed: 'M3 18a10 10 0 1 1 18 0H3zm9-4 4-5M6 13h1m5-6v1m5 5h1',
  antenna: 'M2 9q10-10 20 0M5 12q7-7 14 0M8 15q4-4 8 0M11.5 18.5h1',
  battery: 'M3 6h15v12H3q-1 0-1-1V7q0-1 1-1M21 10v4M6 10v4m4-4v4m4-4v4',
  lens: 'M2 7h5l2-3h6l2 3h5v13H2zM8 13a4 4 0 1 0 8 0 4 4 0 1 0-8 0',
  play: 'M7 4 20 12 7 20z',
  pause: 'M6 5h3v14H6zM15 5h3v14h-3z',
  route:
    'M7 6h10a3 3 0 0 1 0 6H7a3 3 0 0 0 0 6h10M3 6a2 2 0 1 1 4 0 2 2 0 1 1-4 0m14 12a2 2 0 1 1 4 0 2 2 0 1 1-4 0',
  wave: 'M2 12h5l3-9 4 18 3-9h5',
  gas: 'M3 9h12a3 3 0 1 0-3-3M2 13h17a2 2 0 1 1-2 2M5 17h6a2 2 0 1 1-2 2',
  thermo: 'M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0m3-5v8m-1 0h2',
  water: 'M12 2q7 9 7 13a7 7 0 0 1-14 0q0-4 7-13zm-3 13q0 2 2 3',
  sun: 'M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  alert: 'M10 4q2-3 4 0l8 14q1 2-2 2H4q-3 0-2-2zM12 9v4m0 3v.3',
  cone: 'M2 20h20M5 20l5-17h4l5 17M9 9h6m-8 5h10',
  crack: 'M4 3h16v18H4zM14 3l-4 6 4 4-5 8m5-8 3-3',
  stairs: 'M2 19h6v-5h5V9h5V4h4M2 11l7-7M4 4h5v5',
  power: 'M14 2 4 14h7l-1 8 10-12h-7z',
  cube: 'm12 2 9 5v10l-9 5-9-5V7zm0 20V12L3 7m9 5 9-5M8 5l8 4',
};
function icon(key, w = 18) {
  return `<svg aria-hidden="true" width="${w}" height="${w}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"><path d="${artwork[key]}"/></svg>`;
}
function installShell() {
  const nav = document.querySelector('nav');
  for (const [key, item] of Object.entries(pages)) {
    nav.insertAdjacentHTML('beforeend', `<button data-page="${key}">${icon(item.icon || key, 20)}${item.title}</button>`);
  }
  document.querySelector('.brand-mark').outerHTML =
    `<svg width="39" height="40" viewBox="0 0 40 40" aria-hidden="true"><defs><linearGradient id="logo" x2=".8" y2="1"><stop stop-color="#38b8ff"/><stop offset="1" stop-color="#164bdf"/></linearGradient></defs><path fill="url(#logo)" d="M2 34V21a18 18 0 1 1 36 0v13H25l-3-15 8 10v-8a10 10 0 0 0-20 0v8l8-10-3 15Z"/><path fill="#2665ff" d="M19.5 23h1l1 11h-3z"/></svg>`;
  document.querySelector('.platform').innerHTML =
    icon('cube', 22) + '<span>AI 中台<small>三维场景与事件处置</small></span>' + icon('external', 16);
  document.querySelector('.side-source').innerHTML = '<span class="dot"></span>本地演示环境<b>V4</b>';
  document.querySelector('.location').innerHTML =
    '<h1 id="breadcrumb"></h1><span></span>' + icon('pin', 17) + '<strong>仙人溪 1 号隧道</strong>';
  if (liveMode) {
    document.querySelector('.side-source').innerHTML = '<span class="dot"></span>实时巡检<b>V4</b>';
    document.querySelector('.location strong').textContent = '隧道巡检 · 位置待确认';
    document.querySelector('.platform small').textContent = '本轮证据与数字场景';
    $('fullscreen').insertAdjacentHTML('beforebegin',
      button('启动巡检', 'inspection', 'primary', 'id="pi-inspection" disabled'));
  }
  $('fullscreen').innerHTML = icon('expand') + '全屏';
}
const panelTitle = (title, key, action = '') =>
  `<div class="panel-head"><h2>${icon(key, 21)}${title}</h2>${action}</div>`;
const unit = (n, u) => `<b>${n}<small>${u}</small></b>`;
const onlineLabel = () =>
  `<span class="network ${state.online ? '' : 'off'}"><i class="dot"></i>${state.online ? '在线' : '离线'}</span>`;

function drawCanvas(canvas, paint) {
  if (!canvas) return;
  const w = canvas.clientWidth,
    h = canvas.clientHeight;
  if (!w || !h) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(w * ratio);
  canvas.height = Math.round(h * ratio);
  const c = canvas.getContext('2d');
  c.scale(ratio, ratio);
  paint(c, w, h);
}

const tag = (text, tone = '') => `<span class="tag ${tone ? 'tag-' + tone : ''}">${text}</span>`;
const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
const stamp = () => new Date().toLocaleString('zh-CN', { hour12: false });
const button = (text, action, css = '', attrs = '') =>
  `<button class="${css}" data-action="${action}" ${attrs}>${text}</button>`;
const openState = (title, body, extra = '') =>
  `<section class="glass panel ${extra}"><div class="panel-head"><h2>${title}</h2></div>${body}</section>`;
const field = (name, value) => `<div><dt>${name}</dt><dd>${value}</dd></div>`;
const value = (v, u = '') => `<span class="value">${v}</span>${u ? ' <small>' + u + '</small>' : ''}`;

function toast(message) {
  $('toast').textContent = message;
  $('toast').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($('toast').hidden = true), 3300);
}
