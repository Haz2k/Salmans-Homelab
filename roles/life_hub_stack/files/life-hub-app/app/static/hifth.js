const $=id=>document.getElementById(id);
function el(tag,cls,...kids){const e=document.createElement(tag);if(cls)e.className=cls;e.append(...kids);return e}
const today=()=>new Date().toLocaleDateString('en-CA');
const nice=d=>new Date(d+'T12:00').toLocaleDateString([],{weekday:'short',month:'short',day:'numeric'});
const SECTIONS=[['new','New'],['wajh','Wajh'],['review','Review']], STATUSES=[['passed','Passed','p'],['weak','Weak','w'],['failed','Failed','f']];
const site=s=>location.protocol+'//'+location.hostname.replace(/^(hub|hifth)\./,s+'.');
$('nr').href=location.hostname.startsWith('hub.')?'/receipts':site('receipts');
if(location.hostname.startsWith('hifth.'))$('nh').href=site('hub');
let month=today().slice(0,7), id=null, status={}, rows=[];

for(const [k,label] of SECTIONS){
  const seg=el('div','seg');
  for(const [v,text,c] of STATUSES){
    const b=el('button',c,text);b.dataset.k=k;b.dataset.v=v;
    b.onclick=()=>{status[k]=status[k]===v?'':v;paint()};
    seg.append(b);
  }
  const input=el('input');input.id=k+'Next';input.placeholder=label+' homework for next day';input.setAttribute('aria-label',input.placeholder);
  $('sections').append(el('h3','',label),seg,input);
}
function paint(){document.querySelectorAll('.seg button').forEach(b=>b.setAttribute('aria-pressed',status[b.dataset.k]===b.dataset.v))}
function fill(e){
  id=e?e.id:null;$('date').value=e?e.date:today();$('comments').value=e?e.comments:'';
  for(const [k] of SECTIONS){status[k]=e?e[k+'Status']:'';$(k+'Next').value=e?e[k+'Next']:''}
  $('formTitle').textContent=e?'Editing '+nice(e.date):'New entry';$('del').hidden=!e;$('del').textContent='Delete';paint();
}
async function api(url,method='GET',body){
  const r=await fetch(url,{method,headers:body&&{'Content-Type':'application/json'},body});
  if(!r.ok) throw new Error(r.status);
  return r.json();
}
async function load(){
  $('month').textContent=new Date(month+'-15T12:00').toLocaleDateString([],{month:'long',year:'numeric'});
  try{rows=await api('/api/hifth?month='+month)}catch(e){$('st').textContent='Can’t reach the server.';return}
  const all=rows.flatMap(e=>SECTIONS.map(([k])=>e[k+'Status']));
  $('stats').textContent=STATUSES.map(([v,t])=>t+' '+all.filter(x=>x===v).length).join(', ');
  $('chart').replaceChildren(...[...rows].reverse().map(e=>el('div','',...SECTIONS.map(([k])=>el('i',e[k+'Status'])),String(+e.date.slice(8)))));
  $('list').replaceChildren(...(rows.length?rows.map(e=>{
    const edit=el('button','','Edit');edit.onclick=()=>{fill(e);$('formTitle').scrollIntoView()};
    return el('div','item',el('span','',nice(e.date),...SECTIONS.map(([k,l])=>el('small','soft',l+': '+(e[k+'Status']||'not marked')+(e[k+'Next']?'. Next: '+e[k+'Next']:''))),el('small','soft',e.comments)),edit);
  }):[el('p','soft','No entries this month.')]));
}
function shift(n){const d=new Date(month+'-15T12:00');d.setMonth(d.getMonth()+n);month=d.toLocaleDateString('en-CA').slice(0,7);load()}
$('prev').onclick=()=>shift(-1);$('next').onclick=()=>shift(1);
$('fresh').onclick=()=>{fill();$('st').textContent=''};
$('save').onclick=async()=>{
  const body={date:$('date').value||today(),comments:$('comments').value};
  for(const [k] of SECTIONS){body[k+'Status']=status[k];body[k+'Next']=$(k+'Next').value}
  const rid=id||'e'+Date.now()+Math.random().toString(36).slice(2,7);
  try{await api('/api/hifth/'+encodeURIComponent(rid),'PUT',JSON.stringify(body));month=body.date.slice(0,7);fill({id:rid,...body});$('st').textContent='Saved.';load()}
  catch(e){$('st').textContent='Not saved. Check the connection and try again.'}
};
$('del').onclick=async()=>{
  if($('del').textContent==='Delete'){$('del').textContent='Tap again to delete';return}
  try{await api('/api/hifth/'+encodeURIComponent(id),'DELETE');fill();load()}catch(e){$('st').textContent='Not deleted.'}
};
$('file').onchange=async()=>{
  try{
    const r=await api('/api/hifth/import','POST',await $('file').files[0].text());
    $('result').textContent=(r.mismatched||r.imported!==r.in_file?'Check this: ':'All match: ')+r.imported+' of '+r.in_file+' entries imported, '+r.mismatched+' differ. '+Object.entries(r.months).sort().map(([m,n])=>m+': '+n).join(', ');
    load();
  }catch(e){$('result').textContent='Import failed. Nothing changed. Is it the saved data file?'}
  $('file').value='';
};
(async()=>{await load();fill(rows.find(e=>e.date===today()))})();
