'use strict';

const states = ['待受理', '处置中', '待复核', '已闭环'];
const statusText = ['正常', '关注', '预警'],
  tones = ['good', 'attn', 'risk'];
const demoStart = Date.now();
const eventSeed = [
  [
    0,
    '疑似衬砌裂缝',
    '右洞 · 112 m',
    'crack',
    2,
    0,
    3,
    'TRON1 · 01',
    '巡检图像中出现细长暗纹。建议核对原始连续帧与侧墙接缝，复查后再判定病害。',
  ],
  [
    3,
    '照明回路异常',
    '右洞 · 620 m',
    'light',
    1,
    1,
    19,
    '照明监测',
    '同一路段连续两次照明状态反馈异常，已转入机电巡检。',
  ],
  [
    2,
    '边墙局部渗水',
    '左洞 · 206 m',
    'water',
    1,
    2,
    43,
    '人工巡检',
    '现场已上传处理记录，等待对比处置前后的影像。',
  ],
  [1, '检修道杂物', '右洞 · 86 m', 'scan', 1, 3, 67, '人工巡检', '杂物已清理，复查通过。'],
  [4, '灯具状态异常', '左洞 · 240 m', 'light', 1, 3, 89, '照明监测', '灯具状态已恢复，复查通过。'],
  [0, '墙面水迹', '左洞 · 53 m', 'water', 1, 3, 118, '人工巡检', '复查确认无新增水迹，记录已归档。'],
  [3, '巡检通道占用', '左洞 · 320 m', 'scan', 1, 3, 135, '人工巡检', '检修设备已移走，复查通过。'],
  [1, '疑似墙面裂纹', '右洞 · 78 m', 'crack', 1, 3, 166, '人工巡检', '复查确认是施工缝，已归档。'],
];
const shortTime = (t) =>
  new Date(t).toLocaleTimeString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
function sample() {
  return eventSeed.map(([loc, name, at, symbol, level, stage, minutes, from, desc], id) => ({
    id,
    loc,
    name,
    at,
    symbol,
    level,
    stage,
    from,
    desc,
    time: shortTime(demoStart - minutes * 60000),
    logs: [],
  }));
}
let events = sample(),
  selectedEvent = null,
  pure = false,
  narrow = false,
  centreSpan = 0,
  yAnchor = 0.496,
  xAnchor = 800,
  yCentre = 455,
  sceneTarget = 'fault',
  dirSpin = 0;
const active = () => events.filter((e) => e.stage < 3);
const incident = (i) => active().find((e) => e.loc === i);
const level = (i) => incident(i)?.level || 0;
const cls = (e) => tones[e.stage === 3 ? 0 : e.level];
const mCount = (num, key, c = '') =>
  '<div class="' + c + '"><b>' + num + '</b><small>' + key + '</small></div>';
const tag = (e) => '<span class="tagState ' + cls(e) + '">' + states[e.stage] + '</span>';
function plot(done) {
  let s = '',
    axis = '',
    a = [6, 10, 7, 12, 9, 6, 8],
    b = [5, 8, 5, 9, 8, 4, done];
  let d = new Date(demoStart + 28800000);
  for (let i = 0; i < 7; i++) {
    let day = new Date(+d - (6 - i) * 86400000);
    axis += '<span>' + (i === 6 ? '今日' : String(day.getUTCDate()).padStart(2, '0') + '日') + '</span>';
  }
  for (let j = 0; j < 4; j++)
    s +=
      '<path stroke="#6296c040" stroke-dasharray="3 5" vector-effect="non-scaling-stroke" d="M10 ' +
      (5 + j * 30) +
      'h280"/>';
  let cur = (values, c, g) => {
    let x = (i) => 10 + (i * 280) / 6,
      y = (i) => 95 - values[i] * 7,
      p = 'M10 ' + y(0);
    for (let i = 1; i < 7; i++)
      p +=
        ' C' +
        (x(i - 1) + 19) +
        ' ' +
        y(i - 1) +
        ',' +
        (x(i) - 19) +
        ' ' +
        y(i) +
        ',' +
        x(i) +
        ' ' +
        y(i);
    s +=
      '<defs><linearGradient id="' +
      g +
      '" x2="0" y2="1"><stop stop-color="' +
      c +
      '" stop-opacity=".29"/><stop offset="1" stop-color="' +
      c +
      '" stop-opacity=".01"/></linearGradient></defs><path fill="url(#' +
      g +
      ')" d="' +
      p +
      ' L290 95H10Z"/><path vector-effect="non-scaling-stroke" stroke="' +
      c +
      '" stroke-width="2.1" d="' +
      p +
      '"/>';
    for (let i = 0; i < 7; i++)
      s +=
        '<circle cx="' +
        x(i) +
        '" cy="' +
        y(i) +
        '" r="3" fill="#0c2138" stroke="' +
        c +
        '" vector-effect="non-scaling-stroke" stroke-width="1.8"><title>' +
        values[i] +
        ' 起</title></circle>';
  };
  cur(a, '#59afff', 'trendA');
  cur(b, '#52ead3', 'trendB');
  $('historyPlot').innerHTML =
    '<svg viewBox="0 0 300 100" preserveAspectRatio="none">' +
    s +
    '</svg><div class="axis">' +
    axis +
    '</div>';
}
function repaint() {
  let open = active(),
    done = events.length - open.length,
    percent = (100 * done) / events.length;
  $('counts').innerHTML = statusText
    .map((t, i) => mCount(tunnels.filter((_, j) => level(j) === i).length, t, tones[i]))
    .join('');
  $('tunnelList').innerHTML = tunnels
    .map(
      (t, i) =>
        '<button data-site="' +
        i +
        '" class="tunnel ' +
        tones[level(i)] +
        '">' +
        icon('tunnel') +
        t +
        '<span class="mark">' +
        statusText[level(i)] +
        '</span></button>',
    )
    .join('');
  marks.forEach((m, i) => {
    m.firstElementChild.classList.remove(...tones);
    m.firstElementChild.classList.add(tones[level(i)]);
  });
  $('pending').textContent = open.length;
  $('alertList').innerHTML =
    open
      .map(
        (e) =>
          '<button data-event="' +
          e.id +
          '" class="event ' +
          cls(e) +
          '"><div class="eName">' +
          icon(e.symbol) +
          e.name +
          '<span class="stamp">' +
          e.time +
          '</span></div><div class="ePlace">' +
          icon('pin') +
          tunnels[e.loc] +
          ' · ' +
          e.at +
          '</div><div class="footline">' +
          tag(e) +
          '<span>' +
          e.from +
          '</span></div></button>',
      )
      .join('') || '<div class="empty">' + icon('check') + '今日事件已全部闭环</div>';
  $('closedCount').innerHTML =
    mCount(events.length, '事件总数') +
    mCount(done, '已闭环', 'good') +
    mCount(percent + '<em>%</em>', '闭环率', 'good');
  $('stacked').innerHTML = '<i style="width:' + percent + '%"></i>';
  plot(done);
  stats();
  syncPin();
  paintScene();
}
function refresh() {
  let e = selectedEvent == null ? incident(pick) : events[selectedEvent];
  $('assetIcon').className = 'tile ' + (e ? cls(e) : 'good');
  $('assetIcon').innerHTML = icon(e?.symbol || 'tunnel');
  $('desc').textContent = e
    ? e.name + ' · ' + e.at
    : '运行正常 · ' + (pick ? '仅二维定位' : '双洞 · 约 175 m');
  $('peek').hidden = !e;
  $('peek').textContent = e && e.stage === 3 ? '处置记录' : '事件详情';
  $('go').innerHTML = pick ? icon('focus') + '返回全线' : icon('box') + '进入三维';
  Q('[data-site]').forEach((b) => b.classList.toggle('sel', +b.dataset.site === pick));
  Q('#alertList [data-event]').forEach((b) => b.classList.toggle('sel', +b.dataset.event === e?.id));
  $('source').textContent = in3 ? '三维示意模型 ⓘ' : network ? '在线路网 ⓘ' : '路线与点位示意 ⓘ';
}
function focusAt(i, id = null) {
  if (in3 || busy) return;
  closeAside();
  if (!rawPts()[i]) {
    network = false;
    note('此点位未匹配在线数据，已切回路线概化图');
  }
  pick = i;
  selectedEvent = id;
  stats();
  toView(centered(i, Math.max(1.62, view.s)), 570);
}
function hideDialog() {
  if ($('detail').open) $('detail').close();
}
function modal(title, body) {
  $('dTitle').textContent = title;
  $('dBody').innerHTML = body;
  if (!$('detail').open) $('detail').showModal();
  $('detail').scrollTop = 0;
}
function allEvents(filter = -1) {
  let rows = events.filter((e) => filter < 0 || e.stage === filter);
  modal(
    '今日事件记录',
    '<div class="filters">' +
      ['全部', ...states]
        .map(
          (n, i) =>
            '<button data-filter="' +
            (i - 1) +
            '" class="' +
            (filter === i - 1 ? 'filterOn' : '') +
            '">' +
            n +
            ' ' +
            events.filter((e) => !i || e.stage === i - 1).length +
            '</button>',
        )
        .join('') +
      '</div>' +
      rows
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
            tunnels[e.loc] +
            ' · ' +
            e.at +
            '</small></span>' +
            tag(e) +
            '<small>' +
            e.time +
            '</small></button>',
        )
        .join('') +
      (rows.length ? '' : '<p>该状态暂无事件。</p>'),
  );
}
function details(id, fromList = false) {
  let e = events[id],
    act = ['模拟受理', '模拟提交复核', '模拟复核通过'][e.stage];
  let sceneAction =
    id === 0 ? '<button class="secondary" data-op="scene">' + icon('focus') + '三维定位</button>' : '';
  let mapAction = !in3 ? '<button class="secondary" data-op="map">地图定位</button>' : '';
  modal(
    '事件详情',
    '<div class="case ' +
      cls(e) +
      '" data-case="' +
      id +
      '" data-from="' +
      Number(fromList) +
      '">' +
      '<div class="caption">' +
      icon(e.symbol) +
      e.name +
      tag(e) +
      '</div><div class="place">' +
      icon('pin') +
      tunnels[e.loc] +
      ' · ' +
      e.at +
      '</div>' +
      '<div class="way">' +
      states
        .map((t, i) => '<span class="' + (i <= e.stage ? 'done' : '') + '"><i></i>' + t + '</span>')
        .join('') +
      '</div>' +
      '<div class="memo"><small>发现记录 · ' +
      e.time +
      ' · ' +
      e.from +
      '</small><p>' +
      e.desc +
      '</p></div>' +
      e.logs.map((l) => '<div class="log">' + icon('check') + l + '</div>').join('') +
      '<div class="demoNote">演示操作只更新当前页面，不会发送工单或控制现场设备。</div>' +
      '<div class="actions">' +
      (fromList
        ? in3
          ? '<button data-op="localList" class="link">本隧道记录</button>'
          : '<button data-op="list" class="link">全部事件</button>'
        : '') +
      mapAction +
      sceneAction +
      (act
        ? '<button class="primary" data-op="next">' + act + '</button>'
        : '<button class="primary" data-op="done">完成</button>') +
      '</div></div>',
  );
}
function demoSettings() {
  modal(
    '演示数据',
    '<p>当前展示 5 座隧道、12 项巡检任务和 8 条模拟事件。时间以本次打开页面为基准。三维页面中可播放机器人模拟视频，回放经过 112 m 时会切换到事件分析。机器人位置、异常和工单均为演示数据。</p><p>受理、提交复核和复核通过只在本次页面内生效。重置或刷新后恢复初始状态。</p><div class="actions"><button class="secondary" data-op="about">路线与建模说明</button><button class="primary" data-op="reset">重置演示</button></div>',
  );
}
$('dBody').onclick = (ev) => {
  let b = ev.target.closest('button');
  if (!b || busy) return;
  if (b.hasAttribute('data-filter')) return allEvents(+b.dataset.filter);
  if (b.hasAttribute('data-record')) return details(+b.dataset.record, true);
  let c = $('detail').querySelector('[data-case]'),
    e = c ? events[+c.dataset.case] : null;
  switch (b.dataset.op) {
    case 'localList':
      return $('allMine').click();
    case 'ticket':
      return ticketView();
    case 'advance':
      return advanceTicket();
    case 'demoCam':
      hideDialog();
      return restoreVideo();
    case 'fileCam':
      hideDialog();
      return $('localVid').click();
    case 'localCam':
      hideDialog();
      return openLocalCam();
    case 'list':
      return allEvents();
    case 'about':
      hideDialog();
      return $('refs').showModal();
    case 'reset':
      events = sample();
      resetAll();
      selectedEvent = null;
      pick = 0;
      sceneTarget = 'fault';
      hideDialog();
      repaint();
      if (in3) {
        cutaway = true;
        tuneCam(0);
      } else reset2();
      return note('已恢复初始演示数据');
    case 'map':
      hideDialog();
      return focusAt(e.loc, e.id);
    case 'follow':
      hideDialog();
      closeAside();
      sceneTarget = 'robot';
      if (in3) normalBot();
      else enter(true, 'robot', true);
      return;
    case 'scene':
      hideDialog();
      closeAside();
      sceneTarget = 'fault';
      if (in3) chooseFault(true);
      else enter(true, 'fault', true);
      return;
    case 'next':
      e.stage++;
      e.logs.push(
        '演示 · ' +
          shortTime(Date.now()) +
          '  ' +
          ['', '已受理，转入处置', '已提交，等待复核', '复核通过，事件闭环'][e.stage],
      );
      if (e.stage === 3 && selectedEvent === e.id) selectedEvent = null;
      repaint();
      if (in3) draw3();
      else drawMap();
      return details(e.id, !!+c.dataset.from);
    default:
      hideDialog();
  }
};
$('peek').onclick = () => {
  let e = selectedEvent == null ? incident(pick) : events[selectedEvent];
  if (e) details(e.id);
};
$('demo').onclick = demoSettings;
$('showAll').onclick = () => allEvents();
$('rover').onclick = () =>
  modal(
    '当前巡检任务',
    '<div class="caption">' +
      icon('bot') +
      'TRON1 · 01 <span class="tagState good">巡检中</span></div><p>仙人溪 1 号隧道 · 右洞<br>已巡检 ' +
      Math.round(robotM) +
      ' m / 约 175 m　剩余电量 82%</p><div class="stripes taskLine"><i style="width:' +
      (100 * robotM) / 175 +
      '%"></i></div><p>右洞距入口 112 m 处有一条疑似裂缝记录。机器人位置与事件均为演示数据。</p><div class="actions"><button class="secondary" data-record="0">查看记录</button><button class="primary" data-op="follow">查看机器人位置</button></div>',
  );
$('dClose').onclick = hideDialog;
$('detail').onclick = (e) => {
  let r = $('detail').getBoundingClientRect();
  if (
    e.target === $('detail') &&
    (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)
  )
    hideDialog();
};
$('tunnelList').onclick = (e) => {
  let b = e.target.closest('[data-site]');
  if (b) focusAt(+b.dataset.site);
};
$('alertList').onclick = (e) => {
  let b = e.target.closest('[data-event]');
  if (b) {
    let a = events[+b.dataset.event];
    if (selectedEvent === a.id && pick === a.loc) return details(a.id);
    focusAt(a.loc, a.id);
  }
};
