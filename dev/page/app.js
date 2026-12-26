const D=/*DATA*/null;
const $=(t,a,...k)=>{const e=document.createElement(t);for(const n in a||{}){const v=a[n];if(v==null||v===false)continue;
  if(n==='on')for(const x in v)e.addEventListener(x,v[x]);else if(n==='html')e.innerHTML=v;else if(n==='tip')e.dataset.tip=v;else e.setAttribute(n,v===true?'':v)}
  for(const c of k.flat(9))if(c!=null&&c!==false)e.append(c.nodeType?c:document.createTextNode(c));return e};
const N=n=>(n||0).toLocaleString('en-US'),pc=(a,b)=>b?(a>=b?'100 %':Math.min(99.9,100*a/b).toFixed(1)+' %'):'none';
const S=(n,one,many)=>N(n)+' '+(n===1?one:many||one+'s'),up=s=>s[0].toUpperCase()+s.slice(1);
const listed=x=>x.length<2?x.join(''):x.slice(0,-1).join(', ')+' and '+x[x.length-1];
/* one set of marks for the whole page */
const MARK={ok:'<circle cx="9" cy="9" r="8" fill="var(--good)"/><path d="M5 9.4l2.7 2.7L13 6.6" fill="none" stroke="var(--sheet)" stroke-width="2"/>',
 part:'<circle cx="9" cy="9" r="7" fill="none" stroke="var(--ink2)" stroke-width="2"/><path d="M9 2a7 7 0 0 1 0 14z" fill="var(--ink2)"/>',
 no:'<circle cx="9" cy="9" r="7" fill="none" stroke="var(--ink2)" stroke-width="2"/>',na:'<path d="M5 9h8" stroke="var(--none)" stroke-width="2"/>',
 old:'<circle cx="9" cy="9" r="7" fill="none" stroke="var(--ink2)" stroke-width="2"/><path d="M9 5v4.4l3 1.8" fill="none" stroke="var(--ink2)" stroke-width="2"/>',
 bad:'<path d="M9 1l8 15H1z" fill="var(--bad)"/><path d="M9 6v5M9 12.6v1.8" stroke="var(--sheet)" stroke-width="2"/>'};
const SAY={ok:'yes',part:'partly',no:'no',na:'does not apply',old:'on an earlier version',bad:'problem'};
const mark=(k,label)=>$('span',{html:`<svg class="mk" viewBox="0 0 18 18" role="img" aria-label="${label||SAY[k]}">${MARK[k]}</svg>`}).firstChild;
const STATE={verified:['ok','all its evidence is there'],partial:['part','evidence is missing'],none:['no','not verified on this version'],open:['bad','a bug is open']};
const more=()=>$('span',{class:'m',html:'<svg class="more" viewBox="0 0 12 12" aria-hidden="true"><path d="M4 1.5L8.5 6 4 10.5" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>'});
const tick=t=>t.split('`').map((x,i)=>i%2?$('code',null,x):x);                 /* `names` of the specification */
/* one tooltip for everything that carries data-tip */
const tip=document.getElementById('tip'),hide=()=>tip.classList.remove('on'),show=e=>{const t=e.target.closest&&e.target.closest('[data-tip]');if(!t)return hide();
  tip.textContent=t.dataset.tip;const r=t.getBoundingClientRect(),w=tip.offsetWidth,h=tip.offsetHeight;
  tip.style.left=Math.max(6,Math.min(innerWidth-w-6,r.left+r.width/2-w/2))+'px';tip.style.top=(r.top-h-7>4?r.top-h-7:r.bottom+7)+'px';tip.classList.add('on')};
for(const n of ['mouseover','focusin','click'])document.addEventListener(n,show);addEventListener('scroll',hide,{passive:true});
const full=c=>c.replace(/^argos /,'python3 -m argos ');
const copy=async(b,t)=>{let ok=true;try{await navigator.clipboard.writeText(t)}catch(e){const a=$('textarea',{style:'position:fixed;opacity:0'});a.value=t;document.body.append(a);a.select();ok=document.execCommand('copy');a.remove()}
  const o=b.dataset.t||(b.dataset.t=b.textContent);b.textContent=ok?'Copied':'Not copied';setTimeout(()=>b.textContent=o,1600)};
const cmd=c=>$('div',{class:'cmd'},$('code',null,full(c).split(' ').map((w,i)=>[i?' ':'',$('span',null,w)])),$('button',{type:'button','aria-label':'Copy the command',on:{click:e=>copy(e.currentTarget,full(c))}},'Copy'));
const copyBtn=(label,text,main)=>$('button',{type:'button',class:'btn'+(main?' main':''),on:{click:e=>copy(e.currentTarget,text)}},label);
const plain=(head,rows,num=[])=>$('div',{class:'scroll'},$('table',{class:'plain'},$('thead',null,$('tr',null,head.map((h,i)=>$('th',{class:num.includes(i)&&'num'},h)))),
  $('tbody',null,rows.map(r=>$('tr',null,r.map((c,i)=>$('td',{class:num.includes(i)&&'num'},c)))))));

/* ---- shell */
const openBugs=D.bugs.filter(b=>['claimed','confirmed'].includes(b.status)),V=D.reqs.filter(r=>r.state==='verified').length;
const REQ=Object.fromEntries(D.reqs.map(r=>[r.id,r])),failed=D.runs.length-D.counts.pass;
const unresolved = D.weak.filter(f=>f.status==='noresult');
const missed = D.weak.filter(f=>f.status!=='noresult');
const retryFault = f => f.sealed || f.kind==='violation' ? 'argos sabotage run' : 'argos recheck '+f.key;
const TABS=[['result','Result'],['decide','Your decisions',D.cards.length,'you','cards wait for you'],['bugs','Bugs',openBugs.length,'alert','bugs open'],
 ['spec','Specification',D.reqs.length-V,'','requirements without all their evidence',1],['quality','Spec quality',D.audit?.pending,'alert','findings to resolve'],['trace','Traceability'],['timing','Timing',D.cross.missing+D.cross.thin+D.cross.wrong,'','crossings missing, rare or wrong'],
 ['tests','Tests',failed,'alert','simulations that did not pass'],['detection','Detection',D.weak.length,'','faults to investigate'],['help','Help',0,'','',1]];
const app=document.getElementById('app'),P={},B={},mainEl=$('main');
const goTab=id=>{for(const [k] of TABS){const on=k===id;P[k].hidden=!on;B[k].setAttribute('aria-selected',String(on));B[k].tabIndex=on?0:-1}
  const t=B[id],l=t.parentNode;if(l.scrollWidth>l.clientWidth)l.scrollLeft=t.offsetLeft-l.clientWidth/2+t.offsetWidth/2;
  P[id].querySelectorAll('.lanes thead .hit').forEach(h=>{const s=h.closest('.scroll');s.scrollLeft=h.offsetLeft-s.clientWidth/2-20})};
const pickTab=(k,focus)=>{goTab(k);if(k==='tests'&&D.runs.length)showRuns('');history.replaceState(null,'',k==='trace'?traceHash():'#'+k);scrollTo(0,0);if(focus)B[k].focus()};
{const list=$('div',{role:'tablist','aria-label':'Parts of the report',on:{keydown:e=>{const i=TABS.findIndex(t=>B[t[0]]===document.activeElement),d={ArrowDown:1,ArrowRight:1,ArrowUp:-1,ArrowLeft:-1}[e.key];
  const n=e.key==='Home'?0:e.key==='End'?TABS.length-1:d?(i+d+TABS.length)%TABS.length:-1;if(n>=0){e.preventDefault();pickTab(TABS[n][0],true)}}}});
for(const [k,t,n,c,mean,gap] of TABS){
  B[k]=$('button',{type:'button',role:'tab',id:'t-'+k,'aria-controls':k,class:gap&&'gap',on:{click:()=>pickTab(k)}},t,n>0&&$('i',{class:c,title:N(n)+' '+mean},N(n)));list.append(B[k]);
  mainEl.append(P[k]=$('div',{class:'panel',role:'tabpanel',id:k,'aria-labelledby':'t-'+k,tabindex:-1}))}
const brand = $('div',{class:'brand'},$('span',{'aria-hidden':'true',class:'brand-eye'},$('i')),'Argos');
const top = $('div',{class:'top'},brand,$('h1',null,D.name),$('div',{class:'meta'},D.date));
app.append($('div',{class:'rail'},top,list,$('div',{class:'meta foot'},D.versions.map(v=>$('div',null,`${v[0]}: ${v[1]}`)))),mainEl)}
const put=(tab,...k)=>P[tab].append(...k.flat().filter(Boolean));
const sect=(id,title,intro,...k)=>$('section',{id},$('h2',null,title),intro&&$('p',{class:'sub'},intro),...k);
const advice=(tab,beside,...a)=>{a=a.filter(Boolean);if(!a.length)return;const x=$('aside',{class:'advice','aria-label':'Advice'},$('h3',null,'Advice'),$('div',null,a.map(([t,p,c])=>$('article',null,$('h4',null,t),$('p',null,p),c&&cmd(c)))));
  if(beside){const m=$('div');m.append(...P[tab].childNodes);P[tab].append(m,x);P[tab].classList.add('beside')}else P[tab].append($('div',{class:'under'},x))};

/* ---- the events of a bug, cycle by cycle. The columns that matter are tinted */
function lanes(b,around){
  let ev=b.events||[];const at=b.moment;
  if(around&&at!=null){const near=ev.filter(e=>Math.abs(e[0]-at)<=around);if(near.length)ev=near}
  const cyc=[...new Set(ev.map(e=>e[0]))],names=[...new Set(ev.map(e=>e[1]))].sort((a,c)=>ev.findIndex(e=>e[1]===a)-ev.findIndex(e=>e[1]===c));
  const cells=f=>cyc.flatMap((c,i)=>[i&&c-cyc[i-1]>1?f(null):null,f(c)].filter(Boolean));
  return $('div',{class:'scroll'},$('table',{class:'lanes'},$('thead',null,$('tr',null,$('th',{class:'row'},'cycle'),cells(c=>c==null?$('th',{class:'gap'}):$('th',{class:c===at&&'hit'},c)))),
    $('tbody',null,names.map(n=>$('tr',null,$('th',{class:'row',scope:'row',tip:D.events[n]},n),cells(c=>{if(c==null)return $('td',{class:'gap'});const e=ev.find(x=>x[0]===c&&x[1]===n);
      return $('td',{class:c===at&&'hit',tip:e&&`Cycle ${c}: ${D.events[n]||n}${e[2]?' ('+e[2]+')':''}`},e&&$('i',{role:'img','aria-label':`${n} in cycle ${c}`}))}))))))}
const names=b=>[...new Set((b.events||[]).filter(e=>e[0]===b.moment).map(e=>e[1]))];

const runLabels = {pass:'Passed', fail:'Failed', hang:'Timed out', none:'No verdict'};

/* ---- result */
{
  const header = $('header',{class:'report-heading'},
    $('h2',null,'Verification overview'),
    $('div',{class:'acts'}, D.history.length>1 && $('a',{href:'#progress'},'View changes'),
      copyBtn('Copy summary',D.summary)));
  const bug = openBugs[0];
  const issue = D.strange.some(f=>!f.bug);
  const primary = bug ? [bug.id, 'View '+bug.id] :
    issue ? ['tests?status=problem','Inspect failures'] :
    D.counts.none ? ['tests?status=none','Review missing verdicts'] :
    D.tone==='good' ? ['limits','Review limitations'] :
    D.cards.length ? ['decide','Review decisions'] :
    !D.reqs.length ? ['spec','View specification'] : ['proof','Review evidence'];
  const figure = bug && bug.moment!=null && bug.events?.length && $('figure',null,
    $('figcaption',null,$('b',null,'Event trace'),$('span',null,'Cycle '+bug.moment)),
    lanes(bug,10),$('p',null,bug.seen.replace(/ \(cycle.*$/,'')));
  const verdict = $('section',{id:'answer',class:'answer '+D.tone+(figure?' two':'')},
    $('div',null,
      $('h2',null,mark({bad:'bad',good:'ok',warn:'part'}[D.tone]),D.title),
      $('p',{class:'why'},D.why[0]),
      D.why.slice(1).map(t=>$('p',{class:'then'},t)),
      $('div',{class:'acts'},$('a',{class:'btn main',href:'#'+primary[0]},primary[1]),
        bug && copyBtn('Copy bug ticket',bug.ticket))),
    figure || null);
  put('result',header,verdict);

  const metrics = $('nav',{class:'metrics','aria-label':'Verification metrics'});
  function metric(label,to,have,total,caption,attention=false) {
    const fraction = total ? Math.min(have/total,1) : 0;
    const color = !total ? 'none' : attention ? 'warn' : fraction===1 ? 'good' : 'act';
    metrics.append($('a',{href:'#'+to},
      $('span',{class:'meter','aria-hidden':'true',style:'--amount:'+fraction*100+'%;--color:var(--'+color+')'}),
      $('span',null,$('span',{class:'metric-label'},label),
        $('strong',null,total ? N(have) : '—',total ? $('small',null,' / '+N(total)) : null),
        $('span',{class:'metric-note'},caption))));
  }
  metric('Requirements','spec',V,D.reqs.length,D.reqs.length?'Fully verified':'No requirements');
  metric('Timing','timing',D.cross.done,D.cross.possible,D.cross.wrong ?
    S(D.cross.wrong,'contradiction') : 'Crossings covered',D.cross.wrong);
  metric('Detection',unresolved.length ? 'inconclusive' : 'detection',D.faults.detected,D.faults.counted,
    unresolved.length ? N(unresolved.length)+' inconclusive' : !D.trained && D.faults.counted ?
    'Remeasure faults' : 'Faults detected',!D.trained || unresolved.length);
  metric('Simulations','tests',D.counts.pass,D.runs.length,D.runs.length ?
    (D.masked.length ? 'Passed with fixes' : 'Passed') : 'No runs yet',failed);
  put('result',metrics);
  if(D.masked.length && D.runs.length) put('result',$('p',{class:'mask-note'},'Simulations use a temporary fix for ',
    D.masked.map((id,i)=>[i?', ':'',$('a',{href:'#'+id},id)]),'.'));
  if (failed) {
    const overview = $('nav', {class:'run-overview', 'aria-label':'Simulation results'});
    for (const [status, label] of Object.entries(runLabels)) {
      const count = D.counts[status];
      const content = [$('b', null, N(count)), label];
      overview.append(count ? $('a', {class:status, href:'#tests?status='+status}, content) : $('span', null, content));
    }
    put('result', overview);
  }

  const review = $('div',{class:'review'});
  const proofs = $('div',{class:'proof'});
  const pending = D.proof.filter(p=>p.state!=='ok').length;
  const filters = $('div',{class:'seg',role:'group','aria-label':'Filter sign-off checks'});
  const labels = {read:'Specification read',accepted:'Human approval',evidence:'Requirement evidence',
    time:'Event crossings',noticed:'Fault detection',attacked:'RTL review',closed:'Bugs closed',exam:'Blind exam'};
  for(const p of D.proof) {
    const link = p.id==='coverage' ? 'coverage' : p.id==='noticed' && unresolved.length ? 'inconclusive' : p.to;
    const state = {ok:'Complete',part:'Partial',no:'Missing',bad:'Problem',old:'Outdated'}[p.state];
    proofs.append($('details',{'data-state':p.state},
      $('summary',null,mark(p.state,state),$('span',null,labels[p.id]||p.short),
        $('span',{class:'v'},p.value),more()),
      $('div',{class:'in'},$('h4',null,p.ask),$('p',null,p.said),$('p',{class:'sub'},p.limit),
        $('a',{href:'#'+link},'Open '+TABS.find(t=>t[0]===p.to)[1]))));
  }
  for(const [open,label] of [[false,'All '+D.proof.length],[true,'Open '+pending]]) {
    filters.append($('button',{type:'button','aria-pressed':String(!open),on:{click:e=>{
      for(const button of filters.children) button.setAttribute('aria-pressed',String(button===e.currentTarget));
      for(const proof of proofs.children) proof.hidden=open && proof.dataset.state==='ok';
      empty.hidden=!open || pending>0;
    }}},label));
  }
  const empty = $('p',{class:'sub',hidden:true},'All sign-off checks are complete.');
  review.append($('section',{id:'proof'},$('header',null,$('h2',null,'Sign-off checks'),filters),proofs,empty));

  if(D.left.length) {
    const queue = $('section',{id:'left'});
    const roles = Object.fromEntries(D.groups);
    const select = $('select',{'aria-label':'Filter actions by owner'},
      $('option',{value:''},'All owners'),D.left.map(([id])=>$('option',{value:id},roles[id])));
    queue.append($('header',null,$('h2',null,'Next actions'),select));
    const groups = [];
    for(const [id,rows] of D.left) {
      const group = $('div',{class:'owner','data-owner':id},$('h3',null,roles[id]));
      for(const r of rows) {
        const action = r.to ? $('a',{href:'#'+r.to},r.text) : r.text;
        const line = $('div',{class:'action'},r.who && $('b',null,r.who+' '),action);
        if(r.do[0] && id!=='agents') line.append(cmd(r.do[0]));
        group.append(line);
      }
      if(id==='agents') group.querySelector('h3').append(copyBtn('Copy /argos-verify','/argos-verify'));
      if(id==='you' && rows[0].ask) group.append($('p',{class:'sub small'},'Ask guide “'+rows[0].ask+'” in chat.'));
      groups.push(group);
      queue.append(group);
    }
    select.addEventListener('change',()=>{
      for(const group of groups) group.hidden=!!select.value && group.dataset.owner!==select.value;
    });
    review.append(queue);
  }
  put('result',review);
  if(D.holds.length) put('result',$('section',{id:'holds'},$('h3',null,'Supporting results'),
    $('ul',{class:'holds'},D.holds.map(h=>$('li',null,up(h)+'.')))));
{const h=D.history,now=h[h.length-1],was=h[h.length-2];if(was){
  const d=[['verified','requirement with all its evidence','requirements with all their evidence'],['crossed','crossing seen','crossings seen'],['detected','injected mistake noticed','injected mistakes noticed'],['attacks','attack made','attacks made'],['bugs','bug found','bugs found'],['closed','bug closed','bugs closed'],['requirements','requirement','requirements']]
   .map(([k,o,m])=>[now[k]-was[k],o,m]).filter(x=>x[0]).map(([n,o,m])=>$('li',null,$('b',null,(n>0?'+':'−')+N(Math.abs(n))),' '+(Math.abs(n)===1?o:m)));
  const x=i=>44+i*(560-44-140)/Math.max(1,h.length-1),line=(title,series,top,fmt)=>{const W=560,HT=210,b=HT-28,y=v=>b-(b-14)*v/top;let s=`<svg viewBox="0 0 ${W} ${HT}" role="img" aria-label="${title}">`;
    for(const t of [0,.5,1])s+=`<line x1="44" x2="${W-140}" y1="${y(top*t)}" y2="${y(top*t)}" stroke="var(--line)"/><text x="38" y="${y(top*t)+4}" text-anchor="end">${fmt(top*t)}</text>`;
    const ends=series.map((q,i)=>({i,y:y(q.v[q.v.length-1])})).sort((a,b)=>a.y-b.y);for(let k=1;k<ends.length;k++)if(ends[k].y-ends[k-1].y<16)ends[k].y=ends[k-1].y+16;
    const over=Math.max(0,ends[ends.length-1].y-b);for(const e of ends)e.y-=over;
    series.forEach((q,i)=>{const e=ends.find(z=>z.i===i),l=y(q.v[q.v.length-1]);s+=`<polyline fill="none" stroke="var(--l${i+1})" stroke-width="2" stroke-linejoin="round" points="${q.v.map((v,k)=>x(k)+','+y(v)).join(' ')}"/><circle cx="${x(h.length-1)}" cy="${l}" r="4.5" fill="var(--l${i+1})" stroke="var(--page)" stroke-width="2"/><line x1="${x(h.length-1)+6}" x2="${W-130}" y1="${l}" y2="${e.y}" stroke="var(--l${i+1})"/><text class="name" x="${W-126}" y="${e.y+4}">${q.n}</text>`});
    return $('div',null,$('h3',null,title),$('div',{html:s+`<text x="44" y="${HT-6}">${h[0].date}</text><text x="${W-140}" y="${HT-6}" text-anchor="end">${now.date}</text></svg>`}))};
  const share=(a,b)=>h.map(p=>p[b]?100*p[a]/p[b]:0),top=Math.max(4,...h.map(p=>p.bugs));
  put('result',sect('progress','Since the previous report',null,d.length?$('ul',{class:'delta'},d):$('p',null,'Nothing moved.'),h.length>2&&$('div',{class:'charts'},
    line('Evidence, in percent',[{n:'Crossings',v:share('crossed','possible')},{n:'Mistakes noticed',v:share('detected','counted')},{n:'Requirements',v:share('verified','requirements')},{n:'Attacks',v:share('attacks','attacks_all')}],100,v=>v),
    line('Bugs',[{n:'Found',v:h.map(p=>p.bugs)},{n:'Closed',v:h.map(p=>p.closed)}],top%2?top+1:top,v=>v)),
    h.length>2&&$('details',null,$('summary',null,'The same figures in a table'),plain(['Date','Requirements','Crossings','Mistakes noticed','Attacks','Bugs','Closed'],h.map(p=>[p.date,`${p.verified} of ${p.requirements}`,`${N(p.crossed)} of ${N(p.possible)}`,`${p.detected} of ${p.counted}`,`${p.attacks} of ${p.attacks_all}`,p.bugs,p.closed])))))}}}

// Old reports may predate the separate RTL fingerprint.
{
  const now=D.history[D.history.length-1];
  const previous=D.history.slice(0,-1).reverse().filter(p=>p.rtl && p.stamp);
  if(now && now.rtl && previous.length) {
    const table=$('div'), label=p=>p.rtl+' · '+p.stamp.slice(0,10);
    const select=$('select',{'aria-label':'Compare with snapshot'},
      previous.map((p,i)=>$('option',{value:i},p.date+' · '+label(p)+' · #'+(previous.length-i))));
    const compare=()=>{
      const p=previous[Number(select.value)];
      const ratio=(r,a,b)=>r[b] ? N(r[a])+' / '+N(r[b])+' ('+pc(r[a],r[b])+')' : '—';
      const metric=(title,a,b)=>[title,ratio(p,a,b),ratio(now,a,b)];
      const detection=r=>r.current_faults ? ratio(r,'detected','counted') : 'Unconfirmed';
      table.replaceChildren(plain(['Evidence','Baseline','Current'],[
        ['RTL',p.rtl,now.rtl],['All inputs',p.stamp.slice(0,10),now.stamp.slice(0,10)],
        ['Temporary fixes',p.masked.join(', ')||'None',now.masked.join(', ')||'None'],
        ['Verdict',p.verdict,now.verdict],metric('Requirements','verified','requirements'),
        metric('Timing','crossed','possible'),metric('Simulations','passed','simulations'),
        ['Fault detection',detection(p),detection(now)],['Open bugs',p.bugs-p.closed,now.bugs-now.closed]
      ]));
    };
    select.value=String(Math.max(0,previous.findIndex(p=>p.rtl!==now.rtl)));
    select.addEventListener('change',compare);
    compare();
    put('result',sect('versions','Compare RTL versions','The input fingerprint also tracks the bench, specification and simulation settings. Changes can affect the comparison.',
      $('div',{class:'tools'},$('label',null,'Baseline ',select)),table));
  }
}

/* ---- the seven distances around an event */
const COL=['3 to 5 cycles before','2 cycles before','1 cycle before','in the same cycle','1 cycle after','2 cycles after','3 to 5 cycles after'],SHORT=['−3..5','−2','−1','same','+1','+2','+3..5'];
const AT=new Map(D.cells.names.map((n,i)=>[n,i])),ST={d:'done',t:'thin',m:'missing',i:'impossible',w:'wrong'};
const cellName=(a,b,i)=>i===3?[a,b].sort().join('='):i<3?`${b}>${a}:${['3-5','2','1'][i]}`:`${a}>${b}:${['1','2','3-5'][i-4]}`;
const shade=n=>n<30?'c1':n<100?'c2':n<1000?'c3':'c4',shorter=n=>n>=1e6?(n/1e6).toFixed(1)+'M':n>=1000?(n/1000).toFixed(n<10000?1:0)+'k':String(n);
function timeTable(a,counts,own,only,rows=D.base){
  const row=b=>{const tr=$('tr',null,$('th',{class:'row',scope:'row',tip:D.events[b]},b.split(/(?<=_)/).map((p,i)=>[i?$('wbr'):null,p])));
    COL.forEach((_,i)=>{const name=cellName(a,b,i),x=AT.get(name);if(x==null||only&&!only.includes(i)){tr.append($('td',only&&x!=null?{tip:'Not counted for one state at a time'}:null));return}
      const st=ST[D.cells.status[x]],n=counts?counts[x]||0:D.cells.count[x];let cls,txt=n?shorter(n):'';
      if(st==='impossible'){cls='imp';txt=''}else if(own){cls=n?(n<10?'c1':n<100?'c2':n<1000?'c3':'c4'):'c0'}
      else if(st==='missing'){cls='zero';txt='0'}else if(st==='thin')cls='thin';else cls=shade(n);
      const why=D.cells.why[x]<0?'':D.reasons[D.cells.why[x]];
      tr.append($('td',{class:cls,tip:`${b} ${COL[i]}${i===3?' as ':' '}${a}`+(st==='impossible'?': excluded. '+up(why):`: ${S(n,'time')}`+(st==='wrong'?'. It was declared impossible':''))},txt))});
    return tr};
  return $('div',{class:'scroll'},$('table',{class:'time'},$('thead',null,$('tr',null,$('th'),SHORT.map((s,i)=>$('th',{class:i===3&&'now',tip:COL[i]},s)))),$('tbody',null,rows.map(row))));
}
const pairs=x=>{const o={};for(let i=0;i<(x||[]).length;i+=2)o[x[i]]=x[i+1];return o};
const timeKey=own=>$('div',{class:'key'},own?[$('span',null,$('i',{class:'c1'}),'under 10'),$('span',null,$('i',{class:'c2'}),'10 to 99')]:
  [$('span',null,$('i',{class:'c1'}),`${D.need[0]} to 29 times`),$('span',null,$('i',{class:'c2'}),'30 to 99')],
  $('span',null,$('i',{class:'c3'}),'100 to 999'),$('span',null,$('i',{class:'c4'}),'1,000 or more'),$('span',null,$('i',{class:'imp'}),'excluded by a reason'),
  own&&$('span',null,$('i',{class:'c0'}),'not seen'),!own&&$('span',null,$('i',{class:'thin'}),`seen, but fewer than ${D.need[0]} times`),!own&&$('span',null,$('i',{class:'zero'}),'never seen'));

/* Multiple documents can have the same section and sentence numbers. */
const qualified=new Set(D.spec.map(c=>c.doc)).size>1;
const refKey=(c,id)=>(qualified?c.doc+':':'')+id;
const clauseKey=c=>refKey(c,c.clause);

/* ---- one requirement */
function detail(r){
  const own=r.events[0],box=$('div'),seen=pairs(r.seen),draw=e=>box.replaceChildren(timeTable(e,seen,true),timeKey(true)),l=r.latency;if(own)draw(own);
  const pick=r.events.length>1&&$('select',{'aria-label':'Event at the centre',on:{change:e=>draw(e.target.value)}},r.events.map(e=>$('option',{value:e},e)));
  return $('div',{class:'body'},
    (r.scope||qualified)&&$('p',{class:'sub'},[r.doc,r.scope].filter(Boolean).join(' · ')),$('h4',null,`${r.id}: what Argos understands`),$('p',null,r.says),
    l&&$('p',{class:'sub'},`In time: from ${l.from} to ${l.to}, ${String(l.min)===String(l.max)?(l.min==0?'same cycle':l.min==1?'1 cycle':l.min+' cycles'):`${l.min} to ${l.max} cycles`}.`),
    r.quote.length>1&&$('p',{class:'sub'},'It comes from ',S(r.quote.length,'sentence'),': ',r.quote.map((q,i)=>[i?' ... ':'','“',tick(q),'”'])),
    $('h4',null,'Its evidence'),$('dl',{class:'steps7'},r.stale.map(m=>[mark('bad'),$('dt',null,'Up to date'),$('dd',null,up(m))]),
      D.stepnames.map(([k,name])=>[mark(r.steps[k][0]),$('dt',null,name),$('dd',null,k==='clean'&&r.bugs.length?r.bugs.map((b,i)=>[i?', ':'',$('a',{href:'#'+b},b)]):up(r.steps[k][1]))])),
    (r.how||r.code.length>0)&&$('h4',null,'How it is checked'),r.how&&$('p',null,r.how),
    r.checks.length>0&&$('p',{class:'sub'},'Seen by ',r.checks.map((c,i)=>[i?', ':'',$('code',null,c[0]),` (${N(c[1])} times)`]),'.'),
    r.code.length>0&&$('pre',{class:'src code'},r.code.map(c=>[$('b',null,`${c[0]}:${c[1]}  `),c[2]+'\n'])),
    $('p',{style:'margin-top:14px'},$('a',{href:'#trace?req='+r.id},'See its tests, checkers, coverage and mutations')),
    own&&[$('h4',null,'What happened around it'),$('p',{class:'sub'},'How many times it was verified with each other event before, after or in the same cycle as ',pick||$('b',null,own),pick?'':'.'),box]);
}

/* ---- the specification, sentence by sentence, with its evidence in the margin */
{const worst=u=>!u.reqs.length?(u.aside||u.kind==='table'?'aside':'gap'):['open','none','partial','verified'].find(s=>u.reqs.some(i=>REQ[i]&&REQ[i].state===s)),cls={open:'open',none:'none',partial:'part',verified:'ok',aside:'aside',gap:'gap'};
const mean={open:'a bug is open',none:'not verified',partial:'evidence is missing',verified:'all its evidence is there',aside:'holds no requirement',gap:'nobody read it'};
const units=D.spec.flatMap(c=>c.units),box=$('div');let view='text',filter='all',text='',lack=null,input;
const lacks=r=>D.stepnames.filter(([k])=>['no','bad'].includes(r.steps[k][0])).length;
const short=r=>r.state==='open'?listed(r.bugs)+' open':r.state==='verified'?'all its evidence':(()=>{const m=D.stepnames.filter(([k])=>k!=='accepted'&&['no','bad'].includes(r.steps[k][0])).map(([k])=>({twice:'a second reading',checked:'a verification',configs:'configurations',crossed:'crossings',noticed:'a noticed mistake',clean:'an answer'})[k]);return 'lacks '+(m[0]||'evidence')+(m.length>1?` and ${m.length-1} more`:'')})();
const good=r=>(filter==='all'||(filter==='open'?r.state==='open':r.state!=='verified'))&&(!lack||['no','bad'].includes(r.steps[lack][0]))&&
  text.toLowerCase().split(/\s+/).filter(Boolean).every(x=>(r.id+' '+(r.scope||'')+' '+(r.doc||'')+' '+r.says+' '+r.quote.join(' ')+' '+r.clause+' '+r.events.join(' ')+' '+(r.tag||'')).toLowerCase().includes(x));
const free=()=>filter==='all'&&!text&&!lack;
function drawText(){
  const out=[];for(const c of D.spec){const us=c.units.filter(u=>free()||u.reqs.some(i=>REQ[i]&&good(REQ[i]))||text&&filter==='all'&&u.text.toLowerCase().includes(text.toLowerCase()));if(!us.length&&!(free()&&c.units.length===0))continue;
    const rs=[...new Set(c.units.flatMap(u=>u.reqs))],ok=rs.filter(i=>REQ[i]&&REQ[i].state==='verified').length;
    out.push($('section',{class:'clause',id:'clause-'+clauseKey(c),style:'margin-top:34px'},$('h3',null,`${clauseKey(c)} ${c.title}`,rs.length>0&&$('span',null,`${ok} of ${rs.length} complete`)),us.map(u=>{
      const row=$('div',{class:'unit',id:'u-'+refKey(c,u.id)}),cols=u.kind==='row'||u.kind==='table'?u.text.split(' | '):null;
      row.append(cols?$('p',{class:!u.reqs.length&&'aside'},cols.map((x,i)=>[i?', ':'',i===1?$('b',null,x):x]),u.aside&&$('i',null,u.aside)):$('p',{class:!u.reqs.length&&'aside'},tick(u.text),u.aside&&$('i',null,'No requirement: '+u.aside[0].toLowerCase()+u.aside.slice(1)),D.reqs.length>0&&!u.reqs.length&&!u.aside&&$('i',null,'Nobody read this sentence yet')),
        $('div',{class:'refs'},u.reqs.filter(i=>REQ[i]).map(i=>{const r=REQ[i],b=$('button',{type:'button',class:'ref','data-req':i,'aria-expanded':'false',on:{click:()=>{const was=b.getAttribute('aria-expanded')==='true';row.querySelectorAll('.body').forEach(x=>x.remove());row.querySelectorAll('.ref').forEach(x=>x.setAttribute('aria-expanded','false'));
          if(!was){row.append(detail(r));b.setAttribute('aria-expanded','true')}}}},mark(...STATE[r.state]),$('span',null,i),$('span',null,short(r)));return b})));
      return row})))}
  box.replaceChildren(...out,...(out.length?[]:[$('p',{class:'sub'},'Nothing matches.')]))}
function drawTable(){
  const rs=D.reqs.filter(good),cnt=k=>[D.reqs.filter(r=>r.steps[k][0]==='ok').length,D.reqs.filter(r=>r.steps[k][0]!=='na').length];
  box.replaceChildren($('p',{class:'sub',style:'margin-top:14px'},'Press the title of a column to keep only the requirements that lack it.'),$('div',{class:'scroll'},$('table',{class:'matrix'},$('thead',null,$('tr',null,$('th',null,'Requirement'),$('th',null,''),D.stepnames.map(([k,name])=>$('th',{class:'c'},
    $('button',{type:'button','aria-pressed':String(lack===k),on:{click:()=>{lack=lack===k?null:k;draw()}}},name,$('i',null,cnt(k).join(' of '))))))),
   $('tbody',null,rs.map(r=>{const tr=$('tr',null,$('td',null,$('button',{type:'button',class:'link','data-req':r.id,'aria-expanded':'false',on:{click:e=>{const n=tr.nextSibling;if(n&&n.classList.contains('det')){n.remove();e.currentTarget.setAttribute('aria-expanded','false')}else{tr.after($('tr',{class:'det'},$('td',{colspan:9},detail(r))));e.currentTarget.setAttribute('aria-expanded','true')}}}},r.id)),
     $('td',{class:'says'},r.says),D.stepnames.map(([k,name])=>$('td',{class:'c',tip:`${name}: ${r.steps[k][1]}`},mark(r.steps[k][0],`${name}: ${r.steps[k][1]}`))));return tr})))),!rs.length?$('p',{class:'sub'},'Nothing matches.'):'')}
const draw=()=>view==='text'?drawText():drawTable();
const seg=(label,items,get,set)=>{const s=$('div',{class:'seg',role:'group','aria-label':label},items.map(([k,t])=>$('button',{type:'button','data-k':k,'aria-pressed':String(k===get()),on:{click:()=>{set(k);sync();draw()}}},t)));s.get=get;return s};
const s1=seg('View',[['text','Along the text'],['table','Table of evidence']],()=>view,k=>{view=k;lack=null}),s2=seg('Filter',[['all','All'],['missing','Something missing'],['open','Bug open']],()=>filter,k=>{filter=k});
const sync=()=>[s1,s2].forEach(s=>[...s.children].forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.k===s.get()))));
{
  const a=D.audit;
  const panel=sect('spec-audit','Specification Quality',
    !a?.units?'Import the specification and regenerate this report to run the audit.':
    [S(a.units,'source unit'),S(a.registers,'register'),S(a.windows,'numeric window'),S(a.figures,'figure')].join(' · '));
  if(a?.units){
    panel.append($('p',null,a.findings.length?N(a.pending)+' open out of '+S(a.findings.length,'finding')+'.':'No issue found by the supported checks.'),
      $('p',{class:'sub'},'Review conditions and diagrams manually. The audit compares explicit values and matching contexts. '+S(a.symbolic,'symbolic window')+' excluded from numeric comparisons.'));
    const list=$('div',{class:'findings'});
    const filter=$('select',{'aria-label':'Filter specification findings'},...['All','Open','Resolved'].map(t=>$('option',null,t)));
    const drawAudit=()=>{
      list.replaceChildren(...a.findings.filter(f=>filter.value==='All'||(filter.value==='Resolved')===f.resolved).map(f=>
        $('article',{id:f.id},$('h3',null,mark(f.resolved?'ok':f.kind==='review'?'part':'bad'), ' ',f.message),
          $('p',{class:'sub'},[f.id,f.code,f.kind,f.question].filter(Boolean).join(' · ')),
          f.sources.map(s=>$('blockquote',null,$('b',null,s.doc,' §',s.clause,' ',s.req&&REQ[s.req]?$('a',{href:'#'+s.req},s.req):s.unit&&$('a',{href:'#u-'+encodeURIComponent(refKey(s,s.unit))},s.unit)),$('p',null,s.text))),
          f.fix&&$('p',null,'Correct the conflicting requirements to apply this decision.'),
          f.answer?$('p',null,$('b',null,'Decision · '),f.answer):$('p',null,f.question?$('a',{href:'#decide'},'Awaiting your answer'): 'Awaiting review'))));
      if(!list.children.length)list.append($('p',{class:'sub'},'No matching findings.'));
    };
    if(a.findings.length){filter.onchange=drawAudit;drawAudit();panel.append(filter,list)}
    if(a.findings.some(f=>!f.question))panel.append(cmd('argos spec audit --questions'));
    if(a.findings.some(f=>f.question&&!f.answer))panel.append(cmd('argos decide questions'));
  }
  put('quality',panel);
  advice('quality',true,['Compare sources','Check that mode, clock, target and reset domain match. Correct the source or ask its owner to resolve the conflict.','argos spec audit'],
    ['Review the changes','Import revised documents before updating the requirements and checks.','argos spec diff']);
}
put('spec',$('section',{id:'reading'},$('h2',null,!D.reqs.length?'The specification waits for its reader':V===D.reqs.length?`All ${S(V,'requirement')} have all their evidence`:`${V} of ${S(D.reqs.length,'requirement')} have all their evidence`),
  $('p',{class:'sub'},!D.reqs.length?`This is the text as Argos sees it: ${S(units.length,'sentence')}. Check that nothing is missing, then choose the agent lead in the chat.`:'This is the text of the specification. In the margin, the requirements that Argos took from each sentence, and where they stand. Open one to follow it from its sentence to its check.'),
  $('nav',{class:'map','aria-label':'The whole document at a glance'},D.spec.filter(c=>c.units.length).map(c=>$('div',{style:`--n:${c.units.length}`},c.units.map(u=>$('a',{href:'#u-'+encodeURIComponent(refKey(c,u.id)),class:cls[worst(u)],'aria-label':`${u.id}: ${mean[worst(u)]}`,tip:`${clauseKey(c)} ${c.title}: ${mean[worst(u)]}`}))))),
  $('div',{class:'key'},[['ok','background:var(--good)','all its evidence'],['part','background:var(--gold)','evidence missing'],['none','background:var(--none)','not verified'],['open','background:var(--bad)','bug open'],['aside','box-shadow:inset 0 0 0 1px var(--none)','holds no requirement'],['gap','background:repeating-linear-gradient(135deg,var(--bad) 0 3px,transparent 3px 6px)','not read']].filter(([k])=>units.some(u=>cls[worst(u)]===k)).map(([k,st,t])=>$('span',null,$('i',{style:st}),t))),
  $('div',{class:'tools',hidden:!D.reqs.length},s1,s2,input=$('input',{type:'search',placeholder:'Search a word, a clause, an event','aria-label':'Search the specification',on:{input:e=>{text=e.target.value;draw()}}})),box));
drawText();
window.showReq=id=>{view='text';filter='all';text='';lack=null;input.value='';sync();drawText();const b=box.querySelector(`[data-req="${id}"]`);if(b){b.click();b.closest('.unit').scrollIntoView()}};
window.wholeSpec=()=>{if(view!=='text'||!free()){view='text';filter='all';text='';lack=null;input.value='';sync();drawText()}};
advice('spec',false,['Read one clause you know by heart','Open its requirements and follow one to its check. If you do not believe that one, the rest is not worth reading.'],
  D.reqs.some(r=>r.steps.noticed[0]==='no')&&['A check that never caught anything is unproven',`Nobody ever saw a violation of ${S(D.reqs.filter(r=>r.steps.noticed[0]==='no').length,'requirement')}. The saboteur breaks them on purpose, one by one.`,'argos sabotage list'],
  D.reqs.some(r=>r.steps.twice[0]==='no')&&['Have the text read twice',`${S(D.reqs.filter(r=>r.steps.twice[0]==='no').length,'example')} wait for a second reader. Use another model: the same one tends to repeat its mistake.`,'argos req quiz'],
  ['What is not in the text cannot be verified','When a sentence is silent on a case, the right answer is a question to its author, not a guess in a check.'])}

/* ---- timing */
{
  const c=D.coverage;
  if(c && (c.rows.length||c.stale||c.missing.length)){
    const missing=c.missing.length?' Missing metrics include '+c.missing.join(', ')+'.':'';
    const note=c.stale?'The export is from an earlier version. Import a new measurement.':
      c.rows.length?'Imported from '+c.source+' on '+c.date+'. Each scope is shown separately.':'No measurements on this version.';
    const rows=c.rows.slice().sort((a,b)=>a.covered/a.total-b.covered/b.total);
    put('timing',sect('coverage','Functional and code coverage',note+missing,
      rows.length>0&&plain(['Scope','Metric','Covered','Rate','Target'],rows.map(r=>[
        r.scope,r.metric,N(r.covered)+' / '+N(r.total),pc(r.covered,r.total),
        r.goal?[mark(r.below?'bad':'ok'), ' '+r.goal+' %']:'—']),[2,3,4]),
      cmd(c.rows.length?'argos coverage show':'argos coverage stamp')));
  }
}
if(D.base.length){
  const states=Object.keys(D.in_state).sort(),counted=new Set(Object.values(D.in_state).flatMap(x=>x.filter((_,i)=>!(i%2)))),near=[0,1,2,3,4,5,6].filter(i=>D.base.some(a=>D.base.some(b=>counted.has(AT.get(cellName(a,b,i))))));let ev=null,state='';
  const pair=(a,b)=>{let miss=0,thin=0,min=Infinity,sum=0,poss=0;const c=state&&S1;for(const i of c?near:[0,1,2,3,4,5,6]){const x=AT.get(cellName(a,b,i));if(x==null)continue;const s=D.cells.status[x];if(s==='i')continue;poss++;const n=c?c[x]||0:D.cells.count[x];sum+=n;min=Math.min(min,n);if(c?!n:s==='m')miss++;else if(!c&&s==='t')thin++}
    return{miss,thin,min,sum,poss}};
  const lackOf=a=>D.base.reduce((t,b)=>{const p=pair(a,b);return t+p.miss+p.thin},0);let S1=null;
  ev=[...D.base].sort((a,b)=>lackOf(b)-lackOf(a))[0];if(!lackOf(ev))ev=(openBugs[0]&&names(openBugs[0]).find(n=>D.base.includes(n)))||D.base[0];
  const heat=$('div'),around=$('div'),says=$('p',{class:'sub'}),hint=$('p',{class:'sub small'}),note=$('p',{class:'sub small'});
  const sel=$('select',{'aria-label':'Event at the centre',on:{change:e=>{ev=e.target.value;draw()}}},D.base.map(b=>$('option',{value:b},b)));
  const ss=states.length>0&&$('select',{'aria-label':'Configuration or state',on:{change:e=>{state=e.target.value;S1=pairs(D.in_state[state]);draw()}}},$('option',{value:''},'in any state'),states.map(x=>$('option',{value:x},'only with '+x.replace('=',' = '))));
  const pickEv=a=>{ev=a;draw()};
  function draw(){sel.value=ev;
    heat.replaceChildren($('div',{class:'scroll'},$('table',{class:'heat'},$('tbody',null,D.base.map((a,i)=>$('tr',{class:a===ev&&'on'},$('th',{class:'row',scope:'row'},$('button',{type:'button',tip:D.events[a],on:{click:()=>pickEv(a)}},a)),
      D.base.slice(0,i+1).map(b=>{const p=pair(a,b);return $('td',{class:!p.poss?'imp':state?(p.miss===p.poss?'c0':p.miss>p.poss/2?'c1':p.miss?'c2':'c3'):p.miss?'zero':p.thin?'thin':shade(p.min),on:{click:()=>pickEv(a)},tip:`${a} and ${b}: `+(!p.poss?'excluded at every distance':`${p.poss-p.miss-p.thin} of ${p.poss} distances ${state?'seen in this state':'seen often enough'}, ${N(p.sum)} times in all`)})})))),
      $('tfoot',null,$('tr',{class:'last'},$('th'),D.base.map(b=>$('th',null,$('span',null,b))))))),
      state?$('div',{class:'key'},[['c3','every distance seen'],['c2','more than half'],['c1','less than half'],['c0','none'],['imp','excluded by a reason']].map(([k,t])=>$('span',null,$('i',{class:k}),t))):timeKey(false));
    hint.textContent=state?`The colour shows how many of its distances were seen while ${state.replace('=',' = ')}, up to 2 cycles apart. Press a pair to see them below.`:'The colour shows the rarest of its distances. Press a pair to see them all below.';
    says.textContent=`${ev}: ${D.events[ev]}.`;around.replaceChildren(timeTable(ev,state?S1:null,!!state,state?near:null),state?timeKey(true):'');
    note.textContent=state?`Counted only while ${state.replace('=',' = ')}. The goal adds all the states together, so an empty box here is a hint for the next tests, not a failure.`:''}
  put('timing',sect('time',D.cross.missing+D.cross.thin===0?`All ${N(D.cross.possible)} crossings in time were seen`:`${N(D.cross.done)} of ${N(D.cross.possible)} crossings in time were seen`,
    `Most late bugs need two events at the wrong distance. Every pair is tried from the same cycle to five cycles apart, and counts when it was seen at least ${S(D.need[0],'time')} in ${S(D.need[1],'simulation')}. ${N(D.cross.impossible)} crossings were excluded, each with a reason that you accept or refuse.`,
    $('div',{class:'tools'},ss),$('h3',{style:'margin:18px 0 8px'},'Each pair of events'),hint,heat),
   $('section',{id:'around',style:'margin-top:34px'},$('h3',{style:'margin:0 0 4px'},$('label',null,'Clock cycles around ',sel)),says,around,note),
   Object.keys(D.states).length>0&&sect('states','Configurations that changed while it was running',`Verifying a configuration once is not enough: it must also change at a bad moment. ${N(D.moves.reduce((t,m)=>t+m[1],0))} changes were seen.`,
    plain(['State','Its values','Changes seen'],Object.entries(D.states).map(([s,v])=>[$('b',null,s),v.join(', '),D.moves.filter(m=>m[0].startsWith(s+':')).map(m=>m[0].slice(s.length+1).replace('>',' to ')+' ('+N(m[1])+')').join(', ')||'none']))));
  draw();
  if(D.triples){
    const indices=D.cells.names.map((n,i)=>i).filter(i=>D.cells.names[i].split('=').length===3);
    const body=$('div'), filter=$('select',{'aria-label':'Triple status'},
      [['open','Open'],['d','Covered'],['i','Excluded'],['all','All']].map(([value,label])=>$('option',{value},label)));
    const search=$('input',{type:'search','aria-label':'Search triples',placeholder:'Event name'});
    const drawTriples=()=>{
      const rows=indices.filter(i=>(filter.value==='all'||(filter.value==='open'?'mtw':filter.value).includes(D.cells.status[i]))
        &&D.cells.names[i].toLowerCase().includes(search.value.trim().toLowerCase()));
      body.replaceChildren($('p',{class:'sub'},S(rows.length,'combination')+(rows.length>100?' · First 100 shown. Refine the search.':'')),
        plain(['Simultaneous events','Hits','Runs','Status'],rows.slice(0,100).map(i=>{
          const name=D.cells.names[i], why=D.reasons[D.cells.why[i]];
          return [D.cells.status[i]==='i'?name:$('a',{href:'#trace?cov='+encodeURIComponent(name.replaceAll('=','&'))},name),
            N(D.cells.count[i]),N(D.cells.runs[i]),ST[D.cells.status[i]]+(why?' · '+why:'')];
        }),[1,2]));
    };
    filter.onchange=search.oninput=drawTriples;
    drawTriples();
    put('timing',sect('triples','Three events in the same cycle','Only simultaneous observations count. Open a combination to see its test and requirement links.',
      $('div',{class:'tools'},filter,search),body));
  }
  advice('timing',true,D.cross.missing+D.cross.thin>0?['Close the gaps',`${N(D.cross.missing)} crossings were never seen and ${N(D.cross.thin)} are too rare. The engine moves the events until they meet.`,'argos cross go']:['Now question what is hatched','A crossing excluded by mistake looks just as quiet as one that works.','argos decide impossible'],
    D.cross.wrong>0&&['A reason was false',`${N(D.cross.wrong)} crossings declared impossible were seen.`,'argos cross list wrong'],
    ['Read the column in the middle','Two events in the same cycle need a rule of priority. If the specification gives none, that is a question, not a test.'],
    ss&&['Choose a state','A crossing seen a thousand times in one mode may be missing in another. The list above the map shows one state at a time.'],
    ['See one crossing now','Name the two events and the distance.',`argos run <test> --seed 1 --aim "${D.base[0]}=${D.base[1]||D.base[0]}"`]);
}else put('timing',sect('time','No event is crossed in time yet','The oracle declares the events and the states of the block. Until then, nothing says whether the difficult moments were tried.',cmd('argos next')));

/* ---- traceability: five lists that filter each other */
{const L=D.links,COLS=[['req','Features','requirement'],['test','Tests','test'],['chk','Checkers','checker'],['cov','Coverage','item'],['mut','Mutations','mutation']];
const many=(n,k)=>S(n,k),CL={};for(const c of D.spec)for(const u of c.units)for(const i of u.reqs)CL[i]=c;
const tests=L.tests,two=a=>{const m=new Map();for(let i=0;i<(a||[]).length;i+=2)m.set(a[i],a[i+1]);return m},np=L.pairs.length;
const cover=(p,v)=>{const m=two(p);for(const [k,n] of two(v))m.set(np+k,n);return m};
const RC=Object.fromEntries(D.reqs.map(r=>[r.id,cover(L.req_pairs[r.id],L.req_values[r.id])])),TC=Object.fromEntries(tests.map(t=>[t,cover(L.test_pairs[t],L.test_values[t])]));
const T=[];for(const [r,c,x] of L.checks)for(let i=0;i<x.length;i+=3)T.push({r,c,t:x[i]<0?null:tests[x[i]],n:x[i+1],runs:x[i+2]});
const M=L.faults.map(f=>({id:f[0],file:f[1],line:f[2],kind:f[3],old:f[4],now:f[5],st:f[6],...(f[6]==='noticed'?{r:f[7],c:f[8],t:f[9]}:{}),seed:f[10],extra:f[11],msg:f[12]})),MK=Object.fromEntries(M.map(m=>[m.id,m]));
const covs=[...L.values.map((v,i)=>({id:v,i:np+i,label:v.replace('=',' = '),g:'Configuration'})),...L.pairs.map((entry,i)=>{
  const events=entry.slice(0,-3),[a,b,third]=events,[all,ok,none]=entry.slice(-3);
  return {id:events.join('&'),i,a,b,third,all,ok,none,label:a===b?a+' twice':listed(events),g:third?'Simultaneous triples':'Pairs of events'};
})],CK=Object.fromEntries(covs.map(c=>[c.id,c]));
const chks=[...new Set([...Object.keys(L.where),...T.map(x=>x.c)])].sort(),caught={},by=(o,k)=>{o[k]=(o[k]||0)+1};for(const m of M)if(m.st==='noticed')for(const k of ['r','c','t'])if(m[k])by(caught,k+m[k]);
const testsOf={};for(const x of T)if(x.t)(testsOf[x.r]=testsOf[x.r]||new Set()).add(x.t);
let pick={},order=[],text='',weak=false,shown='req',most={};
/* what is linked to a choice. A list never filters itself, so that another line of it can be pressed */
const inReq=(r,p)=>(!p.req||(p.req[0]==='§'?CL[r]&&'§'+clauseKey(CL[r])===p.req:r===p.req))&&(!p.cov||RC[r]&&RC[r].has(CK[p.cov].i));
const rowsOf=p=>{const m=p.mut&&MK[p.mut];return T.filter(x=>inReq(x.r,p)&&(!p.chk||x.c===p.chk)&&(!p.test||x.t===p.test)&&(!p.cov||!x.t||TC[x.t].has(CK[p.cov].i))&&(!m||m.r===x.r&&m.c===x.c&&m.t===x.t))};
const mutsOf=p=>M.filter(m=>(!p.mut||m.id===p.mut)&&(!(p.req||p.cov)||m.r&&inReq(m.r,p))&&(!p.chk||m.c===p.chk)&&(!p.test||m.t===p.test));
const but=(p,k)=>{const q={...p};delete q[k];return q},none=p=>!Object.keys(p).length;
/* with a crossing or a configuration chosen, the numbers speak of it alone */
const total=(p,f)=>{const m=new Map(),i=p.cov&&CK[p.cov].i,own=p.cov&&{r:RC,t:TC}[f];for(const x of rowsOf(p)){const k=x[f];if(k!=null)m.set(k,p.cov?own?own[k].get(i)||0:0:(m.get(k)||0)+x.n)}return m};
const unitOf=(p,f)=>!p.cov?'comparison':f==='r'?'verification':'time';
const LISTS={
 req(p){const c=total(p,'r');return D.reqs.filter(r=>none(p)||c.has(r.id)).map(r=>({id:r.id,g:'§'+clauseKey(r),code:0,label:r.id,sub:r.says,n:c.get(r.id)||0,unit:unitOf(p,'r'),
   why:!T.some(x=>x.r===r.id)?'never verified':!caught['r'+r.id]?'no mutation noticed':testsOf[r.id]&&testsOf[r.id].size===1&&tests.length>1?'in one test only':''}))},
 test(p){const c=total(p,'t');return tests.filter(t=>none(p)||c.has(t)).map(t=>({id:t,label:t,code:1,n:c.get(t)||0,unit:unitOf(p,'t'),why:!TC[t].size&&!T.some(x=>x.t===t)?'no run on this version':!caught['t'+t]&&M.length?'no mutation noticed first by it':''}))},
 chk(p){const c=total(p,'c');return chks.filter(k=>none(p)||c.has(k)).map(k=>({id:k,label:k,code:1,n:c.get(k)||0,unit:'comparison',why:!T.some(x=>x.c===k)?'never ran':!caught['c'+k]&&M.length?'never noticed a mutation':''}))},
 cov(p){const viaReq=p.req||p.chk||p.mut,m=new Map(),src=viaReq?[...new Set(rowsOf(p).map(x=>x.r))].map(r=>RC[r]):(p.test?[p.test]:tests).map(t=>TC[t]);
   for(const s of src)if(s)for(const [k,n] of s)if(!viaReq||!p.test||TC[p.test].has(k))m.set(k,(m.get(k)||0)+n);
   return covs.filter(c=>none(p)||m.has(c.i)).map(c=>({id:c.id,g:c.g,label:c.label,n:m.get(c.i)||0,unit:viaReq?'verification':c.a?'time':'verification',why:c.third&&c.ok<c.all?'Missing or rare':c.a&&c.ok<c.all?`${c.all-c.ok} of ${c.all} distances ${c.none===c.all-c.ok?'never seen':'missing or rare'}`:''}))},
 mut(p){return mutsOf(p).map(m=>({id:m.id,g:m.file,label:`line ${m.line}`,sub:D.fault_text[m.kind]||(m.kind==='violation'?'deliberate violation':m.kind),now:m.now,st:m.st,why:m.st==='noresult'?'inconclusive':m.st==='noticed'||m.st==='harmless'?'':'nobody noticed it'}))}};
const match=(k,x)=>(!weak||x.why)&&(!text||text.toLowerCase().split(/\s+/).filter(Boolean).every(w=>(x.id+' '+x.label+' '+(x.sub||'')+' '+(x.g||'')+' '+(k==='mut'?MK[x.id].old+' '+MK[x.id].now:'')).toLowerCase().includes(w)));
const nameOf=(k,v)=>k==='req'?(v[0]==='§'?'Clause '+v.slice(1):v):k==='cov'?CK[v].label:k==='mut'?`${MK[v].file.split('/').pop()}:${MK[v].line}`:v;
const exists=(k,v)=>k==='req'?(v[0]==='§'?D.spec.some(c=>'§'+clauseKey(c)===v):!!REQ[v]):k==='test'?tests.includes(v):k==='chk'?chks.includes(v):k==='cov'?!!CK[v]:!!MK[v];
const hash=()=>'#trace'+(order.length?'?'+[...order].reverse().map(k=>k+'='+encodeURIComponent(pick[k])).join('&'):'');
const toggle=(k,v)=>{if(pick[k]===v||v==null){delete pick[k];order=order.filter(x=>x!==k)}else{pick[k]=v;order=[k,...order.filter(x=>x!==k)]}history.replaceState(null,'',hash());draw()};
const small=matchMedia('(max-width:760px)'),flow=$('div',{class:'flow'}),says=$('p',{class:'now','aria-live':'polite'}),more5=$('div',{class:'picked'}),wrap=$('div'),seg=$('div',{class:'seg',role:'group','aria-label':'Filter'}),clear=$('button',{type:'button',class:'btn',hidden:true,on:{click:()=>{pick={};order=[];history.replaceState(null,'','#trace');draw()}}},'Clear the choice');
const input=$('input',{type:'search',placeholder:'Search the five lists','aria-label':'Search the five lists',on:{input:e=>{text=e.target.value;draw()}}});
for(const [v,t] of [[false,'Everything'],[true,'Only the weak points']])seg.append($('button',{type:'button','aria-pressed':String(v===weak),on:{click:e=>{weak=v;[...seg.children].forEach(b=>b.setAttribute('aria-pressed',String(b===e.currentTarget)));draw()}}},t));
const MS={noresult:['no','inconclusive'],noticed:['ok','noticed'],harmless:['na','declared harmless']};
function column([k,title,one]){
  const all=LISTS[k](but(pick,k)),rows=all.filter(x=>match(k,x)),size=k==='req'?D.reqs.length:k==='test'?tests.length:k==='chk'?chks.length:k==='cov'?covs.length:M.length,sel=pick[k],list=$('div',{class:'items',id:'l-'+k,tabindex:-1});
  const cap=most[k]||150;let g=null;
  const item=(x,head)=>$('button',{type:'button',class:head?'grp':'it5','data-id':x.id,'aria-pressed':String(sel===x.id),tip:x.n?`${S(x.n,x.unit)}`:null,on:{click:()=>toggle(k,x.id)}},
    head?[$('b',null,x.label)]:[k==='mut'&&mark(...(MS[x.st]||['bad','not noticed'])),$('span',null,x.code?$('code',null,x.label.split(/(?<=_)/).map((p,i)=>[i?$('wbr'):null,p])):$('span',{class:'nm'},x.label),x.sub&&$('small',null,x.sub),x.now&&$('small',null,$('code',null,x.now)),x.why&&$('small',{class:'why'},up(x.why))),k!=='mut'&&$('span',{class:'v'},x.n?shorter(x.n):'')]);
  for(const x of rows.slice(0,cap)){if(x.g&&x.g!==g){g=x.g;const c=k==='req'&&D.spec.find(c=>'§'+clauseKey(c)===g);list.append(c?item({id:g,label:`${clauseKey(c)} ${c.title}`},true):$('div',{class:'grp'},$('b',null,g)))}list.append(item(x))}
  if(rows.length>cap)list.append($('button',{type:'button',class:'btn',on:{click:()=>{most[k]=1e9;draw()}}},`Show the other ${N(rows.length-cap)}`));
  if(!rows.length)list.append($('p',{class:'sub small'},weak&&all.length?'No weak point here.':text&&all.length?'No match.':k==='mut'&&!M.length?'No mutation was injected yet.':'Nothing is linked.'));
  const n=all.length,head=[$('span',null,title),$('b',null,none(but(pick,k))&&!weak&&!text?N(size):`${N(weak||text?rows.length:n)} of ${N(size)}`)];
  return $('div',{class:'col5'+(shown===k?' on':''),role:'group','aria-label':title},small.matches?$('button',{type:'button',class:'seg5'+(sel?' sel':''),'aria-expanded':String(shown===k),on:{click:()=>{shown=shown===k?null:k;draw()}}},head):$('div',{class:'seg5'+(sel?' sel':'')},head),
    sel&&$('button',{type:'button',class:'chosen','aria-label':'Remove '+nameOf(k,sel),on:{click:()=>toggle(k,null)}},$('span',null,nameOf(k,sel)),$('i',{'aria-hidden':'true'},'×')),list)}
/* the sentence that sums the choice up */
function sentence(){
  if(!order.length)return !T.length?'Nothing was verified on this version yet: the links come with the first regression that passes.':`Everything meets at the requirement: ${many(tests.length,'test')} and ${many(chks.length,'checker')} verify ${many(D.reqs.length,'requirement')}, among ${N(L.pairs.length)} pairs of events and ${many(L.values.length,'configuration value')}, and ${N(M.filter(m=>m.st==='noticed').length)} of ${many(M.length,'mutation')} were noticed. `;
  const rows=rowsOf(pick),mu=mutsOf(pick).filter(m=>m.st==='noticed').length,u=f=>new Set(rows.map(x=>x[f]).filter(Boolean)).size,n=rows.reduce((s,x)=>s+x.n,0),who=[...order].reverse().map(k=>nameOf(k,pick[k]));
  if(pick.mut && MK[pick.mut].st==='noresult') return 'The measurement was inconclusive. Repeat it before judging the checker.';
  if(pick.mut&&MK[pick.mut].st!=='noticed')return `${who.join(' + ')}: no check noticed this mutation, so nothing is linked to it.`;
  if(!rows.length)return `${who.join(' + ')}: nothing links them on this version.`;
  const r=u('r');return `${who.join(' + ')}: ${pick.req&&pick.req[0]!=='§'?'':many(r,'requirement')+', '}${many(u('t'),'test')}, ${many(u('c'),'checker')}`+(pick.cov?'':`, ${many(n,'comparison')} at the pins`)+(pick.mut?'.':`, ${mu?many(mu,'mutation')+' noticed':'no mutation noticed'}${pick.cov?' in what they verify':''}.`)}
/* what is known of one line */
const jump=(k,ids,max=12)=>ids.length?[ids.slice(0,max).map((i,n)=>[n?', ':'',$('button',{type:'button',class:'lk',on:{click:()=>toggle(k,i)}},nameOf(k,i))]),ids.length>max?` and ${N(ids.length-max)} more`:'']:'none';
const fact=(...r)=>$('dl',{class:'facts'},r.filter(Boolean).map(([a,b])=>[$('dt',null,a),$('dd',null,b)])),src=l=>$('pre',{class:'src code'},l.map(c=>[$('b',null,`${c[0]}:${c[1]}  `),c[2]+'\n']));
const only=(f,v,g)=>{const o={};for(const x of T)(o[x[g]]=o[x[g]]||new Set()).add(x[f]);return Object.keys(o).filter(k=>o[k].size===1&&o[k].has(v))};
const ABOUT={
 req(v){if(v[0]==='§'){const c=D.spec.find(c=>'§'+clauseKey(c)===v),rs=D.reqs.filter(r=>CL[r.id]===c),st=s=>rs.filter(r=>r.state===s).length;
   return [`Clause ${clauseKey(c)}, ${c.title}`,fact(['Where it stands',[['verified','with all their evidence'],['partial','with evidence missing'],['none','not verified'],['open','with an open bug']].filter(([s])=>st(s)).map(([s,t])=>`${st(s)} ${t}`).join(', ')],['Weak points',jump('req',LISTS.req({}).filter(x=>x.why&&x.g===v).map(x=>x.id))]),$('a',{href:'#clause-'+encodeURIComponent(clauseKey(c))},'Read the clause')]}
  const r=REQ[v],lack=D.stepnames.filter(([k])=>['no','bad'].includes(r.steps[k][0]));return [`${v}, clause ${r.clause}`,$('p',null,r.says),fact(['In the specification',['“',tick(r.quote[0]),'”']],r.how&&['How it is checked',r.how],T.some(x=>x.r===v)&&['Never verified with',jump('cov',covs.filter(c=>!c.a&&!RC[v].has(c.i)).map(c=>c.id))],['What is missing',lack.length?lack.map(([k,t])=>r.steps[k][1]).map((t,i)=>[i?'; ':'',i?t:up(t)]):'nothing']),$('a',{href:'#'+v},'Its evidence, step by step')]},
 test(v){const rs=D.runs.filter(r=>r.test===v),ok=rs.filter(r=>r.status==='pass').length,cv=[...TC[v].keys()].filter(k=>k<np&&!tests.some(t=>t!==v&&TC[t].has(k))).map(k=>covs[L.values.length+k].id);
  return [v,fact(['Runs',rs.length?`${N(rs.length)}, ${ok===rs.length?'all passed':N(rs.length-ok)+' did not pass'}, ${N(rs.reduce((s,r)=>s+r.cycles,0))} clock cycles`:'none on this version'],['Requirements that only this test verifies',jump('req',only('t',v,'r'))],['Crossings that only this test creates',jump('cov',cv,6)],['Mutations it was the first to notice',N(caught['t'+v])]),rs.length&&$('a',{href:'#tests?q='+encodeURIComponent(v)},'Inspect simulations'),cmd(`argos run ${v} --seed 1`)]},
 chk(v){const w=L.where[v]||[];return [v,w.length?src(w):$('p',{class:'sub'},'The test bench does not name it.'),fact(['Requirements that only this checker verifies',jump('req',only('c',v,'r'))],['Mutations it noticed first',caught['c'+v]?N(caught['c'+v]):'none. Nobody knows yet whether it would complain'])]},
 cov(v){const c=CK[v],never=D.reqs.filter(r=>T.some(x=>x.r===r.id)&&!RC[r.id].has(c.i)).map(r=>r.id);
  if(c.third){
    const i=AT.get([c.a,c.b,c.third].join('='));
    return [c.label,$('p',null,S(D.cells.count[i],'hit')+' across '+S(D.cells.runs[i],'simulation')+' · '+ST[D.cells.status[i]]),
      $('a',{href:'#triples'},'All simultaneous triples')];
  }
  return c.a?[c.label,$('p',{class:'sub'},`${up(D.events[c.a]||c.a)}${c.a===c.b?'':'; '+(D.events[c.b]||c.b)}. How many times each distance was seen:`),timeTable(c.a,null,false,null,[c.b])]
   :[c.label,fact(['Requirements never verified with it',jump('req',never)]),$('p',{class:'sub small'},'That is a hole only where the rule applies in this configuration.')]},
 mut(v){
  const fault = unresolved.find(f=>f.key===v);
  if(fault) return [v+' · Inconclusive',fault.why || 'No reliable verdict',cmd(retryFault(fault)),
    $('a',{href:'#inconclusive'},'Review incomplete measurements')];
  const m=MK[v],x=m.t?`argos run ${m.t} --seed ${m.seed} --fault ${v}${m.extra?` --args "${m.extra}"`:''}`:'argos explain '+v;
  return [`${m.file}, line ${m.line}`,$('pre',{class:'src code diff'},$('span',{class:'o'},'- '+m.old+'\n'),$('span',{class:'w'},'+ '+m.now)),fact(['The mistake',up(D.fault_text[m.kind]||m.kind)],['Noticed by',m.st==='noticed'?[$('code',null,m.c),' in ',$('code',null,m.t),`, seed ${m.seed}`]:m.st==='harmless'?'nobody, and it was declared harmless':'nobody'],m.msg&&['What the checker said',m.msg.replace(/; rules applied before it.*$/,'')]),cmd(x)]}};
function draw(){
  const at=document.activeElement&&document.activeElement.closest('.col5')?[document.activeElement.closest('.col5').querySelector('.items').id,document.activeElement.dataset.id,document.activeElement.className]:null,top={};flow.querySelectorAll('.items').forEach(l=>top[l.id]=l.scrollTop);
  flow.replaceChildren(...COLS.map(column));says.textContent=sentence();clear.hidden=!order.length;
  flow.querySelectorAll('.items').forEach(l=>{l.scrollTop=top[l.id]||0;const s=l.querySelector('[aria-pressed=true]');if(s&&(s.offsetTop<l.scrollTop||s.offsetTop>l.scrollTop+l.clientHeight-30))l.scrollTop=s.offsetTop-60});
  if(at){const l=document.getElementById(at[0]),e=at[1]?[...l.querySelectorAll('[data-id]')].find(b=>b.dataset.id===at[1]):l.parentNode.querySelector('button.seg5')||l;if(e)e.focus({preventScroll:true})}
  more5.replaceChildren(...order.map(k=>{const [t,...b]=ABOUT[k](pick[k]);return $('article',{class:'bug'},$('h3',null,t),...b)}))}
small.addEventListener('change',draw);
window.traceHash=hash;
window.showTrace=q=>{pick={};order=[];for(const s of (q||'').split('&')){const i=s.indexOf('='),k=s.slice(0,i),v=decodeURIComponent(s.slice(i+1));if(LISTS[k]&&exists(k,v)){pick[k]=v;order=[k,...order.filter(x=>x!==k)]}}draw()};
const lost=L.kept[1]-L.kept[0];
put('trace',$('section',{id:'links'},$('h2',null,'What is linked to what'),$('p',{class:'sub'},'Press a feature, a test, a checker, a crossing or a mutation: the other lists keep only what is linked to it. Press a second one to combine them.'),
  lost>0&&$('p',null,$('b',null,`${S(lost,'simulation')} ran before Argos kept these links.`),' Run a regression to have all of them.'),(lost>0||!D.runs.length)&&cmd('argos regress'),
  $('div',{class:'tools'},seg,input,clear),says,flow,more5));
draw();
advice('trace',false,['Start from the feature you doubt','Choose its clause, then look at the last list. If no mutation of it was noticed, its checkers have proved little.'],
  ['First does not mean only','A mutation is linked to the check and the test that noticed it first, because its run stops there. Others may see it too. A crossing reaches a mutation only through the requirement they share.'],
  ['Before you remove a test','Choose it: the page lists what only this test verifies or creates.'],
  ['What coverage means here','Events crossed in time and configurations, as Argos counts them at the pins. External coverage exports appear separately in Timing.'])}

/* ---- tests */
function simulationBrowser() {
  const statuses = {all:'All results', problem:'All problems', ...runLabels};
  const counts = {all:D.runs.length, problem:failed, ...D.counts};
  const filter = $('select', {'aria-label':'Simulation status'},
    Object.entries(statuses).map(([value,label]) => $('option', {value}, label+' ('+N(counts[value])+')')));
  const search = $('input', {type:'search', placeholder:'Test, seed or error', 'aria-label':'Search simulations'});
  const reset = $('button', {class:'btn', type:'button'}, 'Reset');
  const summary = $('p', {class:'sub small', role:'status'});
  const detail = $('article', {class:'run-detail', 'aria-live':'polite'});
  const grid = $('dl', {class:'facts wide'});
  let selected;

  function inspect(run, button) {
    if (selected) selected.setAttribute('aria-pressed','false');
    selected = button;
    button.setAttribute('aria-pressed','true');
    detail.className = 'run-detail '+run.status;
    detail.replaceChildren(
      $('div', {class:'run-title'},
        $('strong', null, runLabels[run.status]),
        $('code', null, run.test),
        $('span', null, 'Seed '+run.seed),
        $('span', null, N(run.cycles)+' cycles')),
      $('div', {class:'run-message'}, run.signature && $('code', null, run.signature+' '), run.message,
        run.bug && $('a', {href:'#'+run.bug}, ' '+run.bug)),
      cmd(run.replay));
  }

  function draw(target) {
    const terms = search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    const groups = new Map();
    const status = filter.value;
    let count = 0;
    for (const run of D.runs) {
      if (status==='problem' ? run.status==='pass' : status!=='all' && run.status!==status) continue;
      if (terms.length) {
        const text = [run.test,run.seed,run.signature,run.message,run.args,run.bug].join(' ').toLowerCase();
        if (!terms.every(term => text.includes(term))) continue;
      }
      if (!groups.has(run.test)) groups.set(run.test, []);
      groups.get(run.test).push(run);
      count++;
    }
    reset.disabled = !search.value && status==='all' && !target;
    summary.textContent = count ? N(count)+' of '+S(D.runs.length,'simulation')+'. Select a seed to inspect it and copy its command.'
                                : 'No simulations match these filters.';
    grid.replaceChildren();
    detail.hidden = !count;
    selected = null;
    let first, firstProblem;
    for (const [test, runs] of groups) {
      const row = $('div', {class:'runs'});
      for (const run of runs) {
        const label = test+' · Seed '+run.seed+' · '+runLabels[run.status]+' · '+N(run.cycles)+' cycles';
        const button = $('button', {type:'button', class:run.status+(run.args.includes('+ARGOS_WANT=')?' aimed':''),
          'aria-pressed':'false', 'aria-label':label+(run.args?' '+run.args:''), tip:run.message ? label+' · '+run.message : label});
        button.addEventListener('click', () => {
          inspect(run, button);
          history.replaceState(null, '', run.report.slice(run.report.indexOf('#')));
          reset.disabled = false;
          copy(detail.querySelector('button'), run.replay);
        });
        row.append(button);
        if (!first) first = [run,button];
        if (!firstProblem && run.status!=='pass') firstProblem = [run,button];
        if (run===target) inspect(run,button);
      }
      const cycles = runs.reduce((sum,run) => sum+run.cycles,0);
      grid.append($('dt', null, $('a', {href:'#trace?test='+encodeURIComponent(test)}, $('code', null, test))),
        $('dd', null, row, $('p', {class:'sub small'}, S(runs.length,'simulation')+', '+N(cycles)+' cycles')));
    }
    if (!selected && first) inspect(...(firstProblem || first));
  }

  function update() {
    const params = new URLSearchParams();
    if (filter.value!=='all') params.set('status',filter.value);
    if (search.value) params.set('q',search.value);
    history.replaceState(null,'','#tests'+(params.toString()?'?'+params:''));
    draw();
  }
  search.addEventListener('input',update);
  filter.addEventListener('change',update);
  reset.addEventListener('click',() => {
    search.value = '';
    filter.value = 'all';
    update();
    search.focus();
  });
  const browser = $('div', {class:'run-browser'}, $('div', {class:'tools'}, filter, search, reset), summary, detail, grid);
  window.showRuns = (query, target) => {
    const params = new URLSearchParams(query);
    const status = params.get('status');
    filter.value = Object.keys(statuses).includes(status) ? status : 'all';
    search.value = params.get('q') || '';
    draw(target);
    if (target || query) browser.scrollIntoView({block:'start'});
    else scrollTo(0,0);
  };
  draw();
  return browser;
}

{
if(D.monitor){
  const {name,required,missing,events,peaks}=D.monitor;
  put('tests',sect('monitor',name,'The project checker defines these events and measurements. Only passing simulations contribute.',
    required.length>0&&$('h3',null,N(required.length-missing.length)+' of '+S(required.length,'required scenario')+' observed'),
    missing.length?$('p',null,mark('bad'),' Missing · '+missing.join(', ')):null,
    Object.keys(peaks).length?plain(['Measurement','Peak'],Object.entries(peaks),[1]):null,
    Object.keys(events).length?$('details',null,$('summary',null,'Observed events'),plain(['Event','Count'],Object.entries(events),[1])):'No passing trace yet.'));
}
put('tests',sect('runs',!D.runs.length?'No simulation on this version yet':failed?`${N(failed)} of ${S(D.runs.length,'simulation')} did not pass`:`All ${N(D.runs.length)} simulations passed`,
  D.runs.length?`On this version of the design and of the test bench: ${N(D.cycles)} clock cycles, ${N(D.checks)} comparisons made at the pins. A simulation passes only when it proves that it checked something.${D.masked.length?` ${listed(D.masked)} ${D.masked.length===1?'is':'are'} corrected on a copy of the design, so that the search goes on behind.`:''}`:'Every change of the design or of the test bench starts from zero. Older results do not count any more.',
  !D.runs.length&&cmd('argos regress'),
  D.runs.length>0&&simulationBrowser(),
  D.strange.length>0&&[$('h3',null,'Failures by signature'),
    D.strange.map(f => $('article', {class:'failure-group'},
      $('div', {class:'run-title'},
        $('a', {href:'#tests?status=problem&q='+encodeURIComponent(f.sig)}, $('code',null,f.sig)),
        $('span', null, S(f.runs,'simulation')),
        f.bug ? $('a', {href:'#'+f.bug}, f.bug) : $('span', null, 'Unexplained')),
      $('p', null, f.msg), cmd(f.replay)))]),
 D.regressions.length>0&&sect('regressions','The last regressions','Each one uses new seeds. The test of every past bug is always in it.',plain(['Date','Simulations','Passed','Failed','Kinds of failure','Clock cycles','Duration','Version'],[...D.regressions].reverse().slice(0,12).map(r=>[r.date,N(r.runs),N(r.pass),N(r.fail+(r.none||0)),N(r.signatures),N(r.cycles),r.seconds<120?r.seconds+' s':Math.round(r.seconds/60)+' min',$('code',null,r.stamp)]),[1,2,3,4,5])));
advice('tests',true,['Green is a beginning','It says that nothing the test bench can see went wrong. The tab Detection tells how much it can see.'],
  D.strange.some(f=>!f.bug)&&['Explain every failure','Each kind ends as a bug, as a correction of the test bench with its reason, or as a question on the specification.','argos triage'],
  ['Jenkins','Publish junit.xml and archive this report even if the build fails. To require a verdict ready for signature, use the command below.','argos report --require-ready'],
  ['More seeds, or better tests?','When two regressions in a row bring no new crossing and no new failure, more seeds are only heat.','argos regress --scale 0.5'])}

/* ---- detection */
{const TIME=['priority','late','stale','stretched','back-to-back'],F=D.faults,ex=D.exams[D.exams.length-1];
const kinds=Object.entries(D.kinds).sort((a,b)=>(TIME.includes(b[0])-TIME.includes(a[0]))||(b[1].detected+b[1].unnoticed)-(a[1].detected+a[1].unnoticed)),most=Math.max(1,...kinds.map(k=>k[1].detected+k[1].unnoticed+k[1].settled));
const what={visible:'It changed the pins, and no check complained',absorbed:'It was exercised, but never reached the pins',unexercised:'No test created the situation'};
const list=(fs,why)=>plain(['Where','In the design','With the mistake',why?'Why it is harmless':'Why nobody noticed'],fs.map(f=>[$('a',{href:'#trace?mut='+f.key},f.kind==='violation'?'violates '+f.req:`${f.file} line ${f.line}`),$('code',null,f.old),$('code',null,f.new),why?`${f.reason} (${f.settled}, ${f.settled_by})`:[what[f.status]||f.status,f.was&&$('span',null,'. ',$('b',null,'An earlier regression noticed it'),` (${f.was}): the tests find it only by luck.`)]]));
const title = F.counted ? N(F.detected)+' of '+N(F.counted)+' faults detected' :
  unresolved.length ? 'Fault measurements incomplete' : D.settled.length ? 'All measured faults set aside' : 'No faults injected yet';
const explanation = [];
if(F.counted) explanation.push('Each fault was injected into a copy of the design and tested against the regression.');
if(F.unattributed) explanation.push('Of these, '+N(F.unattributed)+' had no requirement tag and gave no credit to any requirement.');
if(!D.trained && F.counted) explanation.push('Measurements are incomplete or out of date. Rerun the campaign before quoting this rate.');
if(D.silent) explanation.push(D.silent.length ?
  'With injection off, the copy differs between clock edges on '+listed(D.silent.map(x=>x[0]))+'.' :
  'With injection off, the pin transition counts match the design.');
const pending = unresolved.length && sect('inconclusive',S(unresolved.length,'inconclusive measurement'),
  'These faults are excluded from the detection rate. Inspect the simulator logs before retrying.',
  unresolved.map(f=>$('article',{class:'measurement'},
    $('h3',null,$('a',{href:'#trace?mut='+encodeURIComponent(f.key)},f.key),
      f.sealed ? ' · '+f.req : ' · '+f.file+' line '+f.line),
    $('p',null,f.why || 'No reliable verdict'),
    f.test && $('p',{class:'sub small'},f.test+' · Seed '+f.seed),
    cmd(retryFault(f)))));
put('detection',sect('noticed',title,explanation.join(' '),
  !D.trained && (!unresolved.length || unresolved.some(f=>!f.sealed)) && cmd('argos train')),
 pending,
 missed.length>0&&sect('weak',S(missed.length,'undetected fault'),'Check the stimulus and the comparisons at the pins.',list(missed,false)),
 sect('exam','The blind exam',null,$('div',{class:'empty'},ex?[$('p',null,$('b',null,`${N(ex.detected)} of ${N(ex.n)} new faults were noticed on ${ex.date}, ${pc(ex.detected,ex.n)}.`),` With 95 % confidence, at least ${(100*ex.at_least).toFixed(1)} % of such faults would be.`),$('p',null,ex.current?'It was taken on this version.':'The design or the test bench changed since. It must be taken again.')]:
   [$('p',null,$('b',null,'Not taken yet.')),$('p',null,'The agents have seen the mistakes above, so that rate flatters them. The exam uses faults that nobody has seen, once. The script opens it when nothing else is left to do.')]),
  D.exams.length>1&&plain(['Exam','Date','Noticed','Rate','At least, with 95 % confidence','In time'],D.exams.slice(-8).map(e=>[e.id,e.date,`${N(e.detected)} of ${N(e.n)}`,pc(e.detected,e.n),(100*e.at_least).toFixed(1)+' %',e.temporal.join(' of ')]),[2,3,4,5])),
 kinds.length>0&&sect('kinds','By kind of mistake','The mistakes in time come first, in bold: they are the ones that a simple test misses.',
  $('div',{class:'bars'},kinds.map(([k,v])=>[$('div',{class:TIME.includes(k)?'in-time':''},up(D.fault_text[k]||(k==='violation'?'deliberate violation of one requirement':k))),
    $('div',{class:'bar',tip:`${N(v.detected)} noticed, ${N(v.unnoticed)} not noticed, ${N(v.settled)} declared harmless`},['detected','unnoticed','settled'].map(s=>v[s]?$('i',{style:`width:${100*v[s]/most}%;background:var(--${{detected:'good',unnoticed:'bad',settled:'none'}[s]})`}):null)),
    $('div',{class:'num'},`${N(v.detected)} of ${N(v.detected+v.unnoticed)}`)])),
  $('div',{class:'key'},$('span',null,$('i',{style:'background:var(--good)'}),'noticed'),$('span',null,$('i',{style:'background:var(--bad)'}),'not noticed'),$('span',null,$('i',{style:'background:var(--none)'}),'declared harmless')),
  D.settled.length>0&&$('details',null,$('summary',null,`The ${S(D.settled.length,'fault')} declared harmless, with the reason`),list(D.settled,true))));
advice('detection',true,missed.some(f=>f.was)&&['Lost since the last time','A mistake that was noticed once and is not any more points at a situation that no test creates on purpose. Make it happen every time.','argos weak'],missed.length>0&&['Each one is a clue','Do not write a test for that one fault. Ask which situation is missing, and add an operation that creates it.',!missed.some(f=>f.was)&&'argos weak'],
  ['Set a trap yourself','Break a copy of an RTL file without telling anyone. Argos says whether it sees the difference, in which test and by which check.','argos challenge <file>'],
  D.settled.length>0&&['Harmless is a claim',`${S(D.settled.length,'fault')} left the count because somebody argued that they change nothing. You decide whether that is true.`,'argos decide settled'],
  ['A high rate is not a proof','Injected mistakes are small and local. A case that the designer forgot has no line to break.'])}

/* ---- bugs */
{const st={claimed:'claimed, waits for the skeptic',confirmed:'confirmed by the skeptic',fixed:'closed',rejected:'refuted'},order=[...D.bugs].sort((a,b)=>['confirmed','claimed','fixed','rejected'].indexOf(a.status)-['confirmed','claimed','fixed','rejected'].indexOf(b.status));
put('bugs',sect('found',D.bugs.length?(openBugs.length?`${S(openBugs.length,'bug')} open`+(D.bugs.length>openBugs.length?`, ${D.bugs.length-openBugs.length} closed or refuted`:''):`${S(D.bugs.length,'bug')} reported, none open`):'No bug found so far',D.bugs.length?null:'Nothing has failed for a reason that belongs to the design. That is good news only once the RTL was attacked, below.',
  order.map(b=>{const r=REQ[b.req];return $('article',{class:'bug',id:b.id},$('h3',null,b.title),$('p',{class:'sub'},`${b.id}, ${st[b.status]}, found on ${b.date}${b.masked&&b.status!=='fixed'?'. Corrected on a copy, so that the search goes on behind':''}`),
    $('div',{class:'acts',style:'margin:14px 0 20px'},copyBtn('Copy the ticket for the designer',b.ticket,true),r&&$('a',{class:'btn',href:'#'+b.req},'Follow the requirement')),
    b.events&&b.events.length>0&&[lanes(b),$('p',{class:'sub small',style:'margin-top:8px'},b.moment!=null?`The events before the failure, cycle by cycle. Everything is decided in cycle ${b.moment}.`:'The events before the failure, cycle by cycle.')],
    $('dl',{class:'facts'},r&&[$('dt',null,'Expected'),$('dd',null,$('p',null,r.quote.map((q,i)=>[i?' ... ':'','“',tick(q),'”']),` (clause ${r.clause}, `,$('a',{href:'#'+b.req},b.req),')'))],
      $('dt',null,'Seen'),$('dd',null,b.seen),b.why&&[$('dt',null,'Why it is a bug'),$('dd',null,$('p',null,b.why))],
      $('dt',null,'See it again'),$('dd',null,cmd(b.replay),$('p',{class:'sub small',style:'margin-top:5px'},'The same failure every time.')),
      b.fix&&b.fix.length>0&&[$('dt',null,'Where to look'),$('dd',null,b.fix.map(f=>$('pre',{class:'diff code'},f.file+'\n',$('span',{class:'o'},'− '+f.old+'\n'),$('span',{class:'w'},'+ '+f.new))),$('p',{class:'sub small',style:'margin-top:5px'},'This change on a copy makes the failure disappear. The designer decides on the real one.'))],
      b.status==='confirmed'&&[$('dt',null,'After the correction'),$('dd',null,cmd(`argos fixed ${b.id} --by <name>`))],
      b.log&&[$('dt',null,'Its story'),$('dd',null,b.log.map(l=>$('p',null,`${l[0]}: ${l[1].split(':')[0]}`)))]))})));
const G={ok:'<circle cx="7" cy="7" r="4.5" fill="var(--act)"/>',bug:'<path d="M7 1.5l6 11H1z" fill="var(--bad)"/>',open:'<path d="M7 1l6 6-6 6-6-6z" fill="none" stroke="var(--warn)" stroke-width="2"/>',two:'<circle cx="3.7" cy="7" r="3" fill="var(--act)"/><circle cx="10.3" cy="7" r="3" fill="var(--act)"/>'},g=k=>$('span',{html:`<svg viewBox="0 0 14 14" aria-hidden="true">${G[k]}</svg>`});
const H=D.hunts.cover,an=Object.keys(D.hunts.angles).filter(a=>D.hunts.units.some(u=>a in u.angles));
put('bugs',sect('attacks',H.once?`${N(H.once)} of ${N(H.cells)} attacks on the RTL were made`:`None of the ${N(H.cells)} attacks on the RTL was made yet`,'Where bugs were looked for on purpose: one row for each piece of logic, one column for each angle of attack. An empty box was never tried.',
  $('div',{class:'scroll'},$('table',{class:'board'},$('thead',null,$('tr',null,$('th'),an.map(a=>$('th',{class:'tilt',tip:up(D.hunts.angles[a])},$('span',null,a))))),
  $('tbody',null,D.hunts.units.map(u=>$('tr',null,$('th',{class:'row',scope:'row',tip:u.where},u.id),an.map(a=>{if(!(a in u.angles))return $('td',{class:'na'});const h=u.angles[a];
    return $('td',{tip:`${u.id}, ${a}: ${h.length?h.join(', '):'not tried'}`},h.length?g(h.includes('bug')?'bug':h.includes('open')?'open':h.length>1?'two':'ok'):'')})))))),
  $('div',{class:'key'},$('span',null,g('ok'),'attacked, nothing found'),$('span',null,g('two'),'by more than one hunter'),$('span',null,g('bug'),'bug found'),$('span',null,g('open'),'could not be decided'))));
advice('bugs',true,openBugs.length>0&&['Show the red column to the designer','Several events in one cycle are usually the whole story. The ticket says it in words, with the command to see it again.'],
  D.masked.length>0&&['When the RTL is corrected','Argos removes its temporary correction, runs the test of the bug again and closes it if it passes.',`argos fixed ${D.masked[0]} --by <name>`],
  H.once<H.cells&&['Send the hunters',`${S(H.cells-H.once,'box is','boxes are')} empty. Give the same box to two different models: they do not miss the same things.`,'argos hunt next'],
  ['A bug is never only one bug','Ask where else the same thought was made: the same priority, the same comparison, the neighbour register.'])}

/* ---- your decisions */
{const T={question:['Questions on the specification','Your answer becomes the rule until the specification says it.'],requirements:['How the specification was read','Everything else is built on this reading. Look for what the second sentence adds to the first.'],
  impossible:['Situations that will never be tested','If one reason is wrong, no test will ever try that case, and nothing will tell you.'],settled:['Injected mistakes declared harmless','Nobody can see them from outside, says the skeptic. They no longer count as holes.']};
const open=D.cards.reduce((n,c)=>n+c.items.length,0);
put('decide',$('section',{id:'cards'},$('h2',null,open?`${S(open,'decision')} wait for you`.replace(/^1 decision wait/,'1 decision waits'):'Nothing waits for you'),
  $('p',{class:'sub'},open?`They are on ${S(D.cards.length,'card')}: what is judged with the same page open is together. Agents cannot take these decisions.`:`${S(D.decided,'decision')} ${D.decided===1?'was':'were'} taken. A decision comes back when its text changes.`),
  open>0&&$('div',{class:'empty chat'},$('div',null,$('p',null,$('b',null,'The easy way is in the chat.'),' Choose the agent ',$('b',null,'guide'),' and ask: “What waits for me?” It shows you the same cards and explains them.'),$('p',{class:'sub'},'Without the chat, the same cards in a terminal:')),$('div',null,cmd('argos decide')))));
if(D.back.length)put('decide',sect('back',`${S(D.back.length,'refusal')} the agents have not corrected yet`,null,plain(['','You said'],D.back.map(b=>[$('b',null,b.id),b.why]))));
for(const kind of ['question','requirements','impossible','settled']){
  const cs=D.cards.filter(c=>c.kind===kind);if(!cs.length)continue;const chosen=new Set(),bar=$('div',{class:'pick',hidden:true}),box=$('div');
  const draw=()=>{bar.hidden=!chosen.size;if(chosen.size){const c=`argos approve ${kind} ${[...chosen].join(' ')}`;bar.replaceChildren($('div',{class:'acts'},$('span',null,$('b',null,S(chosen.size,'item')),' ticked'),
    $('button',{type:'button',class:'btn',on:{click:()=>{chosen.clear();box.querySelectorAll('input').forEach(i=>i.checked=false);draw()}}},'Clear'),copyBtn('Copy the refusal',full(c.replace('approve','reject')+' --why "say why"')),copyBtn('Copy the approval',full(c),true)))}};
  const line=(it)=>[$('b',null,it.lines[0]),it.lines.length>1&&$('ul',null,it.lines.slice(1).map(l=>$('li',null,tick(l))))];
  const card=c=>{const title=kind==='requirements'?`Clause ${c.about}, ${S(c.items.length,'requirement')}`:kind==='impossible'?`${c.about?'Clause '+c.about:'The interface'}, ${S(c.items.length,'situation')}`:kind==='settled'?S(c.items.length,'fault')+(c.items.length>1?', for the same reason':''):`${c.items[0].id}, clause ${c.about}`;
    if(kind==='question')return $('article',{class:'card'},$('h4',null,title),$('p',{style:'margin:8px 0 0'},tick(c.items[0].lines[0])),cmd('argos decide '+c.items[0].id));
    const all=$('input',{type:'checkbox','aria-label':'All of this card',on:{change:e=>{el.querySelectorAll('.it input').forEach(i=>{i.checked=e.target.checked;e.target.checked?chosen.add(i.value):chosen.delete(i.value)});draw()}}});
    const el=$('article',{class:'card'},$('label',{class:'head'},all,title),kind==='settled'&&c.items.length>1&&$('p',{style:'margin:8px 0 0'},c.about),c.items.map(it=>$('label',{class:'it'},$('input',{type:'checkbox',value:it.id,on:{change:e=>{e.target.checked?chosen.add(it.id):chosen.delete(it.id);all.checked=[...el.querySelectorAll('.it input')].every(i=>i.checked);draw()}}}),$('div',null,line(it)))),$('p',{class:'end'},c.close));return el};
  box.append(...cs.slice(0,4).map(card));if(cs.length>4){const b=$('button',{type:'button',class:'btn',style:'margin-top:14px',on:{click:()=>{b.remove();box.append(...cs.slice(4).map(card))}}},`Show the other ${S(cs.length-4,'card')}`);box.append(b)}
  put('decide',sect('d-'+kind,T[kind][0],T[kind][1],box,bar))}
const done=D.questions.filter(q=>q.status!=='open');if(done.length)put('decide',sect('answered','Questions you have answered',null,plain(['Question','Answer'],done.map(q=>[$('span',null,$('b',null,q.id),` Clause ${q.clause}. ${q.text}`),`${q.answer} (${q.answered_by||''})`]))));
advice('decide',true,['Questions first','The agents stop on them. Write your answer in the specification too: an answer that lives only here will be lost.'],
  ['Look for what the sentence adds','A good reading says the same as the clause, or less. If it says more, the reader filled a gap: refuse it, or ask the author.'],
  ['Try to break each reason','Think of a reset in the middle, an access to another slave, an extreme value.'],['Ten cards, then a pause','Nobody reads fifty of them well in a row. What you have decided is kept.'])}

/* ---- help */
put('help',$('section',{id:'words'},$('h2',null,'The words of this page'),plain(['Word','What it means'],[['Requirement','One sentence of the specification that can be verified, quoted word for word.'],['Crossing','Two events at a given distance in cycles, or three distinct events at once when enabled.'],
   ['Injected mistake, or mutation','A small error made on purpose in a copy of the design, to see whether a test fails.'],['Blind exam','The same with new faults that no agent has seen. It is the only rate worth quoting.'],['Attack','A search for bugs in one piece of the RTL, from one angle: a collision, a limit, an interruption.'],
   ['Declared harmless','An injected mistake that nobody can see from outside, with an argument that a person accepts.'],['Version','The fingerprint of the design and of the test bench. When one of them changes, the evidence starts from zero.']].map(([a,b])=>[$('b',null,a),b]))),
 sect('limits','What this evidence does not cover',null,$('ul',{class:'limits'},
  $('li',null,'Nobody can prove that all the bugs were found. This page shows what was tried, how well mistakes are noticed, and what is left.'),
  $('li',null,'A behaviour that the specification does not describe is not verified. The questions list the gaps that were noticed.'),
  $('li',null,'This is a simulation of the RTL without delays. Clock domain crossings, gate-level timing, power and analog behaviour need their own tools.'),
  D.masked.length>0&&$('li',null,`${listed(D.masked)}: these results were obtained with a correction on a copy. They must be repeated on the corrected design.`),
  D.unread.length>0&&$('li',null,`No mistake was injected in ${S(D.unread.length,'construct')}, because the tool cannot read them or because they drive a clock or an asynchronous reset: ${D.unread.slice(0,4).map(u=>`${u[0]} line ${u[1]}`).join(', ')}${D.unread.length>4?' and others':''}.`),
  D.valid.length>0&&$('li',null,'Some outputs only have a meaning at certain moments. Elsewhere they are not compared: ',D.valid.map((v,i)=>[i?'; ':'',$('code',null,v[0]),' when ',$('code',null,v[1])]),'.'))),
 sect('who','Who does what',null,plain(['Who','The work','What is closed to them'],[['You','accept the reading, the situations declared impossible and the harmless faults, answer the questions, sign',''],['guide','answers your questions and brings you the decisions','the files, for writing'],['lead','hands out the work that the script chooses',''],['reader','turns the specification into requirements','the RTL'],['spec-reviewer','compares clauses, figures and tables','the RTL and test bench'],['second-reader','answers the examples on its own','the RTL and the first answers'],['oracle','writes the model and the checks','the RTL'],['stimulus','makes difficult situations happen','the files of the checks'],['hunter','attacks the RTL','the files of the checks'],['skeptic','tries to refute each claim','the notes of the hunters'],['saboteur','breaks one requirement at a time','the test bench']].map(r=>[$('b',null,r[0]),r[1],r[2]]))),
 sect('how','Getting the most out of it',null,$('ol',{class:'steps'},[['Start small.','Take a block that somebody knows by heart, with a few pages of specification. You need to judge the results.'],['Give the whole specification.','Errata, figures and protocol documents too. What is not in the text becomes a question, or a hole.'],
  ['Accept the reading before anything else.','One hour here saves a week of checks built on a wrong sentence.'],['Use different models','for the reader and the second reader, the oracle and the skeptic. Two runs of one model agree even when they are wrong.'],
  ['Watch for checks that become softer.','A failing test must end in a bug, a correction with its reason, or a question. The guard looks for the usual tricks.'],['Stop when two rounds change nothing.','Then read what the evidence does not cover, and decide.']].map(([b,t])=>$('li',null,$('b',null,b),' '+t)))));
advice('help',true,['Ask in the chat','The agent guide knows this project and these words: “Why is this requirement not verified?”'],['What to do now','A script chooses the next task and the agent who should do it.','argos next'],['Is the wall up?','The agent that writes the checks must not read the RTL. This tells you whether the rule is enforced.','argos guard']);

/* ---- links */
const go=h=>{
  if (D.runs.length && (/^#tests(?:\?|$)/.test(h) || /^#run-\d+$/.test(h))) {
    goTab('tests');
    const target = h.startsWith('#run-') ? D.runs[Number(h.slice(5))-1] : null;
    showRuns(h.split('?')[1] || '', target);
    return;
  }
  if(/^#trace\?/.test(h||'')){goTab('trace');showTrace(h.slice(7));scrollTo(0,0);return}
  const id=decodeURIComponent((h||'').slice(1));
  if(REQ[id]){goTab('spec');showReq(id);return}
  if(/^(u-|clause-)/.test(id)&&!document.getElementById(id))wholeSpec();
  const e=id&&document.getElementById(id),p=e&&e.closest('.panel');goTab(p?p.id:'result');if(e&&!e.classList.contains('panel'))e.scrollIntoView();else scrollTo(0,0)};
addEventListener('hashchange',()=>go(location.hash));go(location.hash);
