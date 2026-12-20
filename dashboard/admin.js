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
  return h('section',null,h('h2',null,'FinOps'),h('p',null,'Last seven active days · UTC'),
    rows.length===0 ? h('p',null,'No usage recorded yet.') :
    h('table',{className:'trend'},h('thead',null,h('tr',null,
      ['Day','Requests','Tokens','USD held or charged'].map(x=>h('th',{key:x},x)))),
      h('tbody',null,rows.map(r=>h('tr',{key:r.day},
        [r.day,r.requests,r.tokens,Number(r.charged_micros)/1000000].map((v,i)=>h('td',{key:i},v)))))));
}
function Admin({config,manager,authenticated,problem}) {
  const [session,setSession] = React.useState(null);
  const [data,setData] = React.useState(null);
  const [message,setMessage] = React.useState(problem);
  React.useEffect(()=>{ if(authenticated) load(authenticated); },[]);
  const [secret,setSecret] = React.useState('');
  const [busy,setBusy] = React.useState(false);
  const [pending,setPending] = React.useState(null);
  function reset(){
    setData(null); setSession(null); setSecret(''); setMessage(''); setPending(null);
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
      setSession(s); setData(current);
    } catch(e) { reset(); setMessage(e.message); }
    finally { setBusy(false); }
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
    if(action==='create') {
      setBusy(true);
      try {
        const response=await fetch('/onboard',{method:'POST',headers:{Authorization:'Bearer '+next.token}});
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
  const top = h('header',null,h('strong',null,config.name+'  /  Administration'),
      session && button('Sign out',reset,{disabled:busy}));
  const notice = h('div',{role:'status'}, busy?'Loading…':message);
  if(!data) return h(React.Fragment,null,top,h('main',{className:'login'},h('section',null,
    h('h1',null,'Workspace access'),h('p',null,'Use a workspace administrator token from your identity provider.'),
    h('form',{onSubmit:login},h('label',null,'Workspace ID',h('input',{name:'workspace',required:true,pattern:'[a-z0-9][a-z0-9_\\-]{0,63}'})),
      h('label',null,'Access token',h('input',{name:'token',type:'password',autoComplete:'off'})),
      h('button',{disabled:busy},'Open workspace'),
      manager && h('button',{value:'sso',disabled:busy},'Single sign-on'),
      config.onboarding && h('button',{value:'create',disabled:busy},'Create Community workspace')),notice)));
  const {policy:p,usage:u,trust:t} = data;
  return h(React.Fragment,null,top,h('main',null,
    h('div',{className:'line'},h('div',null,h('small',null,data.subscription.edition+' / '+(data.subscription.expires?'Expires '+data.subscription.expires.slice(0,10):'Workspace')),
      h('h1',null,p.workspace),h('code',null,p.organization)),button('Refresh',()=>load(session),{disabled:busy})),
    notice,
    h('section',{className:'metrics'},
      card('Requests today',u.requests,'of '+p.daily_requests+' · UTC'),
      card('Charged or held','$'+u.charged_usd,'of $'+p.daily_micros/1000000+' · UTC'),
      card('Tokens today',u.tokens,u.unknowns+' unknown attempts'),
      card('Trust score',t?t.score.toFixed(1):'—',t?(t.demo?'Demo · ':t.ready?'Passed · ':'Blocked · ')+t.release:'No matching report')),
    h('div',{className:'line'},h('h2',null,'Release evidence'),button('Download evidence',download,{disabled:busy})),
    h(Trust,{report:t}),h(Costs,{rows:data.trend}),
    h('fieldset',{disabled:busy},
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
