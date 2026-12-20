'use strict';

document.addEventListener('click', (event) => {
  const control = event.target.closest('button');
  if (!control) return;
  if (control.dataset.page) {
    go(control.dataset.page);
    return;
  }
  const action = control.dataset.action;
  if (!action) return;
  if (control.classList.contains('hold-drive')) return;
  if (action === 'stop') {
    stopMotion();
    return;
  }
  switch (action) {
    case 'inspection':
      toggleInspection(control);
      break;
    case 'buzzer':
    case 'gimbal':
      toggleDevice(action, control);
      break;
    case 'close':
      $('dialog').close();
      break;
    case 'close-v4':
      $('v4-dialog').close();
      break;
    case 'v4':
      openV4();
      break;
    case 'v4-event':
      openV4(true);
      break;
    case 'evidence':
      evidence();
      break;
    case 'set-mode':
      setMode(control.dataset.mode);
      break;
    case 'motion':
      go('motion');
      break;
    case 'archive':
      archiveInfo(Number(control.dataset.index));
      break;
    case 'log-view':
    case 'library-view':
      selectRecordView(control, action);
      break;
    case 'station':
      stationInfo(Number(control.dataset.index));
      break;
    case 'playback': {
      const v = $('camera');
      if (v.paused) v.play().catch(() => toast('无法播放当前视频'));
      else v.pause();
      break;
    }
    case 'tasks':
      $('dialog').close();
      go('tasks');
      break;
    case 'monitor':
      feed = liveMode ? 'rgb1' : 'rgb';
      go('monitor');
      break;
    case 'rgb1':
    case 'rgb2':
    case 'thermal':
    case 'rgb':
    case 'depth':
      if (feed !== action) {
        if (liveMode) mediaRequest++;
        rememberVideo();
        feed = action;
        render();
        expandTone(document.querySelector('.video-wrap'));
      }
      break;
    case 'camera':
      camera();
      break;
    case 'replay':
      mediaRequest++;
      release(source.rgb);
      source.rgb = { kind: 'replay' };
      render();
      break;
    case 'select-video':
      $('video-file').click();
      break;
    case 'snapshot':
      snapshot();
      break;
    case 'map-file':
      endDrive('已打开地图选择');
      $('map-file').click();
      break;
    case 'reset-map':
      URL.revokeObjectURL(mapImage);
      mapImage = '';
      render();
      break;
    case 'new-task':
      dispatch();
      break;
    case 'receipt':
      receipt();
      break;
    case 'toggle-task':
      if (
        save((next) => {
          next.task.status = next.task.status === '暂停' ? '执行中' : '暂停';
          log(next, '任务 ' + next.task.id + ' · ' + next.task.status);
        })
      )
        render();
      break;
    case 'net':
      if (
        save((next) => {
          next.online = !next.online;
          log(next, next.online ? '模拟链路已恢复' : '模拟链路离线');
        })
      )
        render();
      break;
    case 'retry':
      if (
        state.online &&
        save((next) => {
          let count = 0;
          for (const x of next.shots) {
            if (x.queue) {
              x.queue = false;
              x.sent = true;
              count++;
            }
          }
          log(next, '补传演练 · ' + count + ' 张截图已收到模拟回执');
        })
      ) {
        render();
        toast('补传演练已完成。');
      }
      break;
    case 'export':
      exportData();
      break;
    case 'shot':
      showShot(Number(control.dataset.index));
      break;
    case 'download-shot': {
      const shot = state.shots[Number(control.dataset.index)];
      if (shot) download(shot.src, '巡检截图-' + fileSafe() + '.jpg');
      break;
    }
    case 'fullscreen':
      (document.fullscreenElement
        ? document.exitFullscreen()
        : document.documentElement.requestFullscreen()
      ).catch(() => toast('当前浏览器限制了全屏。'));
      break;
  }
});

$('content').addEventListener('pointerdown', (event) => {
  if (event.button !== 0) return;
  if (event.target.closest('.stop-key')) {
    endDrive('已触发停止');
    return;
  }
  const button = event.target.closest('.hold-drive');
  if (!button || !event.isPrimary) return;
  if (startDrive(button.dataset.action, button, { pointerId: event.pointerId })) {
    button.setPointerCapture(event.pointerId);
  }
});

function releaseDrivePointer(event) {
  if (heldDrive && heldDrive.pointerId === event.pointerId) {
    endDrive(event.type === 'pointerup' ? '已松开控制键' : '按压已取消');
  }
}
document.addEventListener('pointerup', releaseDrivePointer);
document.addEventListener('pointercancel', releaseDrivePointer);
document.addEventListener('lostpointercapture', releaseDrivePointer);
$('content').addEventListener('contextmenu', (event) => {
  if (event.target.closest('.hold-drive')) event.preventDefault();
});

$('video-file').onchange = (e) => {
  const file = e.target.files[0];
  if (!file) return;
  e.target.value = '';
  if (!['video/mp4', 'video/webm', 'video/ogg'].includes(file.type)) {
    toast('请选择 MP4、WebM 或 Ogg 视频。');
    return;
  }
  mediaRequest++;
  rememberVideo();
  if (feed in piChannels) return;
  release(source[feed]);
  source[feed] = { kind: 'file', url: URL.createObjectURL(file) };
  render();
};
$('map-file').onchange = (e) => {
  const file = e.target.files[0];
  if (!file) return;
  e.target.value = '';
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
    toast('请选择 PNG、JPG 或 WebP 地图文件。');
    return;
  }
  if (mapImage) URL.revokeObjectURL(mapImage);
  mapImage = URL.createObjectURL(file);
  render();
};
$('dialog').addEventListener('close', () => {
  if (!$('dialog').open) $('dialog-content').replaceChildren();
});
$('v4-dialog').addEventListener('close', () => {
  if (v4Ready) {
    v4Stage = $('v4-frame').contentWindow.readIncidentStage();
    const event = $('content').querySelector('.event-button .tag');
    if (event) {
      event.textContent = incidentStages[v4Stage];
      event.className = 'tag tag-' + (v4Stage === 3 ? 'good' : 'warn');
    }
  }
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Tab') endDrive('键盘焦点切换');
  if (
    page !== 'motion' ||
    $('content').inert ||
    $('dialog').open ||
    $('v4-dialog').open ||
    event.altKey ||
    event.ctrlKey ||
    event.metaKey
  )
    return;
  if (event.target.closest('input,select,textarea,[contenteditable],video')) return;
  const focusedButton = event.target.closest('.hold-drive');
  const activateButton = focusedButton && (event.key === ' ' || event.key === 'Enter');
  const action = activateButton
    ? focusedButton.dataset.action
    : {
        ArrowUp: 'forward',
        ArrowDown: 'backward',
        ArrowLeft: 'left',
        ArrowRight: 'right',
        Escape: 'stop',
      }[event.key];
  if (!action) return;
  event.preventDefault();
  if (event.repeat) return;
  if (action in driveDirections) {
    const button = document.querySelector(`.hold-drive[data-action="${action}"]`);
    startDrive(action, button, { key: event.code || event.key });
  } else {
    stopMotion();
  }
});
document.addEventListener('keyup', (event) => {
  if (heldDrive && heldDrive.key === (event.code || event.key)) endDrive();
});
window.addEventListener('blur', () => endDrive('窗口失去焦点'));
document.addEventListener('visibilitychange', () => {
  if (document.hidden) endDrive('页面已隐藏');
});
document.addEventListener(
  'fullscreenchange',
  () =>
    ($('fullscreen').innerHTML = icon('expand') + (document.fullscreenElement ? '退出全屏' : '全屏')),
);
reduced.addEventListener('change', () => {
  if (reduced.matches) pageAnimation?.cancel();
});
window.addEventListener('resize', () => {
  placeNav();
  chart();
  map();
});
window.addEventListener('pagehide', () => {
  endDrive('页面已退出');
  release(source.rgb);
  release(source.depth);
});
function tick() {
  const current = Date.now();
  if (state.online) {
    runtime += Math.max(0, Math.round((current - lastTick) / 1000));
    lastHeartbeat = current;
  }
  beats.push({
    time: new Date(current).toLocaleTimeString('zh-CN', { hour12: false }),
    online: state.online,
  });
  if (beats.length > 30) beats.shift();
  paintBeats();
  lastTick = current;
  $('clock').textContent = new Date(current).toLocaleTimeString('zh-CN', { hour12: false });
  if ($('runtime')) $('runtime').textContent = formatRuntime();
  if ($('heartbeat'))
    $('heartbeat').textContent = new Date(lastHeartbeat).toLocaleTimeString('zh-CN', { hour12: false });
}
installShell();
tick();
setInterval(tick, 1000);
render();
