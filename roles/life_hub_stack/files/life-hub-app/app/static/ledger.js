const $=id=>document.getElementById(id);
function el(tag,cls,...kids){const e=document.createElement(tag);if(cls)e.className=cls;e.append(...kids);return e}
const usd=n=>n.toLocaleString('en-US',{style:'currency',currency:'USD'});
const nice=d=>d?new Date(d+'T12:00').toLocaleDateString([],{month:'short',day:'numeric'}):'No date';
const site=s=>location.protocol+'//'+location.hostname.replace(/^(hub|receipts)\./,s+'.');
if(location.hostname.startsWith('receipts.')){$('nh').href=site('hub');$('nf').href=site('hifth')}
let month=new Date().toLocaleDateString('en-CA').slice(0,7);

async function api(url,method='GET',body){
  const r=await fetch(url,{method,headers:body&&!(body instanceof FormData)&&{'Content-Type':'application/json'},body:body instanceof FormData?body:body&&JSON.stringify(body)});
  if(!r.ok) throw new Error(r.status);
  return r.json();
}
const act=(fn,msg)=>async()=>{try{await fn();await load()}catch(e){$('st').textContent=msg||'That didn’t save. Try again.'}};
const btn=(t,fn,msg)=>{const b=el('button','',t);b.onclick=act(fn,msg);return b};

async function load(){
  $('month').textContent=new Date(month+'-15T12:00').toLocaleDateString([],{month:'long',year:'numeric'});
  $('csv').href='/api/ledger/export.csv?month='+month;
  let s,rv,w,pers,tr;
  try{[s,rv,w,pers,tr]=await Promise.all([api('/api/ledger/summary?month='+month),api('/api/ledger/review'),api('/api/ledger/words'),api('/api/ledger/personal?month='+month),api('/api/ledger/trash')])}
  catch(e){$('st').textContent='Can’t reach the server.';return}
  $('st').textContent='';
  $('total').textContent=usd(s.business_total);
  $('waiting').textContent=s.waiting?s.waiting+(s.waiting===1?' item is':' items are')+' waiting for your review and not counted yet.':'';
  $('review').hidden=!rv.length;
  if(rv.length){const i=rv[0];$('rv').textContent=i.description+'  '+usd(i.price);$('rvinfo').textContent=[i.merchant,nice(i.date)].filter(Boolean).join(', ');$('rvcount').textContent='1 of '+rv.length;
    $('yes').onclick=act(()=>api('/api/ledger/items/'+i.id+'/tag','POST',{tag:'business'}));$('no').onclick=act(()=>api('/api/ledger/items/'+i.id+'/tag','POST',{tag:'personal'}))}
  $('attn').hidden=!s.attention.length;
  $('attnlist').replaceChildren(...s.attention.map(a=>el('div','item',el('span','',a.filename,el('small','soft',a.status==='failed'?'Failed: '+(a.error||'unknown'):'Reading…')),
    ...(a.status==='failed'?[btn('Retry',()=>api('/api/ledger/receipts/'+a.id+'/retry','POST'))]:[]),btn('Trash',()=>api('/api/ledger/receipts/'+a.id,'DELETE')))));
  $('list').replaceChildren(...(s.receipts.length?s.receipts.map(g=>{
    const open=el('a','','Original');open.href='/api/ledger/receipts/'+g.id+'/file';open.target='_blank';
    return el('div','',el('div','row',el('b','',(g.merchant||'Unknown store')+', '+nice(g.date)),el('b','',usd(g.total))),
      ...g.items.map(i=>el('div','item',el('span','',i.description),el('span','',usd(i.price)),btn('Trash',()=>api('/api/ledger/items/'+i.id,'DELETE')))),
      el('p','',open,' ',btn('Trash receipt',()=>api('/api/ledger/receipts/'+g.id,'DELETE'))))
  }):[el('p','soft','No business expenses this month.')]));
  for(const [id,kind,input] of [['wb','business','nb'],['wp','personal','np']])
    $(id).replaceChildren(...w[kind].map(x=>el('span','chip',x,btn('×',()=>api('/api/ledger/words','DELETE',{kind,word:x}),'Not removed.'))));
  $('pers').replaceChildren(...(pers.length?pers.map(i=>el('div','item',el('span','',i.description,el('small','soft',usd(i.price))),btn('Make business',()=>api('/api/ledger/items/'+i.id+'/tag','POST',{tag:'business'})))):[el('p','soft','None this month.')]));
  $('trash').replaceChildren(...[...tr.receipts.map(r=>['receipt',r]),...tr.items.map(i=>['item',i])].map(([k,r])=>el('div','item',el('span','',r.name),btn('Restore',()=>api('/api/ledger/restore/'+k+'/'+r.id,'POST')))),...(tr.receipts.length+tr.items.length?[]:[el('p','soft','Trash is empty.')]));
}
for(const [k,input] of [['business','nb'],['personal','np']])
  $(input).onkeydown=e=>{if(e.key==='Enter'&&$(input).value.trim())act(async()=>{await api('/api/ledger/words','POST',{kind:k,word:$(input).value});$(input).value=''},'Not added.')()};
const shift=n=>{const d=new Date(month+'-15T12:00');d.setMonth(d.getMonth()+n);month=d.toLocaleDateString('en-CA').slice(0,7);load()};
$('prev').onclick=()=>shift(-1);$('next').onclick=()=>shift(1);
$('addbtn').onclick=()=>$('file').click();
$('file').onchange=async()=>{
  const f=new FormData();for(const x of $('file').files)f.append('files',x);
  try{const r=await api('/api/ledger/upload','POST',f);const n=r.filter(x=>x.result==='uploaded').length,d=r.length-n;
    $('st').textContent=n+' uploaded'+(d?', '+d+' already uploaded':'')+'. Reading takes a few seconds.';setTimeout(load,6000)}
  catch(e){$('st').textContent='Upload failed. Try again.'}
  $('file').value='';load();
};
$('imp').onclick=async()=>{
  $('impres').textContent='Importing…';
  try{const r=await api('/api/ledger/import-old','POST');
    $('impres').textContent=(r.match?'All match: ':'Check this: ')+r.in_ledger_v2+' of '+r.old_receipts+' receipts, items total '+usd(r.v2_items_total)+' vs '+usd(r.old_items_total)+' in the old Ledger.';load()}
  catch(e){$('impres').textContent='Import failed. Nothing is lost; try again.'}
};
load();
