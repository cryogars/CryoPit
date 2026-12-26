// SEND A COPY
// Home's list with a circle to tick on each pit. The ticked ones go in one file
// for an email (send.py). At first those are ticked that are new or changed since
// they last went into one here, but not the ones someone else sent.
let _send=null;               // the pits there are and the ones ticked; null when the list is just the list
const _SENT_KEY='cp-sent';    // {site_id: [its mark, the day]}: what went into a file, in this browser
const _SEND_BIG=18e6;         // most email takes 20 to 25 MB, and an attachment grows by a third on its way

const _sendEl=id=>document.getElementById(id);
function _sentBefore(){try{return JSON.parse(localStorage.getItem(_SENT_KEY))||{};}catch(e){return {};}}
function _sizeText(bytes){    // as Finder and an email program count
  const mb=bytes/1e6;
  return mb<1?`${Math.max(1,Math.round(bytes/1e3))} KB`:mb<9.95?`${mb.toFixed(1)} MB`
    :mb<1000?`${Math.round(mb)} MB`:`${(mb/1e3).toFixed(1)} GB`;
}
// One step of sending or adding: GET without a body, a piece of a file, or JSON.
// A server that has had many requests asks to wait, and then goes on.
async function mailStep(path,body){
  for(;;){
    const r=await(body===undefined?apiFetch(path):body instanceof Blob
      ?apiFetch(path,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body}):post(path,body,300000));
    if(r.status===429){await new Promise(done=>setTimeout(done,1000*(retryAfterSeconds(r)||5)));continue;}
    const said=await r.json().catch(()=>({}));
    if(r.ok)return said;
    throw Object.assign(new Error(said.msg||`error ${r.status}`),{told:!!said.msg});
  }
}
const mailErr=e=>toast(e.told?e.message:fetchErr(e),'err',{id:'mail'});
// Safari can hand the file on at once: to Mail, Messages or AirDrop. Chrome says
// that it can and then refuses a ZIP.
const _canShare=()=>'GestureEvent' in window&&!!navigator.canShare
  &&navigator.canShare({files:[new File(['x'],'x.zip',{type:'application/zip'})]});

async function openSend(){
  if(_send)return;
  let pits;
  try{({pits}=await mailStep('/api/send'));}catch(e){mailErr(e);return;}
  if(_send||!document.body.classList.contains('workspace-open'))return;   // pressed twice, or a pit was opened meanwhile
  closeHomePage();
  const sent=_sentBefore();
  _send={pits:new Map(pits.map(p=>[p.site_id,p])),photos:true,making:null,made:null,last:null,
    on:new Set(pits.filter(p=>!p.received&&(sent[p.site_id]||[])[0]!==p.mark).map(p=>p.site_id))};
  _sendEl('workspace').classList.add('sending');
  _sendEl('send-head').hidden=_sendEl('send-bar').hidden=false;
  _sendEl('send-switch').checked=true;_sendEl('send-bar').classList.toggle('can-share',!!_canShare());
  const q=_sendEl('lib-q');if(q.value){q.value='';loadPitList();}
  _sendEl('workspace').scrollTop=0;
  sendRows();_sendSay();
  _sendEl('send-title').focus();
}
function closeSend(){
  if(!_send)return;
  _sendForget();
  _send=null;
  _sendEl('workspace').classList.remove('sending');
  _sendEl('send-head').hidden=_sendEl('send-bar').hidden=true;
  sendRows();
  if(document.body.classList.contains('workspace-open'))_sendEl('send-btn').focus();
}
// The file that was made is not wanted any more, or not as it is.
function _sendForget(){
  const id=(_send.making||_send.made||{}).id;
  if(id)mailStep(`/api/send/${id}/cancel`,{}).catch(()=>{});
  _send.making=_send.made=null;
}

// ---- the list
function _sendDay(day){
  const [today,before]=[0,1].map(ago=>{const d=new Date();d.setDate(d.getDate()-ago);
    return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;});
  return day===today?'today':day===before?'yesterday':day;
}
const _sendBytes=p=>p.bytes+(_send.photos?p.photo_bytes:0);
// A circle on each row, and what goes with it in place of the snow depth.
function sendRows(){
  const sent=_send?_sentBefore():{};
  _libRows().forEach(row=>{
    row.querySelectorAll('.send-tick,.send-goes').forEach(el=>el.remove());
    const p=_send&&_send.pits.get(row.dataset.site);
    row.disabled=!!_send&&!p;             // archived in another window meanwhile, or not to the end
    if(!p){row.removeAttribute('role');row.removeAttribute('aria-checked');return;}
    const [mark,day]=sent[p.site_id]||[];
    const says=[mark===p.mark?`Sent ${_sendDay(day)}`:p.received?'Received':'',_sizeText(_sendBytes(p))].filter(Boolean).join(' · ');
    row.append(_libSpan('send-goes',says));
    row.insertAdjacentHTML('afterbegin','<span class="send-tick"><i class="ic ic-tick" aria-hidden="true"></i></span>');
    row.setAttribute('role','checkbox');row.setAttribute('aria-checked',String(_send.on.has(p.site_id)));
  });
}
function sendTick(row,range){
  const rows=_libRows(),on=!_send.on.has(row.dataset.site),from=range&&_send.last?rows.indexOf(_send.last):-1;
  // with Shift, from the last one to this one
  const some=from<0?[row]:rows.slice(Math.min(from,rows.indexOf(row)),Math.max(from,rows.indexOf(row))+1);
  _send.last=row;
  _sendPut(some.map(r=>r.dataset.site),on);
}
function _sendPut(ids,on){
  if(_send.making)return;
  _sendForget();
  ids.forEach(id=>{if(_send.pits.has(id))_send.on[on?'add':'delete'](id);});
  _libRows().forEach(row=>{if(!row.disabled)row.setAttribute('aria-checked',String(_send.on.has(row.dataset.site)));});
  _sendSay();
}
// All there are, or, in a search, all it found.
const _sendAll=()=>_libQuery()?_libRows().filter(row=>!row.disabled).map(row=>row.dataset.site):[..._send.pits.keys()];
async function sendAll(){
  while(_send&&_libQuery()&&_libHasMore)await loadPitList({append:true});
  if(!_send)return;
  const all=_sendAll();
  _sendPut(all,!all.every(id=>_send.on.has(id)));
}
function sendPhotos(on){
  _sendForget();
  _send.photos=on;sendRows();_sendSay();
}

// ---- the bar at the foot of the window
function _sendSay(){
  if(!_send)return;
  const at=document.activeElement;      // now: a button that is hidden loses it at once
  const pits=[..._send.on].map(id=>_send.pits.get(id)),n=pits.length,{making,made}=_send;
  const bytes=made?made.size:pits.reduce((sum,p)=>sum+_sendBytes(p),0),photos=pits.some(p=>p.photos);
  const big=bytes>_SEND_BIG&&!making;
  _sendEl('send-count').textContent=making?(making.of>1?`Preparing ${making.n} of ${making.of}…`:'Preparing…')
    :n?`${_bkPits(n)} · ${_sizeText(bytes)}`:'No pits selected';
  _sendEl('send-note').textContent=big?`Too large for most email. Send it as a link${photos&&_send.photos?', or without photos':''}.`:'';
  _sendEl('send-photos').hidden=!photos||!!making;
  _sendEl('send-stop').hidden=!making;
  _sendEl('send-down').hidden=!!making;_sendEl('send-share').hidden=!!making||!_canShare();
  _sendEl('send-down').disabled=_sendEl('send-share').disabled=!n;
  // The button that was pressed made way for another: the keyboard goes on there.
  if(at.hidden&&_sendEl('send-bar').contains(at))_sendEl(making?'send-stop':_canShare()?'send-share':'send-down').focus();
  const all=_sendAll();
  _sendEl('send-all').textContent=all.length&&all.every(id=>_send.on.has(id))?'Deselect all':'Select all';
}

// ---- the file
async function sendCopy(share){
  if(!_send||_send.making||!_send.on.size)return;
  const mine=_send;
  try{
    if(!mine.made&&!await _sendMake(mine))return;
    if(share&&!await _sendShare(mine))return;
  }catch(e){
    if(_send!==mine)return;     // closed meanwhile
    _sendForget();_sendSay();mailErr(e);
    return;
  }
  if(_send!==mine)return;
  const {id,name,size,pits,left_out:left}=mine.made;
  if(!share){
    const a=document.createElement('a');a.href=`/api/send/${id}`;a.download=name;
    document.body.append(a);a.click();a.remove();
  }
  const sent=_sentBefore(),today=todayISO();
  pits.forEach(site=>{sent[site]=[mine.pits.get(site).mark,today];});
  try{localStorage.setItem(_SENT_KEY,JSON.stringify(sent));}catch(e){}
  mine.made=null;               // it stays for the browser to fetch
  closeSend();
  // Without .zip: Safari has unpacked it by now, and Finder does not show it.
  toast(share?`${_bkPits(pits.length)} shared.`:`Downloaded ${name.replace(/\.zip$/,'')}. ${
    size>_SEND_BIG?'Send it as a link.':'Attach it to your email.'}`,'ok',{id:'mail'});
  if(left.length)await ask({title:`${_bkPits(left.length)} could not be copied`,text:_leftText(left),main:'OK',stay:''});
}
const _leftText=left=>left.map(p=>`${_bkTitle(p)||p.name}: ${p.message}`).join('\n\n');
// True once it is made; false when someone pressed Stop or Cancel meanwhile.
async function _sendMake(mine){
  const making=mine.making={n:1,of:mine.on.size},wanted=()=>_send===mine&&mine.making===making;
  _sendSay();
  try{
    const {id,of}=await mailStep('/api/send',{site_ids:[...mine.on],photos:mine.photos});
    if(!wanted()){mailStep(`/api/send/${id}/cancel`,{}).catch(()=>{});return false;}   // before it had a number
    making.id=id;
    for(let n=0;n<of;n++){
      making.n=n+1;_sendSay();
      await mailStep(`/api/send/${id}/pit/${n}`,{});
      if(!wanted())return false;
    }
    const made=await mailStep(`/api/send/${id}/done`,{});
    if(!wanted())return false;
    mine.made={id,...made};mine.making=null;_sendSay();
    return true;
  }catch(e){
    if(!wanted())return false;      // there is nothing to say any more
    throw e;
  }
}
function stopSend(){_sendForget();_sendSay();}
// Safari opens its share sheet only right after a press. Where making the file
// took longer, the file waits for one more.
async function _sendShare(mine){
  const {id,name}=mine.made;
  if(!mine.made.file){
    const r=await apiFetch(`/api/send/${id}`);
    if(!r.ok)throw new Error(`error ${r.status}`);
    mine.made.file=new File([await r.blob()],name,{type:'application/zip'});
  }
  try{await navigator.share({files:[mine.made.file]});return true;}
  catch(e){
    if(e.name==='NotAllowedError'&&_send===mine){
      _sendEl('send-count').textContent='Ready to share';_sendEl('send-share').focus();return false;
    }
    if(e.name==='AbortError')return false;      // its sheet was closed: still there to share
    throw e;
  }
}
document.addEventListener('keydown',e=>{
  if(!_send||document.querySelector('dialog[open]'))return;
  if(e.key==='Escape'&&!e.defaultPrevented)closeSend();
  else if(e.key==='a'&&(e.metaKey||e.ctrlKey)&&!/^(INPUT|TEXTAREA)$/.test(e.target.tagName)){e.preventDefault();sendAll();}
});
