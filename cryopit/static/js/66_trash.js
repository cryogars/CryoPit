// RECENTLY DELETED
// Delete Pit, at the end of an archived pit's form, moves the pit to Recently
// Deleted: gone from the list and the archive, restorable for 30 days
// (trash.py). Home shows a row for it only when it holds something.
const TRASH_DAYS=__TRASH_DAYS__;   // trash.KEEP_DAYS
const _FLASH_KEY='cryopit-flash';

async function _trashPost(path){
  try{
    const r=await post(path,{});
    return await r.json();
  }catch(e){return{ok:false,msg:'No response. Is CryoPit still running?'};}
}

async function deleteThisPit(){
  const sid=_loaded_site_id;if(!sid)return;
  if(_archiveBusy||((typeof attachmentQueueIsBusy==='function')&&attachmentQueueIsBusy())){
    setst('Please wait for the current archive or photo upload to finish.','err');return;
  }
  const pid=_loaded_pit_id||'this pit';
  const queued=(typeof _pendingTotal==='function')?_pendingTotal():0;
  const lines=[`It moves to Recently Deleted with its photos and files, and can be restored there for ${TRASH_DAYS} days.`];
  if(queued)lines.push(`${queued} photograph${queued===1?'':'s'} waiting to upload ${queued===1?'is':'are'} discarded.`);
  if(!confirm(`Delete ${pid}?\n\n${lines.join('\n')}`))return;
  const r=await _trashPost(`/api/pit/${encodeURIComponent(sid)}/delete`);
  if(!r.ok){toast(r.msg||`${pid} was not deleted.`,'err');return;}
  // The form held the deleted pit: reload clean, on Home, and say so there.
  try{
    if(typeof discardAttachmentQueue==='function')await discardAttachmentQueue({rotateDraft:true});
    clearDraft();
    sessionStorage.setItem(_FLASH_KEY,`${r.pit_id} moved to Recently Deleted.`);
  }catch(e){}
  location.reload();
}
function showFlash(){
  try{
    const msg=sessionStorage.getItem(_FLASH_KEY);
    sessionStorage.removeItem(_FLASH_KEY);
    if(msg)toast(msg,'ok');
  }catch(e){}
}

// Home's row: shown only when something is in Recently Deleted.
function renderTrashEntry(n){
  const entry=document.getElementById('lib-trash');if(!entry)return;
  entry.hidden=!n;
  const count=document.getElementById('lib-trash-count');if(count)count.textContent=String(n||'');
}

function openTrash(){
  const ws=document.getElementById('workspace');if(!ws)return;
  ws.classList.add('in-trash');
  document.getElementById('trash-view').hidden=false;
  ws.scrollTop=0;
  loadTrash();
  const h=document.getElementById('trash-title');if(h)h.focus();
}
function closeTrash(){
  const ws=document.getElementById('workspace');if(!ws)return;
  ws.classList.remove('in-trash');
  document.getElementById('trash-view').hidden=true;
  loadWorkspaceSummary();
  const entry=document.querySelector('#lib-trash .lib-row');if(entry&&!entry.closest('[hidden]'))entry.focus();
}
function loadTrash(){
  return apiFetch('/api/deleted')
    .then(r=>{if(!r.ok)throw new Error('request failed ('+r.status+')');return r.json();})
    .then(d=>renderTrash(d.pits||[]))
    .catch(err=>toast('Recently Deleted: '+err.message,'err'));
}
function _daysLeft(n){return n<=1?'1 day':`${n} days`;}
function renderTrash(pits){
  const list=document.getElementById('trash-list'),status=document.getElementById('trash-status');
  list.innerHTML='';list.hidden=!pits.length;
  status.textContent=pits.length?'':'Nothing in Recently Deleted.';
  status.classList.toggle('empty',!pits.length);
  pits.forEach(p=>{
    const row=document.createElement('div');row.className='trash-row';
    const copy=document.createElement('div');copy.className='trash-copy';
    const title=document.createElement('strong');title.textContent=p.site||p.pit_id;
    const sub=document.createElement('span');
    sub.textContent=[p.location,p.date,p.pit_id].filter(Boolean).join(' · ');
    copy.append(title,sub);
    const left=document.createElement('span');left.className='trash-left';
    left.textContent=_daysLeft(p.days_left);
    left.title=`Deleted for good in ${_daysLeft(p.days_left)}`;
    const restore=document.createElement('button');restore.type='button';restore.className='trash-restore';
    restore.textContent='Restore';restore.setAttribute('aria-label',`Restore ${p.pit_id}`);
    restore.onclick=()=>restoreTrashed(p,restore);
    const del=document.createElement('button');del.type='button';del.className='trash-delete';
    del.textContent='Delete';del.setAttribute('aria-label',`Delete ${p.pit_id} now`);
    del.onclick=()=>deleteTrashedNow(p,del);
    row.append(copy,left,restore,del);
    list.append(row);
  });
}
async function restoreTrashed(p,btn){
  btn.disabled=true;
  const r=await _trashPost(`/api/deleted/${encodeURIComponent(p.site_id)}/restore`);
  btn.disabled=false;
  if(!r.ok){toast(r.msg||`${p.pit_id} was not restored.`,'err');return;}
  toast(`${p.pit_id} is back in Pits.`,'ok');
  pitsChanged();
  loadTrash();
}
async function deleteTrashedNow(p,btn){
  if(!confirm(`Delete ${p.pit_id} now?\n\nIts data, photos and files are removed for good. This cannot be undone.`))return;
  btn.disabled=true;
  const r=await _trashPost(`/api/deleted/${encodeURIComponent(p.site_id)}/delete`);
  btn.disabled=false;
  if(!r.ok){toast(r.msg||`${p.pit_id} was not deleted.`,'err');return;}
  loadTrash();
}
