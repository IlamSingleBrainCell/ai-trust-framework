// Loaded before admin.js. Use the console's shared React helpers at render time.
function Builder({session,close,dirtyRef}) {
  const [studio,setStudio]=React.useState(null);
  const [draft,setDraft]=React.useState(null);
  const [version,setVersion]=React.useState(0);
  const [review,setReview]=React.useState(null);
  const [demo,setDemo]=React.useState(null);
  const [busy,setBusy]=React.useState(false);
  const [msg,setMsg]=React.useState('');
  const [question,setQuestion]=React.useState('');
  const [result,setResult]=React.useState(null);
  const [dirty,setDirty]=React.useState(false);
  React.useEffect(()=>{dirtyRef.current=dirty;},[dirty]);
  const [pending,setPending]=React.useState(null);
  const dragged=React.useRef(null);
  const base='/admin/'+encodeURIComponent(session.workspace)+'/builder';
  const headers={Authorization:'Bearer '+session.token,'Content-Type':'application/json'};
  async function api(suffix='',body) {
    const r=await fetch(base+suffix,{headers,method:body?'POST':'GET',body:body?JSON.stringify(body):undefined});
    if(!r.ok) throw new Error(({400:'Check agent order, templates and sources.',403:'Access denied. Check your role, plan and release evidence.',
      404:'Revision unavailable.',409:'Another administrator made changes. Reopen the builder to refresh.',
      429:'Daily quota reached.'})[r.status]||'Unable to complete the request.');
    return r.json();
  }
  async function task(fn) {
    setBusy(true); setMsg(''); setPending(null);
    try {await fn();} catch(e) {setMsg(e.message);}
    finally {setBusy(false);}
  }
  const step=agent=>({agent,template:'{input}'});
  function template(s) {
    return {name:'Support assistant',limit:s.limit,sources:s.sources,
      steps:s.agents.map(step)};
  }
  async function open(number) {
    const s=await api();
    const n=number??s.history[0]?.revision??0;
    const info=n?await api('/'+n):null;
    setStudio(s);setVersion(n);setDraft(info?.spec||template(s));setReview(info);
    setDirty(false);setResult(null);setDemo(null);
  }
  React.useEffect(()=>{task(()=>open());},[]);
  function edit(change) {
    setDraft({...draft,...change});setDirty(true);setResult(null);setDemo(null);setPending(null);setMsg('');
  }
  function move(from,to) {
    if(!Number.isInteger(from)||from===to||to<0||to>=draft.steps.length) return;
    const steps=draft.steps.slice();steps.splice(to,0,steps.splice(from,1)[0]);edit({steps});
  }
  function save() {
    task(async()=>{
      const saved=await api('',{parent:studio.history[0]?.revision||0,spec:draft});
      await open(saved.revision);setMsg('Saved revision '+saved.revision+'.');
    });
  }
  function release() {
    task(async()=>{
      await api('/release',{revision:pending,generation:studio.app_generation});
      await open(version);setMsg(pending?'Published revision '+pending+'.':'Application offline.');
    });
  }
  const back=button('Back to workspace',()=>{if(!dirty||confirm('Discard unsaved edits?'))close();},{disabled:busy});
  const notice=h('div',{role:'status'},busy?'Working…':msg);
  if(!draft) return h('main',null,back,notice);
  const agents=draft.steps.filter(x=>x.agent!=='prompt').map(x=>x.agent).join('/');
  const valid=['research/review','research/review/compose'].includes(agents) &&
    draft.steps[draft.steps.findIndex(x=>x.agent==='research')+1]?.agent==='review';
  const issue=!valid?'Place Research directly before Review, then optionally Compose.':
    draft.steps.some(s=>s.template.split('{input}').length!==2||/[{}]/.test(s.template.replace('{input}','')))?
      'Use exactly one {input} placeholder per prompt.':
    !draft.sources.length?'Select at least one source.':
    !Number.isInteger(draft.limit)||draft.limit<1||draft.limit>studio.limit?'Choose a passage limit between 1 and '+studio.limit+'.':
    !draft.name.trim()?'Enter an application name.':'';
  const saved=version>0&&!dirty;
  const labels={research:'Research',review:'Review',compose:'Compose',prompt:'Prompt'};
  const help={research:'Retrieve matching workspace passages.',review:'Check sources and append references.',
    compose:'Format the reviewed answer as a support reply.'};
  const live=studio.live_app;
  const action=!version?'Publish':live && version<live?'Roll back to revision '+version:'Publish revision '+version;
  const canRelease=saved && review?.report?.ready && !review.report.demo && version!==live;
  return h('main',{className:'builder'},
    h('div',{className:'line'},h('div',null,h('small',null,session.workspace+' / '+(live?'Live revision '+live:'Unpublished')),
      h('h1',null,'Application builder')),back),
    notice,
    h('fieldset',{disabled:busy},
      h('section',{className:'line'},
        h('label',null,'Application name',h('input',{value:draft.name,maxLength:64,onChange:e=>edit({name:e.target.value})})),
        h('label',null,'Revision',h('select',{value:version,onChange:e=>{
          if(!dirty||confirm('Discard unsaved edits?'))task(()=>open(Number(e.target.value)));
        }},!version && h('option',{value:0},'New draft'),studio.history.map(v=>
          h('option',{key:v.revision,value:v.revision},'R'+v.revision+' · '+v.name)))),
        button('Save revision',save,{disabled:!!issue||(saved&&version===studio.history[0]?.revision)})),
      h('div',{className:'workbench'},
        h('section',null,h('h2',null,'Workflow'),h('p',null,'Drag steps or use the arrows. Prompts before research change the query. Later prompts format the answer.'),
          draft.steps.map((s,i)=>h('article',{className:'node',key:i,draggable:true,
            onDragStart:e=>{dragged.current=i;e.dataTransfer.setData('text/plain',String(i));},
            onDragEnd:()=>dragged.current=null,onDragOver:e=>e.preventDefault(),
            onDrop:e=>{e.preventDefault();move(dragged.current,i);dragged.current=null;}},
            h('div',{className:'line'},h('strong',null,(i+1)+' · '+labels[s.agent]),
              h('div',null,button('↑',()=>move(i,i-1),{disabled:i===0,'aria-label':'Move step '+(i+1)+' up'}),
                button('↓',()=>move(i,i+1),{disabled:i===draft.steps.length-1,'aria-label':'Move step '+(i+1)+' down'}),
                ['prompt','compose'].includes(s.agent)&&button('Remove',()=>edit({steps:draft.steps.filter((_,j)=>i!==j)}),
                  {'aria-label':'Remove step '+(i+1)}))),
            s.agent==='prompt'?h('textarea',{'aria-label':'Prompt '+(i+1),maxLength:512,value:s.template,
              onChange:e=>edit({steps:draft.steps.map((x,j)=>i===j?{...x,template:e.target.value}:x)})}):h('span',null,help[s.agent]))),
          h('div',{className:'choices'},button('Add prompt',()=>edit({steps:[...draft.steps,step('prompt')]}),{disabled:draft.steps.length>=studio.max_steps}),
            studio.compose&&!agents.includes('compose')&&button('Add compose',()=>edit({steps:[...draft.steps,step('compose')]}),{disabled:draft.steps.length>=studio.max_steps}),
            button('Use workspace template',()=>edit({steps:template(studio).steps}))),
          issue&&h('p',{role:'alert'},issue)),
        h('div',null,h('section',null,h('h2',null,'Knowledge'),
          h('label',null,'Passage limit',h('input',{type:'number',min:1,max:studio.limit,value:draft.limit,
            onChange:e=>edit({limit:Number(e.target.value)})})),
          h('div',{className:'sources'},studio.sources.map(id=>h('label',{key:id},
            h('input',{type:'checkbox',checked:draft.sources.includes(id),
              onChange:e=>edit({sources:e.target.checked?[...draft.sources,id]:draft.sources.filter(x=>x!==id)})}),id))),
          h('h3',null,'Active marketplace plugins'),h('p',null,studio.plugins.join(' · ')||'Workspace defaults')),
          h('section',null,h('h2',null,'Playground'),
            h('p',null,saved?'Testing saved revision '+version+'.':'Save your changes to test them.'),
            studio.managed&&h('p',null,'This sends data to your configured provider and can incur charges.'),
            h('textarea',{'aria-label':'Test question',placeholder:'Ask a test question',value:question,maxLength:1200,
              onChange:e=>{setQuestion(e.target.value);setResult(null);}}),
            button('Run preview',()=>task(async()=>setResult(await api('/'+version+'/preview',{question}))),
              {disabled:!saved||!question.trim()}),
            result&&h('pre',null,result.answer||result.reason||result.status)))),
      h('section',null,h('div',{className:'line'},h('h2',null,'Release controls'),
        !studio.managed&&button('Run demo checks',()=>task(async()=>setDemo(await api('/'+version+'/check',{}))),{disabled:!saved}),
        button('Refresh approval',()=>task(()=>open(version)),{disabled:!saved})),
        h('p',null,'Publication requires a passing operator review for this revision. Demo checks cannot approve a release.'),
        saved && h('details',null,h('summary',null,'Validation details'),h('code',null,review.fingerprint)),
        saved&&review.report&&h(Trust,{report:review.report}),
        demo&&h(Trust,{report:{...demo,gates:demo.review.gates}}),
        button(action,()=>setPending(version),{disabled:!canRelease}),
        live&&button('Unpublish',()=>setPending(0)),
        pending!==null&&h('div',{className:'confirm'},pending?action+'?':'Take the application offline?',
          button('Confirm release',release),button('Cancel',()=>setPending(null))),
        live&&h('p',null,h('code',null,'POST /v1/'+session.workspace+'/application/run')))));
}
