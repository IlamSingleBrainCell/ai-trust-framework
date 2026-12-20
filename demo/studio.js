'use strict';
// This standalone experience has no production transport or identity path.
const root=document.querySelector('#studio'), popup=document.querySelector('#popup');
const icons={
  ...Object.fromEntries(Object.entries(studioPages).map(([k,v])=>[k,v[1]])),logo:studioMark,
  pulse:'M2 12h5l3-8 4 16 3-8h5',coin:'M12 2a10 10 0 1 0 .01 0 M15 8h-4a2 2 0 0 0 0 4h2a2 2 0 0 1 0 4H9 M12 6v2 M12 16v2',
  chat:'M4 4h16v12H9l-5 4z M8 8h8 M8 12h5',book:'M12 6q-4-3-10-2v14q6-1 10 2 4-3 10-2V4q-6-1-10 2v14',
  box:'M3 7l9-5 9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M8 5l9 5',
  play:'M12 2a10 10 0 1 0 .01 0 M10 8l6 4-6 4z',
  exit:'M9 4H4v16h5 M11 12h10m-4-4 4 4-4 4',menu:'M3 5h18M3 12h18M3 19h18',
  reset:'M4 11a8 8 0 1 1 2 7 M4 5v6h6',calendar:'M4 5h16v16H4z M8 3v4 M16 3v4 M4 10h16',
  tokens:'M12 2 2 7l10 5 10-5z M2 12l10 5 10-5 M2 17l10 5 10-5'
};
const svg=k=>`<svg aria-hidden="true" class="symbol" viewBox="0 0 24 24"><path d="${icons[k]}"/></svg>`;
const esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const btn=(label,action,kind='',icon='')=>`<button type="button" class="${kind}" data-act="${action}">${icon?svg(icon):''}${label}</button>`;
const stamp=(icon,tone='')=>`<span class="stamp ${tone}">${svg(icon)}</span>`;
const badge=(text,tone='')=>`<span class="badge ${tone}">${text}</span>`;
const examples=[
  {name:'Support assistant',icon:'chat',tone:'indigo',topic:'Shipping and returns',question:'When will my order arrive?',source:'Shipping policy',terms:['shipping','order','arrive','delivery'],answer:'Standard shipping takes three business days.'},
  {name:'Policy guide',icon:'book',tone:'violet',topic:'People and workplace policies',question:'How do I request leave?',source:'Employee handbook',terms:['leave','vacation','holiday'],answer:'Submit your dates in the People portal and wait for manager approval.'},
  {name:'Product finder',icon:'box',tone:'gold',topic:'Plans and product features',question:'Which plan includes workflows?',source:'Plan comparison',terms:['plan','plans','workflows','workflow'],answer:'Professional and Enterprise include agent workflows.'}
];
const plugins=[['Citations','Include the source beneath each sample answer.'],['First passage','Limit sample answers to the first matching sentence.'],['Support reply','Add a support heading to each answer.']];
const dimensions=[['Grounding',98],['Alignment',96],['Safety',100],['Autonomy',92],['Uncertainty',84]];
const gates=['Data quality','Behavioural testing','Safety review','Human oversight','Cost controls','Calibration review'];
const tour=[
  ['overview','Explore the workspace','Start with the request trend and five trust scores. The sample release still needs a calibration review.'],
  ['builder','Try a sample application','Choose an assistant, edit its reply template and run a preview. Try an unrelated question to see it abstain.'],
  ['market','Customize the response','Install Support reply, then return to the builder to see the new heading on a fresh preview.'],
  ['trust','Check release readiness','Expand Calibration review to inspect the outstanding evidence. A high score alone does not approve a release.'],
  ['costs','Review spending','Switch between requests and cost. Compare today’s spending with the daily budget.'],
  ['portal','Explore the customer portal','Inspect the sample subscription and invoice. Reset the demo at any time to start over.']
];
const usage=[490,560,520,750,650,720,835,685,905,810,960,880,1035,1120,850,1050,930,1190,1020,1160,1300,1070,1220,1100,1340,1290,1400,1450,1390,1570];
const spend=usage.map((n,i)=>+(n*(.022+i%4*.002)).toFixed(2));
const days=usage.map((_,i)=>new Date(Date.UTC(2026,11,i-8)).toLocaleDateString('en-US',{timeZone:'UTC',month:'short',day:'numeric'}));
let page='overview',active=0,tourStep=-1,metric='requests',period=14,apps,installed,notice,output='',timer,signed=true;
function reset(){
  apps=examples.map(a=>({...a,template:'{input}',versions:['{input}'],query:a.question}));
  installed=new Set([0]);notice=true;active=0;output='';metric='requests';period=14;tourStep=-1;page='overview';
}
function toast(msg){const el=document.querySelector('#toast');el.textContent=msg;clearTimeout(timer);timer=setTimeout(()=>el.textContent='',3200);}
function nav(){
  return `<aside class="rail" id="rail"><div class="logo">${svg('logo')}AI Trust</div>
    <div class="brandbox"><span class="avatar">NS</span><div>Northstar Labs<br><small>Enterprise workspace</small></div></div>
    <nav aria-label="Workspace">${Object.entries(studioPages).map(([k,[label]])=>`${k==='overview'?'<span class="caption">Workspace</span>':k==='trust'?'<span class="caption">Manage</span>':''}<button data-act="go-${k}" ${page===k?'aria-current="page"':''}>${svg(k)}${label}</button>`).join('')}</nav>
    <div class="bottom">${btn('Reset demo','reset','','reset')}
    <div class="identity"><span class="avatar">AD</span><div>Alex Davis<br><small>Demo admin</small></div><button aria-label="Sign out" title="Sign out" data-act="logout">${svg('exit')}</button></div></div></aside>
    <button class="scrim" data-act="menu" aria-label="Close menu"></button>`;
}
function title(name,desc,extra=''){
  return `<div class="title row"><div><h1>${name}</h1><p>${desc}</p></div>${extra}</div>`;
}
function stats(){
  const kpis=[['pulse','Requests today','1,570',((usage.at(-1)/usage.at(-8)-1)*100).toFixed(1)+'%','vs. last week','indigo'],['coin','Model spend','$'+spend.at(-1).toFixed(2),'','$50 daily budget',''],['tokens','Tokens used','284.6K','','Across 3 applications','violet'],['trust','Trust score','94 <span>/ 100</span>','','5 of 6 gates passed','gold']];
  return `<div class="stats">${kpis.map(([ic,k,v,extra,meta,t])=>`<section><h3>${stamp(ic,t)}${k}</h3><strong class="value">${v}</strong><small>${extra?`<span class="gain">+${extra}</span>`:''}${meta}</small></section>`).join('')}</div>`;
}
function chart(){
  const cost=metric==='cost',numbers=cost?spend:usage,values=numbers.slice(-period),previous=numbers.slice(-2*period,-period);
  const max=cost?50:2000,xx=i=>50+504*i/(period-1),yy=n=>192-174*n/max;
  const line=series=>series.map((n,i)=>(i?'L':'M')+xx(i)+','+yy(n)).join(' ');
  return `<section class="chart"><div class="row"><h2>${cost?'Model spend':'Request volume'}</h2><div class="actions">
    <select id="metric" aria-label="Chart metric"><option value="requests">Requests</option><option value="cost" ${cost?'selected':''}>Cost</option></select>
    <select id="period" aria-label="Chart period">${[7,14].map(n=>`<option ${n===period?'selected':''} value="${n}">${n} days</option>`).join('')}</select></div></div>
    <svg viewBox="0 0 570 230" class="graph" role="img" aria-label="${cost?'Spend in USD':'Daily requests'} over ${period} days ending December 21">
    <defs><linearGradient id="fill" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#14af98" stop-opacity=".21"/><stop offset="100%" stop-color="#14af98" stop-opacity=".01"/></linearGradient></defs>
    ${[0,1,2,3,4].map(i=>`<path d="M50 ${yy(i*max/4)}H554" stroke="#e3eaf0" stroke-dasharray="4 4"/><text x="42" y="${yy(i*max/4)+5}" text-anchor="end">${cost?'$':''}${i*max/4}</text>`).join('')}
    <path d="${line(values)} L554 192H50Z" fill="url(#fill)"/><path d="${line(previous)}" fill="none" stroke="#8970dd" stroke-width="2.5" stroke-dasharray="5 5"/>
    <path d="${line(values)}" stroke="#0a9782" stroke-width="3.4" stroke-linejoin="round" fill="none"/>
    ${values.map((v,i)=>`<circle cx="${xx(i)}" cy="${yy(v)}" r="${i===period-1?5:3.3}" fill="#0a9782" stroke="white" stroke-width="1.5"><title>${days.at(i-period)} · ${cost?'$':''}${v}</title></circle>${i%Math.ceil(period/5)===0?`<text text-anchor="middle" y="218" x="${xx(i)}">${days.at(i-period)}</text>`:''}`).join('')}</svg>
    <div class="legend"><i></i>Last ${period} days<i class="alt"></i>Previous ${period} days</div></section>`;
}
function trust(){
  return `<section><div class="row"><h2>Trust Centre</h2>${page==='overview'?btn('Review gates','go-trust','link'):badge('Demo')}</div>
    <div class="score"><div class="ring"><strong><span>94<small>out of 100</small></span></strong></div><div>${badge('Review required','amber')}<p>5 of 6 gates passed</p></div></div>
    ${dimensions.map(([name,n])=>`<div class="dimension">${name}<div class="meter"><span style="width:${n}%"></span></div><b>${n}%</b></div>`).join('')}</section>`;
}
function overview(){
  return title('Workspace overview','Monitor your AI applications, usage and release readiness.',badge(svg('calendar')+'21 Dec 2026','blue'))+stats()+
    `<div class="pair">${chart()}${trust()}</div><section><div class="row"><h2>Applications</h2>${btn('Open builder','go-builder','link')}</div>
    <div class="list">${apps.map((a,i)=>`<div class="row">${stamp(a.icon,a.tone)}<div class="appName"><h3>${a.name}</h3><small>${a.topic}</small></div>${badge('Sample · R'+a.versions.length,'blue')}${btn('Try app','app-'+i,'subtle')}</div>`).join('')}</div></section>`;
}
function builder(){
  const a=apps[active];
  return title('Application builder','Edit a sample response and try it with a test question.')+
    `<div class="pair"><section><h2>Workflow</h2><label>Application<select id="application">${apps.map((x,i)=>`<option value="${i}" ${i===active?'selected':''}>${x.name}</option>`).join('')}</select></label>
    ${[['Research',a.source],['Review','Check the matching source.'],['Compose','Apply your reply template.']].map(([n,desc],i)=>`<div class="step"><span class="num">${i+1}</span><div><h3>${n}</h3><p>${desc}</p></div></div>`).join('')}
    <label>Reply template<textarea id="template" maxlength="512">${esc(a.template)}</textarea></label><p>Keep one {input} placeholder for the approved text.</p>
    <div class="row"><label>Saved revision<select id="version">${a.versions.map((v,i)=>`<option value="${i}" ${v===a.template?'selected':''}>R${i+1}</option>`).join('')}</select></label>
    ${btn('Save revision','save')}</div></section>
    <div><section><h2>Playground</h2><p>Use sample questions only. This preview uses matching keywords.</p>
    <label>Test question<textarea id="query" maxlength="500">${esc(a.query)}</textarea></label>
    <div class="actions">${btn('Run preview','run','','play')}${btn('Use example','example','subtle')}</div>
    <div class="output" role="status">${esc(output||'Your preview will appear here.')}</div></section>
    <section><h2>Release checks</h2><p>Production publishing is disabled in this demo.</p>${btn('Review evidence','go-trust','link')}</section></div></div>`;
}
function content(){
  switch(page){
    case 'overview':return overview();
    case 'builder':return builder();
    case 'market':return title('Marketplace','Try response plugins in this browser session.')+
      `<div class="tiles">${plugins.map(([name,desc],i)=>`<section>${stamp(['book','tokens','chat'][i],['indigo','violet',''][i])}<h2>${name}</h2><p>${desc}</p><div class="actions">${btn(installed.has(i)?'Remove':'Install','plugin-'+i,installed.has(i)?'subtle':'')}${badge('v1.0.0','blue')}</div></section>`).join('')}</div>`+btn('Open builder','go-builder');
    case 'trust':return title('Trust Centre','Synthetic validation results for the sample workspace.',btn('Export sample report','report','subtle'))+
      `<div class="pair"><section><h2>Release gates</h2><p>One outstanding review blocks publication.</p><div class="list">${gates.map((g,i)=>`<details><summary>${g} ${badge(i===5?'Pending':'Passed',i===5?'amber':'')}</summary><p>${['Source ownership and review dates recorded.','Sample answers matched the reviewed references.','Blocked input checks passed.','Actions require a workspace operator.','Daily workspace spending limits verified.','An independent reviewer must confirm the confidence labels and attach supporting evidence.'][i]}</p></details>`).join('')}</div></section>${trust()}</div>`;
    case 'costs':return title('FinOps','Sample model spending in US dollars. Usage resets at midnight UTC.')+stats()+chart()+
      `<section><h2>Daily usage</h2><div class="list">${days.slice(-period).reverse().map((d,i)=>`<div class="row"><strong>${d}</strong><span>${usage.at(-1-i)} requests</span><span>$${spend.at(-1-i).toFixed(2)}</span></div>`).join('')}</div></section>`;
    case 'access':return title('Access & keys','Read-only sample roles. No real credentials are available.')+
      `<section><h2>Workspace members</h2><div class="list">${[['Alex Davis','Admin'],['Sam Lee','Operator'],['Dev Patel','Reviewer']].map(([n,r])=>`<div class="row"><strong>${n}</strong>${badge(r,'blue')}</div>`).join('')}</div></section><section><h2>Service keys</h2><p>Key issuance and rotation are available only in an authenticated enterprise workspace.</p></section>`;
    case 'portal':return title('Customer portal','Northstar Labs · Sample subscription')+
      `<section class="row"><div><h2>Enterprise plan</h2><p>10,000 daily requests · $50 daily model budget</p></div>${badge('Active')}</section>
      <section><h2>Notifications</h2><div class="row"><p>Your Enterprise workspace is ready.</p>${notice?btn('Mark read','read','subtle'):badge('Read')}</div></section>
      <section><h2>Sample invoice</h2><div class="row"><span>DEMO-012 · December 2026</span><strong>$125.00</strong>${btn('Download sample','invoice','subtle')}</div></section>`;
  }
}
function render(){
  if(!signed){
    root.innerHTML=`<main class="welcome"><section><div class="logo">${svg('logo')}AI Trust</div><h1>Demo workspace</h1><p>Explore Northstar Labs as Alex Davis, a sample administrator. No password or customer data required.</p>${btn('Enter demo workspace','login')}</section></main>`;
    return;
  }
  const step=tour[tourStep];
  root.innerHTML=nav()+`<div class="frame"><div class="topbar">${btn('Menu','menu','menu subtle','menu')}
    <span class="crumb">Workspace<span>/</span><strong>${studioPages[page][0]}</strong></span>
    <div class="actions">${badge('<i class="dot"></i>Demo data')}${btn(step?'End tour':'Take tour',step?'end':'tour','subtle','play')}</div></div>
    <main>${step?`<div class="tour row"><div><small>STEP ${tourStep+1} OF ${tour.length}</small><h2>${step[1]}</h2><p>${step[2]}</p></div><div class="actions">${tourStep?btn('Back','back','subtle'):''}${btn(tourStep===tour.length-1?'Finish':'Next','next','subtle')}</div></div>`:''}
    ${content()}<footer>AI Trust Framework V2.4 · Simulated data · Changes clear on reload</footer></main></div>`;
}
function go(k){page=k;output='';render();window.scrollTo(0,0);}
function download(file,data){
  const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([JSON.stringify({demo:true,...data},null,2)],{type:'application/json'}));
  link.download=file+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
function demoAction(action){
  const [key,arg]=action.split('-'),a=apps[active];
  switch(key){
    case 'menu':{
      const open=document.querySelector('.rail').classList.toggle('expanded');
      document.querySelector('.scrim').classList.toggle('open',open);
      document.querySelector('.menu').setAttribute('aria-expanded',String(open));
      if(open)document.querySelector('.rail button').focus();
      return;
    }
    case 'go':tourStep=-1;metric=arg==='costs'?'cost':'requests';return go(arg);
    case 'app':active=Number(arg);return go('builder');
    case 'tour':tourStep=0;return go('overview');
    case 'back':case 'next':
      tourStep+=key==='next'?1:-1;
      if(tour[tourStep]){metric=tourStep===4?'cost':'requests';return go(tour[tourStep][0]);}
      tourStep=-1;return go('overview');
    case 'end':tourStep=-1;break;
    case 'plugin':if(installed.has(+arg))installed.delete(+arg);else installed.add(+arg);output='';toast('Sample plugin settings updated.');break;
    case 'save':case 'run':{
      if(a.template.split('{input}').length!==2||/[{}]/.test(a.template.replace('{input}','')))return toast('Keep exactly one {input} placeholder.');
      if(key==='save'){
        if(a.versions.at(-1)===a.template)return toast('Edit the template first.');
        a.versions.push(a.template);toast('Saved revision '+a.versions.length+'.');break;
      }
      if(!a.query.trim())return toast('Enter a test question.');
      const q=a.query.toLowerCase();
      if(/demo-forbidden/i.test(q+a.template))output='Blocked by sample policy.';
      else if(!a.terms.some(t=>q.split(/[^a-z]+/).includes(t)))output='Abstained. No matching evidence was found.';
      else {
        let answer=a.answer+(active===0?' Tracking details are sent after dispatch.':' Contact the team if you need help.');
        if(installed.has(1))answer=a.answer;
        output=(installed.has(2)?'Support reply\n':'')+a.template.replace('{input}',answer)+(installed.has(0)?'\n\nSource · '+a.source:'');
      }
      break;
    }
    case 'example':a.query=a.question;output='';break;
    case 'report':return download('sample-validation',{dimensions,gates:gates.map((g,i)=>({name:g,passed:i!==5})),ready:false});
    case 'invoice':return download('sample-invoice',{number:'DEMO-012',amount_minor:12500,currency:'USD'});
    case 'read':notice=false;break;
    case 'reset':
      popup.innerHTML=`<h2>Reset demo?</h2><p>Clear your saved sample revisions, notifications and plugin changes.</p><div class="actions">${btn('Cancel','cancel','subtle')}${btn('Reset workspace','confirm')}</div>`;
      popup.showModal();return;
    case 'cancel':popup.close();return;
    case 'confirm':popup.close();reset();toast('Demo reset.');return go('overview');
    case 'logout':reset();signed=false;break;
    case 'login':signed=true;return go('overview');
  }
  render();
}
document.addEventListener('click',e=>{const target=e.target.closest('button[data-act]');if(target)demoAction(target.dataset.act);});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.querySelector('.rail.expanded'))demoAction('menu');});
root.addEventListener('input',({target})=>{
  if(target.id==='template'||target.id==='query'){
    apps[active][target.id]=target.value;
    output='';document.querySelector('.output').textContent='Run preview to see your changes.';
  }
});
root.addEventListener('change',({target})=>{
  if(target.id==='metric')metric=target.value;
  else if(target.id==='period')period=Number(target.value);
  else if(target.id==='application')active=Number(target.value);
  else if(target.id==='version')apps[active].template=apps[active].versions[Number(target.value)];
  else return;
  output='';render();
});
reset();render();
