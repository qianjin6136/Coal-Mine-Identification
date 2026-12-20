'use strict';

// 预览、抓拍、人工回执使用各自的数据源。轮询只更新展示区域，不覆盖正在填写的表单。
const patrol = (() => {
  const root = '/api/v1/patrol';
  const runtime = '/api/v1/runtime-settings';
  const routeUrl = key => root + '/routes/' + encodeURIComponent(key);
  const original = uid => '/api/v1/captures/' + encodeURIComponent(uid) + '/images/0';
  const imageUrl = f => f.annotated ? '/api/v1/captures/' + encodeURIComponent(f.capture_id) + '/annotated' : original(f.capture_id);
  const when = time => time ? new Date(time).toLocaleString('zh-CN', {hour12:false}) : '—';
  const short = time => esc(time?.slice(11,19));
  const channel = f => esc(piChannels[f.camera_id] || f.camera_id);
  const names = ['路障绕行','气体检测','裂缝识别','台阶与坡道','高温检测','机电识别'];
  let current = {}, inference = {}, history = [], selected = '', camera = '', station = '', offset = 0;
  let timer, generation = 0, lastSettings = 0, archive = null;
  const action = (key, title, id='', css='quiet', disabled=false) =>
    `<button class="${css}" data-patrol="${key}" data-id="${esc(id)}" ${disabled?'disabled':''}>${title}</button>`;
  const panel = (title, key, html, extra='') =>
    `<section class="glass panel ops-panel pt-panel">${panelTitle(title,key,extra)}${html}</section>`;
  const slot = id => `<div id="${id}"></div>`;
  const put = (id, html) => {
    const el = $(id);
    if (el && el._content !== html) {
      el.innerHTML = html;
      el._content = html;
    }
  };
  async function api(url, body, method=body?'POST':'GET') {
    const res = await fetch(url, {method, cache:'no-store', signal:AbortSignal.timeout(20000),
      ...(body ? {headers:{'Content-Type':'application/json','X-Inspection-Control':'1'},body:JSON.stringify(body)} : {})});
    const json = await res.json();
    if (!res.ok) throw Error(typeof json.detail==='string' ? json.detail : '请求失败，请检查填写内容');
    return json;
  }
  const gpu = () => inference.active_mode === 'gpu';
  const mode = () => !inference.active_mode ? '检查识别状态' : gpu() ? 'GPU 识别' : '仅记录';
  const reason = () => inference.last_error || inference.gpu?.reason || '';
  const warning = () => !current.connected ? '采集端未连接，已有结果已过期' :
    Object.values(current.errors || {}).join(' · ') || (!gpu() ? reason() : '');
  const active = () => current.recording && current.route?.status === 'collecting';
  const ready = cam => active() && current.connected && current.channels?.[cam];
  const badge = r => !r ? tag('暂无轮次') : r.status === 'collecting' ? tag('巡检中','good') :
    r.status==='completed_with_errors' ? tag('有缺失，请核实','warn') : tag('已结束');
  const count = r => Object.keys(r?.receipts || {}).length;
  function metrics() {
    return `<section class="glass machine" aria-label="设备概览">
      <div class="apparatus"><div class="platform-rings"><i></i></div><img src="${data.tron}" alt="机器人"></div>
      <div class="machine-id metric"><h2>TRON1 <span>/ 01</span></h2><span class="network off" id="pi-link">树莓派连接中</span></div>
      <div class="machine-position metric"><small id="pt-state">巡检状态</small><b id="pt-count"></b></div>
      <div class="machine-foot">${action('tasks','查看巡检任务 '+icon('next',12),'','mini-link')}</div></section>
      <section class="glass panel instruments" id="pt-metrics"></section>`;
  }
  function progress(r) {
    const done=count(r);
    return `<div class="journey-top"><h2>${icon('route',21)}巡检进度</h2>
      <span class="task-title">${r?esc(when(r.started_at)):'等待启动'}</span>
      <div class="task-progress"><b>${done}<small> / 6 站</small></b>
      <span class="progress"><i style="width:${done*100/6}%"></i></span><strong>${Math.round(done*100/6)}%</strong></div>
      ${action('tasks','任务详情'+icon('next',13),'','text-button')}</div>
      <ol class="station-list track">${names.map((label,i)=>{
        const n=i+1, ok=r?.receipts[n], chosen=r?.station===n;
        return `<li class="${ok?'done':chosen?'active':'waiting'}" style="--idx:${i}">
          <button data-patrol="station" data-id="${n}"><span class="station-no">${icon(['cone','gas','crack','stairs','thermo','power'][i],21)}${ok?'<i>'+icon('check',11)+'</i>':''}</span>
          <span class="station-name">${label}<small>0${n} · ${ok?'已确认':chosen?'当前站点':'待核实'}</small></span></button></li>`;
      }).join('')}</ol>`;
  }
  function incident() {
    const f=current.candidates?.[3];
    const head=panelTitle(active()?'本轮裂缝':'最近巡检 · 裂缝','alert',f?action('detail','查看详情 ›',f.capture_id,'text-button'):'');
    if (!f) return head+`<p class="note">${!current.connected?'采集端未连接':!current.route?'启动巡检后自动识别':!current.route.capture_total?'等待图像':!gpu()?'仅记录，未运行识别':'暂无裂缝证据'}</p>`;
    const scores=f.objects.filter(o=>o.type==='crack' && o.confidence!=null).map(o=>o.confidence);
    const score=scores.length?(100*Math.max(...scores)).toFixed(1):null;
    return head+`<button class="event-button" data-patrol="v4" data-id="${f.capture_id}">
      <img src="${imageUrl(f)}" alt="裂缝证据"><span class="event-name"><b>疑似衬砌裂缝</b><span>${channel(f)} · ${short(f.capture_time)}</span></span>
      ${tag(!ready(f.camera_id)?active()?'已过期':'历史':f.corrected?'已修正':'待复核','warn')}</button>
      <div class="confidence"><span>识别置信度</span>${score?unit(score,'%'):'人工补录'}</div>
      <div class="progress"><i style="width:${score||0}%"></i></div>
      <div class="note">位置待确认 · 点击证据进入 V4</div>`;
  }
  function preview(f) {
    return `<button class="pt-preview" data-patrol="detail" data-id="${f.capture_id}">
      <img loading="lazy" src="${imageUrl(f)}" alt="${channel(f)} 抓拍">
      <span><strong>${channel(f)}　${short(f.capture_time)}</strong>${f.corrected?tag('已修正','good'):''}
      <small>${esc(f.summary)}</small></span></button>`;
  }
  function engine(){
    return gpu() ? 'GPU 识别 · '+esc(inference.gpu?.device_name || 'CUDA') : mode();
  }
  function latestLabel(f) {
    if(!f)return '等待新抓拍';
    const timing=Number.isFinite(f.processing_ms)?' · 处理 '+f.processing_ms+' ms':'';
    const text=f.objects.length?'检出 '+f.objects.length+' 个目标':f.summary;
    return short(f.capture_time)+' · '+esc(text)+timing;
  }
  function evidenceFor(cam) {
    const f=current.latest?.[cam];
    const events=Object.values(current.candidates||{}).filter(x=>x.camera_id===cam);
    if(f?.objects?.length && !events.length)return f;
    return events.sort((a,b)=>b.capture_time.localeCompare(a.capture_time))[0] || f;
  }
  function monitor(){
    return `<div class="watch"><div class="stack">${feedPanel(true)}${sensorPanel()}</div>
      <div class="stack">${panel('最近识别','lens',slot('pt-last'))}${environment()}${communication()}</div></div>`;
  }
  function lastResult(){
    const f=current.latest?.[feed];
    if (feed==='thermal') return (ready('thermal')?'本轮最高温热像':active()?'热像已过期':'历史热像')+thermal(current.route);
    if (!['rgb1','rgb2'].includes(feed)) return '自动识别仅使用两路 RGB 相机';
    const pinned=evidenceFor(feed);
    const note = !current.connected || (active()&&!current.channels?.[feed])?'画面已过期':!active()?'仅预览 · 历史记录':
      current.busy===feed?'正在处理新抓拍':gpu()?'自动识别中':'仅记录';
    const title=pinned?.objects.length?(active()?'本轮检出 · 点击看标注':'历史检出 · 点击看标注'):'最近抓拍';
    return `<div class="pt-engine">${tag(note,ready(feed)?'good':'warn')}<small>${engine()}</small></div>
      ${f?action('detail',latestLabel(f)+' ›',f.capture_id,'text-button pt-current'):''}
      <p class="pt-pin">${title}</p>${pinned?preview(pinned):'<p class="note">暂无抓拍</p>'}
      <small>${esc(warning() || '左侧实时预览，标注保留在对应的抓拍上')}</small>`;
  }
  function thermal(r,t=r?.thermal) {
    return !t?'暂无热像':`<a class="pt-thermal" target="_blank" href="${routeUrl(r.batch_id)}/thermal/${esc(t.sample_key)}">
      <img alt="最高温热像" src="${routeUrl(r.batch_id)}/thermal/${esc(t.sample_key)}">
      ${short(t.captured_at)} · 最高温 ${Number.isFinite(t.thermal_maximum_c)?t.thermal_maximum_c.toFixed(2):'待核实'} °C</a>`;
  }
  function stationData(r, candidates, n) {
    const receipt = r.receipts[n];
    if (n===2) return esc((receipt?receipt.sample:r.gas)?.summary || '暂无气体样本');
    if (n===5) return thermal(r, receipt?receipt.sample:r.thermal);
    if (receipt?.evidence) return action('detail','查看已确认的证据',receipt.evidence,'text-button');
    if (n===3 || n===6) return candidates?.[n]?preview(candidates[n]):'暂无候选图像，可复拍或手工填写';
    return n===1?'请记录绕行情况':'请记录台阶与坡道通行情况';
  }
  function stations(r,candidates) {
    if (!r) return panel('六站任务','tasks','点击右上角“启动巡检”，系统会建立本轮记录。');
    return `<div class="pt-stations">${names.map((label,i)=>{
      const n=i+1, receipt=r.receipts[n], here=n===r.station && r.status==='collecting';
      const uid=receipt?.evidence||candidates?.[n]?.capture_id;
      const heading='0'+n+'　'+esc(current.stations?.[i]||label);
      return panel(uid?action('detail',heading+' ›',uid,'text-button pt-title'):heading,['cone','gas','crack','stairs','thermo','power'][i],
        `<div class="pt-source">${stationData(r,candidates,n)}</div>
        ${receipt?'<p class="pt-note">'+esc(receipt.note)+'</p>':''}
        <div class="actions">${uid?action('detail','查看标注',uid,'quiet'):''}${r.status==='collecting'&&!here?action('select','设为当前站',n):''}
        ${action('receipt',receipt?'修改回执':'核实并确认',n,'primary')}</div>`,
        (here?tag('当前站','source'):'')+tag(receipt?'已确认':'待核实',receipt?'good':''));
    }).join('')}</div>`;
  }
  function reports(r) {
    if (!r) return '';
    const base='/api/v1/offline-batches/'+encodeURIComponent(r.batch_id);
    const done=r.status!=='collecting';
    return panel('巡检报告','tasks',`<div class="pt-tools">
      ${badge(r)}<strong>${esc(r.team||'未填写队名')}</strong>${action('team',r.team?'修改队名':'填写队名')}
      <span>已核实 ${count(r)} / 6 站　抓拍 ${r.capture_total}　气体 ${r.gas_row_count}　热像 ${r.thermal_frame_count}</span>
      ${done?(r.report_confirmed_at?`<a class="primary" href="${base}/report.html">下载正式报告</a>`:action('confirm','确认报告','','primary'))+
        `<a class="quiet" href="${base}/gas-log.csv">气体日志 CSV</a>`:'<small>停止巡检后可确认并导出</small>'}</div>
      ${r.error||r.capture_failed?`<p class="pt-warning">${esc(r.error||'')}　失败 ${r.capture_failed} 张，请核实缺失项</p>`:''}`);
  }
  function tasks(){
    return `<div class="ops-layout"><section id="patrol-progress" class="glass panel journey"></section>${slot('pt-reports')}${slot('pt-stations')}</div>`;
  }
  function records(){
    return `<div class="ops-layout">${panel('巡检档案','data',slot('pt-filters')+slot('pt-frames'),
      '<a class="quiet" target="_blank" href="/offline">离线工作台 ↗</a>')}${slot('pt-archive')}
      ${panel('浏览器截图','lens',state.shots.length?shotTable(state.shots.map((shot,index)=>({shot,index}))):'暂无本机截图',tag('不计入巡检证据'))}</div>`;
  }
  function maintenance(){
    return `<div class="ops-layout">${slot('pt-health')}${sensorPanel()}${panel('运行设置','maintenance',
      '<a class="quiet" href="/offline" target="_blank">打开离线工作台与高级设置 ↗</a>')}</div>`;
  }
  function paint(){
    const r=current.route;
    const btn=$('patrol-capture');
    if(btn){
      const cam=$('pi-frame')?.dataset.channel;
      btn.disabled=!ready(cam)||current.busy===cam;
      btn.textContent=current.busy===cam?'处理中…':gpu()?'立即识别':'立即抓拍';
      btn.title=ready(cam)?'取当前相机最新帧，重复帧自动跳过':'请先启动巡检并连接相机';
    }
    put('pt-state',!current.connected?'连接中断':active()?'本轮抓拍':'仅预览');
    put('pt-count',active()?unit(r.capture_total,'张'):mode());
    put('pt-metrics',panelTitle('巡检识别','speed',action('maintenance',engine()+' ›','','text-button'))+
      `<div class="pt-metrics">${['rgb1','rgb2'].map(cam=>{
        const f=current.latest?.[cam], pinned=evidenceFor(cam);
        return `<article class="instrument-tile"><h3>${icon('lens',17)}${piChannels[cam]} ${tag(!current.connected?'未连接':current.channels?.[cam]?'在线':'无图像',current.connected&&current.channels?.[cam]?'good':'warn')}</h3>
          ${pinned?preview(pinned):'<p class="note">等待巡检抓拍</p>'}
          ${f?action('detail',latestLabel(f)+' ›',f.capture_id,'text-button pt-current'):''}</article>`;
      }).join('')}</div><small class="pt-foot">${esc(warning()||(!active()?'仅预览 · 已有抓拍为历史记录':'自动识别中 · 保留本轮检出证据，点击缩略图查看标注'))}</small>`);
    put('patrol-incident',incident());
    put('patrol-progress',progress(r));
    put('pt-last',lastResult());
    if(page==='tasks'){
      put('pt-reports',reports(r));
      put('pt-stations',stations(r,current.candidates));
    }
    if(page==='maintenance')put('pt-health',panel('识别服务','speed',
      `<div class="pt-tools">${tag(mode(),gpu()?'good':'warn')} ${esc(inference.gpu?.device_name||'')}
       ${action('mode',gpu()?'切换为仅记录':'启用 GPU 识别',gpu()?'noop':'gpu','primary')}</div>
       <p class="pt-note">${esc(reason()||'模型已就绪')}　${esc(warning())}</p>`));
  }
  function options(items,value){
    return items.map(([k,v])=>`<option value="${esc(k)}" ${String(k)===String(value)?'selected':''}>${esc(v)}</option>`).join('');
  }
  let archiveRequest=0;
  async function loadArchive(){
    const seq=++archiveRequest;
    const all=await api(root+'/history');
    if(seq!==archiveRequest||page!=='data')return;
    history=all;
    if(!all.some(x=>x.batch_id===selected)) selected=all[0]?.batch_id||'';
    put('pt-filters',`<div class="pt-tools"><select id="pt-round" aria-label="巡检轮次">${options(history.map(x=>[x.batch_id,when(x.started_at)+' · '+x.capture_total+' 张']),selected)}</select>
      <select id="pt-camera" aria-label="相机">${options([['','全部相机'],['rgb1','RGB 1'],['rgb2','RGB 2']],camera)}</select>
      <select id="pt-station" aria-label="站点">${options([['','全部站点'],...names.map((x,i)=>[i+1,x])],station)}</select>${action('reload','刷新')}</div>`);
    if(!selected){
      archive=null;
      put('pt-frames','<p class="empty">暂无巡检记录</p>');
      put('pt-archive','');
      return;
    }
    const query=new URLSearchParams({offset});
    if(camera)query.set('camera',camera);
    if(station)query.set('station',station);
    const response=await api(routeUrl(selected)+'?'+query);
    if(seq!==archiveRequest||page!=='data')return;
    archive=response;
    put('pt-frames',`<div class="pt-list">${archive.frames.map(f=>`<div>${preview(f)}
      <small>${esc(when(f.capture_time))}　采集站点 ${esc(f.station_id.split('-').pop())}</small></div>`).join('')||'<p class="empty">没有匹配的抓拍</p>'}</div>
      <div class="pt-tools">${action('prev','上一页','','quiet',!offset)} 第 ${offset/12+1} 页 ${action('next','下一页','','quiet',!archive.more)}</div>`);
    put('pt-archive',`<div class="ops-layout">${reports(archive.route)}${stations(archive.route,archive.candidates)}</div>`);
  }
  let detailCapture;
  async function detail(id){
    const c=await api('/api/v1/results/'+encodeURIComponent(id));
    detailCapture=c;
    const objects=c.result?.objects||[];
    const labels={crack:'裂缝',digital_meter:'数字表',indicator_lights:'指示灯'};
    const meters=objects.filter(o=>o.type==='digital_meter').sort((a,b)=>(a.bbox_xyxy?.[0]||0)-(b.bbox_xyxy?.[0]||0));
    const rows=objects.map((o,i)=>{
      const pos=meters.indexOf(o);
      const label=pos>=0&&meters.length===3?['温度 °C','电压 V','电流 A'][pos]:labels[o.type]||o.class_cn||o.type;
      const input=pos>=0?`<input aria-label="${esc(label)}" type="number" step="any" id="pt-val-${i}" value="${esc(o.raw_text??o.value)}" placeholder="读数待复核">`:
        o.type==='indicator_lights'?`<select aria-label="灯色" id="pt-color-${i}">${options([['unknown','未知色'],['green','绿灯'],['yellow','黄灯'],['red','红灯']],o.color)}</select>
        <select aria-label="灯态" id="pt-light-${i}">${options([['uncertain','待复核'],['on','亮'],['off','灭']],o.status)}</select>`:'';
      return `<tr><td>${esc(label)}</td><td>${o.confidence==null?'—':(o.confidence*100).toFixed(1)+'%'}</td><td>${input}</td></tr>`;
    }).join('');
    const url='/api/v1/captures/'+encodeURIComponent(id);
    dialog('巡检证据 · '+channel(c)+' · '+when(c.capture_time),
      `<div class="pt-detail"><div><img class="evidence" id="pt-photo" src="${url}${c.result?.annotated_image?'/annotated':'/images/0'}" alt="抓拍证据">
      <div class="pt-tools">${action('photo','原图','images/0')}${c.result?.annotated_image?action('photo','标注图','annotated'):''}
      ${action('v4','V4 详情',id)}<a class="quiet" href="${original(id)}" download>下载原图</a></div>
      <p class="pt-note">${esc(id)} · 位置待确认</p></div><div>
      ${c.manually_corrected?tag('已人工修正','good'):''}
      ${rows?`<table><thead><tr><th>目标</th><th>检出置信度</th><th>读数与灯态</th></tr></thead><tbody>${rows}</tbody></table>`:
        esc(c.error|| (c.result?.processing_parameters?.detector?.mode==='noop'?'仅记录，未运行识别':'未检出目标'))}
      <p class="pt-note">${meters.length?'固定控制柜从左至右为温度、电压、电流。无法辨认时请复拍。':''}</p>
      ${c.source_batch_id && c.status==='processed'?`<div class="pt-tools">
        <select id="pt-bind" aria-label="证据站点">${options(names.map((x,i)=>[i+1,x]),objects.some(o=>o.type==='crack')?3:meters.length?6:c.station_id.split('-').pop())}</select>
        ${action('bind','用作本站证据',id)}</div>`:''}
      <div class="pt-tools">${objects.some(o=>['digital_meter','indicator_lights'].includes(o.type))?action('correct','保存读数与灯态',id,'primary'):''}
      ${action('advanced','改框与补录',id)}${action('reprocess','重新识别',id,'quiet',!gpu())}</div>
      ${c.corrections.map(x=>`<p class="pt-note">${esc(when(x.created_at))} · ${esc(x.operator)} · ${esc(x.reason)} ${x.active?'（生效中）':'（历史）'}</p>`).join('')}</div></div>`,true);
  }
  function openV4(id){
    if($('dialog').open)$('dialog').close();
    $('v4-title').textContent='AI 中台 · V4 巡检证据';
    $('v4-frame').src='/static/v4/patrol.html'+(id?'?capture='+encodeURIComponent(id):'');
    $('v4-dialog').showModal();
  }
  function showForm(title,body,save){
    dialog(title,`<form id="pt-form">${body}<button class="primary" type="submit">确认保存</button></form>`);
    $('pt-form').onsubmit=async event=>{
      event.preventDefault();
      const btn=event.currentTarget.querySelector('[type=submit]');
      btn.disabled=true;
      try{
        await save();
        $('dialog').close();
        toast('已保存');
        mount();
      }catch(e){toast(e.message);btn.disabled=false;}
    };
  }
  function receipt(r,n,candidates,uid){
    const old=r.receipts[n];
    const evidence=uid||old?.evidence||candidates?.[n]?.capture_id||'';
    const sample=n===2?r.gas:n===5?r.thermal:null;
    const source=n===2?esc(sample?.summary||'无气体样本'):n===5?thermal(r):'';
    const note=old?.note||'';
    showForm('核实 0'+n+' · '+names[n-1],`${source}
      ${evidence?`<img class="evidence" src="${original(evidence)}" alt="待确认的证据">
      <label class="pt-check"><input id="pt-use" type="checkbox" checked>附上这张抓拍</label>`:''}
      <label>现场核实结果<textarea id="pt-note" maxlength="1000" rows="3" required placeholder="请填写现场结果，缺失项请说明原因">${esc(note)}</textarea></label>`,
      ()=>api(routeUrl(r.batch_id),{action:'receipt',station:n,note:$('pt-note').value,evidence:$('pt-use')?.checked?evidence:'',sample:sample?.sample_key||''}));
  }
  async function click(btn){
    const {patrol:op,id}=btn.dataset;
    const ctx=page==='data'?archive:current;
    const r=ctx?.route;
    if(op==='capture'){
      await api(root+'/capture/'+$('pi-frame').dataset.channel,{});
      toast('已请求最新帧，同一帧只保存一次');
    }else if(op==='detail') await detail(id);
    else if(op==='v4')openV4(id);
    else if(op==='photo')$('pt-photo').src='/api/v1/captures/'+detailCapture.capture_id+'/'+id;
    else if(op==='bind'){
      const n=Number($('pt-bind').value);
      const saved=await api(routeUrl(detailCapture.source_batch_id));
      receipt(saved.route,n,saved.candidates,id);
    }
    else if(op==='advanced')dialog('改框与补录',`<iframe title="复核工作台" src="/offline?capture=${encodeURIComponent(id)}"></iframe>`,true);
    else if(op==='reprocess'){
      if(!confirm('将重新识别原图并停用已有人工修正，历史记录保留。继续吗？'))return;
      await api('/api/v1/results/'+id+'/reprocess',{});
      await detail(id);
    }else if(op==='correct'){
      const objects=structuredClone(detailCapture.result.objects);
      objects.forEach((o,i)=>{
        const input=$('pt-val-'+i);
        if(input){
          if(!input.checkValidity())throw Error('请输入有效数字');
          o.raw_text=input.value||null;
          o.value=input.value===''?null:Number(input.value);
          o.status=input.value===''?'unreadable':'confirmed';
        }
        if($('pt-light-'+i)){
          o.color=$('pt-color-'+i).value;
          o.status=$('pt-light-'+i).value;
          o.indicator_role={red:'fault',green:'run',yellow:'warning'}[o.color]||'unknown';
        }
      });
      await api('/api/v1/results/'+id+'/correction',{operator:'控制中心操作员',reason:'人工核实仪表与灯态',objects},'PATCH');
      await detail(id);
      toast('已保存，报告需重新确认');
    }else if(op==='reload'||op==='prev'||op==='next'){
      offset=op==='reload'?0:Math.max(0,offset+(op==='next'?12:-12));
      await loadArchive();
    }else if(op==='maintenance'||op==='tasks')go(op);
    else if(op==='mode'){
      inference=(await api(runtime,{detector:{mode:id}},'PATCH')).inference;
      toast('已切换到'+mode());
    }else if(op==='station'){
      const uid=r?.receipts?.[id]?.evidence||ctx.candidates?.[id]?.capture_id;
      if(uid)return detail(uid);
      if(page!=='tasks')await go('tasks');
      if(r)receipt(r,Number(id),ctx.candidates);
      else toast('启动巡检后才会有实机记录');
    }else if(op==='select'){
      if(r?.status==='collecting')await api(routeUrl(r.batch_id),{action:'select',station:Number(id)});
    }else if(op==='receipt')receipt(r,Number(id),ctx.candidates);
    else if(op==='team')showForm('填写参赛队名',`<label>队名<input id="pt-team" required maxlength="100" value="${esc(r.team)}"></label>`,
      ()=>api(routeUrl(r.batch_id),{action:'team',team:$('pt-team').value}));
    else if(op==='confirm'){
      if(!r.team)throw Error('请先填写队名');
      if(count(r)!==6)throw Error('请先逐站核实并提交六站回执');
      const missing=[!r.receipts[2].sample&&'气体',!r.receipts[3].evidence&&'裂缝图',!r.receipts[5].sample&&'热像',!r.receipts[6].evidence&&'控制柜图'].filter(Boolean);
      if(!confirm((missing.length?'缺少'+missing.join('、')+'，请核实现场回执。\n':'')+'确认六站结果并生成正式报告？'))return;
      await api('/api/v1/offline-batches/'+r.batch_id+'/confirm-report',{});
      toast('已确认，可下载正式报告');
    }
    if(['select','station','capture','mode','confirm'].includes(op))mount();
  }
  async function poll(seq){
    try{
      const data=await api(root);
      if(seq!==generation)return;
      current=data;
      paint();
      if(Date.now()-lastSettings>5000){
        inference=(await api(runtime)).inference;
        lastSettings=Date.now();
        if(seq===generation)paint();
      }
    }catch(e){
      if(seq===generation){current.connected=false;paint();}
    }finally{
      if(seq===generation)timer=setTimeout(()=>poll(seq),1000);
    }
  }
  function mount(){
    clearTimeout(timer);
    paint();
    poll(++generation);
    if(page==='data')loadArchive().catch(e=>toast(e.message));
  }
  if(liveMode){
    const requested=new URLSearchParams(location.search).get('capture');
    if(requested && /^[a-zA-Z0-9_.-]{1,128}$/.test(requested)){
      window.addEventListener('DOMContentLoaded',()=>detail(requested).catch(e=>toast(e.message)),{once:true});
    }
    document.addEventListener('click',async event=>{
      const button=event.target.closest('[data-patrol]');
      if(!button||button.disabled)return;
      button.disabled=true;
      try{await click(button);}catch(e){toast(e.message);}
      finally{button.disabled=false;if(button.id==='patrol-capture')paint();}
    });
    document.addEventListener('change',event=>{
      if(!['pt-round','pt-station','pt-camera'].includes(event.target.id))return;
      selected=$('pt-round').value;station=$('pt-station').value;camera=$('pt-camera').value;offset=0;
      loadArchive().catch(e=>toast(e.message));
    });
    $('dialog').addEventListener('close',()=>{ $('dialog-content').replaceChildren();mount(); });
  }
  return {views:{monitor,tasks,data:records,maintenance},metrics,mount,openV4};
})();
