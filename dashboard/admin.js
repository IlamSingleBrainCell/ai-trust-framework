const h = React.createElement;
const button = (name, action, props={}) => h('button',{type:'button',onClick:action,...props},name);
const card = (label, value, detail) => h('div',{className:'metric'},h('small',null,label),
  h('strong',null,value),h('span',null,detail));
function Admin() {
  const [session,setSession] = React.useState(null);
  const [data,setData] = React.useState(null);
  const [message,setMessage] = React.useState('');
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
  function login(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    load({workspace:form.get('workspace').trim(),token:form.get('token').trim()});
    event.target.reset();
  }
  function member(event) {
    event.preventDefault();
    const form = new FormData(event.target);
    const roles = form.getAll('roles');
    const body = {subject:form.get('subject'),roles};
    if (!roles.length) setPending({text:'Remove access for this subject?',path:'/members',body});
    else load(session,'/members',body);
  }
  const top = h('header',null,h('strong',null,'AI Trust  /  Administration'),
      session && button('Sign out',reset,{disabled:busy}));
  const notice = h('div',{role:'status'}, busy?'Loading…':message);
  if(!data) return h(React.Fragment,null,top,h('main',{className:'login'},h('section',null,
    h('h1',null,'Workspace access'),h('p',null,'Use a workspace administrator token from your identity provider.'),
    h('form',{onSubmit:login},h('label',null,'Workspace ID',h('input',{name:'workspace',required:true,pattern:'[a-z0-9][a-z0-9_-]{0,63}'})),
      h('label',null,'Access token',h('input',{name:'token',type:'password',autoComplete:'off',required:true})),
      h('button',{disabled:busy},'Open workspace')),notice)));
  const {policy:p,usage:u,trust:t} = data;
  return h(React.Fragment,null,top,h('main',null,
    h('div',{className:'line'},h('div',null,h('small',null,p.organization+' / '+p.plan),
      h('h1',null,p.workspace)),button('Refresh',()=>load(session),{disabled:busy})),
    notice,
    h('section',{className:'metrics'},
      card('Requests today',u.requests,'of '+p.daily_requests+' · UTC'),
      card('Charged or held','$'+u.charged_usd,'of $'+p.daily_micros/1000000+' · UTC'),
      card('Tokens today',u.tokens,u.unknowns+' unknown attempts'),
      card('Trust score',t?t.score.toFixed(1):'—',t?(t.demo?'Demo · ':t.ready?'Passed · ':'Blocked · ')+t.release:'No matching report')),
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
ReactDOM.createRoot(document.querySelector('#root')).render(h(Admin));
