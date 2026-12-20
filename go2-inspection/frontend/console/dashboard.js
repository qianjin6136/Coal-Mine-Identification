'use strict';

function metrics() {
  if (liveMode) return patrol.metrics();
  const batteryLevel = 82;
  return `<section class="glass machine" aria-label="设备概览">
  <div class="apparatus"><div class="platform-rings"><i></i></div><img src="${data.tron}" alt="TRON1 双轮足机器人"></div>
  <div class="machine-id metric"><h2>TRON1 <span>/ 01</span></h2>${liveMode ? '<span class="network off" id="pi-link">树莓派连接中</span>' : onlineLabel()}</div>
  <div class="machine-position metric"><small>模拟里程</small>${unit('<span id="overview-meter">' + position.toFixed(1) + '</span>', 'm')}</div>
  <div class="machine-foot">${button(icon('motion', 15) + mode + '模式 ' + icon('next', 12), 'motion', 'mini-link')}</div>
 </section>
 <section class="glass panel instruments" aria-label="运行指标">
  ${panelTitle('运行指标', 'speed', '<small>模拟遥测</small>')}
  <div class="instruments-grid">
   ${attitude()}
   <article class="instrument-tile charge metric">
    <h3>${icon('battery', 17)}剩余电量</h3>
    <div class="battery-dial" aria-hidden="true"><i style="--charge-angle:${batteryLevel * 1.8}deg"></i></div>
    ${unit(batteryLevel, '%')}
   </article>
   <div class="status-tiles">
    <article class="instrument-tile metric">
     <h3>${icon('antenna', 17)}网络延迟</h3>
     ${unit(state.online ? '24' : '—', 'ms')}
    </article>
    <article class="instrument-tile metric">
     <h3>${icon('timer', 17)}运行时长</h3>
     <b id="runtime">${formatRuntime()}</b>
    </article>
   </div>
  </div>
 </section>`;
}
function route(horizontal = false) {
  const t = state.task,
    labels = ['路障绕行', '气体检测', '裂缝识别', '台阶与坡道', '高温检测', '机电识别'];
  return (
    `<ol class="station-list ${horizontal ? 'track' : ''}">` +
    stationNames
      .map((item, i) => {
        const phase = i < t.done ? 'done' : i === t.done ? 'active' : 'waiting';
        const status = i < t.done ? '已完成' : i === t.done ? t.status : '待执行';
        return `<li class="${phase}" style="--idx:${i}"><button data-action="station" data-index="${i}" title="查看${item}详情"><span class="station-no">${icon(['cone', 'gas', 'crack', 'stairs', 'thermo', 'power'][i], 21)}${i < t.done ? '<i>' + icon('check', 11) + '</i>' : ''}</span><span class="station-name">${horizontal ? labels[i] : item}<small>0${i + 1} · ${status}</small></span></button></li>`;
      })
      .join('') +
    '</ol>'
  );
}
function taskProgress() {
  const t = state.task;
  return `<div class="task-progress"><b>${t.done}<small> / 6 站</small></b><span class="progress" role="progressbar" aria-label="站点完成数" aria-valuemin="0" aria-valuemax="6" aria-valuenow="${t.done}"><i style="width:${(t.done / 6) * 100}%"></i></span><strong>${Math.round((t.done / 6) * 100)}%</strong></div>`;
}
function activeSummary() {
  if (liveMode) return '<section id="patrol-progress" class="glass panel journey"></section>';
  const t = state.task;
  return `<section class="glass panel journey"><div class="journey-top"><h2>${icon('route', 21)}巡检进度</h2><span class="task-title" title="${esc(t.name)}">${esc(t.id)} · ${esc(t.name)}</span>${taskProgress()}${button('任务详情' + icon('next', 13), 'tasks', 'text-button')}</div>${route(true)}</section>`;
}
function stationInfo(i) {
  const t = state.task,
    record = t.receipts.find((r) => r.station === i);
  dialog(
    '站点 0' + (i + 1) + ' · ' + stationNames[i],
    `<p>采集内容</p><h3>${stationHints[i]}</h3><div class="station-detail">${record ? `<p>${esc(record.result)}</p><small>${esc(record.source)}　${esc(record.time)}</small>` : tag(t.done === i ? t.status : '待执行')}</div><div class="actions station-detail">${page !== 'tasks' ? button('打开巡检任务', 'tasks', 'quiet') : ''}${t.done === i && t.status === '执行中' ? button('提交本站回执', 'receipt', 'primary') : ''}</div>`,
  );
}
function incident() {
  if (liveMode) return '<section id="patrol-incident" class="panel glass incident"></section>';
  return `<section class="panel glass incident">${panelTitle('异常事件', 'alert', button('查看详情' + icon('next', 13), 'evidence', 'text-button'))}
 <button class="event-button" data-action="evidence"><img src="${data.crack}" alt="疑似裂缝样例图"><span class="event-name"><b>疑似衬砌裂缝</b><span>${icon('pin', 15)}右洞 · 112 m</span></span>${tag(incidentStages[v4Stage], v4Stage === 3 ? 'good' : 'warn')}</button>
 <div class="confidence"><span>识别置信度</span>${unit('91.6', '%')}</div><div class="progress"><i style="width:91.6%"></i></div>
 <div class="note">V4 模拟识别，病害程度需人工复核</div></section>`;
}
function environment() {
  if (liveMode) return liveEnvironment();
  return `<section class="glass panel environment">${panelTitle('环境感知', 'gas', '<small>HJ-01 · 右洞 46 m</small>')}
 <dl class="climate">${data.environment.map(([label, num, u], i) => `<div><i>${icon(['thermo', 'water', 'gas', 'sun'][i], 20)}</i><dt>${['温度', '相对湿度', 'CO 浓度', '照度'][i]}</dt><dd>${unit(num, u)}</dd></div>`).join('')}</dl>
 <div class="note">烟雾传感器 · 待接入</div></section>`;
}

function overview() {
  return `<div class="dashboard">
  <div class="overview-grid">${metrics()}
   <div class="overview-context">${environment()}${incident()}</div>
   ${feedPanel()}
  </div>
  ${activeSummary()}
 </div>`;
}
