'use strict';

let libraryView = 'shots';

function download(url, name) {
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
}
function exportData() {
  const blob = new Blob(
    [JSON.stringify({ device: 'TRON1 · 01', exportedAt: stamp(), ...state }, null, 2)],
    { type: 'application/json' },
  );
  const url = URL.createObjectURL(blob);
  download(url, '巡检记录-' + fileSafe() + '.json');
  setTimeout(() => URL.revokeObjectURL(url), 4000);
  toast('巡检数据已生成下载文件。');
}
function showShot(index) {
  const x = state.shots[index];
  if (!x) return;
  dialog(
    '历史截图',
    `<p>${esc(x.time)} · ${esc(x.feed)} · ${esc(x.source)}</p><img class="evidence" alt="历史截图" src="${esc(x.src)}"><div class="actions">${button('下载截图', 'download-shot', 'primary', `data-index="${index}"`)}</div>`,
  );
}

function selectRecordView(control, action) {
  const selected = control.dataset.view;
  if (action === 'log-view') {
    if (selected === logView) return;
    logView = selected;
  } else {
    if (selected === libraryView) return;
    libraryView = selected;
  }
  render();
  document
    .querySelector(`[data-action="${action}"][aria-pressed="true"]`)
    ?.focus({ preventScroll: true });
  expandTone(document.querySelector('.ops-records-scroll, .ops-empty'));
}

function archiveInfo(index) {
  const t = state.reports[index];
  if (!t) return;
  dialog(
    '归档任务 · ' + t.id,
    `<h3>${esc(t.name)}</h3><p>已完成 ${t.done} / 6 站</p>${t.receipts.map((r) => `<div class="station-detail"><b>0${r.station + 1}　${stationNames[r.station]}</b><p>${esc(r.result)}</p><small>${esc(r.source)}　${esc(r.time)}</small></div>`).join('')}`,
  );
}

function shotTable(items) {
  return `<div class="table-wrap ops-table ops-records-scroll"><table class="ops-shot-table">
    <thead><tr><th scope="col">采集记录</th><th scope="col">存储状态</th><th scope="col"><span class="visually-hidden">预览</span></th></tr></thead>
    <tbody>${items
      .map(
        ({
          shot,
          index,
        }) => `<tr><td><button data-action="shot" data-index="${index}" class="ops-thumbnail">
      <img src="${esc(shot.src)}" alt="" loading="lazy"><span><strong>${esc(shot.time)}</strong><small>${esc(shot.feed)} · ${esc(shot.source)}</small></span>
      </button></td>
      <td>${shot.queue ? statusDot('待补传', 'warn') : shot.sent ? statusDot('模拟已回执', 'good') : statusDot('本地已保存', 'active')}</td>
      <td>${button('预览', 'shot', 'text-button', `data-index="${index}"`)}</td></tr>`,
      )
      .join('')}</tbody>
  </table></div>`;
}

function archiveTable(reports) {
  return `<div class="table-wrap ops-table ops-records-scroll"><table class="ops-archive-table">
   <thead><tr><th scope="col">归档任务</th><th scope="col">完成站点</th><th scope="col"><span class="visually-hidden">详情</span></th></tr></thead>
   <tbody>${reports
     .map(
       (report, index) => `<tr><td><b>${esc(report.id)}</b><small>${esc(report.name)}</small></td>
   <td>${report.done} / 6 站</td><td>${button('查看', 'archive', 'text-button', `data-index="${index}"`)}</td></tr>`,
     )
     .join('')}</tbody>
  </table></div>`;
}

function dataPage() {
  const shots = state.shots.map((shot, index) => ({ shot, index }));
  const pending = shots.filter(({ shot }) => shot.queue);
  const archivedReceipts = state.reports.reduce((count, report) => count + report.receipts.length, 0);
  const stored = `<dl class="ops-readouts">
    ${field('历史截图', value(shots.length, '张'))}
    ${field('任务回执', value(state.task.receipts.length + archivedReceipts, '条'))}
    ${field('截图占用', value((shotBytes() / 1024).toFixed(1), 'KB'))}
    ${field('本机保存', storageReady ? statusDot('正常', 'good') : statusDot('受限', 'warn'))}
  </dl>`;
  const tabs = viewButtons(
    [
      ['shots', '历史截图', shots.length],
      ['pending', '待补传', pending.length],
      ['archives', '任务归档', state.reports.length],
    ],
    libraryView,
    'library-view',
    '记录类型',
  );
  let records;
  if (libraryView === 'archives') {
    records = state.reports.length
      ? archiveTable(state.reports)
      : compactEmpty('下发新任务后，上一份任务及回执会显示在这里。');
  } else if (libraryView === 'pending') {
    records = pending.length ? shotTable(pending) : compactEmpty('当前没有待补传截图。');
  } else {
    records = shots.length
      ? shotTable(shots)
      : compactEmpty(
          '在监控画面保存截图后，可在这里预览和下载。',
          button('打开监控', 'monitor', 'quiet'),
        );
  }
  const queueSummary = pending.length ? `${pending.length} 张截图等待补传` : '暂无待补传截图';
  const direction = state.online ? '模拟断网' : '恢复模拟链路';
  const transfer = `<p class="ops-transfer-summary">${queueSummary}</p>
    <p class="ops-description">${state.online ? '可模拟断网，检查截图缓存和恢复后的补传流程。' : '离线截图保存在本机，恢复链路后可演练补传。'}</p>
    <div class="actions">${button(direction, 'net', 'quiet')}${button('补传演练', 'retry', 'primary', !pending.length || !state.online ? 'disabled' : '')}</div>`;
  return `<div class="ops-layout">
    ${operationalPanel('本机存储', 'data', stored, button('导出巡检数据', 'export', 'primary'), 'ops-storage')}
    <div class="ops-columns">
      ${operationalPanel('巡检记录', 'tasks', tabs + records, '', 'ops-library')}
      ${operationalPanel('补传演练', 'antenna', transfer, onlineLabel(), 'ops-transfer')}
    </div>
  </div>`;
}

const beats = [];
function paintBeats() {
  if (!$('beat-strip')) return;
  $('beat-strip').innerHTML = Array.from({ length: 30 }, (_, i) => {
    const sample = beats[beats.length - 30 + i];
    return `<i class="${!sample ? '' : sample.online ? 'received' : 'missed'}" title="${!sample ? '尚未采样' : sample.time + (sample.online ? ' · 已收到' : ' · 离线')}" ></i>`;
  }).join('');
  const hits = beats.filter((b) => b.online).length;
  $('beat-summary').textContent = '收到 ' + hits + ' 次　离线 ' + (beats.length - hits) + ' 次';
}
