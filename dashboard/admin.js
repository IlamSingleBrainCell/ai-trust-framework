const h = React.createElement;
const button = (name, action, props={}) => h('button',{type:'button',onClick:action,...props},name);
const card = (label, value, detail) => h('div',{className:'metric'},h('small',null,label),
  h('strong',null,value),h('span',null,detail));
function Trust({report}) {
  return h('section',null,h('h2',null,'Trust Centre'),
    !report ? h('p',null,'Run workspace validation to see the latest matching review.') :
    h('div',null,h('p',null,report.release+' · '+(report.demo?'Demo · ':'')+(report.ready?'Passed':'Blocked')),
      report.blocking?.length>0 && h('p',null,'Outstanding checks — '+report.blocking.join(', ')),
      Object.entries(report.areas||{}).map(([name,a])=>h('div',{className:'row',key:name},
        h('strong',null,name),h('span',null,(a.score*100).toFixed(1)+'%'),
        h('span',{className:a.passed?'pass':'hold'},a.passed?'Passed':'Blocked'))),
      (report.gates||[]).map(g=>h('details',{key:g.gate},h('summary',null,g.gate,
        h('span',null,g.blocking_controls.length+' pending')),
        h('p',null,g.blocking_controls.join(', ')||'All controls reviewed')))));
}
function Costs({rows}) {
  const [mode,setMode]=React.useState('requests');
  const peak=Math.max(1,...rows.map(r=>Number(r[mode])));
  const label=r=>mode==='charged_micros'?'$'+(Number(r[mode])/1000000).toLocaleString('en-US',{maximumFractionDigits:6}):
    Number(r[mode]).toLocaleString('en-US');
  return h('section',null,h('div',{className:'line'},h('h2',null,'Usage trend'),
    rows.length>0 && h('select',{'aria-label':'Usage metric',value:mode,onChange:e=>setMode(e.target.value)},
      h('option',{value:'requests'},'Requests'),h('option',{value:'tokens'},'Tokens'),
      h('option',{value:'charged_micros'},'USD held or charged'))),
    h('p',null,'Last seven active days · UTC'),
    rows.length>0 && h('div',{className:'bars'},[...rows].reverse().map(r=>h('div',{key:r.day},
      h('span',null,r.day.slice(5)),h('progress',{max:peak,value:Number(r[mode]),'aria-label':r.day+' '+mode}),
      h('strong',null,label(r))))),
    rows.length===0 ? h('p',null,'No usage recorded yet.') :
    h('table',{className:'trend'},h('thead',null,h('tr',null,
      ['Day','Requests','Tokens','USD held or charged'].map(x=>h('th',{key:x},x)))),
      h('tbody',null,rows.map(r=>h('tr',{key:r.day},
        [r.day,r.requests,r.tokens,Number(r.charged_micros)/1000000].map((v,i)=>h('td',{key:i},v)))))));
}
const editions={starter:'Community',team:'Professional',enterprise:'Enterprise'};
function money(invoice) {
  const format=new Intl.NumberFormat('en',{style:'currency',currency:invoice.currency});
  const places=format.resolvedOptions().maximumFractionDigits;
  const digits=invoice.amount_minor.padStart(places+1,'0');
  return invoice.currency+' '+(places?digits.slice(0,-places)+'.'+digits.slice(-places):digits);
}
function Portal({account:a,action,busy,back}) {
  const expiry=a.trial_active?a.trial_until:a.license_until;
  const expired=expiry && Date.parse(expiry)<=Date.now();
  return h(React.Fragment,null,
    h('div',{className:'line'},h('div',null,h('small',null,'Customer portal'),
      h('h1',null,a.customer_name||a.workspace)),button('Open workspace',back,{disabled:busy})),
    h('section',null,h('h2',null,a.trial_active?'Professional trial':editions[a.plan]||a.plan),
      expiry && h('p',null,(expired?'Expired on ':'Valid until ')+new Date(expiry).toLocaleString()),
      a.trial_days>0 && h('p',null,'Try Professional workflows and usage limits. Service keys are excluded. Your trial ends automatically.'),
      h('div',{className:'choices'},
        a.trial_days>0 && button('Start '+a.trial_days+'-day trial',()=>action('/trial'),{disabled:busy}),
        a.checkout && ['team','enterprise'].map(plan=>button('Review '+editions[plan]+' checkout',
          ()=>action('/checkout/'+plan),{key:plan,disabled:busy})))),
    h('section',null,h('h2',null,'Paid invoices'),
      !a.invoices.length && h('p',null,'No payments recorded.'),
      a.invoices.map(i=>h('div',{className:'row',key:i.number},h('strong',null,i.number),
        h('span',null,editions[i.plan]),h('span',null,i.created.slice(0,10)),h('b',null,money(i)),
        h('a',{href:'data:application/json;charset=utf-8,'+encodeURIComponent(JSON.stringify({...i,workspace:a.workspace},null,2)),
          download:i.number+'.json'},'Download JSON')))),
    h('section',null,h('h2',null,'Notifications'),
      !a.notices.length && h('p',null,'No messages yet.'),
      a.notices.map(n=>h('div',{className:'row',key:n.id},h('span',null,n.message),
        h('small',null,n.created.slice(0,10)),n.seen?h('span',null,'Read'):
          button('Mark read',()=>action('/read/'+n.id),{disabled:busy})))));
}
function Marketplace({items,busy,change,upgrade}) {
  const [filter,setFilter]=React.useState('all');
  const visible=items.filter(i=>filter==='all'||(filter==='installed'?i.installed:i.kind===filter));
  return h('section',{className:'market'},
    h('div',{className:'line'},h('h2',null,'Plugin marketplace'),
      h('select',{'aria-label':'Filter plugins',value:filter,onChange:e=>setFilter(e.target.value)},
        Object.entries({all:'All plugins',installed:'Installed',model:'Local models',route:'Managed providers',
          retrieval:'Retrieval',experience:'Presentation',workflow:'Workflows'}).map(([value,name])=>
            h('option',{value,key:value},name)))),
    h('p',null,'Changes apply to this workspace immediately. Run validation again after each change.'),
    !visible.length && h('p',null,'No matching releases.'),
    h('div',{className:'releases'},visible.map(item=>{
      const current=items.find(i=>i.direct && i.id===item.id);
      const deps=Object.entries(item.requires).map(([id,v])=>id+'@'+v);
      const status=item.active?'Active':item.installed?'Inactive · '+item.status:item.status;
      const action=item.direct?'Remove':current?'Switch version':'Install';
      return h('article',{key:item.ref},
        h('small',null,item.kind+' / '+editions[item.tier]),
        h('h3',null,item.id,' ',h('span',null,'v'+item.version)),
        h('p',null,item.description),
        deps.length>0 && h('p',null,'Includes '+deps.join(', ')),
        h('div',{className:'row'},h('span',null,status),
          item.installed && !item.direct ? h('b',null,'Dependency') :
          (item.direct || item.status==='available') &&
            button(action,()=>change(item.direct?'remove':'install',item.ref),
              {disabled:busy,'aria-label':action+' '+item.ref}),
          item.status==='upgrade' && button('View plans',upgrade,{disabled:busy})));
    })));
}
function Admin({config,manager,authenticated,problem}) {
  const [view,setView]=React.useState('overview');
  const [drawer,setDrawer]=React.useState(false);
  const dirty=React.useRef(false);
  const [building,setBuilding]=React.useState(false);
  const [session,setSession] = React.useState(null);
  const [data,setData] = React.useState(null);
  const [message,setMessage] = React.useState(problem);
  const [items,setItems]=React.useState(null);
  const [account,setAccount] = React.useState(null);
  React.useEffect(()=>{ if(authenticated) load(authenticated); },[]);
  const [secret,setSecret] = React.useState('');
  const [busy,setBusy] = React.useState(false);
  const [pending,setPending] = React.useState(null);
  function reset(){
    setView('overview'); setDrawer(false); dirty.current=false;
    setBuilding(false);
    setItems(null); setAccount(null); setData(null); setSession(null); setSecret(''); setMessage(''); setPending(null);
  }
  async function portal(s,path='') {
    setBusy(true); setMessage(''); setSecret(''); setPending(null);
    const url='/customer/'+encodeURIComponent(s.workspace);
    const headers={Authorization:'Bearer '+s.token};
    try {
      if(path) {
        const response=await fetch(url+path,{method:'POST',headers});
        if(!response.ok) throw new Error();
        if(path.startsWith('/checkout/')) {
          location.assign((await response.json()).url);
          return;
        }
      }
      const result=await fetch(url,{headers});
      if(!result.ok) throw new Error();
      setItems(null); setAccount(await result.json()); setSession(s);
    } catch { setMessage('Customer portal request failed. Check access or try again.'); }
    finally { setBusy(false); }
  }
  async function load(s, path='', body=null) {
    setBusy(true); setMessage(''); setSecret(''); setPending(null);
    const get = async (suffix,method,payload) => {
      const res = await fetch('/admin/'+encodeURIComponent(s.workspace)+suffix,{
        method,headers:{Authorization:'Bearer '+s.token,'Content-Type':'application/json'},
        body:payload ? JSON.stringify(payload) : undefined});
      if (!res.ok) throw new Error(({401:'Token rejected',403:'Access denied',400:'Check the workspace and form values'})[res.status] || 'Service unavailable');
      return res.json();
    };
    try {
      if(path) {
        const result = await get(path,body?'PUT':path.startsWith('/members/')?'DELETE':'POST',body);
        if(result.secret) setSecret(result.secret);
        setMessage('Workspace updated');
      }
      const current = await get('','GET');
      setItems(null); setAccount(null); setSession(s); setData(current);
    } catch(e) {
      if(!path && e.message==='Access denied') {
        setData(null); await portal(s); setMessage('Workspace access denied. Check your subscription or contact support.');
      } else { reset(); setMessage(e.message); }
    }
    finally { setBusy(false); }
  }
  async function market(operation,ref) {
    setBusy(true); setSecret(''); setPending(null); setMessage('');
    const url='/admin/'+encodeURIComponent(session.workspace);
    const headers={Authorization:'Bearer '+session.token};
    try {
      if(operation) {
        const result=await fetch(url+'/plugins/'+operation+'/'+encodeURIComponent(ref),{method:'POST',headers});
        if(!result.ok) throw new Error();
      }
      const [catalog,current]=await Promise.all([fetch(url+'/plugins',{headers}),fetch(url,{headers})]);
      if(!catalog.ok || !current.ok) throw new Error();
      setData(await current.json()); setItems(await catalog.json());
      if(operation) setMessage('Plugins updated. Run workspace validation again.');
    } catch {
      setItems(null);
      setMessage('Could not verify plugin status. Refresh and check your plan or dependencies.');
    } finally { setBusy(false); }
  }
  async function download() {
    setBusy(true);
    try {
      const response=await fetch('/admin/'+encodeURIComponent(session.workspace)+'/evidence',
        {headers:{Authorization:'Bearer '+session.token}});
      if(!response.ok) throw new Error();
      const link=document.createElement('a');
      link.href=URL.createObjectURL(await response.blob());
      link.download='workspace-evidence.json'; link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),1000);
    } catch { setMessage('Evidence download failed'); }
    finally { setBusy(false); }
  }
  async function login(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    const next={workspace:form.get('workspace').trim(),token:form.get('token').trim()};
    const action=event.nativeEvent.submitter?.value;
    event.target.reset();
    if(action==='sso') {
      try { await manager.signinRedirect({state:{workspace:next.workspace}}); }
      catch { setMessage('Single sign-on unavailable'); }
      return;
    }
    if(!next.token) { setMessage('Provide an access token'); return; }
    if(action==='portal') return portal(next);
    if(action==='create') {
      setBusy(true);
      try {
        const response=await fetch('/onboard',{method:'POST',headers:{Authorization:'Bearer '+next.token,'Content-Type':'application/json'},
          body:JSON.stringify({name:form.get('customer')?.trim()||null})});
        if(!response.ok) throw new Error();
        next.workspace=(await response.json()).workspace;
      } catch { setMessage('Unable to create workspace. Check permissions or open an existing workspace.'); return; }
      finally { setBusy(false); }
    }
    load(next);
  }
  function member(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    const roles = form.getAll('roles');
    const body = {subject:form.get('subject'),roles};
    if (!roles.length) setPending({text:'Remove access for this subject?',path:'/members',body});
    else load(session,'/members',body);
  }
  function workspace(content) {
    const page=building?'builder':account?'portal':items?'market':view;
    const icon=d=>h('svg',{viewBox:'0 0 24 24','aria-hidden':true},h('path',{d}));
    function go(target) {
      setDrawer(false);
      if(target===page)return;
      if(building && dirty.current && !confirm('Discard unsaved edits?'))return;
      dirty.current=false;
      setBuilding(false); setAccount(null); setItems(null); setMessage(''); setSecret(''); setPending(null);
      setView('overview');
      if(target==='builder') setBuilding(true);
      else if(target==='portal') portal(session);
      else if(target==='market') market();
      else {setView(target); load(session);}
      window.scrollTo(0,0);
    }
    const controls=Object.entries(studioPages).filter(([key])=>key!=='builder'||data?.policy.workflows);
    return h('div',{className:'shell',onKeyDown:e=>{if(e.key==='Escape')setDrawer(false);}},
      h('aside',{className:'rail'+(drawer?' expanded':'')},
        h('div',{className:'logo'},icon(studioMark),config.name),
        h('div',{className:'brandbox'},h('div',null,session.workspace,h('br'),h('small',null,data?.subscription.edition||'Workspace'))),
        h('nav',{'aria-label':'Workspace'},controls.map(([key,[name,path]])=>h(React.Fragment,{key},
          (key==='overview'||key==='trust')&&h('span',{className:'caption'},key==='overview'?'Workspace':'Manage'),
          h('button',{type:'button',disabled:busy,onClick:()=>go(key),'aria-current':page===key?'page':undefined},icon(path),name)))),
        h('div',{className:'bottom'},h('small',null,'AI Trust Framework · V2.4'))),
      button('',()=>setDrawer(false),{className:'scrim'+(drawer?' open':''),'aria-label':'Close navigation'}),
      h('div',{className:'frame'},h('div',{className:'topbar'},
        button('Menu',()=>setDrawer(true),{className:'menu','aria-expanded':drawer}),
        h('span',{className:'crumb'},config.name+' / '+studioPages[page][0]),
        button('Sign out',reset,{disabled:busy})),content));
  }
  const top = h('header',null,h('strong',null,config.name+'  /  Administration'),
      session && button('Sign out',reset,{disabled:busy}));
  const notice = h('div',{role:'status'}, busy?'Loading…':message);
  if(building && session) return workspace(h(Builder,{session,dirtyRef:dirty,
    close:()=>{dirty.current=false;setBuilding(false);load(session);}}));
  if(account) return workspace(h('main',null,notice,
    h(Portal,{account,busy,action:path=>portal(session,path),back:()=>load(session)})));
  if(!data) return h(React.Fragment,null,top,h('main',{className:'login'},h('section',null,
    h('h1',null,'Workspace access'),h('p',null,'Use a workspace administrator token from your identity provider.'),
    h('form',{onSubmit:login},h('label',null,'Workspace ID',h('input',{name:'workspace',required:true,pattern:'[a-z0-9][a-z0-9_\\-]{0,63}'})),
      h('label',null,'Access token',h('input',{name:'token',type:'password',autoComplete:'off'})),
      h('button',{disabled:busy},'Open workspace'),
      manager && h('button',{value:'sso',disabled:busy},'Single sign-on'),
      h('button',{value:'portal',disabled:busy},'Customer portal'),
      config.onboarding && h('label',null,'Customer name for registration',h('input',{name:'customer',maxLength:80})),
      config.onboarding && h('button',{value:'create',disabled:busy},'Create Community workspace')),notice)));
  const {policy:p,usage:u,trust:t} = data;
  return workspace(h('main',null,
    h('div',{className:'line'},h('div',null,h('small',null,data.subscription.edition+' / '+p.organization),
      h('h1',null,items?'Marketplace':view==='overview'?p.workspace:studioPages[view][0])),
      items?button('Close marketplace',()=>setItems(null),{disabled:busy}):button('Refresh',()=>load(session),{disabled:busy})),
    notice,
    items && h(Marketplace,{items,busy,change:market,upgrade:()=>portal(session)}),
    !items && view==='overview' && h('section',{className:'metrics'},
      card('Requests today',u.requests,'of '+p.daily_requests+' · UTC'),
      card('Charged or held','$'+u.charged_usd,'of $'+p.daily_micros/1000000+' · UTC'),
      card('Tokens today',u.tokens,u.unknowns+' unknown attempts'),
      card('Trust score',t?t.score.toFixed(1):'—',t?(t.demo?'Demo · ':t.ready?'Passed · ':'Blocked · ')+t.release:'No matching report')),
    !items && ['overview','trust'].includes(view) && h('div',{className:'line'},h('h2',null,'Release evidence'),button('Download evidence',download,{disabled:busy})),
    !items && ['overview','trust'].includes(view) && h(Trust,{report:t}),
    !items && ['overview','costs'].includes(view) && h(Costs,{rows:data.trend}),
    !items && view==='access' && h('fieldset',{disabled:busy},
      pending && h('section',{className:'confirm'},pending.text,
        button('Confirm',()=>load(session,pending.path,pending.body)),button('Cancel',()=>setPending(null))),
      h('section',null,h('h2',null,'Workspace members'),
        h('p',null,'Enter the identity provider subject and select all allowed roles. Clear all roles to remove access.'),
        h('form',{onSubmit:member},h('input',{name:'subject',placeholder:'Identity provider subject',required:true,'aria-label':'Subject'}),
          h('div',{className:'choices'},['user','operator','reviewer','admin'].map(role=>
            h('label',{key:role},h('input',{type:'checkbox',name:'roles',value:role}),role))),
          h('button',null,'Update access')),
        data.members.map(m=>h('div',{key:m.actor,className:'row'},
          h('code',{title:m.actor},m.actor.slice(0,14)+(m.actor===data.actor?' (you)':'')),h('b',null,m.roles.join(', ')),
          m.actor!==data.actor && button('Remove',()=>setPending({text:'Remove access for '+m.actor.slice(0,14)+'?',path:'/members/'+m.actor}))))),
      h('section',null,h('div',{className:'line'},h('h2',null,'Service keys'),
        button('Issue key',()=>load(session,'/keys/issue'),{disabled:!p.api_keys})),
        h('p',null,p.api_keys?'Keys can only submit questions. Rotation immediately disables the previous key.':'Unavailable on this plan.'),
        secret && h('div',{className:'secret'},'Save this key now. It is shown once.',h('code',null,secret),button('Hide',()=>setSecret(''))),
        data.keys.map(k=>h('div',{key:k.id,className:'row'},h('code',null,k.id), k.revoked?h('span',{className:'hold'},'Revoked'):
          h('div',null,['rotate','revoke'].map(op=>button(op==='rotate'?'Rotate':'Revoke',
            ()=>setPending({text:op+' key '+k.id+'?',path:'/keys/'+op+'?key_id='+k.id}),
            {key:op,disabled:op==='rotate'&&!p.api_keys}))))))),
      h('footer',null,'Workflows '+(p.workflows?'enabled':'disabled')+' · Usage resets at midnight UTC.')));
}
async function boot() {
  const config=await (await fetch('/console-settings')).json();
  document.title=config.name+' · Workspace';
  document.documentElement.style.setProperty('--accent',config.accent);
  let manager,authenticated,problem='';
  if(config.oidc) {
    try {
      manager=new oidc.UserManager({...config.oidc,redirect_uri:location.origin+'/',
        response_type:'code',automaticSilentRenew:false,loadUserInfo:false,
        userStore:new oidc.WebStorageStateStore({store:new oidc.InMemoryWebStorage()})});
      const search=new URLSearchParams(location.search);
      if(search.has('state') && (search.has('code') || search.has('error'))) {
        const user=await manager.signinRedirectCallback();
        authenticated={token:user.access_token,workspace:user.state.workspace};
        await manager.removeUser();
      }
    } catch {problem='Single sign-on failed';}
    finally {history.replaceState({},'',location.pathname);}
  }
  ReactDOM.createRoot(document.querySelector('#root')).render(h(Admin,{config,manager,authenticated,problem}));
}
boot().catch(()=>document.querySelector('#root').textContent='Unable to load workspace settings.');
