'use strict';

// 实时采样与本地演练互相独立。禁止把演练的在线状态或样例值作为传感器数据。
const liveMode = new URLSearchParams(location.search).get('demo') !== '1';
const piChannels = { rgb1: 'RGB 相机 1', rgb2: 'RGB 相机 2', thermal: '热像' };
const gasChannels = ['ch4', 'o2', 'co', 'h2s'];
const gasStates = {
  warming: '预热',
  data_error: '数据异常',
  sensor_fault: '传感器故障',
  warning: '预警',
  low_alarm: '低报',
  high_alarm: '高报',
  access_fault: '接入故障',
  over_range: '超量程',
  calibration_required: '需校准',
  timeout: '超时',
  stel_alarm: '短时报警',
  twa_alarm: '加权平均报警',
  communication_fault: '通信故障',
  read_error: '读取失败',
};

function liveEnvironment() {
  return `<section class="glass panel environment">
    ${panelTitle('环境感知', 'gas', '<small id="gas-time">等待采样</small>')}
    <dl class="climate">${gasChannels
      .map(
        (k) => `<div><i>${icon('gas', 20)}</i>
      <dt>${k.toUpperCase()}</dt><dd id="gas-${k}">—</dd></div>`,
      )
      .join('')}</dl>
    <div class="note" id="gas-note" role="status"></div></section>`;
}

function liveChoices(type) {
  const choices = { ...piChannels, depth: '深度相机', rgb: '本地视频' };
  return (
    '<div class="segmented pi-choices">' +
    Object.entries(choices)
      .map(([key, label]) => button(label, key, '', `aria-pressed="${type === key}"`))
      .join('') +
    '</div>'
  );
}

function livePanel(type, large, choices) {
  return `<section class="glass panel camera-panel ${large ? 'feed-wide' : ''}">
    ${panelTitle('巡检画面', 'lens', choices)}
    <div class="video-wrap">
      <img class="view-port" id="pi-frame" data-channel="${type}" alt="树莓派${piChannels[type]}" hidden>
      <div class="overlay">树莓派 / ${piChannels[type]}</div>
    </div>
    <div class="feed-meta"><small class="mono" id="pi-time">等待图像</small><div class="actions">
    ${type === 'thermal' ? '' : '<button class="primary" data-patrol="capture" id="patrol-capture" disabled>立即识别</button>'}
    ${button('蜂鸣', 'buzzer', 'quiet pi-toggle', 'id="pi-buzzer" disabled aria-label="蜂鸣器"')}
    ${button('云台', 'gimbal', 'quiet pi-toggle', 'id="pi-gimbal" disabled aria-label="云台扫描"')}
    ${button(icon('lens', 16) + (large ? '保存截图' : '截图'), 'snapshot', 'quiet')}</div></div></section>`;
}

let controlBusy = false;
function paintControls(state, unavailableReason = '控制状态未确认，正在重新读取') {
  for (const device of ['buzzer', 'gimbal']) {
    const el = $('pi-' + device);
    if (!el) continue;
    const available = typeof state?.[device] === 'boolean';
    const pending = device === 'gimbal' && state?.pending;
    const centering = device === 'gimbal' && state?.centering && !pending;
    const on = Boolean(state?.[device] || pending);
    el.disabled = controlBusy || !available || Boolean(centering);
    if (available) el.setAttribute('aria-pressed', String(on));
    else el.removeAttribute('aria-pressed');
    if (device === 'buzzer') {
      el.textContent = on ? '静音' : '蜂鸣';
      el.title = on ? '关闭蜂鸣器，云台停止扫描并归中' : '开启蜂鸣器，1 秒后启动云台扫描';
    } else {
      el.textContent = centering ? '归中' : pending ? '待转' : on ? '停转' : '云台';
      el.title = centering
        ? '正在恢复初始角度'
        : pending
          ? '取消即将开始的扫描'
          : on
            ? '停止扫描，恢复并保持初始角度'
            : '开始云台扫描';
    }
    if (!available) {
      el.title = !state
        ? unavailableReason
        : device === 'buzzer'
          ? '蜂鸣器 GPIO 不可用，请检查 GPIO 17 权限和占用'
          : '未收到云台状态，请检查树莓派控制服务';
    }
  }
}

async function toggleDevice(device, control) {
  if (!liveMode || controlBusy || control.disabled) return;
  const target = control.getAttribute('aria-pressed') === 'true' ? 'off' : 'on';
  controlBusy = true;
  document.querySelectorAll('.pi-toggle').forEach((el) => (el.disabled = true));
  let state = null;
  try {
    const res = await fetch(`/api/v1/live/${device}/${target}`, {
      method: 'POST',
      headers: { 'X-Inspection-Control': '1' },
      signal: AbortSignal.timeout(4500),
    });
    const result = await res.json();
    if (res.ok) state = result;
    else toast(result.detail || '设备控制失败，请检查树莓派服务');
  } catch {
    toast('未确认设备状态，请检查连接和现场设备');
  } finally {
    controlBusy = false;
    paintControls(state);
    refreshLive(); // 取消指令前发出的旧快照，避免覆盖刚确认的开关状态。
  }
}

let inspectionBusy = false;
async function toggleInspection(control) {
  if (!liveMode || inspectionBusy || control.disabled) return;
  const start = control.dataset.recording === 'false';
  inspectionBusy = true;
  control.disabled = true;
  control.textContent = start ? '正在启动…' : '正在停止…';
  try {
    const res = await fetch('/api/v1/live/inspection/' + (start ? 'on' : 'off'), {
      method: 'POST',
      headers: { 'X-Inspection-Control': '1' },
      signal: AbortSignal.timeout(4500),
    });
    const result = await res.json();
    if (!res.ok || result.recording !== start) throw new Error();
    toast(start ? '巡检已启动，开始保存数据' : '巡检已停止，保留实时预览');
  } catch {
    toast('未确认巡检状态，请检查树莓派连接和页面状态');
  } finally {
    inspectionBusy = false;
    refreshLive();
  }
}

function paintLive(sample) {
  if (!controlBusy) {
    const reason = !sample
      ? '树莓派预览未连接，请检查采集服务和 SSH 隧道'
      : !('controls' in sample)
        ? '采集端未提供控制接口，请更新树莓派程序并重新安装服务'
        : '预览已连接，但云台控制服务无响应。请在巡检控制中选 7 检查服务版本和状态';
    paintControls(sample?.controls, reason);
  }
  const gas = sample?.gas,
    images = sample?.images;
  const status = sample ? '已连接' : '未连接';
  const known = typeof sample?.recording === 'boolean';
  const mode = !sample ? '未连接' : !known ? '请升级采集端' : sample.recording ? '巡检中' : '仅预览';
  document.querySelector('.top-actions .tag-source').textContent = '树莓派 · ' + mode;
  const control = $('pi-inspection');
  if (control && !inspectionBusy) {
    control.disabled = !known;
    control.dataset.recording = String(sample?.recording);
    control.textContent = !known ? '状态未知' : sample.recording ? '停止巡检' : '启动巡检';
    control.title = !known ? '等待树莓派确认巡检状态' : sample.recording
      ? '停止存档、同步与自动联动，继续预览'
      : '开始存档、同步与自动联动，请确保云台周围安全';
  }
  if ($('pi-link')) {
    $('pi-link').textContent = '树莓派' + status;
    $('pi-link').classList.toggle('off', !sample);
  }
  for (const key of Object.keys(piChannels)) {
    const node = $('status-' + key);
    if (!node) continue;
    const fps = images?.fps?.[key];
    node.textContent = !sample
      ? '未连接'
      : !images?.[key]
        ? '暂无数据'
        : Number.isFinite(fps)
          ? fps.toFixed(1) + ' 帧/秒'
          : '已接入';
  }
  if (!$('gas-time')) return;
  const timeLabel = (item) => item?.time?.slice(11, 19) || '暂无数据';
  $('gas-time').textContent = timeLabel(gas);
  const warnings = [];
  for (const key of gasChannels) {
    const r = gas?.readings?.[key];
    if (r?.message) warnings.push(r.message);
    else if (gas && r?.status !== 'normal')
      warnings.push(key.toUpperCase() + ' ' + (gasStates[r?.status] || r?.status || '无数据'));
    $('gas-' + key).innerHTML = r?.value == null ? '—' : unit(esc(r.value), esc(r.unit));
  }
  const peak = images?.maximum_c;
  const sources = sample?.controls?.alarms || [];
  if (sources.length) {
    const names = sources.map((key) =>
      key === 'thermal' ? '高温' : key === 'smoke' ? '烟雾' : key.toUpperCase(),
    );
    warnings.unshift('异常 · ' + names.join('、'));
  }
  if (sample && !gas) warnings.push('气体数据缺失或过期');
  $('gas-note').textContent = !sample
    ? '树莓派未连接，正在重试'
    : warnings.join(' · ') || (peak == null ? '暂无热像' : '热像最高温 ' + peak.toFixed(2) + ' °C');
  if ($('pi-summary')) {
    $('pi-summary').innerHTML =
      field('采集服务', status) +
      field('气体采样', esc(timeLabel(gas))) +
      Object.entries(piChannels)
        .map(([key, label]) => field(label, esc(images?.times?.[key]?.slice(11, 19) || '暂无数据')))
        .join('');
  }
  const img = $('pi-frame');
  if (!img) return;
  const thermal = img.dataset.channel === 'thermal';
  if (!images?.image) {
    img.hidden = true;
    img.removeAttribute('src');
    $('pi-time').textContent = sample ? '无图像或已过期' : '连接中断，正在重试';
    return;
  }
  if (img.dataset.stamp === images.time && !img.hidden) return;
  img.dataset.stamp = images.time;
  img.onerror = () => {
    img.hidden = true;
    $('pi-time').textContent = '图像读取失败';
  };
  img.onload = () => {
    if (!img.isConnected || !img.hasAttribute('src')) return;
    img.hidden = false;
    const fps = images.fps?.[img.dataset.channel];
    $('pi-time').textContent =
      timeLabel(images) +
      (Number.isFinite(fps) ? ' · 采集 ' + fps.toFixed(1) + ' 帧/秒' : '') +
      (thermal && peak != null ? ' · 最高 ' + peak.toFixed(2) + ' °C' : '');
  };
  img.src = 'data:image/' + (thermal ? 'png' : 'jpeg') + ';base64,' + images.image;
}

// 切换通道时取消旧请求。慢网下每次只允许一个快照请求在途。
let liveRequest, liveTimer;
function refreshLive() {
  clearTimeout(liveTimer);
  liveRequest?.abort();
  const controller = (liveRequest = new AbortController());
  async function poll() {
    const channel = $('pi-frame')?.dataset.channel || 'snapshot';
    const started = performance.now();
    let interval = 1000;
    try {
      const res = await fetch('/api/v1/live?channel=' + channel, {
        cache: 'no-store',
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(4500)]),
      });
      if (!res.ok) throw new Error('预览不可用');
      const sample = await res.json();
      if (!controller.signal.aborted) paintLive(sample);
      if (channel === 'rgb1' || channel === 'rgb2') interval = sample.images?.image ? 100 : 500;
    } catch {
      if (!controller.signal.aborted) paintLive(null);
    } finally {
      if (!controller.signal.aborted)
        liveTimer = setTimeout(poll, Math.max(0, interval - (performance.now() - started)));
    }
  }
  poll();
}
