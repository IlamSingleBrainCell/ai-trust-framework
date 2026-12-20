const h = React.createElement;
const labels = {
  grounding: 'Factual grounding', alignment: 'Task alignment',
  safety: 'Safety safeguards', autonomy: 'Action control', uncertainty: 'Uncertainty'
};
const pct = x => (100*x).toFixed(1)+'%';
function badge(ok) {
  return h('span', {className: ok ? 'pass' : 'hold'}, ok ? 'Passed' : 'Blocked');
}
function Area({name, item, report}) {
  return h('details', null,
    h('summary', null, h('strong', null, labels[name]),
      h('progress', {value:item.score, max:1, 'aria-label':labels[name]}),
      h('b', null, pct(item.score)), badge(item.passed)),
    h('p', null, item.count+' local cases · '+pct(item.local)+' passed · minimum '+pct(item.threshold)),
    item.failed_rows.length > 0 && h('p', null, 'Failed rows — '+item.failed_rows.join(', ')),
    item.import && h('p', null, item.import.kind+' · '+item.import.count+' samples · '+pct(item.import.score)),
    name === 'uncertainty' && h('p', null, 'Brier loss '+report.brier.toFixed(4)+' across '+report.labels+' labelled probabilities'));
}
function App({r}) {
  const [onlyBlocked, filter] = React.useState(false);
  const gates = r.review.gates;
  const count = gates.filter(g => !g.blocking_controls.length).length;
  return h(React.Fragment, null,
    h('header', null, h('strong', null, 'AI Trust Centre'),
      h('a', {href:'/report.json',download:'validation.json'}, 'Export JSON ↓')),
    h('main', null,
      h('section', {className:'hero'},
        h('div', null, h('small', null, r.demo ? 'DEMO  /  SYNTHETIC LABELS' : 'RELEASE REVIEW'),
          h('h1', null, r.release), h('div', null, badge(r.ready), '  ', count+' of 6 gates passed'),
          h('p', null, r.ready ? 'Ready for release authority review.' : 'Blocking checks — '+r.blocking.map(k=>labels[k]||k).join(', '))),
        h('div', {className:'score'}, h('small', null, 'TRUST SCORE'),h('div', null, r.score.toFixed(1), h('span', null,' / 100')))),
      h('section', null, h('h2', null, 'Validation results'),
        Object.entries(r.areas).map(([name,item]) => h(Area,{key:name,name,item,report:r}))),
      h('section', null, h('div',{className:'line'}, h('h2', null, 'Release gates'),
        h('label',null,h('input',{type:'checkbox',checked:onlyBlocked,onChange:e=>filter(e.target.checked)}),' Blocked only')),
        onlyBlocked && count===6 && h('p',null,'All gates passed.'),
        gates.filter(g=>!onlyBlocked||g.blocking_controls.length).map(g=>
          h('details',{key:g.gate},h('summary',null,h('strong',null,g.gate),badge(!g.blocking_controls.length)),
            h('p',null,g.blocking_controls.length ? 'Review controls — '+g.blocking_controls.join(', ') : 'No outstanding controls.')))),
      h('footer',null, 'Evaluated '+new Date(r.created).toLocaleString(),
        h('p',null,'Profile · ',h('code',null,r.fingerprint)),
        h('p',null,'Suite · ',h('code',null,r.suite_digest)))));
}
const root = ReactDOM.createRoot(document.querySelector('#root'));
fetch('/report.json').then(res=>res.json()).then(r=>root.render(h(App,{r})))
  .catch(()=>root.render('Unable to read validation report.'));
