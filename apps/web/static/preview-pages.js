/* 各预览页右上角「切换预览页」下拉:页面清单只在这里维护。页面里需有 <select id="pvnav"> 与隐藏的 #project 输入框。 */
(function(){
  'use strict';
  var PAGES=[['/preview/refs','🖼 参考文件'],['/preview/novel','📖 故事原文'],['/preview/workflow','🧭 工作流预览'],
    ['/preview/design','📐 游戏策划'],['/preview/play','🎮 试玩'],['/preview/assets','🎨 美术与音频'],
    ['/preview/worldview','🌍 世界观预览'],['/preview/scenes','🏔 场景预览'],['/preview/characters','👤 人物预览'],
    ['/preview/creatures','🐎 生物预览'],['/preview/props','🗡 道具预览']];
  var nav=document.querySelector('#pvnav');
  if(!nav)return;
  PAGES.forEach(function(p){
    var o=document.createElement('option');o.value=p[0];o.textContent=p[1];o.selected=location.pathname===p[0];nav.appendChild(o);
  });
  nav.onchange=function(){
    var el=document.querySelector('#project'),p=(el&&el.value||'').trim()||'demo';
    location.href=nav.value+'?project='+encodeURIComponent(p);
  };
})();
