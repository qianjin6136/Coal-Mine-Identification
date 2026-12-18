'use strict';

function operationalPanel(title, symbol, content, actions = '', classes = '') {
  return `<section class="glass panel ops-panel ${classes}">${panelTitle(title, symbol, actions)}${content}</section>`;
}

function compactEmpty(message, action = '') {
  return `<div class="ops-empty"><span>${message}</span>${action}</div>`;
}

function statusDot(label, tone = 'muted') {
  return `<span class="ops-status status-${tone}"><i class="dot"></i>${label}</span>`;
}

function tasks() {
  const task = state.task;
  const complete = task.done >= stationNames.length;
  const paused = task.status === '暂停';
  const taskActions =
    button('新建任务', 'new-task', 'quiet') +
    (complete ? '' : button(paused ? '继续任务' : '暂停任务', 'toggle-task', 'quiet'));
  const top = `<section class="glass panel ops-panel ops-task-summary">
    <div class="ops-summary-title"><span class="ops-emblem">${icon('route', 23)}</span>
      <div><div class="ops-task-id"><span class="mono">${esc(task.id)}</span>${statusDot(esc(task.status), complete ? 'good' : paused ? 'warn' : 'active')}</div>
      <h2>${esc(task.name)}</h2></div>
    </div>
    ${taskProgress()}<div class="actions">${taskActions}</div>
  </section>`;

  const rows = stationNames
    .map((name, index) => {
      const receipt = task.receipts.find((record) => record.station === index);
      const current = index === task.done;
      const status =
        index < task.done
          ? statusDot('已完成', 'good')
          : current
            ? statusDot(esc(task.status), paused ? 'warn' : 'active')
            : statusDot('待执行');
      const text = receipt
        ? `<span class="ops-record-value">${esc(receipt.result)}</span><small>${esc(receipt.source)}${receipt.time ? ' · ' + esc(receipt.time) : ''}</small>`
        : `<small>${current ? '等待提交回执' : '—'}</small>`;
      return `<tr class="${current ? 'is-current' : ''}">
      <td><button class="ops-row-link" data-action="station" data-index="${index}"><span class="ops-station-num">${String(index + 1).padStart(2, '0')}</span>${name}</button></td>
      <td>${status}</td><td>${text}</td>
      <td>${button(icon('next', 15), 'station', 'ops-disclosure', `aria-label="查看${name}" data-index="${index}"`)}</td></tr>`;
    })
    .join('');
  const stations = operationalPanel(
    '站点与回执',
    'tasks',
    `<div class="table-wrap ops-table">
    <table class="station-table"><thead><tr><th scope="col">站点</th><th scope="col">状态</th><th scope="col">执行结果</th><th scope="col"><span class="visually-hidden">详情</span></th></tr></thead>
    <tbody>${rows}</tbody></table></div>`,
    `<small>${task.receipts.length} 条回执</small>`,
  );

  const i = task.done;
  const caseImage =
    i === 2
      ? `<button class="ops-evidence" data-action="evidence">
    <img src="${data.crack}" alt=""><span><strong>疑似衬砌裂缝</strong><small>V4 样例 · 右洞 112 m</small></span>${icon('next', 14)}
  </button>`
      : '';
  const focus = complete
    ? `<p class="ops-description">六站回执已收齐，可导出本次巡检记录。</p>${button('导出巡检数据', 'export', 'primary')}`
    : `<h3 class="ops-focus-name"><span>${String(i + 1).padStart(2, '0')}</span>${stationNames[i]}</h3>
      <p class="ops-description">采集要求 · ${stationHints[i]}</p>${caseImage}
      <div class="actions">${button('填写回执', 'receipt', 'primary', paused ? 'disabled' : '')}
      ${button('打开监控', 'monitor', 'quiet')}</div>
      ${i + 1 < stationNames.length ? `<p class="ops-follow-up">下一站 <span>${stationNames[i + 1]}</span></p>` : ''}`;
  return `<div class="ops-layout">${top}<div class="ops-columns">${stations}
   ${operationalPanel(complete ? '任务完成' : '当前站点', 'pin', focus, '', 'ops-focus')}</div></div>`;
}

let logView = 'all';

function viewButtons(items, current, action, label) {
  return `<div class="ops-switch" role="group" aria-label="${label}">
    ${items.map(([key, name, count]) => button(`${name}<span>${count}</span>`, action, '', `data-view="${key}" aria-pressed="${key === current}"`)).join('')}
  </div>`;
}

function isAbnormalLog(entry) {
  return entry.text === '模拟链路离线' || /失败/.test(entry.text);
}

function upkeep() {
  const errors = state.log.filter(isAbnormalLog);
  const entries = logView === 'errors' ? errors : state.log;
  const waiting = state.shots.filter((shot) => shot.queue).length;
  const seenAt = new Date(lastHeartbeat).toLocaleTimeString('zh-CN', { hour12: false });
  const telemetry = `<dl class="ops-readouts">
    ${field('模拟链路', onlineLabel())}
    ${field('网络延迟', state.online ? value('24', 'ms') : '—')}
    ${field('模拟心跳频率', state.online ? value('1', 'Hz') : '离线')}
    ${field('最近收到心跳', `<time id="heartbeat">${seenAt}</time>`)}
    ${field('待补传', value(waiting, '张'))}
  </dl>
  <div class="ops-heartbeat"><div class="spread"><small>最近 30 次模拟心跳</small><small id="beat-summary"></small></div>
    <div id="beat-strip" aria-label="最近 30 次模拟心跳"></div>
    <div class="ops-heartbeat-legend"><span><i></i>收到</span><span><i></i>离线</span><span><i></i>未采样</span><small>上传服务 · ${state.online ? '待接入' : '离线暂存'}</small></div>
  </div>`;
  const logBody = entries.length
    ? `<div class="table-wrap ops-table ops-records-scroll"><table class="ops-log-table">
    <thead><tr><th scope="col">时间</th><th scope="col">类型</th><th scope="col">事件</th></tr></thead>
    <tbody>${entries
      .map((entry) => {
        const abnormal = isAbnormalLog(entry);
        return `<tr><td><time>${esc(entry.time)}</time></td><td>${statusDot(abnormal ? '异常' : '操作', abnormal ? 'warn' : 'active')}</td><td>${esc(entry.text)}</td></tr>`;
      })
      .join('')}</tbody></table></div>`
    : compactEmpty(logView === 'errors' ? '暂无异常记录' : '暂无运行日志');
  const logTabs = viewButtons(
    [
      ['all', '全部', state.log.length],
      ['errors', '异常', errors.length],
    ],
    logView,
    'log-view',
    '日志筛选',
  );
  const sensors = sensorSources();
  const unwired = sensors.filter(([, source]) => source === '待接入').length;
  const sensorRows = sensors
    .map(
      ([name, source]) =>
        `<div><dt>${name}</dt><dd>${statusDot(source, source === '待接入' ? 'muted' : 'active')}</dd></div>`,
    )
    .join('');
  return `<div class="ops-layout">
    ${operationalPanel('通信监测', 'antenna', telemetry, '<small>TRON1 / 01</small>', 'ops-telemetry')}
    <div class="ops-columns">
      ${operationalPanel('设备日志', 'tasks', logBody, logTabs)}
      ${operationalPanel('传感器状态', 'wave', `<dl class="ops-device-list">${sensorRows}</dl>`, `<small>${unwired} 项待接入</small>`)}
    </div>
  </div>`;
}
