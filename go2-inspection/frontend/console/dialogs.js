'use strict';

function dialog(title, html, wide = false) {
  endDrive('已打开弹窗');
  $('dialog-title').textContent = title;
  $('dialog-content').innerHTML = html;
  $('dialog').classList.toggle('wide', wide);
  if (!$('dialog').open) $('dialog').showModal();
}
function openV4(event = false) {
  endDrive('已打开 AI 中台');
  const frame = $('v4-frame');
  $('v4-title').textContent = event ? 'AI 中台 · 疑似衬砌裂缝' : 'AI 中台 · V4 数字场景';
  if (liveMode) return patrol.openV4(typeof event === 'string' ? event : '');
  v4WantsEvent = event;
  if ($('dialog').open) $('dialog').close();
  if (!$('v4-dialog').open) $('v4-dialog').showModal();
  if (v4Ready) {
    if (event) frame.contentWindow.details(0);
    else {
      frame.contentWindow.hideDialog();
      frame.contentWindow.enter(false);
    }
    frame.contentWindow.dispatchEvent(new frame.contentWindow.Event('resize'));
    return;
  }
  frame.onload = () => {
    if (!frame.contentWindow.readIncidentStage) return;
    v4Ready = true;
    if (v4WantsEvent) frame.contentWindow.details(0);
  };
  frame.src = '/static/v4/index.html' + (event ? '' : '?scene');
}
function evidence() {
  dialog(
    '疑似衬砌裂缝',
    `<div class="spread"><span>仙人溪 1 号隧道 · 右洞 112 m</span>${tag(incidentStages[v4Stage], v4Stage === 3 ? 'good' : 'warn')}</div>
    <img class="evidence" src="${data.crack}" alt="V4 疑似裂缝样例图"><p>原始证据帧可在 AI 中台查看。任务复拍、派单和复核沿用 V4 处置流程。</p>
    <div class="actions station-detail">${button('打开 V4 事件详情 ↗', 'v4-event', 'primary')}</div>`,
  );
}
function dispatch() {
  dialog(
    '下发模拟巡检任务',
    `<form id="task-form"><label>任务名称<input name="name" maxlength="60" value="仙人溪 1 号隧道 · 六站巡检" required></label><p class="note">执行路线包含全部六站。当前任务与回执将归档到本机。</p><div class="actions station-detail"><button class="primary">确认下发</button></div></form>`,
  );
  $('task-form').onsubmit = (e) => {
    e.preventDefault();
    const name = new FormData(e.currentTarget).get('name').trim();
    if (!name) {
      toast('请输入任务名称。');
      return;
    }
    if (
      save((next) => {
        next.reports.unshift(next.task);
        next.taskNumber++;
        next.task = {
          id: 'XL-' + String(next.taskNumber).padStart(3, '0'),
          name,
          status: '执行中',
          done: 0,
          receipts: [],
        };
        log(next, '已下发模拟任务 ' + next.task.id);
      })
    ) {
      $('dialog').close();
      render();
      toast('模拟任务已下发。');
    }
  };
}
function receipt() {
  const stop = state.task.done;
  if (stop >= 6 || state.task.status !== '执行中') return;
  dialog(
    '提交回执 · ' + stationNames[stop],
    `<form id="receipt-form"><label>采集或执行结果<textarea name="result" required maxlength="400" rows="3" placeholder="${stationHints[stop]}"></textarea></label>
  <label>结果来源<select name="source"><option>模拟演示</option><option>现场采集 · 人工登记</option></select></label>
  <div class="actions"><button class="primary">保存回执</button></div></form>`,
  );
  $('receipt-form').onsubmit = (e) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget),
      result = f.get('result').trim();
    if (!result) {
      toast('请填写执行结果。');
      return;
    }
    if (
      save((next) => {
        next.task.receipts.push({ station: stop, result, source: f.get('source'), time: stamp() });
        next.task.done++;
        if (next.task.done === 6) next.task.status = '已完成';
        log(next, '已登记站点 0' + (stop + 1) + '回执');
      })
    ) {
      $('dialog').close();
      render();
      toast('本站回执已保存。');
    }
  };
}
