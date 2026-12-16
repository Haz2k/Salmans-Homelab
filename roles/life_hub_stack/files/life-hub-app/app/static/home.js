const $=id=>document.getElementById(id), D=s=>new Date(s);
const tm=d=>d.toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});
const day=d=>d.toLocaleDateString([],{weekday:'short',month:'short',day:'numeric'});
function el(tag,cls,...kids){const e=document.createElement(tag);if(cls)e.className=cls;e.append(...kids);return e}
const empty=t=>el('p','soft',t);
$('nr').href='/receipts';
let editing=null, wholeWeek=false;
const isDue=e=>/\bdue\b/i.test(e.title);
const dueRow=e=>el('div','item',el('span','',e.title,el('small','soft',D(e.start).toDateString()===new Date().toDateString()?'Today':day(D(e.start)))));

async function api(url,method='GET',body){
  const r=await fetch(url,{method,headers:body&&{'Content-Type':'application/json'},body:body&&JSON.stringify(body)});
  if(!r.ok) throw new Error(r.status);
  return r.json();
}
function row(e){
  const now=new Date(), s=D(e.start), end=e.end?D(e.end):s;
  return el('li',!e.all_day&&s<=now&&now<end?'now':'',el('time','',e.all_day?'All day':tm(s).replace(/ [AP]M/,'')),
    el('div','',el('b','',e.title),el('span','soft',(e.all_day?'':'until '+tm(end))+(e.location?' at '+e.location:''))));
}
function reset(){editing=null;$('title').value=$('when').value='';$('add').textContent='Add reminder';$('cancel').hidden=true}
function reminder(r){
  const done=el('button','','Done'), edit=el('button','','Edit');
  done.onclick=()=>act(()=>api('/api/reminders/'+r.id,'PUT',{...r,done:true}));
  edit.onclick=()=>{editing=r.id;$('title').value=r.title;$('when').value=(r.due_at||'').slice(0,16);$('add').textContent='Save changes';$('cancel').hidden=false;$('title').focus()};
  return el('div','item'+(r.due_at&&D(r.due_at)<new Date()?' late':''),
    el('span','',r.title,el('small','soft',r.due_at?day(D(r.due_at))+', '+tm(D(r.due_at)):'No date')),done,edit);
}
async function act(fn){try{await fn();await load()}catch(e){$('st').textContent='That didn’t save. Reload and try again.'}}

async function load(){
  $('date').textContent=new Date().toLocaleDateString([],{weekday:'long',month:'long',day:'numeric'});
  try{
    const [today,week,due,ck,health]=await Promise.all(['/api/today','/api/week','/api/reminders','/api/checkins','/health'].map(u=>api(u)));
    const all=today.filter(e=>!isDue(e)).sort((a,b)=>(b.all_day?1:0)-(a.all_day?1:0)||D(a.start)-D(b.start));
    $('today').replaceChildren(...(all.length?all.map(row):[empty('Nothing scheduled.')]));
    const later=[];let last='';
    for(const e of week){const d=D(e.start);if(d.toDateString()===new Date().toDateString()||d<new Date()||isDue(e))continue;
      if(day(d)!==last){if(!wholeWeek&&later.filter(x=>x.tagName==='H3').length===2)break;last=day(d);later.push(el('h3','day',last))}
      later.push(el('div','item',el('span','',e.title,el('small','soft',e.all_day?'All day':tm(d)))))}
    const more=el('button','',wholeWeek?'Show less':'Show the whole week');more.onclick=()=>{wholeWeek=!wholeWeek;load()};
    $('week').replaceChildren(...(later.length?[...later,el('p','',more)]:[empty('Nothing else this week.')]));
    const items=[...week.filter(isDue).map(dueRow),...due.map(reminder)];
    $('due').replaceChildren(...(items.length?items:[empty('Nothing due.')]));
    $('ck').replaceChildren(...(ck.length?ck.slice(0,4).map(c=>el('div','item',el('span','','Week of '+day(D(c.week_of+'T12:00'))+', rated '+c.rating+' of 5',
      el('small','soft','Done: '+c.done),el('small','soft','Quran: '+c.quran),el('small','soft','Passed: '+c.passed)))):[empty('No check-ins yet.')]));
    $('st').textContent=health.calendar.error?'Calendar sync error.':health.calendar.last_success?'Synced '+tm(D(health.calendar.last_success))+'.':'Syncing…';
  }catch(e){$('st').textContent='Can’t reach the server.'}
}
$('add').onclick=()=>{const title=$('title').value.trim();if(!title)return $('title').focus();
  act(async()=>{await api('/api/reminders'+(editing?'/'+editing:''),editing?'PUT':'POST',{title,due_at:$('when').value||null});reset()})};
$('cancel').onclick=reset;
$('sync').onclick=()=>act(()=>api('/api/sync','POST'));
async function hifth(){
  try{const h=await api('/api/hifth?month='+new Date().toLocaleDateString('en-CA').slice(0,7));
    const n=v=>h.flatMap(e=>[e.newStatus,e.wajhStatus,e.reviewStatus]).filter(x=>x===v).length;
    $('hifth').textContent=new Set(h.map(e=>e.date)).size+' days logged. '+n('passed')+' passed, '+n('weak')+' weak, '+n('failed')+' failed.';
  }catch(e){$('hifth').textContent='Couldn’t load Hifth.'}
}
async function spend(){
  try{const s=await api('/api/ledger/summary?month='+new Date().toLocaleDateString('en-CA').slice(0,7));
    $('spend').textContent='Business spend this month: '+s.business_total.toLocaleString('en-US',{style:'currency',currency:'USD'})+(s.waiting?'. '+s.waiting+' to review.':'.');
  }catch(e){$('spend').textContent='Couldn’t load spend.'}
}
hifth();spend();load();setInterval(load,60000);
