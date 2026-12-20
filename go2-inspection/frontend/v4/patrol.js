'use strict';

(async () => {
  const list=document.getElementById('cases');
  const node=(parent,name,text)=>{
    const el=document.createElement(name);
    el.textContent=text;
    parent.append(el);
    return el;
  };
  async function get(path){
    const res=await fetch(path,{cache:'no-store'});
    if(!res.ok)throw Error('证据不可用，请返回数据管理核实');
    return res.json();
  }
  try{
    const uid=new URLSearchParams(location.search).get('capture');
    const status=uid?null:await get('/api/v1/patrol');
    const ids=uid?[uid]:[...new Set(Object.values(status.candidates).map(f=>f.capture_id))];
    list.textContent=uid?'':(status.recording?'本轮巡检':'最近一轮巡检')+(ids.length?'':' · 暂无目标证据');
    for(const id of ids){
      const c=await get('/api/v1/results/'+encodeURIComponent(id));
      const el=node(list,'article','');
      el.className='case';
      const targets=c.result?.objects||[];
      const crack=targets.some(o=>o.type==='crack');
      node(el,'h2',crack?'疑似衬砌裂缝':targets.length?'机电设备检测':'抓拍记录').className='caption';
      node(el,'p',c.camera_id.toUpperCase()+'　'+new Date(c.capture_time).toLocaleString('zh-CN')+'　位置待确认'+(c.manually_corrected?'　人工修正已生效':''));
      const url='/api/v1/captures/'+encodeURIComponent(id);
      const img=node(el,'img','');
      img.alt='巡检证据';
      img.src=url+(c.result?.annotated_image?'/annotated':'/images/0');
      for(const [label,path] of [['原始图像','/images/0'],['标注图像','/annotated']]){
        if(path==='/annotated'&&!c.result?.annotated_image)continue;
        const btn=node(el,'button',label);
        btn.className='secondary';
        btn.onclick=()=>img.src=url+path;
      }
      node(el,'p',targets.map(o=>[o.class_cn||o.type,o.confidence==null?'人工补录':(o.confidence*100).toFixed(1)+'%',
        o.type==='digital_meter'?o.raw_text??o.value??'读数待复核':'',
        o.type==='indicator_lights'?({green:'绿灯',yellow:'黄灯',red:'红灯'}[o.color]||'未知色')+({on:'亮',off:'灭'}[o.status]||'待复核'):''].join(' ')).join('　'));
      node(el,'small','证据编号　'+id);
    }
  }catch(e){list.textContent=e.message;}
})();
