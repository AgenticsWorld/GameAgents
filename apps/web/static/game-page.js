/* 游戏策划 / 试玩 / 美术与音频 / 游戏开发工具四页共用:请求、签字卡、修改浮窗、图片放大 */
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const proj=()=>$('#project').value.trim()||'demo';
$('#project').value=new URLSearchParams(location.search).get('project')
  ||(JSON.parse(localStorage.getItem('webui_prefs')||'{}').project)||'demo';
const fmtSize=n=>n>=1048576?(n/1048576).toFixed(1)+' MB':n>=1024?Math.round(n/1024)+' KB':(n||0)+' B';
const fmtTime=s=>{const d=new Date(typeof s==='number'?s*1000:s);return isNaN(d)?'':d.toLocaleString(I18N.lang==='zh'?'zh-CN':I18N.lang,{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})};
async function call(path,body){
  const r=await fetch('/api/v1'+path,body===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const d=await r.json().catch(()=>({}));
  if(!r.ok)throw new Error(t(d.detail||String(r.status)));
  return d;
}
const P=()=>'/projects/'+encodeURIComponent(proj());
/* 待签字的单子:签字前服务端会检查构建与测试,不满足时原因显示在卡里 */
function renderGates(host,gates,done){
  const key=JSON.stringify((gates||[]).map(g=>g.id));
  if(host.dataset.key===key)return;   // 定时刷新时保留卡片里的报错
  host.dataset.key=key;
  host.replaceChildren(...(gates||[]).map(g=>{
    const d=document.createElement('div');d.className='gatebox';
    d.innerHTML=`<b data-no-i18n>✍️ ${esc(t(g.title))}</b><p data-no-i18n>${esc(g.question)}</p><div class="row"><button class="primary" data-a="签字">${esc(t('签字'))}</button><button data-a="暂缓">${esc(t('暂缓'))}</button><span class="dim">${esc(t('暂缓后可以写修改意见,主创改完会再请你签'))}</span></div><div class="err" role="alert"></div>`;
    d.querySelectorAll('button').forEach(b=>b.onclick=async()=>{
      const all=[...d.querySelectorAll('button')];all.forEach(x=>x.disabled=true);d.querySelector('.err').textContent='';
      try{
        await call('/approvals/'+encodeURIComponent(g.id)+'/answer',{answer:b.dataset.a});
        d.remove();host.dataset.key='';
        if(b.dataset.a==='暂缓')revise({kind:'design',label:g.title});
        done&&done();
      }catch(e){d.querySelector('.err').textContent=e.message;all.forEach(x=>x.disabled=false)}
    });
    return d;
  }));
}
/* 打开右下角修改浮窗;target.kind 决定主创加载哪几份专业规范 */
function revise({kind,id='',file='',label,text}){
  const subject=file?'data/projects/'+proj()+'/'+file:label;
  EditPopup.open({project:proj(),compose:t('修改 ')+(label||subject)+(file&&label?'('+subject+')':'')+'\n'+(text?text+'\n':'')+t('修改意见:'),
    target:{kind,id,files:file?[subject]:[],label:label||subject}});
}
function zoom(src){
  let b=$('#lightbox');
  if(!b){b=document.createElement('div');b.id='lightbox';b.innerHTML='<img alt="">';b.onclick=()=>b.style.display='none';document.body.appendChild(b);
    document.addEventListener('keydown',e=>{if(e.key==='Escape')b.style.display='none'})}
  b.firstChild.src=src;b.style.display='flex';
}
