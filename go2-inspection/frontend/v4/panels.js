'use strict';

function closeAside() {
  $('app').classList.remove('sLeft', 'sRight');
  $('app').classList.remove('seeLeft', 'seeRight');
  $('veil').hidden = true;
}
$('veil').onclick = closeAside;
for (let [id, cn] of [
  ['mobileL', 'seeLeft'],
  ['mobileR', 'seeRight'],
])
  $(id).onclick = () => {
    closeAside();
    $('app').classList.add(cn);
    $('veil').hidden = false;
  };
function layer(open) {
  $('layerMenu').hidden = !open;
  $('layerBtn').setAttribute('aria-expanded', String(open));
}
$('layerBtn').onclick = () => layer($('layerMenu').hidden);
document.addEventListener('click', (e) => {
  if (!e.target.closest('#layerBtn')) layer(false);
});
$('immersive').onclick = () => {
  if (busy) return;
  anim++;
  pure = !pure;
  $('app').classList.toggle('pure', pure);
  $('immersive').innerHTML = icon(pure ? 'wide' : 'plain') + (pure ? '指挥视图' : '纯地图');
  $('immersive').setAttribute('aria-label', pure ? '展开面板' : '收起面板');
  view = home();
  size();
};
let robotM = 126,
  follow = false,
  tabCase = false,
  focused = false,
  facility = 0,
  prior = 0,
  sourceType = 'demo',
  mediaURL = '',
  webStream = null,
  trackingCam = null,
  freezeAt = 0,
  hasOrder = false;
const layers = { robot: true, route: true, fault: true, env: false, device: false, past: false };
const layerLabel = {
  robot: '机器人位置',
  route: '巡检轨迹',
  fault: '病害标记',
  env: '环境监测点',
  device: '机电设备',
  past: '历史事件',
};
const media = $('camera');
const savedVideo = media.getAttribute('src'),
  savedCover = media.getAttribute('poster');
const digital = [
  ['light', '照明灯组', '24 / 24', 76],
  ['cam', '监控设备', '4 / 4', 34],
  ['power', '配电柜', '2 / 2', 146],
  ['exitWay', '疏散指示灯', '6 / 6', 16],
];
const environment = [
  [
    'temp',
    '温度',
    '23.6',
    '°C',
    '#56dddf',
    [35, 40, 24, 20, 28, 25, 27, 17, 26, 32, 38, 35, 25, 29, 27],
  ],
  ['water', '湿度', '61', '%', '#57aaff', [25, 24, 33, 29, 34, 27, 18, 13, 10, 17, 26, 21, 19, 25, 20]],
  ['wave', 'CO', '2.1', 'ppm', '#8e9aff', [35, 35, 25, 33, 33, 19, 26, 25, 31, 32, 21, 24, 33, 31, 30]],
  ['light', '照度', '86', 'lx', '#fbbc6c', [21, 25, 12, 20, 13, 25, 33, 26, 14, 29, 15, 20, 27, 20, 25]],
];
function sensorRows(prefix = 'grad') {
  return environment
    .map(([id, name, val, u, col, series], i) => {
      let path = series.map((z, j) => (j ? 'L' : 'M') + j * 7 + ' ' + z).join('');
      return (
        '<div class="sensor">' +
        icon(id) +
        '<span>' +
        name +
        '</span><b>' +
        val +
        ' <small>' +
        u +
        '</small></b><svg class="spark" viewBox="0 0 98 46" preserveAspectRatio="none"><defs><linearGradient id="' +
        prefix +
        i +
        '" x2="0" y2="1"><stop stop-color="' +
        col +
        '" stop-opacity=".33"/><stop offset="1" stop-color="' +
        col +
        '" stop-opacity="0"/></linearGradient></defs><path d="' +
        path +
        ' L98 46H0Z" fill="url(#' +
        prefix +
        i +
        ')"/><path d="' +
        path +
        '" fill="none" stroke="' +
        col +
        '" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg></div>'
      );
    })
    .join('');
}
$('sensors').innerHTML = sensorRows();
$('electric').innerHTML = digital
  .map(
    ([id, name, n], i) =>
      '<button class="equip" data-device="' +
      i +
      '">' +
      icon(id) +
      '<span>' +
      name +
      '</span><small>' +
      n +
      '</small><em>在线</em></button>',
  )
  .join('');
const radarLabels = ['结构', '环境', '设备', '空间', '历史', '关联'],
  weight = [0.79, 0.31, 0.26, 0.59, 0.45, 0.47];
function radar() {
  let center = [86, 76],
    point = (i, k) => [86 + Math.sin((i * pi) / 3) * k, 76 - Math.cos((i * pi) / 3) * k],
    points = (scale) =>
      radarLabels.map((_, i) => point(i, scale * (scale === 51 ? weight[i] : 1)).join(',')).join(' ');
  return (
    '<svg viewBox="0 0 172 152">' +
    [13, 26, 39, 52]
      .map(
        (s) => '<polygon points="' + points(s) + '" fill="none" stroke="#547fa8b3" stroke-width="1"/>',
      )
      .join('') +
    radarLabels
      .map((v, j) => {
        let [x, y] = point(j, 66);
        return (
          '<path stroke="#547fa878" d="M86 76L' +
          point(j, 52).join(' ') +
          '"/><text x="' +
          x +
          '" y="' +
          (y + 4) +
          '" text-anchor="middle">' +
          v +
          '</text>'
        );
      })
      .join('') +
    '<polygon points="' +
    points(51) +
    '" stroke="#53ebd6" stroke-width="2" fill="#51dcca44"/>' +
    weight
      .map(
        (k, i) =>
          '<circle cx="' +
          point(i, 51 * k)[0] +
          '" cy="' +
          point(i, 51 * k)[1] +
          '" r="2.5" fill="#94ffee"/>',
      )
      .join('') +
    '</svg>'
  );
}
$('radar').innerHTML = radar();
function switchRight(show, notice = false) {
  tabCase = show;
  $('caseTab').setAttribute('aria-pressed', show);
  $('overviewTab').setAttribute('aria-pressed', !show);
  $('operations').hidden = show;
  $('incidentMode').hidden = !show;
  if (notice) note('回放到达右洞 112 m · 已切换至事件分析', 2700);
}
$('caseTab').onclick = () => switchRight(true);
$('overviewTab').onclick = () => switchRight(false);
function paintScene() {
  let e = events[0],
    closed = e.stage === 3;
  $('unread').hidden = closed;
  $('latestState').innerHTML = tag(e);
  $('findings').innerHTML =
    mCount(2, '发现记录') +
    mCount(+!closed, '待处置', 'attn') +
    mCount(1 + Number(closed), '已闭环', 'good');
  $('myTrail').innerHTML = [
    [e.time, '疑似衬砌裂缝', '右洞 · 112 m', cls(e), 0],
    [events[5].time, '历史水迹复查', '左洞 · 53 m', 'normal', 5],
    [shortTime(demoStart - 145 * 60000), '日常巡检任务', 'TRON1 · 01', 'good', -1],
  ]
    .map(
      ([t, n, p, c, i]) =>
        '<button class="trailRow ' +
        c +
        '" data-row="' +
        i +
        '"><span>' +
        t +
        '</span><i></i><span><b>' +
        n +
        '</b><small>' +
        p +
        '</small></span></button>',
    )
    .join('');
  $('riskName').textContent = closed ? '已归档' : '待核实';
  $('riskAdvice').textContent = closed
    ? '已模拟复核通过，可查看事件记录。'
    : '建议复拍侧墙，核对接缝与历史影像。';
  $('m112').style.setProperty('--tone', closed ? '#78e7d6' : '#ff8279');
  $('processBox').innerHTML =
    '<div class="steps">' +
    states
      .map(
        (s, i) =>
          '<span class="' +
          (i < e.stage || closed ? 'past' : i === e.stage ? 'now' : '') +
          '"><i></i>' +
          s +
          '</span>',
      )
      .join('') +
    '</div><p class="eventNote">' +
    [
      '等待人工核对识别结果。',
      '模拟工单已生成，等待现场反馈。',
      '现场反馈已提交，等待人工复核。',
      '本次事件已完成模拟闭环。',
    ][e.stage] +
    '</p><div class="lineActions"><button id="assist">' +
    icon('nodes') +
    '协同记录</button><button id="ticket">' +
    (closed ? '查看工单' : e.stage ? '处置工单' : '受理派单') +
    '</button></div>';
  $('assist').onclick = () =>
    modal(
      '智能体协同 · 模拟记录',
      '<p><b>视觉检测</b>标记右洞距入口 112 m 的线状暗纹，保留原始帧和点位。</p><p><b>风险研判</b>缺少标定尺寸、连续帧与历史同点位影像，建议由现场人员核实。</p><p><b>工单协同</b>' +
        [
          '已拟定复拍任务，等待人工受理。',
          '已建立演示工单，等待复拍反馈。',
          '等待人工复核。',
          '已归档模拟处置记录。',
        ][events[0].stage] +
        '</p><div class="actions"><button class="primary" data-op="ticket">查看处置</button></div>',
    );
  $('ticket').onclick = ticketView;
}
function ticketView() {
  let e = events[0],
    s = e.stage;
  modal(
    s ? '模拟工单 · XL-001' : '受理派单 · 演示',
    '<div class="caption">' +
      icon('file') +
      '侧墙疑似裂缝复查' +
      tag(e) +
      '</div><p>仙人溪 1 号隧道 · 右洞 112 m<br>执行班组　隧道养护一组<br>任务内容　复拍侧墙，检查线状暗纹与接缝的关系，附现场复核记录。</p><div class="memo"><small>处置记录</small><p>' +
      [e.time + '　机器人上报异常', ...e.logs].join('<br>') +
      '</p></div><p class="demoNote">演示流程只更新本页，不发送真实工单或控制设备。</p><div class="actions"><button class="secondary" data-op="done">关闭</button>' +
      (s < 3
        ? '<button class="primary" data-op="advance">' +
          ['模拟受理并派单', '模拟提交复核', '模拟复核通过'][s] +
          '</button>'
        : '') +
      '</div>',
  );
}
function advanceTicket() {
  let e = events[0];
  if (e.stage >= 3) return;
  e.stage++;
  e.logs.push(
    '演示 · ' +
      shortTime(Date.now()) +
      '　' +
      ['', '已受理并建立复查工单', '现场记录已提交复核', '复核通过，工单归档'][e.stage],
  );
  selectedEvent = null;
  repaint();
  if (in3) draw3();
  ticketView();
}
$('inspectRisk').onclick = () =>
  modal(
    '风险研判依据',
    '<div class="memo"><small>演示结论</small><p>模型标出的线状特征需要人工核验。91.6% 仅表示模拟识别置信度，无法据此评定危险程度。</p></div><p>雷达图展示结构、环境、设备、空间、历史与事件关联六个观察维度。图形为演示样例，未使用实测评分。</p><p>当前缺少同位置历史影像、裂缝尺寸和复拍记录。建议核实原始图片及现场情况。</p><div class="actions"><button data-op="done" class="primary">返回分析</button></div>',
  );
$('openLog').onclick = () => details(0);
$('latest').onclick = () => chooseFault(false);
$('myTrail').onclick = (ev) => {
  let b = ev.target.closest('[data-row]');
  if (!b) return;
  if (+b.dataset.row === 0) chooseFault(false);
  else if (+b.dataset.row === 5) historySite();
  else normalBot();
};
$('allMine').onclick = () =>
  modal(
    '本隧道巡检记录',
    events
      .filter((e) => !e.loc)
      .map(
        (e) =>
          '<button class="record ' +
          cls(e) +
          '" data-record="' +
          e.id +
          '">' +
          icon(e.symbol) +
          '<span>' +
          e.name +
          '<small>' +
          e.at +
          '</small></span>' +
          tag(e) +
          '<small>' +
          e.time +
          '</small></button>',
      )
      .join(''),
  );
function chooseFault(close = true) {
  if (busy) return;
  closeAside();
  media.pause();
  follow = false;
  sceneTarget = 'fault';
  layers.fault = true;
  syncLayers();
  syncPin();
  switchRight(true);
  if (close) locate3();
  else {
    cutaway = true;
    tuneCam(0);
    if (narrow) openWing('sRight');
  }
}
function normalBot() {
  if (busy) return;
  closeAside();
  sceneTarget = 'robot';
  layers.robot = true;
  syncLayers();
  syncPin();
  locate3();
  follow = true;
  paintVideo();
}
$('watchBot').onclick = () => {
  if (!follow) return normalBot();
  follow = false;
  cutaway = true;
  tuneCam(0);
  paintVideo();
};
$('caseZoom').onclick = $('goFault').onclick = () => chooseFault(true);
function historySite() {
  closeAside();
  layers.past = true;
  syncLayers();
  cutaway = true;
  tuneCam(0);
  details(5);
}
$('archiveMark').onclick = $('m53').onclick = historySite;
$('m112').onclick = () => chooseFault(true);
$('mBot').onclick = $('botMark').onclick = normalBot;
$('envMark').onclick = () =>
  modal(
    '环境监测点 · 右洞 46 m',
    '<p>监测点 HJ-01 · 模拟采样</p><div class="sampleTable">' +
      sensorRows('point') +
      '</div><p>曲线为趋势样例，未接入已标定的传感器。</p>',
  );
$('electric').onclick = (ev) => {
  let b = ev.target.closest('[data-device]');
  if (!b) return;
  closeAside();
  facility = +b.dataset.device;
  layers.device = true;
  syncLayers();
  cutaway = true;
  tuneCam(0);
  note('已定位 ' + digital[facility][1] + ' · 右洞 ' + digital[facility][3] + ' m');
};
$('facilityMark').onclick = () => {
  let [, n, num, m] = digital[facility];
  modal(
    '设备定位',
    '<div class="caption">' +
      icon('power') +
      n +
      '</div><p>示例点位　右洞 ' +
      m +
      ' m<br>在线数量　' +
      num +
      '<br>数据来源　模拟设备台账</p><div class="actions"><button data-op="done" class="primary">返回场景</button></div>',
  );
};
function syncLayers() {
  $('layer3').innerHTML = Object.entries(layers)
    .map(
      ([k, v]) =>
        '<label><input type="checkbox" data-ly="' +
        k +
        '" ' +
        (v ? 'checked' : '') +
        '>' +
        layerLabel[k] +
        '</label>',
    )
    .join('');
  $('facilityLabel').textContent = digital[facility][1] + ' · ' + digital[facility][3] + ' m';
}
function popLayer(open) {
  $('layer3').hidden = !open;
  $('showLayers').setAttribute('aria-expanded', String(open));
}
$('showLayers').onclick = () => popLayer($('layer3').hidden);
document.addEventListener('click', (e) => {
  if (!e.target.closest('#sceneTools')) popLayer(false);
});
$('layer3').onchange = (ev) => {
  let k = ev.target.dataset.ly;
  if (!k) return;
  layers[k] = ev.target.checked;
  if (cam !== 0 || !cutaway || openedBands < 136) {
    cutaway = true;
    tuneCam(0);
  } else draw3();
};
function cleanMode(v) {
  focused = v;
  $('app').classList.toggle('clean', v);
  $('focusView').innerHTML = icon(v ? 'plain' : 'wide') + (v ? '指挥视图' : '纯场景');
  if (in3) draw3();
}
$('focusView').onclick = () => {
  popLayer(false);
  cleanMode(!focused);
};
$('showSense').onclick = () => openWing('sLeft');
$('showOps').onclick = () => openWing('sRight');
Q('.dismissWing').forEach((b) => (b.onclick = closeAside));
function openWing(c) {
  closeAside();
  $('app').classList.add(c);
  $('veil').hidden = false;
}
function atEntry(jump, what) {
  popLayer(false);
  focused = false;
  $('app').classList.remove('clean');
  $('focusView').innerHTML = icon('wide') + '纯场景';
  follow = false;
  sceneTarget = what;
  if (jump) layers[what] = true;
  switchRight((jump && what === 'fault') || selectedEvent === 0);
  syncLayers();
  paintScene();
  paintVideo();
}
function atExit() {
  media.pause();
  for (let id of ['lab', 'videoPanel', 'refs', 'detail']) if ($(id).open) $(id).close();
  popLayer(false);
  closeAside();
  follow = false;
  focused = false;
  $('app').classList.remove('clean');
  if (sourceType === 'camera') restoreVideo();
}
function resetAll() {
  restoreVideo();
  facility = 0;
  $('aiToggle').setAttribute('aria-pressed', true);
  Object.assign(layers, {
    robot: true,
    route: true,
    fault: true,
    env: false,
    device: false,
    past: false,
  });
  syncLayers();
  switchRight(false);
  cleanMode(false);
}
let positionLive = false,
  shownUntil = false,
  frameAt = -999,
  trackingTick = 0,
  still = null,
  prevPaint = -999;
function paintVideo() {
  let sim = sourceType === 'demo',
    running = !media.paused && !media.ended,
    stamp = robotM.toFixed(0);
  $('watchBot').innerHTML = icon('focus') + (follow ? '退出跟随' : '跟随');
  $('videoSwitch').textContent = sim ? '模拟回放' : sourceType === 'file' ? '本地视频' : '本机相机';
  $('videoSwitch').title = '切换视频源';
  $('feedTag').textContent = sim
    ? '右洞 · ' + stamp + ' m'
    : sourceType === 'file'
      ? '本地视频'
      : '本机相机';
  $('videoSpec').textContent =
    (media.videoWidth || 640) + ' × ' + (media.videoHeight || 360) + (sim && running ? ' · 2×' : '');
  $('runVideo').innerHTML =
    icon(running ? 'pause' : 'play') + (running ? '暂停' : sim ? '回放' : '播放');
  $('aiToggle').disabled = !sim;
  $('detectBox').hidden =
    !sim ||
    !positionLive ||
    robotM < 111 ||
    robotM > 113.3 ||
    $('aiToggle').getAttribute('aria-pressed') !== 'true';
  $('unitAt').textContent = stamp + ' m';
  $('unitFill').style.width = (100 * robotM) / 175 + '%';
  $('unitPct').textContent = Math.round((100 * robotM) / 175) + '%';
  $('unitState').textContent = sim ? (running ? '回放中 · 右洞' : '巡检中 · 右洞') : '位置为模拟值';
  $('mBot').style.left = $('axisDone').style.width = (100 * robotM) / 175 + '%';
  $('mBot').parentNode.classList.toggle(
    'near',
    (Math.abs(robotM - 112) * $('mBot').parentNode.clientWidth) / 175 < 30,
  );
  $('mBot').title = '机器人 · 右洞 ' + stamp + ' m';
  $('botCall').innerHTML = icon('bot') + 'TRON1 · ' + stamp + ' m';
}
function shiftUnit(m) {
  let part = meshes?.find((p) => p.id.startsWith('Patrol'));
  if (!part) return;
  if (!part.orig) part.orig = part.f.slice();
  if (part.current === m) return;
  for (let i = 0; i < part.f.length; i += 6) part.f[i] = part.orig[i] + (m - 126);
  part.current = m;
  if (gl) {
    gl.bindBuffer(gl.ARRAY_BUFFER, part.vbo);
    gl.bufferSubData(gl.ARRAY_BUFFER, 0, part.f);
  }
}
function syncTime() {
  if (sourceType !== 'demo' || !positionLive) return;
  robotM = 102 + 24 * clamp(media.currentTime / (media.duration || 20), 0, 1);
  if (!shownUntil && robotM >= 112) {
    shownUntil = true;
    if (events[0].stage !== 3) {
      switchRight(true, true);
      layers.fault = true;
      syncLayers();
      if (cam === 0 && !focused && (detached || cutX() < 24.5)) animateCut(136);
      if (narrow && !$('app').classList.contains('sLeft') && !$('videoPanel').open && !$('lab').open)
        openWing('sRight');
    }
  }
  paintVideo();
  if (!in3 || busy) return;
  if (follow && cam === 2) {
    playPos = (robotM - 3.4) / 1.8;
    $('travel').textContent = Math.round(playPos) + '%';
    $('progress').value = playPos;
  }
  let now = performance.now();
  if (now - frameAt > (gl ? 65 : 155) || media.paused || media.ended) {
    draw3();
    frameAt = now;
  }
}
function tickCamera(t) {
  trackingTick = 0;
  if (media.paused || media.ended || !in3 || sourceType !== 'demo') return;
  if (t - prevPaint > 58) {
    prevPaint = t;
    syncTime();
  }
  trackingTick = requestAnimationFrame(tickCamera);
}
media.addEventListener('playing', () => {
  paintVideo();
  if (!trackingTick) trackingTick = requestAnimationFrame(tickCamera);
});
media.addEventListener('pause', () => {
  syncTime();
  paintVideo();
});
media.addEventListener('ended', () => {
  syncTime();
  paintVideo();
});
media.addEventListener('loadedmetadata', paintVideo);
$('runVideo').onclick = async () => {
  if (!media.paused && !media.ended) {
    media.pause();
    return;
  }
  if (sourceType === 'demo') {
    if (media.ended || !positionLive) {
      shownUntil = false;
      media.currentTime = 0;
      positionLive = true;
    }
    if (!shownUntil && events[0].stage < 3) switchRight(false);
  }
  try {
    await media.play();
    paintVideo();
  } catch {
    note('暂时无法播放，请使用支持 MP4 的浏览器或切换至本地视频。');
  }
};
$('aiToggle').onclick = () => {
  let enabled = $('aiToggle').getAttribute('aria-pressed') !== 'true';
  $('aiToggle').setAttribute('aria-pressed', enabled);
  paintVideo();
  note(enabled ? '示例识别框将在回放经过 112 m 时显示' : '已隐藏示例识别框');
};
function videoDock(big) {
  let wasPlaying = !media.paused;
  let target = big ? $('cinema') : document.querySelector('.lens');
  for (let el of [$('monitor'), $('mediaTools')]) {
    if (target.moveBefore) target.moveBefore(el, null);
    else target.append(el);
  }
  if (big) $('videoPanel').showModal();
  if (wasPlaying && in3 && !busy && media.paused) media.play().catch(() => paintVideo());
}
$('maxVid').onclick = () => videoDock(true);
$('videoPanel').onclose = () => videoDock(false);
$('closeVideo').onclick = () => $('videoPanel').close();
function releaseSource() {
  media.pause();
  media.srcObject = null;
  if (webStream) webStream.getTracks().forEach((t) => t.stop());
  webStream = null;
  if (mediaURL) URL.revokeObjectURL(mediaURL);
  mediaURL = '';
  media.removeAttribute('src');
  media.removeAttribute('poster');
  robotM = 126;
  positionLive = false;
  follow = false;
}
function restoreVideo() {
  releaseSource();
  sourceType = 'demo';
  media.poster = savedCover;
  media.setAttribute('src', savedVideo);
  media.load();
  shownUntil = false;
  paintVideo();
  if (in3 && !busy) draw3();
}
$('videoSwitch').onclick = () =>
  modal(
    '选择视频源',
    '<p>内置回放模拟右洞 102 至 126 米的巡检。播放到 112 米时展示样例事件。真实画面可以从本地视频或本机可用的摄像头读取。</p><p>画面只在浏览器内处理。外部视频不会触发模拟识别框，也不会更改三维位置和设备数据的模拟属性。此版未接入 ROS。</p><div class="actions"><button class="secondary" data-op="demoCam">模拟回放</button><button class="secondary" data-op="fileCam">选择视频</button><button class="primary" data-op="localCam">本机相机</button></div>',
  );
$('localVid').onchange = async (ev) => {
  let f = ev.target.files?.[0];
  if (!f) return;
  releaseSource();
  sourceType = 'file';
  mediaURL = URL.createObjectURL(f);
  media.src = mediaURL;
  ev.target.value = '';
  paintVideo();
  if (in3) draw3();
  try {
    await media.play();
  } catch {
    note('文件无法播放，请尝试 MP4 格式。');
  }
};
async function openLocalCam() {
  try {
    let stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
    if (!in3) {
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    releaseSource();
    webStream = stream;
    sourceType = 'camera';
    media.srcObject = stream;
    paintVideo();
    draw3();
    await media.play();
  } catch {
    if (webStream) restoreVideo();
    note('无法使用本机相机，可改选本地视频或模拟回放。');
  }
}
window.addEventListener('pagehide', () => {
  if (webStream) webStream.getTracks().forEach((t) => t.stop());
});
$('shot').onclick = async () => {
  media.pause();
  if (media.readyState >= 2 && media.videoWidth) {
    openLab(
      media,
      sourceType === 'demo'
        ? '机器人模拟画面 · 右洞 ' + Math.round(robotM) + ' m'
        : '本地画面 · 手动截图',
    );
  } else if (sourceType === 'demo') {
    let poster = new Image();
    poster.src = savedCover;
    await poster.decode();
    openLab(poster, '机器人模拟画面 · 右洞 126 m');
  } else note('请等待视频画面加载后再截图。');
};
$('enhance').onclick = () => openLab($('evidence'), '疑似衬砌裂缝 · 右洞 112 m · 模拟原始帧');
function openLab(img, title) {
  media.pause();
  let src = $('rawPic'),
    dst = $('newPic');
  let w = img.videoWidth || img.naturalWidth,
    h = img.videoHeight || img.naturalHeight;
  if (!w || !h) return;
  let scale = Math.min(1, 2048 / Math.max(w, h));
  src.width = dst.width = Math.round(w * scale);
  src.height = dst.height = Math.round(h * scale);
  let ctx = src.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(img, 0, 0, src.width, src.height);
  still = ctx.getImageData(0, 0, src.width, src.height);
  $('labTitle').textContent = title + '　拖动分界线对比亮度与对比度调整。';
  $('boost').value = 29;
  $('contrast').value = 38;
  $('splitter').value = 50;
  frameSplit();
  enhanceFrame();
  $('lab').showModal();
}
function frameSplit() {
  let pct = $('splitter').value + '%';
  $('splitRail').style.left = pct;
  $('newPic').style.clipPath = 'inset(0 0 0 ' + pct + ')';
}
function enhanceFrame() {
  if (!still) return;
  let exp = +$('boost').value,
    contrast = +$('contrast').value;
  $('expOut').textContent = (exp > 0 ? '+' : '') + exp;
  $('conOut').textContent = (contrast > 0 ? '+' : '') + contrast;
  let ctx = $('newPic').getContext('2d'),
    out = ctx.createImageData(still.width, still.height);
  const lut = new Uint8ClampedArray(256);
  for (let i = 0; i < 256; i++) lut[i] = (i - 115) * (1 + contrast / 100) + 115 + exp;
  for (let i = 0; i < still.data.length; i += 4) {
    out.data[i] = lut[still.data[i]];
    out.data[i + 1] = lut[still.data[i + 1]];
    out.data[i + 2] = lut[still.data[i + 2]];
    out.data[i + 3] = 255;
  }
  ctx.putImageData(out, 0, 0);
}
$('splitter').oninput = frameSplit;
$('boost').oninput = $('contrast').oninput = enhanceFrame;
$('labClose').onclick = () => $('lab').close();
$('lab').onclose = () => {
  still = null;
};
function saveImage(id, tag) {
  $(id).toBlob((blob) => {
    if (!blob) return;
    let a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download =
      new Date(Date.now() + 28800000).toISOString().slice(0, 19).replace(/[T:]/g, '-') +
      '_' +
      tag +
      '.png';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  });
}
$('original').onclick = () => saveImage('rawPic', '原图');
$('processed').onclick = () => saveImage('newPic', '增强');
