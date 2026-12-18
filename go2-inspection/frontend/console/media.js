'use strict';

function feedPanel(large = false) {
  const type = large ? feed : liveMode ? 'rgb1' : 'rgb';
  const choices =
    large && liveMode
      ? liveChoices(type)
      : large
        ? `<div class="segmented">${button('RGB', 'rgb', '', `aria-pressed="${type === 'rgb'}"`)}${button('深度', 'depth', '', `aria-pressed="${type === 'depth'}"`)}</div>`
        : button('实时监控' + icon('next', 13), 'monitor', 'text-button');
  if (liveMode && type === 'depth') {
    return `<section class="glass panel camera-panel feed-wide">
      ${panelTitle('巡检画面', 'lens', choices)}
      <div class="video-wrap"><div class="placeholder"><strong>深度相机待接入</strong>
        <small>预留通道，当前没有深度数据</small></div></div></section>`;
  }
  if (type in piChannels) return livePanel(type, large, choices);
  const media = source[type];
  const label = { replay: 'V4 回放', file: '本地视频', camera: '本机相机', empty: '待接入' }[media.kind];
  const controls =
    type === 'rgb' ? button('本机相机', 'camera', 'quiet') + button('V4 回放', 'replay', 'quiet') : '';
  return `<section class="glass panel camera-panel ${large ? 'feed-wide' : ''}">
 ${panelTitle(type === 'depth' ? '深度画面' : '巡检画面', 'lens', choices)}
 <div class="video-wrap">${
   media.kind === 'empty'
     ? '<div class="placeholder"><strong>深度通道待接入</strong><small>可导入设备导出的深度视频查看</small></div>'
     : `<video class="view-port" id="camera" playsinline preload="auto" ${large ? 'controls' : ''} aria-label="机器人巡检画面"></video>
 <div class="overlay">${type.toUpperCase()}　/　${label}</div>${media.kind === 'replay' ? '<div class="feed-pos">右洞　<span id="vid-meter">' + position.toFixed(1) + '</span> m</div>' : ''}`
 }</div>
 <div class="feed-meta">${!large ? `<div class="transport">${button(icon('play', 18), 'playback', 'icon-button', 'aria-label="播放"')}<time id="elapsed">00:00</time><input type="range" aria-label="视频进度" min="0" max="1000" value="0" id="scrub"><time id="length">00:00</time></div>` : ''}<small class="mono" id="video-metrics">${media.kind === 'empty' ? '等待深度视频' : '读取中'}</small><div class="actions">
 ${large ? controls + button('选择视频', 'select-video', 'quiet') : ''}${media.kind !== 'empty' ? button(icon('lens', 16) + (large ? '保存截图' : '截图'), 'snapshot', 'quiet') : ''}</div></div></section>`;
}

function setFrameMeter(video) {
  const field = $('video-metrics');
  if (!field || !video.videoWidth) return;
  if (!video.isConnected) return;
  if (page === 'overview') {
    field.textContent =
      video.paused || !fps ? video.videoWidth + ' × ' + video.videoHeight : fps.toFixed(1) + ' fps';
    return;
  }
  field.textContent =
    video.videoWidth +
    ' × ' +
    video.videoHeight +
    ' · ' +
    (video.paused ? '已暂停' : fps > 0 ? fps.toFixed(1) + ' fps（浏览器播放）' : '帧率采样中');
}
function bindVideo() {
  const v = $('camera');
  if (!v) return;
  const type = page === 'overview' ? 'rgb' : feed,
    media = source[type];
  transport(v);
  fps = 0;
  previousFrame = null;
  if (media.kind === 'replay') {
    v.src = data.video;
    v.poster = data.poster;
  } else if (media.kind === 'file') v.src = media.url;
  else if (media.kind === 'camera') {
    v.srcObject = media.stream;
    v.muted = true;
    v.play().catch(() => {});
  }
  v.addEventListener('loadedmetadata', () => {
    if (media.kind === 'replay' && Number.isFinite(v.duration))
      v.currentTime = movieTime ?? v.duration * (10 / 24);
    setFrameMeter(v);
  });
  v.addEventListener('error', () => toast('画面读取失败，请检查视频格式或摄像头。'));
  v.addEventListener('pause', () => setFrameMeter(v));
  v.addEventListener('timeupdate', () => {
    if (v.isConnected && media.kind === 'replay' && v.duration) {
      if (manualPosition && v.paused) {
        showFeedMeter();
        return;
      }
      manualPosition = false;
      position = 102 + (24 * v.currentTime) / v.duration;
      for (const id of ['overview-meter', 'vid-meter'])
        if ($(id)) $(id).textContent = position.toFixed(1);
    }
  });
  if (v.requestVideoFrameCallback) {
    const frame = (now, info) => {
      if (!v.isConnected) return;
      if (!previousFrame) previousFrame = { now, count: info.presentedFrames };
      if (now - previousFrame.now >= 600) {
        fps = ((info.presentedFrames - previousFrame.count) * 1000) / (now - previousFrame.now);
        previousFrame = { now, count: info.presentedFrames };
      }
      setFrameMeter(v);
      v.requestVideoFrameCallback(frame);
    };
    v.requestVideoFrameCallback(frame);
  }
}

function syncTransport(v) {
  if (!v.isConnected || !$('elapsed')) return;
  const finite = Number.isFinite(v.duration) && v.duration > 0;
  const mm = (t) =>
    [Math.floor(t / 60), Math.floor(t % 60)].map((i) => String(i).padStart(2, '0')).join(':');
  $('elapsed').textContent = mm(v.currentTime);
  $('length').textContent = finite ? mm(v.duration) : '直播';
  const scrub = $('scrub');
  scrub.disabled = !finite;
  scrub.value = finite ? (1000 * v.currentTime) / v.duration : 0;
  scrub.style.setProperty('--filled', scrub.value / 10 + '%');
  const btn = document.querySelector('[data-action="playback"]');
  if (btn.dataset.paused !== String(v.paused)) {
    btn.dataset.paused = v.paused;
    btn.innerHTML = icon(v.paused ? 'play' : 'pause', 18);
    btn.setAttribute('aria-label', v.paused ? '播放' : '暂停');
  }
}
function transport(v) {
  if ($('scrub')) {
    $('scrub').oninput = (e) => {
      if (Number.isFinite(v.duration)) {
        manualPosition = false;
        v.currentTime = (v.duration * e.target.value) / 1000;
      }
    };
    v.onclick = () => document.querySelector('[data-action=playback]').click();
  }
  for (const e of [
    'play',
    'pause',
    'ended',
    'timeupdate',
    'loadedmetadata',
    'durationchange',
    'seeking',
  ])
    v.addEventListener(e, () => syncTransport(v));
  syncTransport(v);
}

function showFeedMeter() {
  const v = $('camera');
  if (v?.isConnected && source.rgb.kind === 'replay' && v.duration) {
    const m = (102 + (24 * v.currentTime) / v.duration).toFixed(1);
    if ($('vid-meter')) $('vid-meter').textContent = m;
  }
}

function snapshot() {
  const image = $('pi-frame');
  const v = image || $('camera');
  const width = image ? image.naturalWidth : v?.videoWidth;
  const height = image ? image.naturalHeight : v?.videoHeight;
  if (!width || (image ? image.hidden || !image.complete : v.readyState < 2)) {
    toast('画面准备好后即可截图。');
    return;
  }
  const canvas = document.createElement('canvas');
  const scale = Math.min(1, 800 / width);
  canvas.width = Math.round(width * scale);
  canvas.height = Math.round(height * scale);
  canvas.getContext('2d').drawImage(v, 0, 0, canvas.width, canvas.height);
  const type = page === 'overview' ? 'rgb' : feed;
  const feedLabel = image ? piChannels[image.dataset.channel] : type === 'rgb' ? 'RGB' : '深度';
  const label = image
    ? '树莓派'
    : { replay: 'V4 模拟回放', file: '本地视频', camera: '本机摄像头' }[source[type].kind];
  if (
    save((next) => {
      next.shots.unshift({
        src: canvas.toDataURL('image/jpeg', 0.8),
        time: stamp(),
        feed: feedLabel,
        source: label,
        queue: !next.online,
        sent: false,
      });
      log(next, '已保存 ' + feedLabel + ' 截图' + (next.online ? '' : ' · 离线队列'));
    })
  )
    toast(state.online ? '截图已保存。' : '截图已进入本地离线队列。');
}
function release(media) {
  if (media.stream) media.stream.getTracks().forEach((t) => t.stop());
  if (media.url) URL.revokeObjectURL(media.url);
}
async function camera() {
  const request = ++mediaRequest;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
    if (request !== mediaRequest) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    rememberVideo();
    release(source.rgb);
    source.rgb = { kind: 'camera', stream };
    feed = 'rgb';
    if (page === 'monitor') render();
    else go('monitor');
  } catch {
    toast('本机摄像头不可用，请检查浏览器授权或使用本地视频。');
  }
}

function rememberVideo() {
  const v = $('camera');
  if (v && source.rgb.kind === 'replay' && (page === 'overview' || feed === 'rgb') && v.readyState >= 1)
    movieTime = v.currentTime;
  if (v) v.pause();
}
