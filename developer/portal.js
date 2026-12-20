import {Client} from '/client.js';
const el = id => document.getElementById(id);
const client = new Client(location.origin,'sandbox');
function step(n) {
  ['setup','play','integrate'].forEach((id,i)=>el(id).hidden = i!==n);
  document.querySelectorAll('li').forEach((li,i)=>li.classList.toggle('active',i===n));
}
el('next').onclick = ()=>step(1);
el('back').onclick = ()=>{step(0); el('show').hidden=true;};
el('again').onclick = ()=>step(1);
el('show').onclick = ()=>step(2);
document.querySelectorAll('.examples button').forEach(b=>b.onclick=()=>el('question').value=b.textContent);
el('copy').onclick = async ()=>{
  try {await navigator.clipboard.writeText(el('code').textContent); el('copy').textContent='Copied';}
  catch {el('copy').textContent='Select the code to copy';}
};
function snippet(question,stream) {
  const py = el('language').value==='Python', q=JSON.stringify(question), url=JSON.stringify(location.origin);
  el('install').textContent=py?'From the repository, run python -m pip install .':'From the repository, run npm install ./sdk/typescript';
  el('code').textContent=py?
    'from aitrust.client import Client\nclient = Client('+url+', "sandbox")\n'+
      (stream?'for event in client.stream('+q+'):\n    print(event)':'print(client.ask('+q+'))'):
    'import { Client } from "@aitrust/client";\nconst client = new Client('+url+', "sandbox");\n'+
      (stream?'for await (const event of client.stream('+q+')) console.log(event);':'console.log(await client.ask('+q+'));');
  el('copy').textContent='Copy code';
}
el('play').onsubmit=async e=>{
  e.preventDefault();
  const question=el('question').value,stream=el('stream').checked;
  el('run').disabled=el('back').disabled=el('show').hidden=true;
  el('state').textContent='Running'; el('answer').textContent=el('meta').textContent='';
  try {
    let result;
    if(stream) {
      for await(const event of client.stream(question)) {
        if(event.type==='delta') el('answer').textContent+=event.text;
        else result=event.result;
      }
    } else {
      const {answer,...metadata}=await client.ask(question);
      el('answer').textContent=answer||''; result=metadata;
    }
    el('state').textContent=result.status;
    if(result.reason) el('answer').textContent=result.reason;
    el('meta').textContent=JSON.stringify(result,null,2);
    snippet(question,stream); el('show').hidden=false;
  } catch(error) { el('state').textContent='Error'; el('answer').textContent=error.message; }
  finally {el('run').disabled=el('back').disabled=false;}
};
const catalog=await (await fetch('/plugins')).json();
for(const item of catalog.plugins) {
  const card=document.createElement('article'), title=document.createElement('strong');
  title.textContent=item.id+(item.id===catalog.selected?' · Active':'');
  card.append(title,document.createElement('br'),item.description); el('plugins').append(card);
}
