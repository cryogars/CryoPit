// Home page (the workspace) ------------------------------------------------
// Home and the field form live in the same page. Switching views never
// destroys the form, the pit list and its search, or the IndexedDB photo outbox.
let _workspaceSummary=null;
let _workspaceLoading=false,_workspaceReloadQueued=false;
let _workspacePhotoTimer=null;

function _workspaceEl(id){return document.getElementById(id);}
function _workspaceText(className,text){
  const span=document.createElement('span');span.className=className;span.textContent=text;return span;
}
// "Location · 2026-03-02": parts joined by " · ", the date kept on one line,
// since a line may break after a hyphen ("2026-03-" then "03").
function _workspaceDetail(el,parts,date){
  const text=parts.filter(Boolean).join(' · ');
  el.textContent=text&&date?text+' · ':text;
  if(date)el.appendChild(_workspaceText('lib-nowrap',date));
  return el;
}
function refreshWorkspaceCurrent(){
  const card=_workspaceEl('workspace-current');if(!card)return;
  const dirty=(typeof formDirty==='function')&&formDirty();
  // An archived pit with nothing changed is only a row in the list, marked open.
  if(_loaded_site_id?!hasUnarchivedWork():!dirty){card.hidden=true;return;}
  card.hidden=false;
  const label=_workspaceEl('workspace-current-title');
  const pit=_workspaceEl('workspace-current-pit');
  const detail=_workspaceEl('workspace-current-detail');
  const continueButton=_workspaceEl('workspace-current-continue');
  if(label)label.textContent=_loaded_site_id?'Changes not archived':'Not archived yet';
  if(continueButton){
    continueButton.textContent='Continue';
    continueButton.setAttribute('aria-label',_loaded_site_id?'Continue record':'Continue draft');
  }
  // Named as the list names it: site, then location and date.
  const visible=document.getElementById('pitid')?.textContent?.trim();
  if(pit)pit.textContent=gv('site').trim()||visible||_loaded_pit_id||'New pit';
  const loc=gv('loc')==='__c'?gv('loc-c').trim():gv('loc').trim(),date=dateISO();
  if(detail){
    if(loc||date)_workspaceDetail(detail,[loc],date);
    else detail.textContent=_loaded_site_id?'Archived record loaded':'Not yet archived';
  }
}
// On Home the CryoPit crumb is the current page; in the form the pit crumb is.
function _markHome(home){
  const link=_workspaceEl('tb-home');
  if(link){if(home)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');}
  if(typeof syncTitle==='function')syncTitle();
}
function openWorkspace(opts={}){
  const workspace=_workspaceEl('workspace'),shell=_workspaceEl('app-shell');
  if(!workspace||!shell)return;
  workspace.hidden=false;shell.hidden=true;
  document.body.classList.add('workspace-open');
  workspace.scrollTop=_libScroll;   // back where the list was left
  _markHome(true);
  if(typeof toggleNav==='function')toggleNav(false);
  if(typeof toggleTodo==='function')toggleTodo(false);
  refreshWorkspaceCurrent();_libMarkOpen();
  if(!_workspaceSummary||opts.reload)loadWorkspaceSummary();
  if(_libStale)loadPitList();
  refreshWorkspacePhotoQueue();
  if(opts.focus!==false){try{workspace.focus({preventScroll:true});}catch(e){workspace.focus();}}
}
function openRecord(opts={}){
  const workspace=_workspaceEl('workspace'),shell=_workspaceEl('app-shell');
  if(!workspace||!shell)return;
  if(!workspace.hidden)_libScroll=workspace.scrollTop;
  workspace.hidden=true;shell.hidden=false;
  document.body.classList.remove('workspace-open');
  _markHome(false);
  if(opts.focus!==false){const main=_workspaceEl('main');if(main)main.focus();}
}
// Home, with the cursor in the search field.
function openPitSearch(){
  openWorkspace({focus:false});
  focusPitSearch();
}
function openAttachmentsSection(){
  openRecord({focus:false});
  const item=document.querySelector('[data-t="s11"]');
  if(item&&typeof item.click==='function')item.click();
  const section=_workspaceEl('s11');if(section)try{section.focus({preventScroll:true});}catch(e){}
}
function openWorkspacePhotoQueue(){
  const current=(typeof formDirty==='function'&&formDirty())||_loaded_site_id;
  if(current)openAttachmentsSection();else openPitSearch();
}
async function workspaceStartNewPit(){
  const dirty=(typeof formDirty==='function')&&formDirty();
  if(dirty||_loaded_site_id){await newPit();return;}
  startBlankForm();
}
function startBlankForm(){
  openRecord({focus:false});
  const first=_workspaceEl('loc')||_workspaceEl('site');if(first)first.focus();
}
// newPit() reloads the page to start clean, and a page load opens on Home.
// This note, kept for one load in this tab only, asks for the new form instead.
const _NEW_FORM_KEY='cryopit-open-new-form';
function openFormAfterReload(){try{sessionStorage.setItem(_NEW_FORM_KEY,'1');}catch(e){}}
function _newFormRequested(){
  try{
    const asked=sessionStorage.getItem(_NEW_FORM_KEY)==='1';
    sessionStorage.removeItem(_NEW_FORM_KEY);
    return asked;
  }catch(e){return false;}
}

// Needs attention: interrupted archives, then missing attachment files.
function _attentionCopy(title,parts,date){
  const copy=document.createElement('span');copy.className='workspace-recovery-copy';
  const name=document.createElement('strong');name.textContent=title;copy.appendChild(name);
  copy.appendChild(_workspaceDetail(document.createElement('span'),parts,date));
  return copy;
}
function _renderWorkspaceRecovery(pending,missing=0){
  const box=_workspaceEl('workspace-recovery'),count=_workspaceEl('workspace-recovery-count');
  if(!box)return;
  box.innerHTML='';if(count)count.textContent=String(pending.length+Number(missing||0));
  // Shown only when something needs doing: an always-present "nothing to do"
  // card is easy to stop reading, which is exactly when it would matter.
  const card=_workspaceEl('workspace-attention-card');if(card)card.hidden=!pending.length&&!missing;
  pending.slice(0,4).forEach(p=>{
    const button=document.createElement('button');button.type='button';button.className='workspace-recovery-item';
    // Named as the list names it (site, location, observation date), so it
    // reads as the same pit.
    button.appendChild(_attentionCopy(p.site||p.pit_id||'Unnamed pit',['Archive interrupted',p.location],p.date));
    button.appendChild(_workspaceText('workspace-pit-status','Recover'));
    button.addEventListener('click',()=>recoverPit(p.site_id,p.pit_id,button));
    box.appendChild(button);
  });
  if(missing){
    // Nothing to press: each pit with missing files is flagged in the list.
    const note=document.createElement('div');note.className='workspace-recovery-note';
    note.appendChild(_attentionCopy('Missing files',
      [`${missing} stored attachment file${missing===1?' is':'s are'} missing. Their pits are marked in the list.`]));
    box.appendChild(note);
  }
}
function loadWorkspaceSummary(){
  if(!ENABLE_EDIT){_renderWorkspaceRecovery([],0);return Promise.resolve();}
  if(_workspaceLoading){_workspaceReloadQueued=true;return Promise.resolve();}
  _workspaceLoading=true;
  const recovery=_workspaceEl('workspace-recovery');
  if(recovery)recovery.setAttribute('aria-busy','true');
  return apiFetch('/api/workspace')
    .then(r=>{if(!r.ok)throw new Error('workspace request failed ('+r.status+')');return r.json();})
    .then(r=>{_workspaceSummary=r;_renderWorkspaceRecovery(r.recovery||[],Number(r.missing_attachments||0));
      if(typeof renderTrashEntry==='function')renderTrashEntry(Number(r.deleted||0));})
    .catch(err=>setst('Home: '+err.message,'err'))
    .finally(()=>{
      _workspaceLoading=false;
      if(recovery)recovery.setAttribute('aria-busy','false');
      if(_workspaceReloadQueued){_workspaceReloadQueued=false;loadWorkspaceSummary();}
    });
}
// Pits were archived or recovered: refresh Needs attention and the list, the
// list now if Home is showing, otherwise the next time it opens.
function pitsChanged(){
  if(typeof loadKnownLocations==='function')loadKnownLocations();
  _libStale=true;
  loadWorkspaceSummary();
  if(document.body.classList.contains('workspace-open'))loadPitList();
}
async function _refreshWorkspacePhotoQueueNow(){
  const count=_workspaceEl('workspace-photo-count');
  const summaryEl=_workspaceEl('workspace-photo-summary');
  const action=_workspaceEl('workspace-photo-action');
  if(!count||!summaryEl)return;
  let local={total:(typeof _pendingTotal==='function'?_pendingTotal():0),contexts:0,available:true,persistence:'unknown'};
  try{
    if(typeof attachmentOutboxAllSummary==='function')local=await attachmentOutboxAllSummary();
  }catch(e){local.available=false;}
  count.textContent=String(local.total||0);
  if(!local.available){
    summaryEl.textContent='Durable browser photo storage is unavailable. Files selected now survive only while this page remains open.';
  }else if(local.total){
    const contexts=local.contexts||1;
    const storage=local.persistence==='persistent'?'persistent storage':'browser storage';
    summaryEl.textContent=`${local.total} photograph${local.total===1?'':'s'} queued across ${contexts} pit or draft context${contexts===1?'':'s'} in ${storage}.`;
  }else{
    summaryEl.textContent='';
  }
  if(action)action.hidden=!local.total;
  // Shown only while this browser holds queued photos, or cannot keep them
  // safe. Photos the server still expects show on their pit's row.
  const card=_workspaceEl('workspace-photo-card');
  if(card)card.hidden=local.available&&!local.total;
}
function refreshWorkspacePhotoQueue(){
  clearTimeout(_workspacePhotoTimer);
  _workspacePhotoTimer=setTimeout(()=>_refreshWorkspacePhotoQueueNow().catch(()=>{}),0);
}
function initWorkspace(){
  document.body.classList.add('workspace-open');
  _markHome(true);
  refreshWorkspaceCurrent();
  loadWorkspaceSummary();
  refreshWorkspacePhotoQueue();
  initPitList();
  if(_newFormRequested())startBlankForm();
  if(typeof showFlash==='function')showFlash();
}

// Pit list -----------------------------------------------------------------
// Home is the one place to find a pit: one search field over every archived
// pit, grouped by the campaign it was archived under, a page at a time as the
// list scrolls. The server sends each campaign's pits together, the campaign
// with the newest pit first. The sidebar lists only the open pit's sections.
let _libOffset=0,_libTotal=0,_libHasMore=false,_libSeq=0,_libTimer=null;
let _libLoading=false,_libStale=true,_libScroll=0,_libLastGroup=null,_libObserver=null;

function _libFold(s){return String(s||'').normalize('NFC').toLowerCase();}
function _libQuery(){const q=_workspaceEl('lib-q');return q?q.value.trim():'';}
// The search's words, each found on its own, as the server finds them.
function _libWords(q){return _libFold(q).split(/\s+/).filter(Boolean);}
function _libHas(text,word){return _libFold(text).includes(word);}
// Text with each occurrence of the query's words marked, as the server's
// case-insensitive search matched it. Left unmarked where lower-casing
// changes the text's length, so the offsets would no longer line up.
function _libMarked(text,q){
  const frag=document.createDocumentFragment(),t=String(text||'');
  const hay=_libFold(t),words=_libWords(q).sort((a,b)=>b.length-a.length);
  if(!words.length||hay.length!==t.length){frag.append(t);return frag;}
  const found=new RegExp(words.map(w=>w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|'),'g');
  let i=0,hit;
  while((hit=found.exec(hay))){
    frag.append(t.slice(i,hit.index));
    i=hit.index+hit[0].length;
    const m=document.createElement('mark');m.textContent=t.slice(hit.index,i);frag.append(m);
  }
  frag.append(t.slice(i));
  return frag;
}
function _libSpan(className,content){
  const span=document.createElement('span');span.className=className;
  if(typeof content==='string')span.textContent=content;else span.append(content);
  return span;
}
const _LIB_CHEVRON='<svg class="lib-chev" viewBox="0 0 8 14" width="8" height="14" aria-hidden="true"><path d="m1.5 1.5 5 5.5-5 5.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>';
// The pit's layers as a small column in the ICSSG colours, surface at the top.
// Snow with no layer recorded stays blank; a pit with no layers has an outline.
function _libSnow(p){
  const layers=p.layers||[],hs=Math.max(Number(p.total_depth)||0,...layers.map(l=>l[0]),0);
  const box=_libSpan('lib-snow'+(layers.length&&hs?'':' none'),'');
  if(!layers.length||!hs)return box;
  const rects=layers.map(([top,bottom,code])=>`<rect y="${(hs-top)/hs*100}" height="${(top-bottom)/hs*100}" width="10" fill="${grainColor(code)}"/>`).join('');
  box.innerHTML=`<svg viewBox="0 0 10 100" preserveAspectRatio="none" aria-hidden="true">${rects}</svg>`;
  return box;
}
function _libRow(p,q){
  const row=document.createElement('button');row.type='button';row.className='lib-row';
  row.append(_libSnow(p));
  row.append(_libSpan('lib-title',_libMarked(p.site||p.pit_id||'Unnamed pit',q)));
  row.append(_libSpan('lib-date',_libMarked(p.date||'',q)));
  const sub=[p.location,p.surveyors||p.recorded_by].filter(Boolean).join(' · ');
  row.append(_libSpan('lib-sub',_libMarked(sub,q)));
  // Only problems get a label.
  const missing=Number(p.missing_attachments||0),pending=Number(p.pending_photos||0);
  const depth=Number(p.total_depth)||0,swe=p.swe==null?'':`${Math.round(p.swe)} mm SWE`;
  const snow=[depth?`${depth} cm`:'',swe].filter(Boolean).join(' · ');
  if(snow)row.append(_libSpan('lib-depth',snow));
  const flag=missing?`${missing} file${missing===1?'':'s'} missing`
    :pending?`${pending} photo${pending===1?'':'s'} to upload`:'';
  if(flag)row.append(_libSpan('lib-flag '+(missing?'missing':'pending'),flag));
  // What the search matched is named when neither the row nor its campaign's
  // heading already shows it.
  const unseen=_libWords(q).filter(w=>![p.site,sub,p.date,p.campaign].some(v=>_libHas(v,w)));
  const why=[['Pit ID',p.pit_id],['Recorded by',p.recorded_by]]
    .filter(([,value])=>unseen.some(w=>_libHas(value,w)));
  if(why.length){
    const box=_libSpan('lib-why','');
    why.forEach(([label,value])=>{
      const line=_libSpan('lib-why-line',label+' ');
      line.append(_libSpan('lib-why-value',_libMarked(value,q)));
      box.append(line);
    });
    row.append(box);
  }
  row.insertAdjacentHTML('beforeend',_LIB_CHEVRON);
  row.dataset.site=p.site_id;
  row.setAttribute('aria-label',[p.site||p.pit_id,p.location,p.date,snow,flag,
    ...why.map(([label,value])=>label+' '+value)].filter(Boolean).join(', '));
  row.addEventListener('click',()=>loadPit(p.site_id,p.pit_id));
  return row;
}
// The row of the pit the form holds is marked, so the way back to it shows.
function _libMarkOpen(){
  document.querySelectorAll('#lib-list .lib-row').forEach(row=>{
    const open=!!_loaded_site_id&&row.dataset.site===_loaded_site_id;
    row.classList.toggle('is-open',open);
    if(open)row.setAttribute('aria-current','true');else row.removeAttribute('aria-current');
  });
}
function _libGroup(list,name,q){
  const section=document.createElement('section');section.className='lib-section';
  const heading=document.createElement('h2');heading.className='lib-group';heading.append(_libMarked(name,q));
  const card=document.createElement('div');card.className='lib-card';
  section.append(heading,card);list.append(section);
  return card;
}
function _libRender(pits,append){
  const list=_workspaceEl('lib-list');if(!list)return;
  const q=_libQuery();
  if(!append){list.innerHTML='';_libLastGroup=null;}
  let card=append?list.querySelector('.lib-section:last-child .lib-card'):null;
  pits.forEach(p=>{
    const group=p.campaign||'No campaign';
    if(group!==_libLastGroup||!card){card=_libGroup(list,group,q);_libLastGroup=group;}
    card.append(_libRow(p,q));
  });
  _libMarkOpen();
  const status=_workspaceEl('lib-status');
  if(status){
    if(!_libTotal&&q)status.textContent=`No pits match “${q}”. Search looks in site, location, observers, date, campaign and Pit ID.`;
    else if(!_libTotal)status.textContent='';
    else status.textContent=q?`${_libTotal} ${_libTotal===1?'pit matches':'pits match'}`:`${_libTotal} pit${_libTotal===1?'':'s'}`;
    status.classList.toggle('empty',!_libTotal);
    const first=_workspaceEl('lib-first');if(first)first.hidden=!!_libTotal||!!q;
    const search=_workspaceEl('lib-search');if(search)search.hidden=!_libTotal&&!q;
  }
}
function loadPitList(opts={}){
  if(!ENABLE_EDIT)return Promise.resolve();
  const list=_workspaceEl('lib-list');if(!list)return Promise.resolve();
  const append=!!opts.append;
  if(append&&(!_libHasMore||_libLoading))return Promise.resolve();
  const seq=++_libSeq;
  _libLoading=true;list.setAttribute('aria-busy','true');
  const q=_libQuery();
  const qs=new URLSearchParams({offset:String(append?_libOffset:0)});
  if(q)qs.set('q',q);
  // While searching, only the results show.
  const workspace=_workspaceEl('workspace');if(workspace)workspace.classList.toggle('lib-searching',!!q);
  return apiFetch('/api/pits?'+qs.toString())
    .then(r=>{if(!r.ok)throw new Error('could not load pits ('+r.status+')');return r.json();})
    .then(r=>{
      if(seq!==_libSeq)return;            // a newer search has started
      const pits=r.pits||[];
      _libTotal=r.total||0;_libHasMore=!!r.has_more;
      _libOffset=(append?_libOffset:0)+pits.length;
      if(!append)_libStale=false;
      _libRender(pits,append);
    })
    .catch(err=>{if(seq===_libSeq)setst('Pits: '+err.message,'err');})
    .finally(()=>{
      if(seq!==_libSeq)return;
      _libLoading=false;list.setAttribute('aria-busy','false');
      // Observing again reports at once whether the end of the list is still
      // in view (a tall window), so the next page follows without a scroll.
      const end=_workspaceEl('lib-more');
      if(_libObserver&&end&&_libHasMore){_libObserver.unobserve(end);_libObserver.observe(end);}
    });
}
function focusPitSearch(){
  const q=_workspaceEl('lib-q');if(!q)return;
  q.focus();q.select();
}
function _libRows(){return [...document.querySelectorAll('#lib-list .lib-row')];}
function initPitList(){
  const q=_workspaceEl('lib-q'),list=_workspaceEl('lib-list');
  if(!q||!list)return;
  if(!ENABLE_EDIT){
    const search=_workspaceEl('lib-search');if(search)search.hidden=true;
    const status=_workspaceEl('lib-status');if(status)status.textContent='Archived pits can’t be reopened on this server.';
    list.setAttribute('aria-busy','false');
    return;
  }
  q.addEventListener('input',()=>{clearTimeout(_libTimer);_libTimer=setTimeout(()=>loadPitList(),180);});
  q.addEventListener('keydown',e=>{
    if(e.key==='ArrowDown'){const first=_libRows()[0];if(first){e.preventDefault();first.focus();}}
    else if(e.key==='Escape'&&q.value){e.preventDefault();q.value='';clearTimeout(_libTimer);loadPitList();}
    else if(e.key==='Enter'&&q.value.trim()){
      // Opens the first match, once the list matches what was typed.
      e.preventDefault();clearTimeout(_libTimer);
      loadPitList().then(()=>{const first=_libRows()[0];if(first)first.click();});
    }
  });
  list.addEventListener('keydown',e=>{
    if(e.key!=='ArrowDown'&&e.key!=='ArrowUp')return;
    const rows=_libRows(),i=rows.indexOf(document.activeElement);if(i<0)return;
    e.preventDefault();
    if(e.key==='ArrowDown'&&rows[i+1])rows[i+1].focus();
    else if(e.key==='ArrowUp')(rows[i-1]||q).focus();
  });
  // "/" or ⌘K (Ctrl+K) anywhere on Home puts the cursor in the search.
  document.addEventListener('keydown',e=>{
    if(!document.body.classList.contains('workspace-open'))return;
    const t=e.target,typing=t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
    if((e.key==='k'&&(e.metaKey||e.ctrlKey)&&!e.altKey&&!e.shiftKey)||(e.key==='/'&&!typing&&!e.metaKey&&!e.ctrlKey&&!e.altKey)){
      e.preventDefault();focusPitSearch();
    }
  });
  // The next page loads as the end of the list comes near.
  const end=_workspaceEl('lib-more');
  if(end&&typeof IntersectionObserver==='function'){
    _libObserver=new IntersectionObserver(entries=>{
      if(entries.some(en=>en.isIntersecting))loadPitList({append:true});
    },{root:_workspaceEl('workspace'),rootMargin:'600px 0px'});
    _libObserver.observe(end);
  }
  loadPitList();
}
