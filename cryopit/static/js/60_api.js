function validate(){
  const p=collect();const e=[];
  // Whitespace alone is blank: the server refuses it, so the form must too.
  const blank=v=>!String(v??'').trim();
  if(blank(p.meta.location))e.push('Location');
  if(blank(p.meta.site))e.push('Site');
  if(blank(p.meta.pit_id))e.push('Pit ID');
  if(blank(p.meta.recorded_by))e.push('Recorded by');
  if(blank(p.meta.surveyors))e.push('Field observers');
  // A date typed but no date is named by siteChecks(), with the rest of §1,
  // unless it is still being typed; then it is named here.
  if(blank(p.meta.date)&&!siteChecks().hard.some(x=>x.startsWith('Date (')))
    e.push(gv('date').trim()?'Date (YYYYMMDD)':'Date');
  // HHMM times block save when malformed instead of just tinting red
  // The blocker list IS global — it appears as one toast covering the whole
  // form — so unlike the in-section warnings these name their section.
  TIME_FIELDS.forEach(([id,lbl,sec])=>{
    const v=gv(id);
    if(v&&!goodTime(v))e.push(`${lbl} (${sec}, HHMM)`);
  });
  _physicalBounds().forEach(x=>e.push(x));
  // Calibration data must name its device — the DB never guesses one.
  ssaCalibrationErrors(true).forEach(x=>e.push(x));
  return{p,e};
}

// Would Archive go through as the form is now?
function canArchive(){return !validate().e.length;}

// Transient messages are TOASTS (bottom-right, self-dismissing: 6 s for
// info/success, 12 s for errors and Undo, hover pauses, × closes). Whether the
// pit is archived is said by the Archive button: refreshArchiveState().
function setst(msg,cls,opts){toast(msg,cls,opts);}
function toast(msg,kind,opts={}){
  let wrap=document.getElementById('toasts');
  if(!wrap){
    wrap=document.createElement('div');wrap.id='toasts';
    // Toasts carry EVERY transient result: "archived", "Not archived: …",
    // upload failures. Without a live region a screen-reader user got no
    // feedback at all from Archive.
    wrap.setAttribute('role','status');
    wrap.setAttribute('aria-live','polite');
    wrap.setAttribute('aria-atomic','false');
    document.body.appendChild(wrap);
  }
  // errors interrupt; successes wait for a pause
  wrap.setAttribute('aria-live',kind==='err'?'assertive':'polite');
  let t=opts.id?wrap.querySelector('[data-tid="'+opts.id+'"]'):null;
  if(!t){t=document.createElement('div');if(opts.id)t.dataset.tid=opts.id;wrap.appendChild(t);}
  t.className='toast '+(kind==='ok'?'ok':kind==='err'?'err':'info');
  t.textContent=msg;
  t.classList.remove('bye');
  if(opts.act){
    const b=document.createElement('button');b.type='button';b.className='toast-act';b.textContent=opts.act;
    b.onclick=()=>{clearTimeout(t._tm);t.remove();opts.run();};
    t.append(b);
  }
  const x=document.createElement('button');x.type='button';x.className='toast-x';x.setAttribute('aria-label','Close');
  x.onclick=()=>{clearTimeout(t._tm);t.remove();};
  t.appendChild(x);
  // opts.stay: work in progress, there until its outcome takes its place
  const ms=kind==='err'||opts.act?12000:6000;
  const arm=()=>{if(!opts.stay)t._tm=setTimeout(()=>{t.classList.add('bye');t._tm=setTimeout(()=>t.remove(),350);},ms);};
  clearTimeout(t._tm);arm();
  t.onmouseenter=()=>clearTimeout(t._tm);
  t.onmouseleave=arm;
}

// Undo belongs to the pit it was offered in. Pressed after another was opened, it
// put a row removed from the first into the second's table.
function forgetUndo(){document.querySelectorAll('#toasts .toast-act').forEach(b=>b.parentNode.remove());}

// Per-endpoint timeouts. A flat 15 s covered every call, but the two heavy
// endpoints do real work: /api/archive writes the DB, builds seven CSVs AND
// renders the matplotlib figure (whose first call also pays the import cost),
// and /api/profile renders.
// On a cold, cheap field laptop with a 60-layer pit those can exceed 15 s — and
// the abort fired CLIENT-side, so the request kept running on the server. The
// pit archived fine; the user was told "no response — is the app running?" and
// would reasonably archive again.
const TIMEOUTS={'/api/archive':120000,'/api/profile':60000};
function post(path,payload,timeoutMs){
  const ms=timeoutMs||TIMEOUTS[path]||15000;
  const ctrl=new AbortController();
  const tid=setTimeout(()=>ctrl.abort(),ms);
  return apiFetch(path,{
    method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(payload),signal:ctrl.signal
  }).finally(()=>clearTimeout(tid));
}
function fetchErr(err,opts={}){
  if(err.offline)return err.message+(opts.write?'. Nothing typed is lost.':'.');
  if(err.name!=='AbortError')return 'That did not work: '+err.message;
  // An abort means WE stopped waiting, not that the server stopped working. A
  // pit that was archived all the same is known when it is sent again.
  return 'CryoPit did not answer in time.'+(opts.write?' Nothing typed is lost: try again.':'');
}

// Draft autosave: the form state survives refreshes/crashes ----------
// Half a second after the first key, not the last: somebody may type on and on.
// At once when the tab is closed or the phone put away.
let _draftT=0, _draftFailing=false;
function scheduleDraft(){if(!_restoring&&!_draftT)_draftT=setTimeout(writeDraft,500);}
function draftNow(){if(_draftT)writeDraft();}
// A failed save (storage full, or blocked by the browser's privacy settings)
// used to be swallowed: the crew believed a refresh was safe when nothing was
// being kept. Say so once when saving starts failing, and once when it works
// again; one toast id so the two replace each other.
// The form as the draft keeps it: collect(), and what is still being typed, as
// it is: a date, a zone without its letter, a list with something else in it.
// The files never get it, and a reload or New pit does not lose it unasked.
function draftOf(){
  const d=collect();
  if(!d.meta.date)d.meta.date=gv('date').trim();
  if(!d.meta.utm_zone_number)d.meta.utm_zone_number=gv('utmz').trim()||null;
  [['ssa-spec','spectralon'],['ssa-calv','calib_values']].forEach(([id,key])=>{
    if(numList(gv(id)).odd.length)d.ssa_calibration[key]=[gv(id)];
  });
  return d;
}
function writeDraft(){
  clearTimeout(_draftT);_draftT=0;
  refreshNewPitButtons();
  refreshArchiveState();
  // An archived pit with nothing changed is no draft: a reload has nothing to
  // restore, and said "draft restored" of a pit safely archived.
  // Nor is a blank form, whose draft would replace another tab's.
  if(!hasUnarchivedWork()){clearDraft();return;}
  try{
    const text=JSON.stringify({...draftOf(),layers_at:layersAt(),new_site_id:_newSiteId});
    localStorage.setItem('cp-draft',text);_myDraft=text;
    if(_draftFailing){
      _draftFailing=false;
      toast('Draft saving works again.','ok',{id:'draft-store'});
    }
  }catch(e){
    if(_draftFailing)return;
    _draftFailing=true;
    toast("This browser can't save a draft (storage full or blocked). "+
      'A refresh would lose your entries: archive soon.','err',{id:'draft-store'});
  }
}
// Every edit anywhere in the form refreshes state and autosaves the draft.
// Autosave used to depend on each field's own inline oninput="tick()", and 21
// fields had none (all comment boxes, slope, elevation, GPS, campaign, the SSA
// calibration fields, ...): text typed there after the last other edit was
// lost on a refresh or crash. One delegated listener covers every current
// and future field. tick() is idempotent, so fields that also call it inline
// are unaffected.
function initFormAutosave(){
  const onEdit=e=>{
    const t=e.target;
    if(t&&typeof t.closest==='function'&&t.closest('.sec'))tick();
  };
  document.addEventListener('input',onEdit,true);
  document.addEventListener('change',onEdit,true);
  document.addEventListener('visibilitychange',draftNow);
  window.addEventListener('pagehide',draftNow);   // all that a tab behind another one is told
  // A part-typed time (e.g. "83") is not flagged while its field has focus, nor
  // an emptied campaign filled in; leaving the field does it.
  document.addEventListener('focusout',e=>{
    const id=e.target&&e.target.id;
    if(id==='campaign')setTimeout(tick,0);
    if(TIME_FIELDS.some(f=>f[0]===id)||['utmz','ssa-spec','ssa-calv'].includes(id)||e.target?.validity?.badInput)setTimeout(()=>{
      if(typeof densityWarnings==='function')densityWarnings();},0);
  },true);
}
// One draft is kept for the whole browser. A tab clears only the one it saved
// or restored: looking up an old pit in a second tab used to remove the draft
// of the pit being typed in the first.
let _myDraft=null;
function clearDraft(){
  clearTimeout(_draftT);_draftT=0;   // cancel any pending write so it can't resurrect the draft
  try{if(_myDraft!==null&&localStorage.getItem('cp-draft')===_myDraft)localStorage.removeItem('cp-draft');}catch(e){}
  _myDraft=null;
}
// Two tabs typed in: the last one's draft replaces the other's, which is told.
function initDraftWatch(){
  window.addEventListener('storage',e=>{
    if(e.key!=='cp-draft'||!e.newValue||e.newValue===_myDraft||!hasUnarchivedWork(false))return;
    toast('CryoPit is open in another tab too. Only the pit typed in last is kept if the browser closes.','err',{id:'two-tabs',stay:true});
  });
}
// A draft is worth restoring when ANY field differs from a blank form. This
// used to be a hand-kept list (Pit ID, Recorded by, temperature, stratigraphy),
// so a draft holding only density, LWC, SSA, weather, ground, instruments or
// comments was skipped, and the startup autosave then overwrote it with the
// empty form. Comparing against the live blank form instead covers every
// section, including ones added later, and treats configured defaults
// (campaign, density method, GPS unit) as not-user-data automatically.
function _isBlankDraftValue(v){
  return v===null||v===undefined||v===''||v===false||(Array.isArray(v)&&v.length===0);
}
function _draftDiffersFromBlank(draft,blank){
  if(draft!==null&&typeof draft==='object'){
    const keys=Array.isArray(draft)?draft.map((_,i)=>i):Object.keys(draft);
    return keys.some(k=>_draftDiffersFromBlank(draft[k],
      (blank!==null&&typeof blank==='object')?blank[k]:undefined));
  }
  if(_isBlankDraftValue(draft))return false;
  return draft!==blank;
}
// The form as it starts, before a draft is restored: what formDirty() and
// restoreDraft() compare against.
let _blankForm=null;
// A browser puts back what the boxes held when the page was left: after Back, or
// with yesterday's tabs. That is another pit's numbers, over the draft's. So the
// page starts with empty boxes and asks the browser to remember none of them. In
// Safari the asking would empty them on the way Back.
function startWithEmptyBoxes(){
  const page=document.body,boxes=()=>page.querySelectorAll('input,select,textarea');
  for(const e of boxes()){
    if(e.options)for(const o of e.options)o.selected=o.defaultSelected;
    else if(/checkbox|radio/.test(e.type))e.checked=e.defaultChecked;
    else e.value=e.defaultValue;
  }
  if('GestureEvent' in window)return;
  const asked=new WeakSet(),ask=()=>{for(const e of boxes())if(!e.hasAttribute('autocomplete')){e.setAttribute('autocomplete','off');asked.add(e);}};
  ask();new MutationObserver(ask).observe(page,{childList:true,subtree:true});
  // Chrome does it only as the page opens. In a box used after that it may suggest
  // what was typed there for the last pit: the same names, all week.
  const allow=e=>{if(asked.has(e.target))e.target.setAttribute('autocomplete','on');};
  if(window.chrome)window.addEventListener('load',()=>setTimeout(()=>page.addEventListener('focusin',allow),500));
}
const _FRESH_KEY='cryopit-fresh';   // set by clearForm(): this load starts blank
function restoreDraft(){
  try{
    _blankForm=collect();
    const fresh=sessionStorage.getItem(_FRESH_KEY)==='1';sessionStorage.removeItem(_FRESH_KEY);
    const d=localStorage.getItem('cp-draft');
    if(!d||fresh)return;
    const p=JSON.parse(d);
    if(!p||!p.meta)return;
    // A campaign the form filled in by itself is not user data either: a
    // blank draft saved on 30 September says WY2026 while the next morning's
    // blank form says WY2027, and that alone must not announce a restore.
    const blank=JSON.parse(JSON.stringify(_blankForm));
    if(isAutoCampaign(p.meta))blank.meta.campaign=p.meta.campaign;
    if(!_draftDiffersFromBlank(p,blank))return;
    populate(p);rememberLayers(p.layers_at||[]);_myDraft=d;
    if(p.site_id){setRecordMode(p.site_id,p.meta.pit_id,false);_loaded_revision_id=p.base_revision_id||null;}
    else _newSiteId=p.new_site_id||null;
    refreshArchiveState();
    if(typeof refreshWorkspaceCurrent==='function')refreshWorkspaceCurrent();
    setst('Draft restored. Not archived yet.');
  }catch(e){}
}
let _archiveBusy=false;
function setRecordMode(siteId,pitId,pending=false,refreshAttachments=true){
  _loaded_site_id=siteId||null;
  _loaded_pit_id=pitId||null;
  if(_loaded_site_id)_newSiteId=null;
  else _loaded_revision_id=null;
  const banner=document.getElementById('record-mode');
  const title=document.getElementById('record-mode-title');
  const detail=document.getElementById('record-mode-detail');
  const act=document.getElementById('archive-do');
  if(_loaded_site_id){
    // The banner is for a problem. An ordinary reopened pit says so in the top
    // bar already: its name, and whether it is archived.
    if(banner)banner.hidden=!pending;
    if(title)title.textContent='Archive needs recovery';
    if(detail)detail.textContent=(pitId||'')+' · retry Archive to recover';
    if(act){
      if(pending)act.textContent='Retry Archive';
      else act.innerHTML='Archive<span class="tb-save-more"> Changes</span>';   // phones show "Archive"
    }
  }else{
    if(banner)banner.hidden=true;
    if(act)act.textContent='Archive';
  }
  // Delete Pit: for an archived pit, not one whose archive needs recovery
  const del=document.getElementById('pit-delete');
  if(del)del.hidden=!_loaded_site_id||pending||!ENABLE_EDIT;
  if(refreshAttachments&&typeof refreshAttachUI==='function')refreshAttachUI();
  if(typeof refreshWorkspaceCurrent==='function')refreshWorkspaceCurrent();
  refreshNewPitButtons();
}
// What would be lost by leaving this form: an unarchived pit, or what changed
// in an archived one since it was opened or last archived.
let _archivedForm=null;   // the open archived pit's form, as archived
function _formText(){
  const d={...draftOf()};delete d.site_id;delete d.base_revision_id;
  return JSON.stringify(d);
}
function hasUnarchivedWork(photos=true){
  if(photos&&(typeof _pendingTotal==='function')&&_pendingTotal()>0)return true;
  return _loaded_site_id?_formText()!==_archivedForm:formDirty();
}
// How the open pit stands, on the Archive button: 'ready', a press archives it
// (blue); 'done', it is archived (pressing writes its files again); 'wait',
// not yet, because it is blank or something needed is missing: a press says
// what. An archive that needs recovery is work until it is recovered.
function refreshArchiveState(){
  const banner=document.getElementById('record-mode'),btn=document.getElementById('archive-btn');
  const recover=!!_loaded_site_id&&!!banner&&!banner.hidden,work=recover||hasUnarchivedWork();
  if(btn)btn.dataset.state=work?canArchive()?'ready':'wait':_loaded_site_id?'done':'wait';
  // The same in words, for a screen reader; said once, not at every edit.
  const say=recover?'archive needs recovery':!_loaded_site_id?'not archived':work?'changes not archived':'archived';
  const el=document.getElementById('tb-st');
  if(el&&el.textContent!==say)el.textContent=say;
}
// New pit, in the top bar and the phone's drawer: there once there is a pit to leave.
function refreshNewPitButtons(){
  const off=!_loaded_site_id&&!formDirty();
  ['tb-new','idx-new'].forEach(id=>{const el=document.getElementById(id);if(el)el.hidden=off;});
}
// A question in the page's own box: 'archive' (its blue button), 'discard'
// (its red one), 'other' (a plain one), or '' to stay (Cancel, Esc). A button
// without words is left out.
function ask({title,text='',main='',lose='',other='',stay='Cancel'}){
  const box=document.getElementById('ask-new');
  if(box.open)return Promise.resolve('');
  const put=(id,t)=>{const el=document.getElementById(id);el.textContent=t;el.hidden=!t;};
  put('ask-new-title',title);put('ask-new-text',text);put('ask-new-archive',main);put('ask-new-discard',lose);
  put('ask-new-other',other);put('ask-new-cancel',stay);
  box.classList.toggle('ask-two',[main,lose,other,stay].filter(Boolean).length<3);
  return new Promise(resolve=>{
    box.returnValue='';
    box.addEventListener('close',()=>resolve(box.returnValue==='cancel'?'':box.returnValue),{once:true});
    box.showModal();
    // Enter never loses anything: only a blue button takes it.
    if(!main)document.getElementById('ask-new-cancel')?.focus();
  });
}
async function askFirst(question){return !!await ask(question);}
// A date after today is a slip of the finger, or a wrong clock: asked every
// time, and never refused. True to go on.
async function confirmDate(){
  const iso=dateISO(),day=d=>`${_shortDate(d)} ${d.slice(0,4)}`;
  if(!dateAhead(iso))return true;
  const say=await ask({title:'Is the date right?',text:`${day(iso)} is after today, ${day(todayISO())}.`,
    main:'Change date',other:'Use this date',stay:''});
  if(say==='archive'){
    if(typeof openRecord==='function')openRecord({focus:false});
    goToField('s1','date');document.getElementById('date').select();
  }
  return say==='other';
}
const _photosToo=queued=>queued?` ${queued} photo${queued===1?'':'s'} waiting to upload ${queued===1?'goes':'go'} too.`:'';
// Leaving a pit whose work is not archived, for a new pit or for another one
// (`to`, its Pit ID).
function askLeave(queued,to=''){
  const then=to?`opening ${to}`:'starting a new pit',lose=_loaded_site_id?'Discard changes':'Discard this pit';
  const gone=(_loaded_site_id?'If you discard them, the pit stays as it was last archived.'
    :'If you discard it, everything entered here is cleared.')+_photosToo(queued);
  // Archive is offered only when it would go through.
  if(!canArchive())return ask({title:_loaded_site_id?`The changes to ${_loaded_pit_id} cannot be archived yet`:'This pit cannot be archived yet',
    text:gone,lose,stay:'Keep editing'});
  const main=to?'Archive, then open it':'Archive, then new pit';
  return ask(_loaded_site_id?{title:`${_loaded_pit_id} has changes that are not archived`,text:`Archive them before ${then}? ${gone}`,main,lose}
    :{title:'This pit is not archived',text:`Archive it before ${to?then:'starting a new one'}? ${gone}`,main,lose});
}
// True, said, while an archive or a photo upload runs: the form stays until it ends.
function stillWorking(){
  if(!_archiveBusy&&!((typeof attachmentQueueIsBusy==='function')&&attachmentQueueIsBusy()))return false;
  setst('Please wait for the current archive or photo upload to finish.','err');return true;
}
// Clears the form, its draft and its queued photographs. Reloading is what
// makes the form clean; it opens on Home, or on the new form when `toForm`.
async function clearForm(toForm,note=''){
  try{
    if(typeof discardAttachmentQueue==='function')await discardAttachmentQueue({rotateDraft:true});
    clearDraft();   // discarded is discarded: not written again on the way out
    document.removeEventListener('visibilitychange',draftNow);window.removeEventListener('pagehide',draftNow);
    if(toForm&&typeof openFormAfterReload==='function')openFormAfterReload();
    try{sessionStorage.setItem(_FRESH_KEY,'1');if(note)sessionStorage.setItem(_FLASH_KEY,note);}catch(e){}
    location.reload();
  }catch(e){setst('Could not clear the local photo queue: '+e.message,'err');}
}
// Home's Discard, beside Continue: the unarchived pit, or an archived one's changes.
async function discardCurrent(){
  if(stillWorking())return;
  const queued=(typeof _pendingTotal==='function')?_pendingTotal():0;
  const name=document.getElementById('workspace-current-pit').textContent;
  if(await askFirst(_loaded_site_id
    ?{title:`Discard the changes to ${name}?`,text:`The pit stays as it was last archived.${_photosToo(queued)}`,lose:'Discard changes'}
    :{title:name==='New pit'?'Discard this pit?':`Discard ${name}?`,text:`Everything entered is cleared.${_photosToo(queued)}`,lose:'Discard'}))
    await clearForm(false);
}
// Archives the open pit so it can be left. False when it was blocked or
// refused, or photographs still wait: the pit stays open, and says why.
async function archiveToLeave(){
  await doArchive({leaving:true});
  if(_loaded_site_id&&!hasUnarchivedWork())return true;
  if(typeof openRecord==='function')openRecord({focus:false});
  return false;
}
async function newPit(){
  if(stillWorking())return;
  const queued=(typeof _pendingTotal==='function')?_pendingTotal():0;
  const work=hasUnarchivedWork();
  // Nothing to lose: the form is already blank, so just open it.
  if(!work&&!_loaded_site_id&&typeof startBlankForm==='function'){startBlankForm();return;}
  // Asked only when something would be lost. An archived pit with nothing
  // changed is simply left.
  let archived='';
  if(work){
    const choice=await askLeave(queued);
    if(choice==='archive'){
      if(!await archiveToLeave())return;
      archived=_loaded_pit_id;
    }else if(choice!=='discard')return;
  }
  await clearForm(true,archived?`${archived} archived. This is a new pit.`:'');
}

// Archive: create a new record or update the immutable site_id currently
// loaded in edit mode. There is no overwrite prompt and no templating path.
async function doArchive({leaving=false}={}){
  if(_archiveBusy)return;
  const first=!_loaded_site_id;let done;
  _archiveBusy=true;   // from the click on: a second one, while photographs are prepared, does nothing
  _openSeq++;          // and a pit still loading does not replace the one being archived
  try{
    try{
      if(typeof awaitAttachmentQueueReady==='function')await awaitAttachmentQueueReady();
    }catch(e){setst('Not archived: the photographs could not be kept safely ('+e.message+').','err');return;}
    const{p,e}=validate();
    if(e.length){openRecord({focus:false});showNeeds();return;}
    if(!await confirmDate())return;
    if(typeof confirmUnmeasured==='function'&&!await confirmUnmeasured())return;
    if(typeof attachmentUploadManifest==='function')p.attachment_manifest=attachmentUploadManifest();
    p.photo_moves={since:_loaded_revision_id,layers:layerMoves()};
    if(first){   // in the draft too, before it is sent: the page may be gone when the answer comes
      p.new_site_id=_newSiteId||(_newSiteId=_attachmentUuid());
      writeDraft();
    }
    done=await _archive(p,undefined,first&&!leaving);
  }finally{_archiveBusy=false;}
  if(done)await askNext(done);
}
// A pit archived for the first time may be finished, or not: asked once, for
// from then on the form changes the archived pit. Later archives, and one on
// the way to another pit, only say so.
async function askNext({lines,folder}){
  const text=[...lines.slice(1).filter(l=>!l.startsWith('Export: ')),shortPath(folder)].filter(Boolean).join('\n'),title=`${_loaded_pit_id} is archived`;
  // Where archived pits cannot be reopened, leaving this one is final.
  const next=await ask(ENABLE_EDIT?{title,text,main:'Done',other:'New pit',stay:'Keep editing'}
    :{title,text:text+'\nOnce you leave it, it cannot be opened again here.',main:'New pit',stay:'Keep editing'});
  if(next==='other'||(next&&!ENABLE_EDIT))await newPit();
  else if(next&&typeof showArchivedPit==='function')showArchivedPit();
}
// The server left the unmeasured rows out; take them off the form too, so it
// shows what was archived. A row typed into meanwhile is measured now, and stays.
function _dropUnmeasuredRows(rows){
  rows.forEach(({id,tr})=>{if(tr.isConnected&&rowState(id,tr)==='unmeasured')tr.remove();});
  if(rows.length){['t','d','l','sa'].forEach(k=>cnt(k));tick();}
}
// sent: the form p was taken from. asking: an archive that went through whole
// returns what it did, for askNext() to say, instead of saying it here.
function _archive(p,sent=_formText(),asking=false){
  const unmeasured=(typeof rowsWhere==='function')
    ?['tb','db','lb','ssab'].flatMap(id=>rowsWhere(id,'unmeasured').map(tr=>({id,tr}))):[];
  const again=!!_loaded_site_id&&!hasUnarchivedWork();   // "Archived" pressed: its files are written anew
  _archiveBusy=true;
  const btn=document.getElementById('archive-btn');if(btn)btn.disabled=true;
  // One toast for the whole archive: "Archiving…" turns into the outcome.
  setst(_loaded_site_id?'Archiving changes…':'Archiving…','',{id:'archive',stay:true});
  return post('/api/archive',p)
    .then(async response=>{
      const r=await response.json().catch(()=>({ok:false,msg:`error ${response.status}`}));
      if(r.exists){
        setst('Not archived: that Pit ID already exists. Open it from Home to edit it.','err',{id:'archive'});
        return;
      }
      // Archived elsewhere since this form opened it, or by this form when the
      // answer got lost: replace that version only when asked to.
      if(r.changed){
        if(!await askFirst({title:p.site_id?'Replace the newer version?':'Replace the archived version?',lose:'Replace it',
          text:r.msg+' Cancel archives nothing; your edits stay here.'})){
          setst('Not archived: '+r.msg+' Your edits are still here.','err',{id:'archive'});
          return;
        }
        return _archive({...p,site_id:r.site_id,base_revision_id:r.revision_id},sent,asking);
      }
      if(!r.ok){
        if(r.pending&&r.site_id){
          setRecordMode(r.site_id,r.pit_id||p.meta.pit_id,true);
          if(r.revision_id)_loaded_revision_id=r.revision_id;
          if(typeof bindAttachmentQueueToSite==='function')await bindAttachmentQueueToSite(r.site_id);
          await layersArchived();
          scheduleDraft();
          if(typeof pitsChanged==='function')pitsChanged();
          refreshArchiveState();
          setst('Archive interrupted: '+r.msg+' Retry Archive, or recover it under Needs attention on Home.','err',{id:'archive'});
        }else setst('Not archived: '+r.msg,'err',{id:'archive'});
        return;
      }
      setRecordMode(r.site_id,r.pit_id,false);
      _loaded_revision_id=r.revision_id||null;
      // anything typed while it was archiving is still to be archived
      const unchanged=_formText()===sent;
      _dropUnmeasuredRows(unmeasured);
      _archivedForm=unchanged?_formText():sent;
      if(typeof bindAttachmentQueueToSite==='function')await bindAttachmentQueueToSite(r.site_id);
      await layersArchived();
      clearDraft();
      if(typeof pitsChanged==='function')pitsChanged();
      refreshArchiveState();   // archived, unless typed into meanwhile
      const lines=[again?'Archived again':p.site_id?'Changes archived':'Pit archived'];
      if(r.recovered)lines[0]+=' (recovered interrupted operation)';
      if(r.folder)lines.push('Export: '+shortPath(r.folder));
      if(r.csv_count!=null){
        const figs=[r.has_png&&'PNG',r.has_pdf&&'PDF'].filter(Boolean).join(' + ');
        lines.push('CSVs: '+r.csv_count+(figs?' · profile figure: '+figs:''));
      }
      const registered=(r.photo_uploads&&r.photo_uploads.pending)||0;
      const localManifest=(p.attachment_manifest||[]).length;
      const unavailable=Math.max(0,registered-localManifest);
      if(unavailable)lines.push(`Photos: ${unavailable} in another browser`);
      const a=await flushPendingAttachments();
      const dup=(a.duplicates||[]).length;
      if(a.done||dup||a.gone||a.failed||a.queued){
        const bits=[a.done+' attached'];
        if(dup)bits.push(dup+' skipped (duplicate)');
        if(a.gone)bits.push(a.gone+' had been removed');
        if(a.failed)bits.push(a.failed+' failed, kept here');
        if(a.queued)bits.push(a.queued+(a.throttled?' waiting for automatic retry':' still queued'));
        lines.push('Photos: '+bits.join('; '));
      }
      if(asking&&!a.failed&&!a.queued&&!hasUnarchivedWork()){
        document.querySelector('#toasts [data-tid="archive"]')?.remove();
        return {lines,folder:r.folder};
      }
      toast(lines.join('\n'),a.failed?'err':'ok',{id:'archive'});
    })
    .catch(err=>{
      setst(fetchErr(err,{write:true}),'err',{id:'archive'});
      if(typeof pitsChanged==='function')pitsChanged();
    })
    .finally(()=>{_archiveBusy=false;if(btn)btn.disabled=false;});
}

function shortPath(pth){
  if(!pth)return'';
  const parts=pth.split(/[\\/]/).filter(Boolean);
  return parts.length<=2?pth:'…/'+parts.slice(-2).join('/');
}

// Reopening and recovering archived pits ------------------------------
function recoverPit(siteId,pitId,button){
  if(button)button.disabled=true;
  return apiFetch('/api/recover/'+encodeURIComponent(siteId),{method:'POST'})
    .then(r=>r.json()).then(r=>{
      if(!r.ok){setst('Recovery failed: '+r.msg,'err');return r;}
      setst(`Recovered ${pitId}.`,'ok');
      if(typeof pitsChanged==='function')pitsChanged();
      return r;
    }).catch(err=>{setst(fetchErr(err,{write:true}),'err');return{ok:false};})
    .finally(()=>{if(button)button.disabled=false;});
}
// Does the form hold anything a new pit would throw away? Any field that
// differs from the blank form, as for drafts. It used to be a hand-kept list
// (Pit ID, Recorded by, temperature and stratigraphy rows), so a form holding
// only a site, density or weather counted as empty: "Start new" opened it
// unchanged, and Home offered no Continue.
function formDirty(){
  if((typeof _pendingTotal==='function')&&_pendingTotal()>0)return true;
  if(_blankForm)return _draftDiffersFromBlank(draftOf(),_blankForm);
  const pid=document.getElementById('pitid').textContent.trim();   // before startup finishes
  return !!(pid||gv('recby').trim()||
    document.getElementById('tb').children.length>0||
    document.getElementById('sb').children.length>0);
}
let _openSeq=0;   // the last pit asked for: an earlier one still loading is dropped
async function loadPit(siteId,pitId){
  if(stillWorking())return;
  const queued=(typeof _pendingTotal==='function')?_pendingTotal():0;
  const switching=_loaded_site_id!==siteId;
  // The pit that is open already, with changes: they are what is wanted, not
  // the version archived before them. Reading that again took them away unasked.
  if(!switching&&hasUnarchivedWork()){openRecord();return;}
  if(switching&&queued&&_loaded_site_id&&typeof attachmentOutboxIsAvailable==='function'&&!attachmentOutboxIsAvailable()){
    setst('Cannot switch pits while photographs are queued only in memory. Archive them or remove them first.','err');
    return;
  }
  // Asked only when something would be lost, as for New pit. An archived
  // pit's queued photographs are not: they stay with it for when it is next
  // opened, so they are not counted.
  if(switching&&hasUnarchivedWork(!_loaded_site_id)){
    const choice=await askLeave(_loaded_site_id?0:queued,pitId);
    if(choice==='archive'){
      if(!await archiveToLeave())return;
    }else if(choice!=='discard')return;
    else if(queued&&!_loaded_site_id&&typeof discardAttachmentQueue==='function'){
      try{await discardAttachmentQueue({rotateDraft:true});}
      catch(e){setst('Could not clear the current local photo queue: '+e.message,'err');return;}
    }
  }
  const seq=++_openSeq;
  return apiFetch('/api/load/'+encodeURIComponent(siteId))
    .then(r=>r.json()).then(async r=>{
      if(seq!==_openSeq)return;
      if(!r.ok){setst('Not opened: '+r.msg,'err');return;}
      // The last pit's photographs stay out of this one's §9: their counts go
      // now, their queue is swapped below, and refreshAttachUI() locks §9's
      // photo rows on this pit's own.
      const another=r.site_id!==_loaded_site_id;
      if(another&&typeof forgetAttachInfo==='function')forgetAttachInfo();
      _openingPit=another;
      try{
        populate(r.pit);rememberLayers();
        setRecordMode(r.site_id,r.pit_id,false,false);
        _loaded_revision_id=r.revision_id||null;
        if(typeof switchAttachmentQueueContext==='function')await switchAttachmentQueueContext(r.site_id);
      }finally{if(seq===_openSeq)_openingPit=false;}
      if(seq!==_openSeq)return;
      if(typeof refreshAttachUI==='function')refreshAttachUI();
      _archivedForm=_formText();
      scheduleDraft();
      if(typeof openRecord==='function')openRecord({focus:false});
      if(typeof refreshWorkspaceCurrent==='function')refreshWorkspaceCurrent();
      refreshArchiveState();
    }).catch(err=>setst(fetchErr(err),'err'));
}
