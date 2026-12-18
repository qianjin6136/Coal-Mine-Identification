'use strict';

function motion() {
  return `<div class="motion-layout">
    <section class="glass panel controls-panel">
      <div class="panel-head"><h2>运动控制</h2>${tag('模拟指令', 'source')}</div>
      <div class="control-mode"><small>控制模式</small><div class="segmented mode-tabs" role="group" aria-label="控制模式">${modes.map((title) => button(title, 'set-mode', '', `data-mode="${title}" aria-pressed="${mode === title}"`)).join('')}</div></div>
      <div class="control-face"><div class="control-pad" role="group" aria-label="模拟方向指令">
        ${button('<i aria-hidden="true">↑</i><span>前进</span>', 'forward', 'direction hold-drive', 'aria-describedby="drive-help"')}${button('<i aria-hidden="true">←</i><span>左转</span>', 'left', 'direction hold-drive', 'aria-describedby="drive-help"')}
        ${button('<i aria-hidden="true"></i><span>停止</span>', 'stop', 'stop-key')}${button('<i aria-hidden="true">→</i><span>右转</span>', 'right', 'direction hold-drive', 'aria-describedby="drive-help"')}${button('<i aria-hidden="true">↓</i><span>后退</span>', 'backward', 'direction hold-drive', 'aria-describedby="drive-help"')}
      </div></div>
      <div class="key-hint" id="drive-help"><span><b>长按方向键，松手即停</b></span><span>模拟速度 <b>${driveSpeed} m/s · ${turnSpeed}°/s</b></span></div>
      <div id="command-receipt" class="command-receipt" aria-live="polite"></div>
      <p class="note control-shortcut">长按 <kbd>↑</kbd> <kbd>↓</kbd> 移动 <span>·</span> <kbd>←</kbd> <kbd>→</kbd> 长按转向 <span>·</span> <kbd>Esc</kbd> 停止</p>
    </section>
    <section class="glass panel navigation-panel"><div class="panel-head"><h2>定位导航</h2>${tag(mapImage ? '导入地图' : '导航示意', 'source')}</div>
    <div class="position-readout"><div><small>所在位置</small><strong>仙人溪 1 号隧道 · 右洞</strong></div>
    <div><small>模拟里程</small><strong class="mono" id="location-meter"></strong></div>
    <div><small>模拟航向</small><strong class="mono" id="location-heading"></strong></div></div>
    ${mapImage ? `<img class="depth-map" alt="导入的 SLAM 地图" src="${esc(mapImage)}">` : '<canvas class="map-canvas" id="map" role="img" aria-label="仙人溪一号隧道示意图，标出机器人位置、巡检轨迹和样例裂缝点"></canvas>'}
    <div class="mode-row"><small>${mapImage ? '地图文件预览' : '右洞里程参考 · 0–175 m'}</small><div class="actions">${button('导入 SLAM 地图', 'map-file', 'quiet')}${mapImage ? button('返回示意', 'reset-map', 'quiet') : button('打开三维场景 ↗', 'v4', 'text-button')}</div></div></section>
    ${jointPanel()}</div>`;
}

function jointPanel() {
  const joints = [
    ['左髋', 4.2],
    ['左膝', 18.6],
    ['右髋', -3.9],
    ['右膝', 18.1],
  ];
  return `<section class="glass panel joint-panel">${panelTitle('关节状态', 'speed', '<small>模拟反馈 · 以 0° 为中线</small>')}
 <div class="joint-grid">${joints.map(([key, a]) => `<div><div class="spread">${key}<b>${a > 0 ? '+' : ''}${a}°</b><small class="good">正常</small></div><div class="joint-scale"><i style="width:${Math.abs(a) * 2}%;left:${50 + Math.min(a * 2, 0)}%"></i></div></div>`).join('')}</div></section>`;
}

function updatePositionReadout() {
  $('location-heading').textContent = (Math.round(heading * 10) % 360) / 10 + '°';
  const meter = $('location-meter');
  if (meter) meter.textContent = position.toFixed(1) + ' m';
}

function updateControl() {
  const receipt = $('command-receipt');
  if (!receipt) return;
  updatePositionReadout();

  const statuses = { idle: '待命', active: '运行中', ok: '已执行', stop: '已停止', blocked: '未执行' };
  const tone = { active: 'source', ok: 'good', stop: 'warn', blocked: 'warn' }[command.tone];
  receipt.innerHTML = `<div class="spread"><small>指令回执</small>${tag(statuses[command.tone], tone)}</div><strong>${esc(command.text)}</strong><small>${esc(command.detail)}</small>`;
  document
    .querySelectorAll('.control-pad .direction')
    .forEach((key) => key.setAttribute('aria-disabled', Boolean(motionLock())));
  document
    .querySelectorAll('.mode-tabs button')
    .forEach((key) => key.setAttribute('aria-pressed', key.dataset.mode === mode));
}
function setMode(next) {
  if (!modes.includes(next) || next === mode) return;
  endDrive('控制模式切换');
  if (!save((state) => log(state, '模拟模式切换 · ' + next))) return;
  mode = next;
  expandTone($('command-receipt'));
  command = {
    text: '已切换至' + mode + '模式',
    detail: mode === '站立' ? '方向指令已锁定' : stamp(),
    tone: 'idle',
  };
  updateControl();
}

function motionLock() {
  if (mode === '站立') return '站立模式已锁定方向指令';
  return state.online ? '' : '模拟链路离线';
}

function startDrive(action, button, input) {
  if (heldDrive || page !== 'motion' || $('content').inert || document.hidden) return false;
  const lock = motionLock();
  if (lock) {
    command = { text: controls[action], detail: lock, tone: 'blocked' };
    updateControl();
    return false;
  }
  const drive = {
    action,
    button,
    ...input,
    origin: position,
    angle: 0,
    turning: action === 'left' || action === 'right',
    lastFrame: null,
    frame: null,
  };
  heldDrive = drive;
  button.classList.add('is-held');
  drive.timer = setTimeout(() => engageDrive(drive), driveHoldMs);
  return true;
}

function engageDrive(drive) {
  if (heldDrive !== drive) return;
  if (!save((next) => log(next, '模拟指令 · 长按' + controls[drive.action]))) {
    endDrive('指令记录未保存');
    return;
  }
  command = { text: controls[drive.action] + '中', detail: '松手或按停止结束移动', tone: 'active' };
  drive.button.querySelector('span').textContent = command.text;
  drive.lastFrame = performance.now();
  updateControl();
  drive.frame = requestAnimationFrame((now) => advanceDrive(drive, now));
}

function advanceDrive(drive, now) {
  if (heldDrive !== drive) return;
  const lock = motionLock();
  if (lock) {
    endDrive(lock);
    return;
  }
  const elapsed = now - drive.lastFrame;
  if (elapsed >= 30) {
    // Cap elapsed time so a stalled frame cannot make the robot jump.
    const seconds = Math.min(elapsed, 70) / 1000;
    const direction = driveDirections[drive.action];
    drive.lastFrame = now;
    if (drive.turning) {
      const step = turnSpeed * seconds;
      drive.angle += step;
      heading = (heading + direction * step + 360) % 360;
    } else {
      position = Math.min(175, Math.max(0, position + direction * driveSpeed * seconds));
      manualPosition = true;
    }
    updatePositionReadout();
    map();
    if (!drive.turning && (position === 0 || position === 175)) {
      endDrive('已到达模拟路线边界');
      return;
    }
  }
  drive.frame = requestAnimationFrame((nextFrame) => advanceDrive(drive, nextFrame));
}

function endDrive(reason = '已松开控制键') {
  const drive = heldDrive;
  if (!drive) return;
  heldDrive = null;
  clearTimeout(drive.timer);
  cancelAnimationFrame(drive.frame);
  drive.button.classList.remove('is-held');
  drive.button.querySelector('span').textContent = controls[drive.action];
  if (drive.pointerId !== undefined && drive.button.hasPointerCapture(drive.pointerId)) {
    drive.button.releasePointerCapture(drive.pointerId);
  }
  if (drive.lastFrame !== null) {
    const amount = drive.turning
      ? drive.angle.toFixed(1) + '°'
      : Math.abs(position - drive.origin).toFixed(2) + ' m';
    command = { text: '本次' + controls[drive.action] + ' ' + amount, detail: reason, tone: 'stop' };
    updateControl();
  }
}

function stopMotion() {
  endDrive('已触发停止');
  save((next) => log(next, '模拟指令 · 停止'));
  command = { text: '停止', detail: stamp(), tone: 'stop' };
  updateControl();
  expandTone(document.querySelector('.stop-key'));
}

function map() {
  drawCanvas($('map'), (c, w, h) => {
    const X = (m) => 24 + (m * (w - 48)) / 175;
    const y = h * 0.46;
    c.strokeStyle = '#8fbedb18';
    c.lineWidth = 1;
    for (let x = 16; x < w; x += 22) {
      c.beginPath();
      c.moveTo(x, 0);
      c.lineTo(x, h);
      c.stroke();
    }
    for (let i = 16; i < h; i += 22) {
      c.beginPath();
      c.moveTo(0, i);
      c.lineTo(w, i);
      c.stroke();
    }
    [y - 38, y + 38].forEach((top) => {
      c.fillStyle = '#293942';
      c.fillRect(X(0), top - 10, X(175) - X(0), 20);
      c.setLineDash([4, 5]);
      c.strokeStyle = '#87a8b980';
      c.beginPath();
      c.moveTo(X(0), top);
      c.lineTo(X(175), top);
      c.stroke();
      c.setLineDash([]);
    });
    const lane = y + 38;
    c.lineCap = 'round';
    c.strokeStyle = '#6ac6ee';
    c.lineWidth = 4;
    c.beginPath();
    c.moveTo(X(0), lane);
    c.lineTo(X(position), lane);
    c.stroke();
    const x = X(position),
      a = (heading * Math.PI) / 180;
    c.save();
    c.translate(x, lane);
    c.rotate(a);
    c.fillStyle = '#6cc7ed29';
    c.beginPath();
    c.arc(0, 0, 20, 0, 2 * Math.PI);
    c.fill();
    c.fillStyle = '#398ab8';
    c.lineWidth = 2;
    c.strokeStyle = 'white';
    c.beginPath();
    c.moveTo(13, 0);
    c.lineTo(-9, -9);
    c.lineTo(-5, 0);
    c.lineTo(-9, 9);
    c.closePath();
    c.fill();
    c.stroke();
    c.restore();
    c.fillStyle = '#e8ba71';
    c.beginPath();
    c.arc(X(112), lane - 25, 4.5, 0, 2 * Math.PI);
    c.fill();
    c.font = '600 13px "Microsoft YaHei"';
    c.fillText('112 m · 裂缝样例', Math.min(X(112) + 9, w - 106), lane - 23);
    c.fillStyle = '#a7bbc7';
    c.fillText('左洞', 24, y - 58);
    c.fillText('右洞', 24, lane - 19);
    c.fillStyle = '#99d6f1';
    c.textAlign = 'center';
    c.fillText('机器人 ' + position.toFixed(1) + ' m', Math.max(59, Math.min(w - 59, x)), lane + 55);
    c.font = '11px Consolas';
    c.textAlign = 'center';
    [0, 50, 100, 150, 175].forEach((n) => c.fillText(n + ' m', X(n), lane + 32));
  });
}
