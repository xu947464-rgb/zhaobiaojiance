
const API='';
let crawlTimer=null,debounceTimer=null,extraFilter={};
const PAGES=['dashboard','projects','open','closed','warning','starred','sources','logs','settings'];

function showPage(name){
  document.querySelectorAll('.page').forEach(p=>p.classList.remove('active'));
  document.querySelectorAll('.nav-item').forEach(n=>n.classList.remove('active'));
  document.getElementById('page-'+name).classList.add('active');
  const idx=PAGES.indexOf(name);
  if(idx>=0) document.querySelectorAll('.nav-item')[idx].classList.add('active');
  if(name==='dashboard') loadDashboard();
  if(name==='projects')  loadProjects();
  if(name==='open')      loadOpenProjects();
  if(name==='closed')    loadClosedProjects();
  if(name==='warning')   loadWarning();
  if(name==='sources')   loadSources();
  if(name==='logs')      loadLogs();
  if(name==='starred')   loadStarred(starFilterMode);
}

async function loadDashboard(){
  try{
    const [stats,trend]=await Promise.all([
      fetch(`${API}/api/stats`).then(r=>r.json()),
      fetch(`${API}/api/stats/trend`).then(r=>r.json()),
    ]);
    document.getElementById('s-total').textContent=stats.total||0;
    document.getElementById('s-open').textContent=stats.open||0;
    document.getElementById('s-closed').textContent=stats.closed||0;
    document.getElementById('s-today').textContent=stats.today||0;
    document.getElementById('s-high').textContent=stats.high_score||0;
    if(stats.last_crawl) document.getElementById('lastCrawlTime').textContent=`最近采集：${stats.last_crawl.started_at||'-'}  新增${stats.last_crawl.total_saved||0}条`;
    renderTrend(trend.trend||[]);
    renderScoreDist(trend.score_dist||{});
    renderBarChart('sourceChart',stats.by_source||[],'#2563eb');
    renderBarChart('regionChart',stats.by_region||[],'#059669');
    renderBarChart('kwChart',trend.by_keyword||[],'#7c3aed');
    const r2=await fetch(`${API}/api/projects?min_score=7&sort=ai_score&size=6`).then(r=>r.json());
    document.getElementById('topProjects').innerHTML=r2.items?.length?r2.items.map(p=>cardHTML(p)).join(''):'<div class="empty">暂无高评分项目</div>';
    loadWarningBanner();
    loadQualityPanel();
    loadStarredBadge();
  }catch(e){console.error(e);}
}

async function loadWarningBanner(){
  try{
    const d=await fetch(`${API}/api/deadline/warning?days=7`).then(r=>r.json());
    const items=d.items||[];
    const badge=document.getElementById('warnBadge');
    if(items.length){
      badge.style.display='inline';badge.textContent=items.length;
      document.getElementById('warnBanner').classList.add('show');
      document.getElementById('warnText').textContent=`${items.length} 个项目即将在7天内截止`;
      document.getElementById('warnItems').innerHTML=items.slice(0,4).map(p=>`<span class="warn-tag" onclick="openProject(${p.id})">${p.title.slice(0,16)}... (${p.deadline})</span>`).join('');
    }else{badge.style.display='none';document.getElementById('warnBanner').classList.remove('show');}
  }catch(e){}
}

function renderTrend(data){
  const el=document.getElementById('trendChart');
  if(!data.length){el.innerHTML='<div style="color:var(--text3);font-size:12px">暂无数据</div>';return;}
  const max=Math.max(...data.map(d=>d.count),1);
  el.innerHTML=data.map(d=>{
    const h=Math.max(8,Math.round(d.count/max*72));
    return `<div class="trend-bar-wrap"><div class="trend-num">${d.count||''}</div><div class="trend-bar" style="height:${h}px" title="${d.day}: ${d.count}条"></div><div class="trend-label">${d.day?d.day.slice(5):''}</div></div>`;
  }).join('');
}

function renderScoreDist(dist){
  const el=document.getElementById('scoreDist');
  const data=[{lbl:'9-10',val:dist.s9||0,color:'#059669'},{lbl:'7-8',val:dist.s7||0,color:'#2563eb'},{lbl:'5-6',val:dist.s5||0,color:'#7c3aed'},{lbl:'1-4',val:dist.s3||0,color:'#d97706'},{lbl:'未评',val:dist.s0||0,color:'#e5e7eb'}];
  const max=Math.max(...data.map(d=>d.val),1);
  el.innerHTML=data.map(d=>{
    const h=Math.max(4,Math.round(d.val/max*52));
    return `<div class="score-col"><div class="score-num">${d.val||''}</div><div class="score-bar" style="height:${h}px;background:${d.color}"></div><div class="score-lbl">${d.lbl}</div></div>`;
  }).join('');
}

function renderBarChart(id,data,color){
  const el=document.getElementById(id);if(!el)return;
  if(!data.length){el.innerHTML='<div style="color:var(--text3);font-size:12px;padding:8px 0">暂无数据</div>';return;}
  const max=Math.max(...data.map(d=>d.count||d.cnt||0),1);
  el.innerHTML=data.slice(0,8).map(d=>{
    const cnt=d.count||d.cnt||0;
    const name=d.name||d.keyword||d.source||'未知';
    return `<div class="bar-item"><span class="bar-name" title="${name}">${name}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.round(cnt/max*100)}%;background:${color}"></div></div><span class="bar-cnt">${cnt}</span></div>`;
  }).join('');
}

function gotoList(filter){
  extraFilter=filter;
  if(filter.status) document.getElementById('filterStatus').value=filter.status;
  else document.getElementById('filterStatus').value='';
  if(filter.min_score) document.getElementById('filterScore').value=filter.min_score;
  else document.getElementById('filterScore').value='0';
  let tip=filter.status==='open'?'正在招标':filter.status==='closed'?'已结束':filter.date==='today'?'今日新增':filter.min_score?`AI评分≥${filter.min_score}分`:'';
  const tipEl=document.getElementById('activeFilterTip');
  if(tip){document.getElementById('activeFilterText').textContent='筛选：'+tip;tipEl.classList.add('show');}
  else tipEl.classList.remove('show');
  showPage('projects');
}
function clearListFilter(){extraFilter={};document.getElementById('filterStatus').value='';document.getElementById('filterScore').value='0';document.getElementById('activeFilterTip').classList.remove('show');loadProjects();}
function debounceLoad(){clearTimeout(debounceTimer);debounceTimer=setTimeout(()=>loadProjects(),400);}

async function loadProjects(page){
  const p=page||1;
  const params=new URLSearchParams({status:document.getElementById('filterStatus')?.value||'',sort:document.getElementById('filterSort')?.value||'created_at',min_score:document.getElementById('filterScore')?.value||0,min_budget:document.getElementById('filterBudget')?.value||0,keyword:document.getElementById('filterKw')?.value||'',page:p,size:15});
  if(extraFilter.date==='today') params.set('date_filter','today');
  const el=document.getElementById('projectList');
  el.innerHTML='<div class="loading">加载中...</div>';
  try{
    const d=await fetch(`${API}/api/projects?${params}`).then(r=>r.json());
    if(!d.items?.length){el.innerHTML='<div class="empty">暂无符合条件的数据</div>';document.getElementById('pagination').innerHTML='';return;}
    const kw=document.getElementById('filterKw')?.value||'';
    el.innerHTML=d.items.map(it=>cardHTML(it,false,false,kw)).join('');
    renderPagination('pagination',d,loadProjects);
  }catch(e){el.innerHTML='<div class="empty">加载失败，请确认后端服务正在运行</div>';}
}

async function loadOpenProjects(page){
  const p=page||1;
  const params=new URLSearchParams({status:'open',sort:'ai_score',keyword:document.getElementById('filterOpenKw')?.value||'',min_score:document.getElementById('filterOpenScore')?.value||0,region:document.getElementById('filterOpenRegion')?.value||'',page:p,size:15});
  const el=document.getElementById('openList');
  el.innerHTML='<div class="loading">加载中...</div>';
  try{
    const d=await fetch(`${API}/api/projects?${params}`).then(r=>r.json());
    if(!d.items?.length){el.innerHTML='<div class="empty">暂无正在招标的项目</div>';return;}
    el.innerHTML=d.items.map(it=>cardHTML(it)).join('');
    renderPagination('openPagination',d,loadOpenProjects);
  }catch(e){el.innerHTML='<div class="loading">加载失败</div>';}
}

async function loadClosedProjects(page){
  const p=page||1;
  const params=new URLSearchParams({status:'closed',sort:'ai_score',page:p,size:15});
  const el=document.getElementById('closedList');
  el.innerHTML='<div class="loading">加载中...</div>';
  try{
    const d=await fetch(`${API}/api/projects?${params}`).then(r=>r.json());
    if(!d.items?.length){el.innerHTML='<div class="empty">暂无已结束项目</div>';return;}
    el.innerHTML=d.items.map(it=>cardHTML(it,false,true)).join('');
    renderPagination('closedPagination',d,loadClosedProjects);
  }catch(e){el.innerHTML='<div class="loading">加载失败</div>';}
}

async function loadWarning(){
  const days=document.getElementById('warnDays')?.value||3;
  const el=document.getElementById('warningList');
  el.innerHTML='<div class="loading">加载中...</div>';
  try{
    const d=await fetch(`${API}/api/deadline/warning?days=${days}`).then(r=>r.json());
    if(!d.items?.length){el.innerHTML='<div class="empty">暂无即将截止的项目 🎉</div>';return;}
    el.innerHTML=d.items.map(p=>cardHTML(p,true)).join('');
  }catch(e){el.innerHTML='<div class="loading">加载失败</div>';}
}

async function loadSources(){
  try{
    const d=await fetch(`${API}/api/stats/sources`).then(r=>r.json());
    const colors=['#2563eb','#059669','#d97706','#7c3aed','#dc2626','#0891b2','#65a30d','#db2777','#ea580c'];
    document.getElementById('srcTableBody').innerHTML=(d.items||[]).map((r,i)=>`<tr><td><span class="src-dot" style="background:${colors[i%colors.length]}"></span>${r.source}</td><td style="color:var(--green);font-weight:${r.today>0?600:400}">${r.today||0}</td><td>${r.week||0}</td><td style="font-weight:600">${r.total||0}</td></tr>`).join('');
  }catch(e){}
}

function cardHTML(p,urgent,showAnalysis,highlightKw){
  urgent=urgent||false; showAnalysis=showAnalysis||false; highlightKw=highlightKw||'';
  var statusTag=p.status==='open'?'<span class="tag tag-open">招标中</span>':p.status==='closed'?'<span class="tag tag-closed">已结束</span>':'<span class="tag tag-unknown">待确认</span>';
  var scoreClass=p.ai_score>=7?' high':'';
  var scoreTag=p.ai_score>0?('<span class="tag tag-score'+scoreClass+'">'+p.ai_score+'分</span>'):'';
  var urgentTag=urgent?'<span class="tag tag-urgent">⏰ 即将截止</span>':'';
  var title=p.title||'';
  if(highlightKw&&highlightKw.length>1){
    try{title=title.replace(new RegExp(highlightKw.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),'gi'),'<mark>$&</mark>');}catch(e){}
  }
  var deadlineHTML='';
  if(p.deadline&&p.deadline!=='未知'){
    var daysLeft=Math.ceil((new Date(p.deadline)-new Date())/(1000*86400));
    var cls=daysLeft<=3?'urgent-deadline':'';
    var daysTip=(daysLeft>=0&&daysLeft<=7)?' ('+daysLeft+'天后)':'';
    deadlineHTML='<span class="'+cls+'">⏰ '+p.deadline+daysTip+'</span>';
  }
  var budgetStr=p.budget_num>0?(p.budget_num+'万'):(p.budget||'未知');
  var regionStr=p.region?('<span>📍 '+p.region+'</span>'):'';
  var buyerStr=p.buyer?('<span>🏢 '+(p.buyer.slice(0,20))+'</span>'):'';
  var dateStr=p.pub_date?('<span>📅 '+p.pub_date+'</span>'):'';
  var sourceStr='<span style="color:var(--text3)">📌 '+(p.source||'-')+'</span>';
  var kwStr=p.keyword?('<div class="pc-tags"><span class="tag tag-kw">'+p.keyword+'</span></div>'):'';
  var analysisHTML='';
  if(showAnalysis&&(p.price_advice||p.competency)){
    analysisHTML='<div class="pc-ai"><div class="ai-cell"><div class="ai-lbl">价格策略</div><div class="ai-val">'+(p.price_advice||'-')+'</div></div><div class="ai-cell"><div class="ai-lbl">技术得分点</div><div class="ai-val">'+(p.tech_points||'-')+'</div></div><div class="ai-cell"><div class="ai-lbl">我方竞争力</div><div class="ai-val '+compClass(p.competency)+'">'+(p.competency||'-')+'</div></div></div>';
  }
  var urgentClass=urgent?' urgent':'';
  var starIcon = p.is_starred ? '★' : '☆';
  var starStyle = p.is_starred ? 'color:#f59e0b;' : 'color:#d1d5db;';
  return '<div class="project-card'+urgentClass+'" style="position:relative">'
    +'<span onclick="event.stopPropagation();toggleStar('+p.id+',this)" style="position:absolute;top:10px;right:10px;cursor:pointer;font-size:16px;'+starStyle+'z-index:1">'+starIcon+'</span>'
    +'<div style="cursor:pointer;padding-right:20px" onclick="openProject('+p.id+')">'
    +'<div class="pc-top"><div class="pc-title">'+title+'</div>'
    +'<div class="pc-badges">'+statusTag+scoreTag+urgentTag+'</div></div>'
    +'<div class="pc-meta"><span>💰 '+budgetStr+'</span>'
    +regionStr+buyerStr+deadlineHTML+dateStr+sourceStr+'</div>'
    +kwStr+analysisHTML+'</div></div>';
}
function compClass(t){if(!t)return'';if(t.includes('强'))return'comp-strong';if(t.includes('中'))return'comp-mid';if(t.includes('弱'))return'comp-weak';return'';}

function renderPagination(id,data,fn){
  const el=document.getElementById(id);
  if(data.pages<=1){el.innerHTML='';return;}
  let html='';
  if(data.page>1) html+=`<button class="page-btn" onclick="${fn.name}(${data.page-1})">‹</button>`;
  const s=Math.max(1,data.page-2),e=Math.min(data.pages,data.page+2);
  for(let i=s;i<=e;i++) html+=`<button class="page-btn${i===data.page?' active':''}" onclick="${fn.name}(${i})">${i}</button>`;
  if(data.page<data.pages) html+=`<button class="page-btn" onclick="${fn.name}(${data.page+1})">›</button>`;
  html+=`<span class="page-info">共${data.total}条</span>`;
  el.innerHTML=html;
}

async function openProject(id){
  document.getElementById('modalOverlay').classList.add('open');
  document.getElementById('modalBody').innerHTML='<div class="loading">加载中...</div>';
  try{
    var p=await fetch(API+'/api/project/'+id).then(r=>r.json());
    var a=p.analysis||{};
    var daysLeft=null;
    if(p.deadline&&p.deadline!=='未知') daysLeft=Math.ceil((new Date(p.deadline)-new Date())/(1000*86400));
    var statusBadge=p.status==='open'?'<span class="tag tag-open">招标中</span>':p.status==='closed'?'<span class="tag tag-closed">已结束</span>':'<span class="tag tag-unknown">待确认</span>';
    var scoreBadge=p.ai_score>0?('<span class="tag tag-score'+(p.ai_score>=7?' high':'')+'">'+p.ai_score+'/10分</span>'):'';
    var kwBadge=p.keyword?('<span class="tag tag-kw">'+p.keyword+'</span>'):'';
    var urgBadge=(daysLeft!==null&&daysLeft<=7)?('<span class="tag tag-urgent">⏰ '+daysLeft+'天后截止</span>'):'';
    var urlBtn=p.url?('<a href="'+p.url+'" target="_blank" class="btn btn-primary" style="margin-bottom:14px;height:32px">查看原文 →</a>'):'';
    var starLabel=p.is_starred?'★ 已标星':'☆ 标星';
    var trackBtns='<div style="display:flex;gap:6px;margin-bottom:14px;flex-wrap:wrap">'
      +(urlBtn?urlBtn:'')
      +'<button onclick="toggleStarModal('+p.id+')" style="height:32px;padding:0 12px;border:1px solid #fde68a;background:#fffbeb;color:#92400e;border-radius:7px;cursor:pointer;font-size:12px" id="starBtnModal">'+starLabel+'</button>'
      +'<select onchange="setTrackStatus('+p.id+',this.value)" style="height:32px;padding:0 10px;border:1px solid var(--border);border-radius:7px;font-size:12px;color:var(--text)" id="trackSelect">'
      +'<option value="">跟踪状态</option>'
      +'<option value="待评估">待评估</option>'
      +'<option value="准备投标">准备投标</option>'
      +'<option value="已投标">已投标</option>'
      +'<option value="中标">中标</option>'
      +'<option value="未中标">未中标</option>'
      +'<option value="放弃">放弃</option>'
      +'</select>'
      +'</div>';
    urlBtn = '';
    var analysisBox='';
    if(a.price_advice){
      var suggBox=a.suggestion?('<div style="margin-top:10px;padding:10px;background:#fff;border-radius:7px;border:1px solid var(--border)"><div style="font-size:10px;color:var(--text3);margin-bottom:3px">核心建议</div><div style="font-size:12px">'+a.suggestion+'</div></div>'):'';
      analysisBox='<div class="analysis-box"><h3>AI 中标分析</h3><div class="analysis-grid">'
        +'<div class="ana-item"><div class="ana-lbl">价格策略</div><div class="ana-val">'+a.price_advice+'</div></div>'
        +'<div class="ana-item"><div class="ana-lbl">资质门槛</div><div class="ana-val">'+a.qualification+'</div></div>'
        +'<div class="ana-item"><div class="ana-lbl">技术得分点</div><div class="ana-val">'+a.tech_points+'</div></div>'
        +'<div class="ana-item"><div class="ana-lbl">竞争力</div><div class="ana-val '+compClass(a.competency)+'">'+a.competency+'</div></div>'
        +'</div>'+suggBox+'</div>';
    }
    document.getElementById('modalBody').innerHTML=
      '<h2>'+p.title+'</h2>'
      +'<div style="display:flex;gap:6px;margin-bottom:14px;flex-wrap:wrap">'+statusBadge+scoreBadge+kwBadge+urgBadge+'</div>'
      +'<div class="info-grid">'
      +'<div class="info-item"><div class="info-lbl">采购单位</div><div class="info-val">'+(p.buyer||'未知')+'</div></div>'
      +'<div class="info-item"><div class="info-lbl">地区</div><div class="info-val">'+(p.region||'未知')+'</div></div>'
      +'<div class="info-item"><div class="info-lbl">预算金额</div><div class="info-val">'+(p.budget||'未知')+'</div></div>'
      +'<div class="info-item"><div class="info-lbl">截止日期</div><div class="info-val">'+(p.deadline||'未知')+'</div></div>'
      +'<div class="info-item"><div class="info-lbl">发布时间</div><div class="info-val">'+(p.pub_date||'未知')+'</div></div>'
      +'<div class="info-item"><div class="info-lbl">数据来源</div><div class="info-val">'+(p.source||'-')+'</div></div>'
      +'<div class="info-item"><div class="info-lbl">采集时间</div><div class="info-val">'+(p.created_at||'-')+'</div></div>'
      +'<div class="info-item"><div class="info-lbl">AI评分理由</div><div class="info-val">'+(p.ai_reason||'-')+'</div></div>'
      +'</div>'+trackBtns+analysisBox;
  }catch(e){document.getElementById('modalBody').innerHTML='<p>加载失败</p>';}
}
function closeModal(e){if(e.target===document.getElementById('modalOverlay'))closeModalDirect();}
function closeModalDirect(){document.getElementById('modalOverlay').classList.remove('open');}

async function startCrawl(keywords){
  var btn=document.getElementById('crawlBtn');
  btn.disabled=true; btn.textContent='采集中...';
  document.getElementById('crawlProgress').style.display='block';
  document.getElementById('progressFill').style.width='0%';
  document.getElementById('crawlNew').textContent='0';
  document.getElementById('crawlDup').textContent='0';
  document.getElementById('crawlRaw').textContent='0';
  try{
    var resp=await fetch(API+'/api/crawl/start',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({keywords:keywords||null})});
    if(resp.status===400){
      await fetch(API+'/api/crawl/reset',{method:'POST',credentials:'include'});
      await new Promise(r=>setTimeout(r,600));
      resp=await fetch(API+'/api/crawl/start',{method:'POST',
        headers:{'Content-Type':'application/json'},
        body:JSON.stringify({keywords:keywords||null,force:true})});
    }
    var result=await resp.json();
    if(resp.ok){
      document.getElementById('progressText').textContent='采集已启动...';
      crawlTimer=setInterval(pollCrawlStatus,2000);
    }else{
      alert('启动失败: '+(result.error||'未知错误'));
      btn.disabled=false; btn.textContent='▶ 开始采集';
    }
  }catch(e){
    alert('连接失败，请确认服务正在运行');
    btn.disabled=false; btn.textContent='▶ 开始采集';
  }}

async function pollCrawlStatus(){
  try{
    const d=await fetch(`${API}/api/crawl/status`).then(r=>r.json());
    document.getElementById('progressFill').style.width=d.progress+'%';
    document.getElementById('crawlNew').textContent=d.new||0;
    document.getElementById('crawlDup').textContent=d.dup||0;
    document.getElementById('crawlRaw').textContent=d.raw||0;
    document.getElementById('progressText').textContent=d.current_kw?`「${d.current_kw}」← ${d.current_source||''}  ${d.progress}%`:'采集中...';
    const log=d.log||[];
    const logEl=document.getElementById('crawlLog');
    logEl.innerHTML=log.slice(-8).map(l=>`<div>${l}</div>`).join('');
    logEl.scrollTop=logEl.scrollHeight;
    if(!d.running){
      clearInterval(crawlTimer);
      document.getElementById('crawlBtn').disabled=false;
      document.getElementById('crawlBtn').textContent='▶ 开始采集';
      document.getElementById('progressText').textContent=d.summary||'采集完成';
      setTimeout(()=>{document.getElementById('crawlProgress').style.display='none';},5000);
      loadDashboard();
    }
  }catch(e){}
}

async function loadLogs(){
  try{
    const logs=await fetch(`${API}/api/crawl/logs`).then(r=>r.json());
    const el=document.getElementById('logsContainer');
    if(!logs.length){el.innerHTML='<div class="empty">暂无采集记录</div>';return;}
    el.innerHTML=logs.map(function(l){
    var finStr=l.finished_at?('<div style="margin-top:6px;font-size:11px;color:var(--text3)">完成：'+l.finished_at+'</div>'):'';
    var tagClass=l.status==='done'?'tag-open':'tag-unknown';
    var tagLabel=l.status==='done'?'完成':'运行中';
    return '<div class="log-card"><div class="log-header"><span style="font-size:13px;font-weight:500">'+(l.started_at||'-')+'</span><span class="tag '+tagClass+'">'+tagLabel+'</span></div><div class="log-stats"><div class="log-stat-item"><div class="ls-lbl">原始采集</div><div class="ls-val">'+(l.total_raw||0)+' 条</div></div><div class="log-stat-item"><div class="ls-lbl">新增入库</div><div class="ls-val" style="color:var(--green)">'+(l.total_saved||0)+' 条</div></div><div class="log-stat-item"><div class="ls-lbl">去重过滤</div><div class="ls-val" style="color:var(--amber)">'+(l.total_dup||0)+' 条</div></div></div>'+finStr+'</div>';
  }).join('');
  }catch(e){}
}

async function saveApiKey(){
  const key=document.getElementById('apiKeyInput').value.trim();if(!key)return;
  try{
    const r=await fetch(`${API}/api/config/apikey`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key})}).then(r=>r.json());
    if(r.message){document.getElementById('apiDot').style.background='#059669';document.getElementById('apiStatus').textContent='已配置';alert(r.message);}
    else alert(r.error||'设置失败');
  }catch(e){alert('请求失败');}
}

async function saveCrawlKeywords(){
  const kws=document.getElementById('kwArea').value.split('\n').map(k=>k.trim()).filter(Boolean);
  if(!kws.length){alert('关键词不能为空');return;}
  try{const r=await fetch(`${API}/api/config/keywords`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({keywords:kws})}).then(r=>r.json());alert(r.message||'保存成功');}
  catch(e){alert('保存失败');}
}

function startCrawlWithKeywords(){
  const kws=document.getElementById('kwArea').value.split('\n').map(k=>k.trim()).filter(Boolean);
  if(!kws.length){alert('请填写关键词');return;}
  startCrawl(kws);showPage('dashboard');
}

async function saveSchedule(){
  const enabled=document.getElementById('scheduleEnabled').checked;
  const hour=document.getElementById('scheduleHour').value;
  const interval=document.getElementById('scheduleInterval').value;
  try{
    await fetch(`${API}/api/schedule/config`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled,hour:parseInt(hour),interval_hours:parseInt(interval)})});
    document.getElementById('scheduleStatus').textContent=enabled?(interval>0?`每${interval}小时采集`:`每天${hour}:00自动采集`):'已关闭';
  }catch(e){}
}

async function loadScheduleConfig(){
  try{
    const d=await fetch(`${API}/api/schedule/config`).then(r=>r.json());
    document.getElementById('scheduleEnabled').checked=d.enabled;
    document.getElementById('scheduleHour').value=d.hour||'8';
    document.getElementById('scheduleInterval').value=d.interval_hours||'0';
    document.getElementById('scheduleStatus').textContent=d.enabled?(d.interval_hours>0?`每${d.interval_hours}小时采集`:`每天${d.hour}:00自动采集`):'已关闭';
  }catch(e){}
}

async function clearAllData(){
  if(!confirm('确定清空全部数据？不可恢复！'))return;
  if(!confirm('再次确认：将删除所有项目、AI分析、采集日志。继续？'))return;
  try{const r=await fetch(`${API}/api/projects/delete_all`,{method:'DELETE'}).then(r=>r.json());alert(r.message);loadDashboard();}
  catch(e){alert('操作失败');}
}

// ── 我的跟踪 ──
async function resetCrawlStatus(){
  try{
    await fetch(API+'/api/crawl/reset',{method:'POST',credentials:'include'});
    document.getElementById('crawlBtn').disabled=false;
    document.getElementById('crawlBtn').textContent='▶ 开始采集';
    document.getElementById('crawlProgress').style.display='none';
    document.getElementById('progressFill').style.width='0%';
    clearInterval(crawlTimer);
  }catch(e){ alert('重置失败'); }
}
async function loadStarredBadge(){
  try{
    var d=await fetch(API+'/api/projects/tracked?type=starred',{credentials:'include'}).then(r=>r.json());
    var badge=document.getElementById('starBadge');
    if(d.items&&d.items.length){badge.style.display='inline';badge.textContent=d.items.length;}
    else badge.style.display='none';
  }catch(e){}
}
async function loadStarred(type){
  type=type||'starred';
  var el=document.getElementById('starredList');
  el.innerHTML='<div class="loading">加载中...</div>';
  try{
    var d=await fetch(API+'/api/projects/tracked?type='+type).then(r=>r.json());
    if(!d.items||!d.items.length){el.innerHTML='<div class="empty">暂无'+(type==='starred'?'标星':'跟踪')+'项目<br><small style="color:var(--text3)">在项目卡片右上角点击 ☆ 标星</small></div>';return;}
    el.innerHTML=d.items.map(function(p){return cardHTML(p);}).join('');
    var badge=document.getElementById('starBadge');
    if(d.items.length){badge.style.display='inline';badge.textContent=d.items.length;}
  }catch(e){el.innerHTML='<div class="loading">加载失败</div>';}
}

var starFilterMode='starred';
function toggleStarFilter(){
  starFilterMode=starFilterMode==='starred'?'tracked':'starred';
  document.getElementById('starFilterBtn').textContent=starFilterMode==='starred'?'显示全部跟踪':'只看标星';
  loadStarred(starFilterMode);
}

async function toggleStar(id,el){
  var isNowStar=el.textContent==='☆';
  try{
    await fetch(API+'/api/project/'+id+'/track',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({is_starred:isNowStar?1:0})});
    el.textContent=isNowStar?'★':'☆';
    el.style.color=isNowStar?'#f59e0b':'#d1d5db';
    if(isNowStar){
      var badge=document.getElementById('starBadge');
      badge.style.display='inline';
      badge.textContent=parseInt(badge.textContent||'0')+1;
    }
  }catch(e){}
}

async function toggleStarModal(id){
  var btn=document.getElementById('starBtnModal');
  var isNowStar=btn.textContent.trim()==='☆ 标星';
  try{
    await fetch(API+'/api/project/'+id+'/track',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({is_starred:isNowStar?1:0})});
    btn.textContent=isNowStar?'★ 已标星':'☆ 标星';
  }catch(e){}
}

async function setTrackStatus(id,status){
  if(!status)return;
  try{
    await fetch(API+'/api/project/'+id+'/track',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({track_status:status})});
  }catch(e){}
}

// ── 数据质量 ──
async function loadQualityPanel(){
  try{
    var d=await fetch(API+'/api/stats/quality',{credentials:'include'}).then(r=>r.json());
    if(!d.total){document.getElementById('qualityPanel').innerHTML='<div style="color:var(--text3);font-size:12px;grid-column:1/-1">暂无数据</div>';return;}
    var pct=function(n){return d.total?Math.round(n/d.total*100):0;};
    document.getElementById('qualityPanel').innerHTML=
      qCell('AI已评分',d.has_ai,d.total,'#2563eb')
      +qCell('有预算',d.has_budget,d.total,'#059669')
      +qCell('有截止日',d.has_deadline,d.total,'#d97706')
      +qCell('有采购方',d.has_buyer,d.total,'#7c3aed')
      +'<div style="grid-column:1/-1;display:flex;align-items:center;gap:10px;padding-top:4px">'
      +'<span style="font-size:11px;color:var(--text2)">数据完整度</span>'
      +'<div style="flex:1;height:6px;background:#f3f4f6;border-radius:3px;overflow:hidden">'
      +'<div style="height:100%;background:var(--blue);border-radius:3px;width:'+d.quality_score+'%"></div>'
      +'</div>'
      +'<span style="font-size:12px;font-weight:600;color:var(--blue)">'+d.quality_score+'%</span>'
      +(d.no_score>0?'<span style="font-size:11px;color:var(--amber)">'+d.no_score+'条待评分</span>':'')
      +'</div>';
  }catch(e){}
}
function qCell(label,n,total,color){
  var pct=total?Math.round(n/total*100):0;
  return '<div style="background:#f9fafb;border-radius:8px;padding:8px 10px">'
    +'<div style="font-size:18px;font-weight:700;color:'+color+'">'+pct+'%</div>'
    +'<div style="font-size:11px;color:var(--text2)">'+label+'</div>'
    +'<div style="font-size:10px;color:var(--text3)">'+n+'/'+total+'</div>'
    +'</div>';
}

async function reanalyzeProjects(){
  try{
    var r=await fetch(API+'/api/projects/reanalyze',{method:'POST'}).then(r=>r.json());
    alert(r.message);
  }catch(e){alert('启动失败');}
}

async function updateStatus(){
  try{
    var r=await fetch(API+'/api/projects/update_status',{method:'POST'}).then(r=>r.json());
    alert(r.message);
  }catch(e){alert('启动失败');}
}

loadDashboard();
loadScheduleConfig();
setInterval(()=>{if(document.getElementById('page-dashboard').classList.contains('active'))loadDashboard();},30000);

// ── 账号管理 ──
var currentUserRole = 'user';

// 页面初始化时获取角色
fetch('/api/me',{credentials:'include'}).then(r=>r.json()).then(function(d){
  if(d.logged_in){
    document.getElementById('currentUser').textContent = d.username;
    currentUserRole = d.role || 'user';
    if(d.role === 'admin'){
      document.getElementById('userMgmtGroup').style.display = 'block';
      loadUserList();
    }
  } else {
    window.location.href = '/login';
  }
}).catch(function(){});

async function doLogout(){
  if(!confirm('确定退出登录？')) return;
  try{
    await fetch('/api/logout',{method:'POST',credentials:'include'});
    window.location.href = '/login';
  }catch(e){ window.location.href = '/login'; }
}

async function loadUserList(){
  try{
    var d = await fetch('/api/users',{credentials:'include'}).then(function(r){return r.json();});
    var users = d.users || [];
    var container = document.getElementById('userList');
    container.innerHTML = '';
    if(!users.length){
      container.innerHTML = '<div style="color:var(--text3);font-size:12px">暂无用户</div>';
      return;
    }
    var me = document.getElementById('currentUser').textContent;
    users.forEach(function(u){
      var initials = u.username.slice(0,1).toUpperCase();
      var roleClass = u.role==='admin'?'role-admin':'role-user';
      var roleLabel = u.role==="admin"?"管理员":"普通用户";
      var lastLogin = u.last_login ? u.last_login.slice(0,16) : "从未登录";
      var isSelf = (u.username === me);

      // 主行
      var row = document.createElement('div');
      row.className = 'user-row';
      row.id = 'urow-'+u.id;
      row.innerHTML =
        '<div class="user-avatar">'+initials+'</div>'
        +'<div class="user-info">'
          +'<div class="user-name">'+u.username+' <span class="role-badge '+roleClass+'">'+roleLabel+'</span></div>'
          +'<div class="user-meta">上次登录：'+lastLogin+'</div>'
        +'</div>'
        +'<div class="user-actions" id="uact-'+u.id+'"></div>';
      container.appendChild(row);

      // 操作按钮
      var actEl = document.getElementById('uact-'+u.id);
      var editBtn = document.createElement('button');
      editBtn.className='btn btn-ghost';
      editBtn.style.cssText='height:26px;font-size:11px';
      editBtn.textContent="编辑";
      editBtn.onclick = function(){ toggleEditUser(u.id, u.username, u.role); };
      actEl.appendChild(editBtn);
      if(!isSelf){
        var delBtn = document.createElement('button');
        delBtn.className='btn btn-danger';
        delBtn.style.cssText='height:26px;font-size:11px;border:1px solid #fecaca';
        delBtn.textContent="删除";
        delBtn.onclick = function(){ deleteUser(u.id, u.username); };
        actEl.appendChild(delBtn);
      }

      // 编辑行
      var editRow = document.createElement('div');
      editRow.className = 'user-edit-row';
      editRow.id = 'uedit-'+u.id;

      var pwdInput = document.createElement('input');
      pwdInput.type='password'; pwdInput.placeholder='新密码（留空不修改）';
      pwdInput.id='upwd-'+u.id; pwdInput.style.width='160px';

      var roleSelect = document.createElement('select');
      roleSelect.id='urole-'+u.id;
      var optUser = document.createElement('option');
      optUser.value='user'; optUser.textContent="普通用户";
      if(u.role==='user') optUser.selected=true;
      var optAdmin = document.createElement('option');
      optAdmin.value='admin'; optAdmin.textContent="管理员";
      if(u.role==='admin') optAdmin.selected=true;
      roleSelect.appendChild(optUser); roleSelect.appendChild(optAdmin);

      var saveBtn = document.createElement('button');
      saveBtn.className='btn btn-primary'; saveBtn.style.cssText='height:28px;font-size:11px';
      saveBtn.textContent="保存";
      saveBtn.onclick = function(){ saveUser(u.id); };

      var cancelBtn = document.createElement('button');
      cancelBtn.className='btn btn-ghost'; cancelBtn.style.cssText='height:28px;font-size:11px';
      cancelBtn.textContent="取消";
      cancelBtn.onclick = function(){ toggleEditUser(u.id); };

      editRow.appendChild(pwdInput);
      editRow.appendChild(roleSelect);
      editRow.appendChild(saveBtn);
      editRow.appendChild(cancelBtn);
      container.appendChild(editRow);
    });
  }catch(e){ console.error('loadUserList error:', e); }
}

function toggleEditUser(uid, username, role){
  var row = document.getElementById('uedit-'+uid);
  if(!row) return;
  var isOpen = row.classList.contains('open');
  // 关闭所有
  document.querySelectorAll('.user-edit-row').forEach(function(r){ r.classList.remove('open'); });
  if(!isOpen) row.classList.add('open');
}

async function saveUser(uid){
  var pwd = document.getElementById('upwd-'+uid).value.trim();
  var role = document.getElementById('urole-'+uid).value;
  if(pwd && pwd.length < 6){ alert('密码至少6位'); return; }
  try{
    var r = await fetch('/api/users/'+uid,{
      method:'PUT', credentials:'include',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({password:pwd, role:role})
    }).then(r=>r.json());
    if(r.message){ alert(r.message); loadUserList(); }
    else alert(r.error||'保存失败');
  }catch(e){ alert('请求失败'); }
}

async function deleteUser(uid, username){
  if(!confirm('确定删除用户「'+username+'」？')) return;
  try{
    var r = await fetch('/api/users/'+uid,{
      method:'DELETE', credentials:'include'
    }).then(r=>r.json());
    if(r.message){ alert(r.message); loadUserList(); }
    else alert(r.error||'删除失败');
  }catch(e){ alert('请求失败'); }
}

async function createUser(){
  var username = document.getElementById('newUsername').value.trim();
  var password = document.getElementById('newUserPwd').value.trim();
  var role = document.getElementById('newUserRole').value;
  if(!username||!password){ alert('请填写用户名和密码'); return; }
  if(username.length < 2){ alert('用户名至少2个字符'); return; }
  if(password.length < 6){ alert('密码至少6位'); return; }
  try{
    var r = await fetch('/api/users',{
      method:'POST', credentials:'include',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({username:username, password:password, role:role})
    }).then(r=>r.json());
    if(r.message){
      alert(r.message);
      document.getElementById('newUsername').value='';
      document.getElementById('newUserPwd').value='';
      loadUserList();
    } else alert(r.error||'创建失败');
  }catch(e){ alert('请求失败'); }
}

async function changeMyPassword(){
  var oldPwd = document.getElementById('oldPwd').value.trim();
  var newPwd = document.getElementById('newPwd').value.trim();
  var confirmPwd = document.getElementById('confirmPwd').value.trim();
  if(!oldPwd||!newPwd||!confirmPwd){ alert('请填写所有字段'); return; }
  if(newPwd !== confirmPwd){ alert('两次输入的新密码不一致'); return; }
  if(newPwd.length < 6){ alert('新密码至少6位'); return; }
  try{
    var r = await fetch('/api/users/change_password',{
      method:'POST', credentials:'include',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({old_password:oldPwd, new_password:newPwd})
    }).then(r=>r.json());
    if(r.message){
      alert(r.message);
      document.getElementById('oldPwd').value='';
      document.getElementById('newPwd').value='';
      document.getElementById('confirmPwd').value='';
      // 密码改完自动退出重新登录
      setTimeout(function(){ window.location.href='/login'; }, 1000);
    } else alert(r.error||'修改失败');
  }catch(e){ alert('请求失败'); }
}

// 账号初始化见页面底部
