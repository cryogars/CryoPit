// PRINTING ------------------------------------------------------------------
// The form is for typing. Paper, or a PDF, gets the pit: a sheet built from
// what the form holds as printing starts, with only what was recorded, and
// gone again afterwards. Its look is 99_print.css. Home prints the list.
const _PAPER_UNIT=/\s*\((cm|mm|m|cc|°|°N|°E|HHMM|comma-separated)\)$/;

function _paperEl(tag,cls,text){
  const el=document.createElement(tag);if(cls)el.className=cls;
  if(text!==undefined)el.textContent=text;
  return el;
}
// One field: its choices, or what was typed or picked, with its unit.
function _paperFact(card){
  const label=card.querySelector(':scope > .rl');
  if(!label||card.querySelector('table'))return null;
  const [,unit='']=label.textContent.replace('*','').trim().match(_PAPER_UNIT)||[];
  const name=label.textContent.replace('*','').trim().replace(_PAPER_UNIT,'');
  const picked=[...card.querySelectorAll('.tog input:checked')].map(i=>i.closest('.tog').textContent.trim());
  const notes=card.querySelector('textarea');
  const box=card.querySelector('input:not([type=checkbox]),select');
  let value=picked.join(', ')||(notes?notes.value.trim():'');
  if(!picked.length&&box){
    value=box.tagName==='SELECT'?(box.value&&box.selectedOptions[0].textContent.trim()):box.value.trim();
    const own=box.tagName==='INPUT'&&card.querySelector('.unit-field select');
    if(value&&own)value+=' '+own.value;
  }
  if(!value)return null;
  if(unit&&!/HHMM|comma/.test(unit))value+=(unit==='°'?'':' ')+unit;
  return{name,value,long:!!notes};
}
function _paperFacts(cards,skip=[]){
  const facts=cards.filter(c=>!skip.some(id=>c.querySelector('#'+id))).map(_paperFact).filter(Boolean);
  const out=[];
  if(facts.some(f=>!f.long)){
    const dl=_paperEl('dl','p-facts');
    facts.filter(f=>!f.long).forEach(f=>{
      const d=_paperEl('div');d.append(_paperEl('dt','',f.name),_paperEl('dd','',f.value));dl.append(d);
    });
    out.push(dl);
  }
  facts.filter(f=>f.long).forEach(f=>{
    const p=_paperEl('p','p-notes');p.append(_paperEl('b','',f.name),_paperEl('span','',f.value));out.push(p);
  });
  return out;
}
// A table with the rows and the columns that hold something.
function _paperTable(table){
  const heads=[...table.tHead.rows[0].cells].filter(h=>h.style.display!=='none');
  const cell=td=>{
    const box=td.querySelector('input,select');
    if(!box)return[td.querySelector('button')?'':td.textContent.trim()];
    const value=box.value.trim();
    return[value,value&&td.querySelector('.lwc-out')?.textContent.trim()].filter(Boolean);   // with its LWC, worked out
  };
  const rows=[...table.tBodies[0].rows].filter(tr=>[...tr.querySelectorAll('input,select')].some(b=>b.value.trim()))
    .map(tr=>[...tr.cells].map(cell));
  if(!rows.length)return null;
  const cols=heads.map((h,i)=>i).filter(i=>rows.some(r=>r[i]&&r[i][0]));
  const out=_paperEl('table'),top=_paperEl('thead'),body=_paperEl('tbody');
  const names=cols.map(i=>heads[i].textContent.replace(/\s+/g,' ').trim());
  const line=(cells,tag)=>{
    const tr=_paperEl('tr');
    cells.forEach(([text='',more],k)=>{
      const c=_paperEl(tag,names[k]==='Comments'?'p-text':'',text);
      if(more)c.append(_paperEl('small','',more));
      tr.append(c);
    });
    return tr;
  };
  top.append(line(names.map(n=>[n]),'th'));
  rows.forEach(r=>body.append(line(cols.map(i=>r[i]||[]),'td')));
  out.append(top,body);
  return out;
}
function _paperBlock(title,parts,cls=''){
  parts=parts.filter(Boolean);if(!parts.length)return null;
  const s=_paperEl('section',cls);s.append(_paperEl('h2','',title),...parts);return s;
}
// §9: what was used, what was not, and nothing about what was left unanswered,
// but for an instrument someone took the trouble to write in.
function _paperChecklist(){
  return [['inst','Used','Not used'],['task','Done','Not done']].flatMap(([group,yes,no])=>{
    const rows=[...document.querySelectorAll(`table.it[data-group="${group}"] tbody tr`)].map(tr=>{
      const own=tr.querySelector('.on-name'),name=own?own.value.trim():tr.cells[0].firstChild.textContent.trim();
      const serial=tr.querySelector('.sn')?.value.trim();
      return{name:name+(serial?` (${serial})`:''),y:!!tr.querySelector('.y.on'),n:!!tr.querySelector('.n.on'),own};
    }).filter(r=>r.name);
    return [[yes,rows.filter(r=>r.y)],[no,rows.filter(r=>r.n)],['Other',rows.filter(r=>r.own&&!r.y&&!r.n)]].filter(([,l])=>l.length).map(([name,l])=>[name,l.map(r=>r.name).join(', ')]);
  });
}
// The photographs, by kind and by layer. One not loaded yet is still counted.
function _paperPhotos(){
  return [...document.querySelectorAll('#attach-list .att-row')].flatMap(row=>{
    const kind=row.querySelector('.att-cat').firstChild.textContent.trim();
    return [...row.querySelectorAll('.photos')].map(box=>{
      const layer=box.parentElement.querySelector(':scope > .lp-lbl')?.textContent,all=box.querySelectorAll('.photo');
      const set=_paperEl('div','p-photos');
      set.append(_paperEl('p','',`${layer||kind} · ${all.length}`));
      all.forEach(t=>{const pic=t.querySelector('img');if(pic&&pic.complete&&pic.naturalWidth){const img=_paperEl('img');img.src=pic.src;img.alt='';set.append(img);}});
      return set;
    });
  });
}
function _paperPit(){
  const paper=_paperEl('article'),cards=id=>[...document.querySelectorAll(`#${id} .ri`)];
  const loc=gv('loc')==='__c'?gv('loc-c').trim():gv('loc').trim(),pid=document.getElementById('pitid').textContent.trim();
  const state=!hasUnarchivedWork()?'':_loaded_site_id?'changes not archived':'not archived';
  const head=_paperEl('header'),name=_paperEl('div'),date=dateISO();
  name.append(_paperEl('h1','',gv('site').trim()||pid||'New pit'),
    _paperEl('p','',[pid,loc,date?`${_shortDate(date)} ${date.slice(0,4)}`:'',state].filter(Boolean).join(' · ')));
  const brand=_paperEl('div','p-brand');brand.innerHTML=document.getElementById('tb-home').innerHTML;
  head.append(name,brand);paper.append(head);

  const sums=_paperEl('dl','p-sums');
  document.querySelectorAll('.rail-stat').forEach(r=>{
    const [label,value]=[...r.children].map(c=>c.textContent.trim());
    if(value&&value!=='—'&&value!=='0'){const d=_paperEl('div');d.append(_paperEl('dt','',label),_paperEl('dd','',value));sums.append(d);}
  });
  if(sums.children.length)paper.append(sums);

  const add=(...blocks)=>blocks.filter(Boolean).forEach(b=>paper.append(b));
  const about=_paperBlock('Pit',_paperFacts(cards('s1'),['loc','site','date','pitid']));
  add(about,_paperBlock('Weather',_paperFacts(cards('s2'))),_paperBlock('Ground & vegetation',_paperFacts(cards('s3'))));
  // The figure as last drawn, never one the numbers have left behind.
  const fig=!_profileStale&&!_profileBusy&&document.querySelector('#profile-wrap img');
  if(fig){
    // many layers make it taller than wide: then it has a page of its own
    const f=_paperEl('figure',fig.naturalHeight>fig.naturalWidth*1.1?'p-tall':''),img=_paperEl('img');
    img.src=fig.src;img.alt=fig.alt;f.append(img);paper.append(f);
  }

  const table=id=>_paperTable(document.querySelector(`#${id} table`));
  // the density method is set before anyone measures: until then it says nothing
  const unset=document.getElementById('density-method').selectedIndex<1?['density-method']:[];
  const measured=(title,id)=>{const t=table(id);return _paperBlock(title,[..._paperFacts(cards(id),t?[]:unset),t]);};
  const side=(cls,...blocks)=>{const row=_paperEl('div','p-side '+cls);row.append(...blocks.filter(Boolean));return row.children.length?row:null;};
  add(side('',measured('Temperature','s4'),measured('Density','s5'),measured('LWC / permittivity','s6')),
    _paperBlock('Stratigraphy',[table('s7'),..._paperFacts(cards('s7'))]));
  const list=_paperEl('dl','p-list'),last=_paperEl('div');
  _paperChecklist().forEach(([k,v])=>{const d=_paperEl('div');d.append(_paperEl('dt','',k),_paperEl('dd','',v));list.append(d);});
  last.append(...[_paperBlock('Interval board SWE',[table('s3')]),
    _paperBlock('Instruments & tasks',[list.children.length?list:null,..._paperFacts(cards('s9'))])].filter(Boolean));
  add(side('p-end',measured('SSA','s8'),last.children.length?last:null),_paperBlock('Photos',_paperPhotos()));
  return paper;
}
// Home: the pits shown, by campaign.
function _paperList(){
  const paper=_paperEl('article'),head=_paperEl('header'),name=_paperEl('div'),brand=_paperEl('div','p-brand');
  const rows=document.querySelectorAll('#lib-list .lib-row').length,q=_libQuery();
  const part=[q?`“${q}”`:'',rows<_libTotal?`the first ${rows} of ${_libTotal}`:''].filter(Boolean).join(' · ');
  name.append(_paperEl('h1','','Pits'));if(part)name.append(_paperEl('p','',part));
  brand.innerHTML=document.getElementById('tb-home').innerHTML;head.append(name,brand);paper.append(head);
  document.querySelectorAll('#lib-list .lib-section').forEach(sec=>{
    const t=_paperEl('table','p-pits'),body=_paperEl('tbody');
    sec.querySelectorAll('.lib-row').forEach(r=>{
      const tr=_paperEl('tr');
      ['title','sub','date','depth'].forEach(k=>tr.append(_paperEl('td','',r.querySelector('.lib-'+k)?.textContent||'')));
      body.append(tr);
    });
    t.append(body);paper.append(_paperBlock(sec.querySelector('.lib-group').textContent,[t]));
  });
  return paper;
}
function buildPaper(){
  removePaper();
  const paper=document.body.classList.contains('workspace-open')?_paperList():_paperPit();
  paper.id='paper';document.body.append(paper);
}
function removePaper(){document.getElementById('paper')?.remove();}
window.addEventListener('beforeprint',buildPaper);
window.addEventListener('afterprint',removePaper);

// The figure is drawn, and the photographs are fetched, only once they come on
// screen: print waits for both, ten seconds at most.
const _paperPics=()=>[...document.querySelectorAll('#attach-list img[src]')].filter(i=>!i.complete);
const _paperWaits=()=>_profileStale||_profileBusy||_paperPics().length>0;
async function printPit(){
  if(_paperWaits()){
    toast('Preparing to print…','',{id:'print',stay:true});
    if(_profileStale&&!_profileBusy)drawProfile();
    _paperPics().forEach(i=>{i.loading='eager';});
    for(const end=Date.now()+10000;Date.now()<end&&(_profileBusy||_paperPics().length);)await new Promise(r=>setTimeout(r,100));
    await document.querySelector('#profile-wrap img')?.decode?.().catch(()=>{});
    document.querySelector('[data-tid="print"]')?.remove();
  }
  window.print();
}
document.addEventListener('keydown',e=>{
  if((e.key||'').toLowerCase()!=='p'||!(e.metaKey||e.ctrlKey)||e.altKey||e.shiftKey)return;
  if(document.body.classList.contains('workspace-open')||!_paperWaits())return;   // the browser prints at once
  e.preventDefault();printPit();
});
