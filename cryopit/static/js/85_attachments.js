// -------------------------------------------------------------------------
// Attachments (§9): pit sheet (always) + pit-wall / stratigraphy photos
// (enabled only when their checklist rows are Y). Uploads require the pit to
// be archived first and never block archiving. Selected image bytes are kept
// at their original resolution; HEIC conversion, when available, happens on
// the server without resizing.
// -------------------------------------------------------------------------
// (a former _pitwallIdx() helper lived here; it was unused AND wrong — it
// returned the INST array index, not the Y/N-row index the DOM ids use.
// _checklistYes() below does the counting correctly.)
function attachmentsEnabled(){
  return _loaded_site_id!==null;
}
function _checklistYes(name){
  let di=0,found=null;
  INST.forEach(it=>{if(it.g)return;const i=di++;if(it.n===name)found=i;});
  return found!==null&&document.getElementById('yy'+found)?.classList.contains('on');
}
// Written in from _ATTACH_LIMITS at page assembly, not typed here. This used
// to be a hand-kept copy of the server's caps; the /api/attachments response
// still overwrites it, but the initial render (before that call returns) now
// shows the real numbers instead of a stale guess.
let _attachInfo={counts:{},limits:__LIM_JSON__,total:__LIM_TOTAL__,stratPerLayer:__LIM_STRAT__,maxBytes:__LIM_BYTES__};
// In-memory view of the durable IndexedDB outbox. Every entry is an object
// carrying queue_id, File, category metadata and a queue status. The actual
// recovery copy lives in IndexedDB until the server confirms storage.
let _pendingAttach={sheet:[],pitwall:[],stratigraphy:[]};
function attachMsg(msg,kind){
  // §11-local message line: attachment problems belong next to the inputs,
  // not in a global toast (which stays for whole-pit operations)
  const el=document.getElementById('attach-msg');
  if(!el)return setst(msg,kind);
  el.textContent=msg;
  el.className='attach-msg'+(kind?' '+kind:'');
  clearTimeout(el._tm);
  if(kind!=='err')el._tm=setTimeout(()=>{el.textContent='';el.className='attach-msg';},8000);
}
async function removePending(category,idx){
  // Removal deletes both the visible item and its durable IndexedDB copy.
  const item=_pendingAttach[category][idx];
  if(item)await removeQueuedAttachment(item,category);
}
function _pendingTotal(){return _pendingAttach.sheet.length+_pendingAttach.pitwall.length+_pendingAttach.stratigraphy.length;}
function _localQueueIds(){return new Set([..._pendingAttach.sheet,..._pendingAttach.pitwall,..._pendingAttach.stratigraphy].map(x=>x.queue_id));}
function _serverPending(){
  const local=_localQueueIds();
  return (_attachInfo.uploads||[]).filter(x=>x.status==='pending'&&!local.has(x.queue_id));
}
function _serverPendingFor(category){return _serverPending().filter(x=>x.category===category);}
function repaintAttachmentQueue(){
  if(typeof refreshWorkspacePhotoQueue==='function')refreshWorkspacePhotoQueue();
  if(typeof syncChecklistFromEvidence==='function')syncChecklistFromEvidence();
  if(typeof renderAttachmentOutboxState==='function')renderAttachmentOutboxState();
  renderAttachList({attachments:_attachInfo.attachments||[],counts:_attachInfo.counts||{},
    limits:_attachInfo.limits||{},strat_per_layer:_attachInfo.stratPerLayer,total_limit:_attachInfo.total});
  if(typeof refreshLayerCams==='function')refreshLayerCams();
  refreshLayerPhotos();
  _showQueueState();
}
// A photo waiting to upload is work not archived yet, and the last one to
// arrive ends that: the top bar and Home's card follow the queue.
function _showQueueState(){
  if(_openingPit)return;
  if(typeof refreshArchiveState==='function')refreshArchiveState();
  if(typeof refreshWorkspaceCurrent==='function')refreshWorkspaceCurrent();
}
function refreshAttachUI(){
  if(typeof refreshWorkspacePhotoQueue==='function')refreshWorkspacePhotoQueue();
  if(typeof syncChecklistFromEvidence==='function')syncChecklistFromEvidence();
  // The §7 per-layer counts are part of the attachment UI, so they repaint
  // here rather than only on the paths that happened to remember. They were
  // updated by the tbody input listener and by the post-upload flush, but NOT
  // by selecting a photo — so a count appeared only when you typed into the
  // next layer, which reads as a lag rather than a missing call.
  if(typeof refreshLayerCams==='function')refreshLayerCams();
  const box=document.getElementById('attach-box');
  if(!box)return;
  const archived=attachmentsEnabled();
  if(typeof renderAttachmentOutboxState==='function')renderAttachmentOutboxState();
  // No standing banner. A queued file is already shown as a pending chip, and
  // the archive toast reports what happened ("archiving…" → "archived · N
  // photos attached") and then goes away. A permanent line restating where
  // files live is noise: it never changes, so after the first read it is just
  // something to scroll past.
  // The §9 checklist no longer GATES the photo inputs — it reflects them. It
  // cannot do both: requiring a Yes before you may attach, while the attachment
  // is what sets the Yes, is a loop. It also silently broke the §7 camera
  // buttons, because .click() on a disabled <input type=file> does nothing at
  // all — the button looked live and simply had no effect.
  //
  // The one thing that still closes these is an explicit "No tasks done": you
  // said there were none, so the door is shut rather than left open for you to
  // walk through and then be contradicted.
  const noTasks=document.getElementById('none-task')?.checked;
  // A row marked N is the same kind of statement as "No tasks done", just
  // narrower: you have said there are no pit-wall photographs, so that door is
  // shut rather than left open for you to walk through and then be
  // contradicted. This is NOT the loop described above — the row is only forced
  // to Y by evidence, so N is always a choice you made, and un-choosing it
  // reopens the input immediately.
  const saidNo=name=>{
    const i=(typeof _rowIndex==='function')?_rowIndex(name):null;
    if(i===null)return false;
    const n=document.getElementById('yn'+i);
    return !!(n&&n.classList.contains('on'));
  };
  const closedBy={
    'att-pitwall':saidNo('Pit pictures')?'Pit pictures':'',
    'att-strat'  :saidNo('Stratigraphy pictures')?'Stratigraphy pictures':'',
  };
  ['att-sheet','att-pitwall','att-strat'].forEach(id=>{
    const inp=document.getElementById(id);
    if(!inp)return;
    const row=closedBy[id];
    inp.disabled=!!noTasks||!!row;
    inp.title=noTasks?'Untick “No tasks done” in Instruments to attach photos'
      :(row?`“${row}” is marked N in Instruments. Change it to Y to attach photos.`:'');
    // the visible button is the label around the input: it carries the reason
    const pick=inp.closest('.pick-btn');
    if(pick){pick.title=inp.title;pick.classList.toggle('is-off',inp.disabled);}
  });
  // the §7 cameras read the same state
  if(typeof refreshLayerCams==='function')refreshLayerCams();
  if(archived)loadAttachList(); else renderAttachList({attachments:[],counts:{},limits:_attachInfo.limits});
}
// The photographs of the pit that is open. Callers in one go share one request
// (populate() sets every §9 row, and each row asks), and an answer for a pit no
// longer open, arriving late on a slow link, is dropped: it would show that
// pit's photographs here and lock §9's photo rows on them.
let _attachListQueued=false;
function loadAttachList(){
  if(_attachListQueued)return;
  _attachListQueued=true;
  Promise.resolve().then(()=>{   // after the code that asked has run
    _attachListQueued=false;
    const sid=_loaded_site_id;
    if(sid)_fetchAttachList(sid);
  });
}
// Photo counts belong to one pit: loadPit() drops them before filling in another.
function forgetAttachInfo(){
  clearTimeout(_attachmentRetryTimer);   // its uploads go on when it is next archived
  _attachInfo={counts:{},limits:_attachInfo.limits,total:_attachInfo.total,
    stratPerLayer:_attachInfo.stratPerLayer,maxBytes:_attachInfo.maxBytes};
}
function _fetchAttachList(sid){
  apiFetch('/api/attachments/'+encodeURIComponent(sid))
    .then(r=>r.json()).then(r=>{if(sid!==_loaded_site_id)return;
      _attachInfo={counts:r.counts||{},limits:r.limits||_attachInfo.limits,
      attachments:r.attachments||[],uploads:r.uploads||[],uploadSummary:r.upload_summary||{},
      perLayer:r.per_layer||{},stratPerLayer:r.strat_per_layer||20,
      total:r.total_limit||_attachInfo.total,maxBytes:_attachInfo.maxBytes,
      byLayer:(r.attachments||[]).reduce((m,a)=>{
        if(a.category!=='stratigraphy'||a.top_cm==null)return m;
        const k=_depthKey(a.top_cm,a.bottom_cm);
        (m[k]=m[k]||[]).push(a);return m;},{}),
      sheetPdf:(r.attachments||[]).some(a=>a.category==='sheet'&&/\.pdf$/i.test(a.filename))};
      repaintAttachmentQueue();})   // the list, and §9's photo locks from this pit's photographs
    .catch(()=>{});
}
// Stored + queued, across every category. Drives the §11 section indicator.
function attachCount(){
  const c=(typeof _attachInfo==='object'&&_attachInfo.counts)||{};
  const q=(typeof _pendingAttach==='object')?_pendingAttach:{};
  let n=0;
  ['sheet','pitwall','stratigraphy'].forEach(k=>{n+=(c[k]||0)+((q[k]||[]).length);});
  n+=_serverPending().length;
  return n;
}

// §11's indicator must repaint on every attachment change. tick() is what fills
// _lastPips, and attaching a photo does not run it — so the pip is refreshed
// here rather than by calling tick(), which would loop back through
// scheduleMini -> densityWarnings.
function _syncAttachPip(){
  if(typeof _lastPips!=='object'||!_lastPips)return;
  _lastPips.p11=attachCount()>0;
  if(typeof refreshStatusGlyphs==='function')refreshStatusGlyphs();
}

// How a photograph that is not uploaded yet is marked; one simply waiting for
// Archive is not.
const _QUEUE_STATE={saving:'saving',uploading:'uploading',waiting:'waiting',
  failed:'not uploaded',volatile:'keep this page open'};
// A layer's name: its folder under uploads/, the same as layer_folder() makes.
const _depthKey=(top,bottom)=>top==null||bottom==null?'':String(Math.round(top)).padStart(3,'0')+'-'
  +String(Math.round(bottom)).padStart(3,'0')+'cm';
// One photograph as a small picture: pressed, it opens whole; its × removes it.
// Until its picture is there, or when this browser cannot draw it (a PDF, a
// HEIC outside Safari), it shows its kind.
function _photoTile({name,cls='',state='',note='',src='',full='',queue='',remove,removeLabel}){
  const kind=((/\.(\w{2,5})$/.exec(name)||[])[1]||'photo').toUpperCase(),pic=kind!=='PDF'&&(src||queue);
  return `<span class="photo${cls?' '+cls:''}" title="${esc(name+(note?' · '+note:''))}">`
    +`<button type="button" class="photo-open" data-name="${esc(name)}"${full?` data-full="${esc(full)}"`:''}${queue?` data-queue="${esc(queue)}"`:''}`
    +` aria-label="Show ${esc(name)}"${full||queue?' onclick="showPhoto(this)"':' disabled'}>`
    +`<span class="photo-kind" aria-hidden="true">${esc(kind)}</span>`
    +(pic?`<img alt="" ${src?`src="${esc(src)}" loading="lazy" onerror="this.remove()"`:`data-pic="${esc(queue)}"`}>`:'')
    +`</button>`
    +`<span class="att-x" role="button" tabindex="0" aria-label="${esc(removeLabel)}" title="${esc(removeLabel)}" onclick="${remove}"`
    +` onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();this.click()}"><i class="ic ic-x" aria-hidden="true"></i></span>`
    +(state?`<span class="photo-state">${esc(state)}</span>`:'')+`</span>`;
}
function _storedTile(a){
  const f=a.filename||'',id=String(a.attachment_id),missing=a.storage_status==='missing';
  const at=missing||a.attachment_id==null?'':API+'/api/attachment/'+encodeURIComponent(_loaded_site_id)+'/'+encodeURIComponent(id)+'?v='+encodeURIComponent(a.v||'');
  return _photoTile({name:f,cls:missing?'missing':'',state:missing?'missing file':'',note:missing?a.storage_error||'':'',
    src:at&&at+'&small',full:at,remove:`deleteStoredAttachment('${esc(id)}','${esc(f)}')`,removeLabel:'Delete '+f});
}
function _queuedTile(it,category,i){
  const f=it.file||it,status=it.status||'queued',state=_QUEUE_STATE[status]||'';
  return _photoTile({name:f.name,cls:'pending '+status,state,note:it.error||'',queue:it.queue_id||'',
    remove:`removePending('${category}',${i})`,removeLabel:'Remove '+f.name});
}
const _expectedTile=it=>_photoTile({name:it.filename,cls:'server-pending',state:'in another browser',
  note:'Added there and not uploaded yet: archive the pit there.',
  remove:`cancelServerExpected('${esc(it.queue_id)}')`,removeLabel:'Cancel expected photograph '+it.filename});
// The tiles of one category, or of one of its layers: stored, waiting here,
// waiting in another browser.
function _photoTiles(stored,category,key){
  const here=x=>key===undefined||(x.key||'')===key;
  return stored.map(_storedTile).join('')
    +_pendingAttach[category].map((it,i)=>here(it)?_queuedTile(it,category,i):'').join('')
    +_serverPendingFor(category).filter(x=>key===undefined||_depthKey(x.top_cm,x.bottom_cm)===key).map(_expectedTile).join('');
}
// What the pit holds, a row a category; one with nothing in it has no row.
function renderAttachList(r){
  const el=document.getElementById('attach-list');
  if(!el)return;
  setTimeout(_syncAttachPip,0);
  const cats=[['sheet','Pit sheet'],['pitwall','Pit wall'],['stratigraphy','Stratigraphy']];
  const by={};(r.attachments||[]).forEach(a=>{(by[a.category]=by[a.category]||[]).push(a);});
  const meta=document.getElementById('att-cnt');
  const at=(r.attachments||[]).length,pd=_pendingTotal(),sp=_serverPending().length;
  if(meta)meta.textContent=[at&&`${at} attached`,pd&&`${pd} to upload`,sp&&`${sp} in another browser`].filter(Boolean).join(' · ');
  const pip=document.getElementById('p11');
  if(pip)pip.classList.toggle('done',at+pd+sp>0);
  const html=cats.map(([c,label])=>{
    const files=by[c]||[],pend=_pendingAttach[c]||[],away=_serverPendingFor(c),n=files.length+pend.length+away.length;
    if(!n)return '';
    if(c!=='stratigraphy')return `<div class="att-row"><span class="att-cat">${label} <span class="att-n">${n}/${(r.limits||_attachInfo.limits)[c]}</span></span>`
      +`<div class="photos">${_photoTiles(files,c)}</div></div>`;
    // By layer, from the surface down. The count has no "/20": that limit is
    // each layer's, and only the 150 files of the whole pit bound them together.
    const layers=new Map();
    const layer=(top,bottom)=>{const k=_depthKey(top,bottom);if(!layers.has(k))layers.set(k,{k,top,bottom,files:[]});return layers.get(k);};
    files.forEach(a=>layer(a.top_cm,a.bottom_cm).files.push(a));
    pend.forEach(it=>layer(it.top,it.bottom));away.forEach(x=>layer(x.top_cm,x.bottom_cm));
    const note=`${_attachInfo.stratPerLayer||20} per layer, ${_attachInfo.total||150} files per pit`;
    return `<div class="att-row"><span class="att-cat">${label} <span class="att-n" title="${esc(note)}">${n}</span></span><div class="photo-layers">`
      +[...layers.values()].sort((a,b)=>(b.top??-1)-(a.top??-1)).map(l=>
        `<div><span class="lp-lbl">${esc(_layerName(l))}</span><div class="photos">${_photoTiles(l.files,c,l.k)}</div></div>`).join('')
      +`</div></div>`;
  }).join('');
  if(el._html!==html){el._html=html;el.innerHTML=html;}   // unchanged, the pictures stay as they are
  _paintQueuedPhotos();
}
const _layerName=l=>l.top==null||l.bottom==null?'No depth':`${+l.top}–${+l.bottom} cm`;

// A photograph waiting to upload is drawn from this device's own copy, reduced
// one at a time: several whole ones at once are too much for a phone.
const _queuedPics=new Map();   // queue_id -> its small picture, '' when it cannot be drawn
let _queuedPicBusy=false;
async function _paintQueuedPhotos(){
  const bare=()=>[...document.querySelectorAll('img[data-pic]:not([src])')].filter(img=>{
    const made=_queuedPics.get(img.dataset.pic);
    if(made)img.src=made;else if(made==='')img.remove();
    return made===undefined;
  });
  if(!bare().length||_queuedPicBusy)return;
  _queuedPicBusy=true;
  try{
    for(let left;(left=bare()).length;){
      const id=left[0].dataset.pic,item=_queuedPhoto(id);let made='';
      if(item)try{made=await _smallPicture(item.file||item);}catch(e){}
      _queuedPics.set(id,made);
    }
  }finally{_queuedPicBusy=false;}
}
const _queuedPhoto=id=>[..._pendingAttach.sheet,..._pendingAttach.pitwall,..._pendingAttach.stratigraphy].find(x=>x.queue_id===id);
async function _smallPicture(file){
  const whole=URL.createObjectURL(file);
  try{
    const img=new Image();
    await new Promise((done,fail)=>{img.onload=done;img.onerror=fail;img.src=whole;});
    const by=Math.min(1,320/Math.max(img.naturalWidth,img.naturalHeight)),c=document.createElement('canvas');
    c.width=Math.max(1,Math.round(img.naturalWidth*by));c.height=Math.max(1,Math.round(img.naturalHeight*by));
    c.getContext('2d').drawImage(img,0,0,c.width,c.height);
    const small=await new Promise(done=>c.toBlob(done,'image/jpeg',.8));
    return small?URL.createObjectURL(small):'';
  }finally{URL.revokeObjectURL(whole);}
}

// The whole photograph, in the page. ← → go through the others beside it.
let _shownPhoto=null,_shownUrl='';
function _photosBeside(btn){return [...btn.closest('.photos').querySelectorAll('.photo-open:not([disabled])')].filter(b=>!/\.pdf$/i.test(b.dataset.name));}
function showPhoto(btn){
  const item=btn.dataset.queue&&_queuedPhoto(btn.dataset.queue),file=item&&(item.file||item);
  if(!btn.dataset.full&&!file)return;
  const url=file?URL.createObjectURL(file):btn.dataset.full;
  if(/\.pdf$/i.test(btn.dataset.name)){
    window.open(url,'_blank','noopener');
    if(file)setTimeout(()=>URL.revokeObjectURL(url),60000);
    return;
  }
  if(_shownUrl)URL.revokeObjectURL(_shownUrl);
  _shownPhoto=btn;_shownUrl=file?url:'';
  const all=_photosBeside(btn),i=all.indexOf(btn),layer=btn.closest('.photos').previousElementSibling;
  const where=[layer&&layer.classList.contains('lp-lbl')&&layer.textContent,all.length>1&&`${i+1} of ${all.length}`].filter(Boolean).join(' · ');
  _view(url,btn.dataset.name,where||btn.dataset.name,
    file?'This browser cannot show this photo until it is archived.':'This photo cannot be shown here.',i>0,i<all.length-1);
}
// §10's figure (70_profile.js), in the same viewer.
function showFigure(url){_shownPhoto=null;_view(url,'Snow profile','','The figure cannot be shown here.');}
function _view(url,name,words,failed,prev,next){
  const box=document.getElementById('photo-view'),img=document.getElementById('photo-view-img'),say=document.getElementById('photo-view-name');
  _wholePhoto();
  say.textContent=words;say.title=name;
  img.hidden=false;img.alt=name;
  img.onerror=()=>{img.hidden=true;say.textContent=failed;};
  img.src=url;
  document.getElementById('photo-view-prev').hidden=!prev;
  document.getElementById('photo-view-next').hidden=!next;
  if(!box.open)box.showModal();
}
// A press on the picture shows it close up, at the spot that was pressed; the
// next one shows it whole.
function _wholePhoto(){
  document.getElementById('photo-view').classList.remove('near');
  document.getElementById('photo-view-img').style.width='';
}
function _nearPhoto(e){
  const box=document.getElementById('photo-view'),img=document.getElementById('photo-view-img');
  if(box.classList.contains('near')){_wholePhoto();return;}
  const r=img.getBoundingClientRect(),w=Math.max(2*r.width,Math.min(4*r.width,img.naturalWidth)),by=w/r.width;
  box.classList.add('near');img.style.width=w+'px';
  box.scrollTo?.((e.clientX-r.left)*by-box.clientWidth/2,(e.clientY-r.top)*by-box.clientHeight/2);
}
function stepPhoto(by){
  if(!_shownPhoto||!_shownPhoto.isConnected)return;
  const all=_photosBeside(_shownPhoto),next=all[all.indexOf(_shownPhoto)+by];
  if(next)showPhoto(next);
}
function initPhotoView(){
  const box=document.getElementById('photo-view');if(!box)return;
  box.addEventListener('keydown',e=>{
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();stepPhoto(e.key==='ArrowLeft'?-1:1);}
  });
  // a press beside the photograph closes it, as × and Esc do
  box.addEventListener('click',e=>{if(!e.target.closest('img,button'))box.close();});
  document.getElementById('photo-view-img').addEventListener('click',_nearPhoto);
  box.addEventListener('close',()=>{
    _wholePhoto();
    document.getElementById('photo-view-img').removeAttribute('src');
    if(_shownUrl)URL.revokeObjectURL(_shownUrl);
    _shownPhoto=null;_shownUrl='';
  });
}
async function cancelServerExpected(queueId){
  if(!_loaded_site_id)return;
  try{
    const response=await apiFetch('/api/attachment-queue/'+encodeURIComponent(_loaded_site_id)
      +'/'+encodeURIComponent(queueId)+'/cancel',{method:'POST'});
    const r=await response.json().catch(()=>({ok:false,msg:'cancel failed ('+response.status+')'}));
    if(!response.ok||!r.ok)throw new Error(r.msg||'Could not cancel expected photograph.');
    attachMsg('Expected photograph cancelled.','ok');loadAttachList();
  }catch(e){attachMsg('Could not cancel expected photograph: '+e.message,'err');}
}

async function deleteStoredAttachment(attachmentId,filename){
  if(!_loaded_site_id)return;
  if(!await askFirst({title:'Delete this photo?',text:`${filename} is removed from the pit for good.`,lose:'Delete'}))return;
  try{
    const response=await apiFetch('/api/attachment/'+encodeURIComponent(_loaded_site_id)
      +'/'+encodeURIComponent(attachmentId)+'/delete',{method:'POST'});
    const r=await response.json().catch(()=>({ok:false,msg:'delete failed ('+response.status+')'}));
    if(!response.ok||!r.ok)throw new Error(r.msg||'Could not delete attachment.');
    attachMsg(`${filename} deleted.`,'ok');loadAttachList();
  }catch(e){attachMsg('Could not delete attachment: '+e.message,'err');}
}

// Photographs are uploaded AS SHOT. An earlier version redrew anything over
// 2000px through a canvas and re-encoded it as JPEG q0.8 — roughly a 75% cut in
// pixels plus compression artefacts, applied silently, with the original never
// leaving the phone. That is the app making a scientific decision: a pit-wall
// overview survives it, but a crystal-card photo you would zoom into to argue
// facets versus rounds does not.
//
// Dropping it also makes deduplication exact. The sha256 was computed on the
// RE-ENCODED bytes, so the same photograph from two browsers produced two
// fingerprints and looked like two different files. Sending the original means
// the same picture is the same bytes everywhere.
//
// The 10 MB per-file limit still applies, and now applies to the real file — a
// high-resolution camera can exceed it where a downscaled copy never would.
function _downscale(file){ return Promise.resolve(file); }
// What is wrong with a picked file, said while the camera is still at hand:
// the server refuses what is no photo only at Archive, and one copied halfway
// it keeps. 'none': no photo at all. 'cut': its end is missing; it is still
// added, for half of it may be all there is.
async function _photoFault(file){
  const b=new Uint8Array(await file.arrayBuffer()),at=(i,s)=>[...s].every((c,k)=>b[i+k]===c.charCodeAt(0));
  if(at(0,'\xff\xd8\xff'))return _jpegEnds(b)?'':'cut';
  if(at(4,'ftyp')&&/^(hei[cfmsx]|hev[cms]|mif1|msf1)$/.test(String.fromCharCode(...b.slice(8,12))))return _heicEnds(b)?'':'cut';
  return at(0,'\x89PNG')||at(0,'%PDF')||(at(0,'RIFF')&&at(8,'WEBP'))?'':'none';
}
// A JPEG is segments, each with its length, then the picture up to an end mark.
function _jpegEnds(b){
  for(let i=2;i+2<=b.length;){
    const m=b[i+1];
    if(b[i]!==0xff||m===0xff)i++;                       // inside the picture
    else if(m===0xd9)return true;
    else i+=m<2||(m>=0xd0&&m<=0xd8)?2:2+(b[i+2]<<8|b[i+3]);
  }
  return false;
}
// An iPhone's HEIC is boxes, each with its length; the last ends with the file.
function _heicEnds(b){
  const v=new DataView(b.buffer);let i=0;
  while(i+8<=b.length){const n=v.getUint32(i);if(n<8)return true;i+=n;}
  return i<=b.length;
}

async function uploadAttachment(inputId,category){
  // Selection works at any point. Files are first persisted in the browser's
  // durable outbox, then travel with Archive / Archive Changes.
  const inp=document.getElementById(inputId);
  const files=inp&&inp.files?[...inp.files]:[];
  if(!files.length)return;
  attachMsg('','');
  // A layer's photos are chosen in Stratigraphy, where Attachments' own line is
  // out of sight: what is said about them is a message.
  const layer=category==='stratigraphy'?_depthKey(num(inp.dataset.top),num(inp.dataset.bottom)):null;
  const say=(msg,kind)=>layer===null?attachMsg(msg,kind):setst(msg,kind,{id:'photos'});
  const lim=_attachInfo.limits[category]||6,serverPending=_serverPendingFor(category);
  const have=layer===null
    ?(_attachInfo.counts[category]||0)+_pendingAttach[category].length+serverPending.length
    :((_attachInfo.perLayer||{})[layer]||0)+_pendingAttach[category].filter(x=>x.key===layer).length
      +serverPending.filter(x=>_depthKey(x.top_cm,x.bottom_cm)===layer).length;
  const total=_attachInfo.total||150,inPit=total-attachCount(),room=Math.max(0,Math.min(lim-have,inPit));
  if(files.length>room){
    const most=inPit<lim-have?`${total} files per pit`:`${lim} ${{sheet:'photos of the sheet',pitwall:'pit wall photos',stratigraphy:'photos per layer'}[category]}`;
    say(`Not added: ${files.length} chosen, room for ${room} more (${most}).`,'err');
    inp.value='';return;
  }
  if(category==='sheet'){
    const isPdf=f=>f.type==='application/pdf'||/\.pdf$/i.test(f.name);
    const pdfSel=files.filter(isPdf).length,imgSel=files.length-pdfSel;
    const serverPdf=serverPending.filter(it=>it.mime_type==='application/pdf'||/\.pdf$/i.test(it.filename)).length;
    const pdfHave=(_attachInfo.sheetPdf?1:0)+_pendingAttach.sheet.filter(it=>isPdf(it.file||it)).length+serverPdf;
    const imgHave=((_attachInfo.counts.sheet||0)+_pendingAttach.sheet.length+serverPending.length)-pdfHave;
    if(pdfSel+pdfHave>1||(pdfSel+pdfHave>0&&imgSel+imgHave>0)){
      attachMsg('Error: the pit sheet is one PDF OR up to three images. Remove one or the other.','err');
      inp.value='';return;
    }
  }
  let meta={};
  if(category==='stratigraphy'){
    const top=num(inp.dataset.top),bottom=num(inp.dataset.bottom);
    meta={top,bottom,key:_depthKey(top,bottom)};delete inp.dataset.top;delete inp.dataset.bottom;
  }
  inp.value='';
  attachMsg(`saving ${files.length} photograph${files.length===1?'':'s'} locally…`,'');
  const none=[],cut=[],good=[];
  for(const f of files){
    const fault=await _photoFault(f).catch(()=>'');
    if(fault==='none')none.push({name:f.name,msg:f.size?'not a photo':'the file is empty'});
    else{good.push(f);if(fault)cut.push(f.name);}
  }
  const result=await queueAttachmentFiles(category,good,meta);
  result.failed.push(...none);
  const bits=[];
  const _KIND={sheet:'the pit sheet',pitwall:'pit wall photos',stratigraphy:'layer photos'};
  if(result.duplicates.length)bits.push('Already added: '+result.duplicates.map(d=>`${d.name}, in ${_KIND[d.as]}`).join('; '));
  if(cut.length)bits.push(`${cut.join(', ')} ${cut.length===1?'is':'are'} cut short. Add ${cut.length===1?'it':'them'} again if you can`);
  if(result.failed.length)bits.push(`${result.failed.length} could not be added`);
  const detail=result.failed.length?'\n'+result.failed.map(x=>`· ${x.name}: ${x.msg}`).join('\n'):'';
  attachMsg('','');
  if(bits.length)say(bits.join(' · ')+detail,result.failed.length||cut.length?'err':'');
  refreshAttachUI();
}

let _attachmentRetryTimer=null;
function _scheduleAttachmentRetry(seconds){
  clearTimeout(_attachmentRetryTimer);
  const wait=Math.max(1,Number(seconds)||5);
  _attachmentRetryTimer=setTimeout(async()=>{
    if(_attachmentUploadBusy||!attachmentsEnabled()){_scheduleAttachmentRetry(2);return;}
    try{await flushPendingAttachments();}
    catch(err){attachMsg('Photographs remain safely queued: '+fetchErr(err),'err');}
  },wait*1000);
}

async function flushPendingAttachments(){
  clearTimeout(_attachmentRetryTimer);
  _attachmentRetryTimer=null;
  // Each durable outbox item is attempted independently. A failure remains in
  // IndexedDB with status=failed; successful and byte-identical duplicate
  // confirmations are removed from both IndexedDB and the visible queue.
  await awaitAttachmentQueueReady();
  if(!attachmentsEnabled())return{done:0,failed:0,queued:_pendingTotal(),rejected:[],duplicates:[],deferred:[],by:{}};
  const sid=_loaded_site_id;   // every photograph goes to the pit it was taken at
  let done=0,netErr=null,throttled=null;
  const rejected=[],duplicates=[],deferred=[],by={};
  const bucket=c=>(by[c]=by[c]||{done:0,dups:0,rejected:0});
  const total=_pendingTotal();let attempted=0;
  _attachmentUploadBusy=true;
  try{
    for(const category of ['sheet','pitwall','stratigraphy']){
      const b=bucket(category);
      const items=[..._pendingAttach[category]];
      for(const item of items){
        const file=item.file||item;attempted++;
        item.status='uploading';item.error='';
        await updateQueuedAttachment(item,category).catch(()=>{});refreshAttachUI();
        attachMsg(`uploading ${attempted}/${total}…`,'');
        let blob;
        try{blob=(file.type==='application/pdf')?file:await _downscale(file);}catch(e){blob=file;}
        const fd=new FormData();
        fd.append('category',category);
        fd.append('queue_id',item.queue_id||'');
        if(item.top!=null)fd.append('top_cm',item.top);
        if(item.bottom!=null)fd.append('bottom_cm',item.bottom);
        fd.append('file',blob,file.name);
        try{
          const response=await apiFetch('/api/attach/'+encodeURIComponent(sid),{method:'POST',body:fd});
          const r=await response.json().catch(()=>({ok:false,msg:`upload failed (${response.status})`}));
          if(response.status===429){
            const retryAfter=retryAfterSeconds(response);
            item.status='waiting';
            item.error=`Server is pacing uploads; retrying automatically in ${retryAfter}s`;
            deferred.push({name:file.name,msg:item.error,category,retry_after:retryAfter});
            await updateQueuedAttachment(item,category).catch(()=>{});
            throttled={retryAfter,name:file.name};
            _scheduleAttachmentRetry(retryAfter);
            break;
          }
          if(!response.ok||!r.ok){
            item.status='failed';item.error=r.msg||`upload failed (${response.status})`;
            rejected.push({name:file.name,msg:item.error,category});b.rejected++;
            await updateQueuedAttachment(item,category).catch(()=>{});continue;
          }
          if(r.duplicate){duplicates.push({name:file.name,category,layer:r.layer||item.key||''});b.dups++;}
          else{done++;b.done++;}
          await confirmQueuedAttachment(item,category);
        }catch(err){
          item.status='failed';item.error=fetchErr(err);netErr=item.error;
          await updateQueuedAttachment(item,category).catch(()=>{});
          break;
        }
      }
      if(netErr||throttled)break;
    }
  }finally{_attachmentUploadBusy=false;}
  loadAttachList();refreshAttachUI();refreshLayerCams();_showQueueState();
  const LABEL={sheet:'Pit sheet',pitwall:'Pit wall',stratigraphy:'Stratigraphy'};
  const lines=[];
  for(const c of ['sheet','pitwall','stratigraphy']){
    const b=by[c];if(!b||(!b.done&&!b.dups&&!b.rejected))continue;
    const bits=[b.done+' uploaded'];
    if(b.dups){
      const where=[...new Set(duplicates.filter(x=>x.category===c&&x.layer).map(x=>x.layer))];
      bits.push(b.dups+' skipped (already on '+(where.length?where.join(', '):'this pit')+')');
    }
    if(b.rejected)bits.push(b.rejected+' failed and retained');
    lines.push(LABEL[c]+': '+bits.join(', '));
  }
  if(netErr)attachMsg('Error: '+netErr+'. Files remain safely queued — press Archive again to retry.','err');
  else if(throttled)attachMsg(`Upload pace limit reached. Files remain safely queued; retrying automatically in ${throttled.retryAfter}s.`,'');
  else if(lines.length){
    const detail=rejected.length?'\n'+rejected.map(x=>`· ${x.name}: ${x.msg}`).join('\n'):'';
    attachMsg(lines.join('\n')+detail,rejected.length?'err':'ok');
  }
  const remaining=[..._pendingAttach.sheet,..._pendingAttach.pitwall,..._pendingAttach.stratigraphy];
  const failed=remaining.filter(x=>x.status==='failed').length;
  const queued=remaining.length-failed;
  return{done,failed,queued,rejected,duplicates,deferred,by,err:netErr,throttled:!!throttled};
}

window.addEventListener('beforeunload',e=>{
  const all=[..._pendingAttach.sheet,..._pendingAttach.pitwall,..._pendingAttach.stratigraphy];
  if(all.some(x=>x.status==='saving'||x.status==='volatile')){e.preventDefault();e.returnValue='';}
});

// ---------------------------------------------------------------------------
// PER-LAYER STRATIGRAPHY PHOTOS
//
// The photo is attached from the layer's own row in §7, because that is where
// the association is obvious: you are looking at the layer, you photograph it,
// you attach it on that line. The alternative — a layer dropdown on each chip
// in §11 — asks you to recall half an hour later which of four thumbnails was
// the depth hoar.
//
// What travels with the file is the layer's DEPTH INTERVAL, never a layer id.
// Layers are deleted and rebuilt on every archive, so their ids are reassigned;
// a depth is a fact about the snowpack and survives that, and survives a layer
// being split in two.
// ---------------------------------------------------------------------------
function _layerBounds(tr){
  const ins=tr.querySelectorAll('input[type=number]');
  const top=num(ins[0]?.value), bot=num(ins[1]?.value);
  return (top===null||bot===null||top<=bot)?null:{top,bottom:bot};
}
function _layerKey(b){
  return b?_depthKey(b.top,b.bottom):'';
}

// Enable a row's camera only once BOTH depths are present and sane — the
// interval IS the link, so there is nothing to attach to without it.
function refreshLayerCams(){
  const perLayer=_attachInfo.perLayer||{};
  const cap=_attachInfo.stratPerLayer||20;
  const noTasks=document.getElementById('none-task')?.checked;
  // "Stratigraphy pictures" marked N in §9 closes the layer cameras too, the
  // same way it closes the §11 input — one statement, one consequence.
  const strNo=(()=>{
    const i=(typeof _rowIndex==='function')?_rowIndex('Stratigraphy pictures'):null;
    if(i===null)return false;
    const n=document.getElementById('yn'+i);
    return !!(n&&n.classList.contains('on'));
  })();
  const blocked=noTasks||strNo;
  document.querySelectorAll('#sb tr').forEach(tr=>{
    const btn=tr.querySelector('.cam'); if(!btn)return;
    const b=_layerBounds(tr), key=_layerKey(b);
    const queued=_pendingAttach.stratigraphy.filter(x=>x.key===key).length;
    const expected=_serverPendingFor('stratigraphy').filter(x=>_depthKey(x.top_cm,x.bottom_cm)===key).length;
    const n=(perLayer[key]||0)+queued+expected;
    btn.querySelector('.cam-n').textContent=n||'';
    btn.classList.toggle('has',n>0);
    const exp=tr.querySelector('.lp-toggle');
    if(exp){
      exp.style.display=n>0?'':'none';
      exp.title=`Show this layer's ${n} photograph${n>1?'s':''}`;
    }
    btn.disabled=!b||blocked||n>=cap;
    const why=!b   ? 'Enter this layer\u2019s top and bottom first \u2014 the photo is filed against the interval, so there is nothing to attach it to yet'
      : noTasks    ? 'Untick \u201cNo tasks done\u201d in Instruments to attach photos'
      : strNo      ? '\u201cStratigraphy pictures\u201d is marked N in Instruments. Change it to Y to attach photos.'
      : n>=cap     ? `This layer already has ${cap} photos`
      : `Attach photos of ${key} (${n}/${cap})`;
    btn.title=why;
    // A title on a DISABLED control is inert: Chrome, Firefox and Safari all
    // suppress the tooltip, so the one state that most needs explaining — a
    // greyed-out camera on a half-filled row — was the one state that could not
    // explain itself. The cell is never disabled, so it can carry the same text
    // and the hover works. (This is also why §7's instruction line used to spell
    // the rule out in prose.)
    const cell=btn.closest('td');
    if(cell)cell.title=why;
  });
}

function pickLayerPhotos(btn){
  const tr=btn.closest('tr'), b=_layerBounds(tr);
  if(!b)return;
  const inp=document.getElementById('att-strat');
  if(!inp)return;
  // one hidden file input, retargeted at whichever layer was clicked
  inp.dataset.top=b.top; inp.dataset.bottom=b.bottom;
  inp.click();
}

// ---------------------------------------------------------------------------
// LAYER PHOTO EXPANDER
//
// Attaching a photo and never seeing what you attached is the gap: the badge
// says "3" and the only way to check was §11, grouped by category rather than
// by layer. Clicking the badge opens a thin row DIRECTLY BENEATH that layer
// listing its photos, each removable while still queued.
//
// A row rather than a column: vertical space is cheap in a form that already
// runs to 14 columns, and the photos read as belonging to the layer above them.
// ---------------------------------------------------------------------------
// The open list is a row of §7's table too: what goes through that table's
// layers (collect(), a sort, a paste) skips it or closes it first.
function closeLayerPhotos(){document.querySelectorAll('#sb .lp-row').forEach(r=>r.remove());}
function toggleLayerPhotos(btn){
  const tr=btn.closest('tr'); if(!tr)return;
  const open=tr.nextElementSibling&&tr.nextElementSibling.classList.contains('lp-row');
  closeLayerPhotos();
  if(open){refreshLayerCams();return;}          // clicking again closes it
  if(!_layerBounds(tr))return;
  const row=document.createElement('tr');row.className='lp-row';
  tr.after(row);refreshLayerPhotos();
}
// The open list follows its layer: a photo added, removed or uploaded, the last
// one gone, or the layer's depths changed.
function refreshLayerPhotos(){
  const row=document.querySelector('#sb .lp-row'); if(!row)return;
  const tr=row.previousElementSibling,b=tr&&_layerBounds(tr),key=_layerKey(b||null);
  const tiles=b?_photoTiles((_attachInfo.byLayer&&_attachInfo.byLayer[key])||[],'stratigraphy',key):'';
  if(!tiles){row.remove();return;}
  const html=`<td colspan="${tr.children.length}"><div class="lp-wrap"><span class="lp-lbl">${esc(_layerName(b))}</span>`
    +`<div class="photos">${tiles}</div></div></td>`;
  if(row._html!==html){row._html=html;row.innerHTML=html;}
  _paintQueuedPhotos();
}
