'use strict';

function monitor() {
  return `<div class="watch"><div class="stack">${feedPanel(true)}${sensorPanel()}</div><div class="stack">${attitude()}${environment()}${communication()}</div></div>`;
}

function chart(index = -1) {
  const el = $('imu');
  if (!el) return;
  const n = index < 0 ? 11 : index;
  $('frame-readout').textContent = index < 0 ? 'IMU · 最近 12 帧' : 'IMU · 第 ' + (n + 1) + ' 帧';
  const deg = (x) => (x > 0 ? '+' : '') + x.toFixed(1) + '°';
  $('pitch').textContent = deg(pitch[n]);
  $('roll').textContent = deg(roll[n]);
  drawCanvas(el, (c, w, h) => {
    const X = (i) => 30 + (i * (w - 43)) / 11,
      Y = (v) => 10 + ((3 - v) * (h - 34)) / 5;
    c.font = '11px Arial';
    c.fillStyle = '#a9bec9';
    for (let i = 3; i >= -2; i--) {
      c.fillText(i + '°', 3, Y(i) + 4);
      c.lineWidth = 1;
      c.strokeStyle = i ? '#9aaeb629' : '#9abac665';
      c.setLineDash(i ? [3, 4] : []);
      c.beginPath();
      c.moveTo(29, Y(i));
      c.lineTo(w - 7, Y(i));
      c.stroke();
    }
    c.setLineDash([]);
    c.textAlign = 'center';
    for (let i of [0, 2, 5, 8, 11]) c.fillText(String(i + 1).padStart(2, '0'), X(i), h - 4);
    if (index >= 0) {
      c.fillRect(X(index), 7, 1, h - 30);
    }
    for (const [s, color] of [
      [pitch, '#77c8fa'],
      [roll, '#76dacc'],
    ]) {
      const g = c.createLinearGradient(0, 0, 0, h);
      g.addColorStop(0, color + '46');
      g.addColorStop(1, color + '00');
      c.beginPath();
      c.moveTo(X(0), Y(s[0]));
      s.slice(1).forEach((v, i) => {
        const x = (X(i) + X(i + 1)) / 2;
        c.bezierCurveTo(x, Y(s[i]), x, Y(v), X(i + 1), Y(v));
      });
      c.strokeStyle = color;
      c.lineWidth = 2.2;
      c.stroke();
      c.lineTo(X(11), Y(-2));
      c.lineTo(X(0), Y(-2));
      c.closePath();
      c.fillStyle = g;
      c.fill();
      c.fillStyle = color;
      c.beginPath();
      c.arc(X(n), Y(s[n]), 4.4, 0, Math.PI * 2);
      c.fill();
      c.strokeStyle = 'white';
      c.stroke();
    }
  });
  el.onpointermove = (e) =>
    chart(Math.min(11, Math.max(0, Math.round(((e.offsetX - 30) * 11) / (el.clientWidth - 43)))));
  el.onpointerleave = el.onblur = () => chart();
  el.onkeydown = (e) => {
    if (['ArrowLeft', 'ArrowRight'].includes(e.key)) {
      e.preventDefault();
      chart(Math.min(11, Math.max(0, n + (e.key === 'ArrowLeft' ? -1 : 1))));
    }
  };
}

function communication() {
  if (liveMode) return openState('通信监测', '<dl class="fields" id="pi-summary"></dl>');
  const waiting = state.shots.filter((x) => x.queue).length;
  return `<section class="glass panel"><div class="panel-head"><h2>通信监测</h2>${tag('模拟', 'source')}</div><dl class="fields">
    ${field('网络延迟', value(state.online ? '24' : '—', state.online ? 'ms' : ''))}
    ${field('心跳', state.online ? '正常 <small>1 Hz</small>' : '离线')}
    ${field('待补传', value(waiting, '张截图'))}
    ${field('上传状态', state.online ? '等待服务接入' : '离线暂存')}</dl>
    <p class="note">最近模拟心跳 · <time id="heartbeat">${new Date(lastHeartbeat).toLocaleTimeString('zh-CN', { hour12: false })}</time></p></section>`;
}

function sensorSources() {
  if (liveMode)
    return [
      ...Object.entries(piChannels).map(([key, label]) => [
        label,
        `<span id="status-${key}">等待采样</span>`,
      ]),
      ['深度相机', '待接入'],
      ['气体监测', '树莓派'],
      ['IMU', '模拟遥测'],
      ['关节反馈', '模拟遥测'],
    ];
  return [
    [
      'RGB 相机',
      { replay: 'V4 回放', file: '本地视频', camera: '本机相机', empty: '待接入' }[source.rgb.kind],
    ],
    ['深度相机', source.depth.kind === 'file' ? '本地视频' : '待接入'],
    ['IMU', '模拟遥测'],
    ['关节反馈', '模拟遥测'],
    ['气体监测', 'V4 CO 样例'],
    ['烟雾传感器', '待接入'],
    ['温度传感器', 'V4 样例 · ' + data.environment[0][1] + ' °C'],
  ];
}
function sensorPanel() {
  return openState(
    '传感器状态',
    '<dl class="fields">' +
      sensorSources()
        .map(([k, v]) =>
          field(
            k,
            '<span class="sensor-state ' + (v === '待接入' ? 'unwired' : '') + '">' + v + '</span>',
          ),
        )
        .join('') +
      '</dl>',
  );
}

function attitude() {
  return `<section class="glass panel imu">${panelTitle('姿态监测', 'wave', '<small id="frame-readout">IMU · 最近 12 帧</small>')}
 <div class="legend"><span>俯仰角<b id="pitch">+1.8°</b></span><span>横滚角<b id="roll">−0.7°</b></span></div>
 <canvas id="imu" class="mini-chart" role="img" aria-label="12 帧模拟姿态数据，蓝色俯仰角，青色横滚角。按左右键查看各帧。" tabindex="0"></canvas></section>`;
}
