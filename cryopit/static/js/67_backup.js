// BACKUP
// The top bar says in a pit that it is archived and, in the same place on Home,
// that the pits are backed up. Its button opens the Backup page: where the copies
// are kept, and what other computers have that is not here. backup_folder.py does
// the work; this asks how it goes, and only while someone looks at Home.
let _bk=null,_bkTimer=null;   // the last answer of /api/backup, and when to ask again
let _bkAdded;                 // the last adding that was told about
let _bkChoosing;              // the place just pressed, until the server answers
let _bkAuto;                  // and what the switch was just set to
let _bkFolder=null;           // the folder "Another folder" is looking into

const _bkEl=id=>document.getElementById(id);
const _bkPits=n=>`${n} pit${n===1?'':'s'}`;
const _bkStep=({done,of})=>`${Math.min(done+1,of)} of ${of}`;
const _bkOpen=()=>_bkEl('workspace').classList.contains('in-backup');
const _bkOn=()=>!!_bk&&!!_bk.state&&_bk.state!=='none';

async function refreshBackup(){
  clearTimeout(_bkTimer);
  try{
    const r=await apiFetch('/api/backup'+(_bkOpen()?'?places=1':''));
    if(r.ok){_bk=await r.json();renderBackup();}
  }catch(e){}   // CryoPit is closed: whatever is pressed next says so
  if(!_bkOn())return;
  const busy=_bk.state==='copying'||(_bk.wishes||[]).length;
  clearTimeout(_bkTimer);
  _bkTimer=setTimeout(_bkAgain,busy?500:_bkOpen()?1500:3000);   // a drive just plugged in shows in seconds
}
function _bkAgain(){if(!document.hidden&&document.body.classList.contains('workspace-open'))refreshBackup();}
document.addEventListener('visibilitychange',_bkAgain);

async function _bkPost(path,body){
  try{
    // Up to two minutes: a Mac first asks the person whether CryoPit may use the drive.
    const r=await (await post('/api/backup/'+path,body,120000)).json();
    if(!r.ok)toast(r.msg,'err');
  }catch(e){toast(fetchErr(e),'err');}
  _bkChoosing=_bkAuto=undefined;
  await refreshBackup();
}

// ---- the button in the top bar
function renderBackup(){
  const btn=_bkEl('backup-btn');if(!btn||!_bkOn())return;
  const {state,waiting,here}=_bk,off=state==='off',busy=state==='copying';
  btn.hidden=state==='starting'||(off&&!here);
  btn.dataset.state=off?'off':busy?'busy':state==='problem'?'stuck':waiting?'wait':'done';
  _bkText(_bkEl('backup-say'),off?'Back up':busy?(_bk.of>1?`Backing up ${_bkStep(_bk)}`:'Backing up')
    :waiting?`${_bkPits(waiting)} not backed up`:state==='problem'?'Check backup':'Backed up');
  _bkEl('lib-restore').hidden=!here;
  if(_bkOpen())_renderBackupPage();
  _renderOffers();
  const added=_bk.added;
  if(added&&_bkAdded!==undefined&&_bkAdded!==added.id)_tellAdded(added);
  _bkAdded=added?added.id:null;
}
function _bkText(el,text){if(el.textContent!==text)el.textContent=text;}

function openBackup(){
  _bkFolder=null;
  openHomePage('backup-view','in-backup');
  if(_bkOn())_renderBackupPage();
  refreshBackup();
}
function closeBackup(){closeHomePage();_bkEl('backup-btn').focus();}
function backupAuto(on){_bkAuto=on;_renderBackupPage();_bkPost('auto',{on});}
// Only where CryoPit does not copy by itself.
function backupNow(){_bkEl('backup-now').disabled=true;_bkPost('now',{});}

// Rows stay in place while what they say changes, so that asking again takes
// away neither the focus nor a press.
function _bkRows(box,items,make,say){
  const old=new Map([...box.children].map(row=>[row.dataset.key,row]));
  items.forEach((item,i)=>{
    let row=old.get(item.key);
    if(row)old.delete(item.key);
    else{row=make(item);row.dataset.key=item.key;}
    say(row,item);
    if(box.children[i]!==row)box.insertBefore(row,box.children[i]||null);
  });
  old.forEach(row=>row.remove());
}
function _bkNew(tag,cls,html=''){
  const el=document.createElement(tag);el.className=cls;el.innerHTML=html;
  if(tag==='button')el.type='button';
  return el;
}
const _BK_COPY='<span class="bk-copy"><strong></strong><span class="bk-sub"></span></span>';
function _bkSay(row,name,sub){
  _bkText(row.querySelector('strong'),name);
  const el=row.querySelector('.bk-sub');_bkText(el,sub);el.hidden=!sub;
}
const _bkTitle=p=>[p.site,p.date].filter(Boolean).join(' · ');

// ---- the Backup page
function _renderBackupPage(){
  _bkEl('backup-note').hidden=!_bk.here;_bkEl('backup-note-away').hidden=!!_bk.here;
  const auto=_bkAuto??_bk.auto,off=_bk.state==='off',now=_bkEl('backup-now');
  _bkEl('backup-switch').checked=auto;_bkEl('backup-auto').hidden=off||!_bk.here||!!_bkFolder;
  now.hidden=auto||off;now.disabled=!['done','problem'].includes(_bk.state);
  _renderPlaces(_bkEl('backup-places'));
  _renderPicker(_bkEl('backup-picker'));
  const left=_bk.not_copied||[],sources=_bk.sources||[];
  _bkEl('backup-left').hidden=!left.length;
  _bkRows(_bkEl('backup-left-list'),left.map(p=>({...p,key:p.site_id})),p=>{
    const row=_bkNew('button','bk-row bk-press',_BK_COPY);row.onclick=()=>loadPit(p.site_id,p.site);return row;
  },(row,p)=>_bkSay(row,_bkTitle(p),p.message));
  _bkEl('backup-others').hidden=!sources.length;
  _renderSources(_bkEl('backup-others-list'),sources,true);
}
function _bkDay(iso){
  const at=new Date(iso),day=d=>new Date(d.getFullYear(),d.getMonth(),d.getDate()),pad=n=>String(n).padStart(2,'0');
  const ago=Math.round((day(new Date())-day(at))/864e5);
  return ago===0?'today':ago===1?'yesterday':`${at.getFullYear()}-${pad(at.getMonth()+1)}-${pad(at.getDate())}`;
}
function _bkWhen(iso){return `${_bkDay(iso)} at ${new Date(iso).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'})}`;}
// What the chosen place's row says under its name, and at its end.
function _placeSays(){
  const {state,pits,waiting,place,saved_at:at,message,auto}=_bk,all=_bkPits(pits)+(at?`, ${_bkWhen(at)}`:'');
  if(state==='starting')return['',''];
  if(state==='copying')return[_bkPits(pits),_bk.of>1?_bkStep(_bk):'Copying'];
  if(state==='away'||state==='strange')return[waiting?`${_bkPits(waiting)} to copy${auto?' when it is back':''}`:all,'Not connected'];
  if(state==='problem')return[message||`${_bkPits(waiting)} could not be copied. See below.`,''];
  if(waiting)return[`${_bkPits(waiting)} to copy`,''];
  return[all+(place.kind==='cloud'?'. Uploads when this computer is online.'
    :place.kind==='folder'?'. On this computer’s own disk, so lost with it.':''),'Backed up'];
}
function _renderPlaces(box){
  const {here,place,places,state}=_bk;
  if(here&&!places)return;   // the first answer did not list them; the next one does
  const rows=here?places.map(p=>({...p,key:(p.connected?'':'away ')+p.path}))
    :place?[{...place,chosen:true,fixed:true,key:'place'}]:[];
  if(here){
    if(!places.some(p=>p.kind==='drive'))rows.push({key:'hint',kind:'hint'});
    rows.push({key:'other',kind:'other'},{key:'off',name:'Off',path:null,chosen:state==='off'});
  }
  box.hidden=!!_bkFolder||!rows.length;
  _bkRows(box,rows,_placeRow,(row,p)=>{
    if(p.kind==='hint'||p.kind==='other')return;
    const now=_bkChoosing!==undefined,chosen=now?p.path===_bkChoosing:!!p.chosen;
    const [sub,end]=chosen&&p.key!=='off'&&!now?_placeSays():[p.kind==='cloud'?'Needs internet':'',''];
    _bkSay(row,p.name+(p.in?` in ${p.in}`:''),sub);
    _bkText(row.querySelector('.bk-end'),end);
    row.classList.toggle('is-chosen',chosen);
    row.classList.toggle('is-bad',chosen&&!now&&state==='problem');
    if(!p.fixed)row.setAttribute('aria-pressed',String(chosen));
  });
}
function _placeRow(p){
  if(p.kind==='hint')return _bkNew('p','bk-row bk-hint','Plug in a USB drive and it appears here.');
  if(p.kind==='other'){
    const row=_bkNew('button','bk-row bk-press bk-other','<span class="bk-copy">Another folder…</span>');
    row.onclick=()=>browseBackup('');return row;
  }
  // Buttons, not a radio group: there an arrow key alone would start copying.
  const row=_bkNew(p.fixed?'div':'button',`bk-row bk-place${p.fixed?'':' bk-press'}`,
    `<i class="ic ic-tick" aria-hidden="true"></i>${_BK_COPY}<span class="bk-end"></span>`);
  if(!p.fixed)row.onclick=()=>{
    if(_bkChoosing!==undefined||row.getAttribute('aria-pressed')==='true')return;
    _bkChoosing=p.path;_renderPlaces(_bkEl('backup-places'));_bkPost('place',{path:p.path});
  };
  return row;
}

// "Another folder": the folders of this computer, one level at a time.
async function browseBackup(path){
  try{
    const d=await (await apiFetch('/api/backup/folders?in='+encodeURIComponent(path))).json();
    if(!d.ok){toast(d.msg,'err');return;}
    _bkFolder=d;_renderBackupPage();
    _bkEl('backup-picker').querySelector('button').focus();
  }catch(e){toast(fetchErr(e),'err');}
}
function _bkLeaveFolders(){
  _bkFolder=null;_renderBackupPage();
  const other=_bkEl('backup-places').querySelector('.bk-other');if(other)other.focus();
}
function _renderPicker(box){
  box.hidden=!_bkFolder;
  if(box._shows===_bkFolder)return;
  box._shows=_bkFolder;box.innerHTML='';
  if(!_bkFolder)return;
  const {path,name,up,folders}=_bkFolder;
  if(path){
    const head=_bkNew('button','bk-row bk-press bk-up','<i class="ic ic-left" aria-hidden="true"></i><span class="bk-copy"><strong></strong></span>');
    head.querySelector('strong').textContent=name;head.setAttribute('aria-label',`Back, out of ${name}`);
    head.onclick=()=>browseBackup(up);box.append(head);
  }
  const list=_bkNew('div','bk-folders');box.append(list);
  folders.forEach(f=>{
    const row=_bkNew('button','bk-row bk-press',`<span class="bk-copy"></span>${_LIB_CHEVRON}`);
    row.firstChild.textContent=f.name;row.onclick=()=>browseBackup(f.path);list.append(row);
  });
  if(!folders.length)list.append(_bkNew('p','bk-row bk-hint','No folders in here.'));
  const foot=_bkNew('div','bk-foot'),cancel=_bkNew('button','bk-btn','Cancel');
  cancel.onclick=_bkLeaveFolders;foot.append(cancel);
  if(path){
    const use=_bkNew('button','bk-btn bk-main','Use this folder');
    use.onclick=()=>{_bkChoosing=path;_bkLeaveFolders();_bkPost('place',{path});};foot.append(use);
  }
  box.append(foot);
  box.onkeydown=e=>{if(e.key==='Escape')_bkLeaveFolders();};
}

// ---- the pits of other computers: all of them on the Backup page, and on Home
// those with something new
function _offerText(s){
  const n=s.new+s.changed;
  if(s.mine&&n)return`${_bkPits(n)} to restore`;
  return [s.new?`${s.new} new pit${s.new===1?'':'s'}`:'',s.changed?`${s.new?s.changed:_bkPits(s.changed)} changed`:'',
    s.arriving?`${s.arriving} still arriving`:''].filter(Boolean).join(', ')
    ||(s.pits?`${_bkPits(s.pits)}, nothing new`:'No pits yet');
}
function _renderSources(box,sources,page){
  _bkRows(box,sources.map(s=>({...s,key:s.id})),s=>{
    const row=_bkNew('div','bk-row',`${_BK_COPY}<button type="button" class="bk-btn bk-main"></button>`
      +(page?'<div class="bk-why" hidden></div>':'<button type="button" class="bk-x" aria-label="Not now" title="Not now"><i class="ic ic-x" aria-hidden="true"></i></button>'));
    row.querySelector('.bk-main').onclick=()=>_bkPost('add',{source:s.id});
    if(!page)row.querySelector('.bk-x').onclick=()=>_bkPost('hide',{source:s.id});
    return row;
  },(row,s)=>{
    const name=s.mine?'This computer’s backup':s.name,n=s.new+s.changed;
    const adding=_bk.adding&&_bk.adding.source===s.id,asked=(_bk.wishes||[]).includes(s.id);
    _bkSay(row,name,page?_offerText(s):`${_offerText(s)} · ${s.place}`);
    const add=row.querySelector('.bk-main');add.hidden=!n&&!asked;add.disabled=asked;
    _bkText(add,adding?_bkStep(_bk.adding):asked?'Waiting':s.mine?'Restore':'Add');
    add.setAttribute('aria-label',adding||asked?`${add.textContent}, from ${name}`:`${s.mine?'Restore':'Add'} ${_bkPits(n)} from ${name}`);
    if(page)_renderLeftOut(row.querySelector('.bk-why'),s);
    else row.querySelector('.bk-x').hidden=asked;
  });
}
// Pits that cannot be added, and why.
function _renderLeftOut(box,s){
  const pits=[...s.blocked];
  if(_bk.added&&_bk.added.source===s.id)_bk.added.left_out.forEach(p=>{
    if(!pits.some(q=>q.site===p.site&&q.date===p.date))pits.push(p);});
  const shows=JSON.stringify(pits);if(box.dataset.shows===shows)return;
  box.dataset.shows=shows;box.hidden=!pits.length;box.innerHTML='';
  pits.forEach(p=>{
    const line=_bkNew('p',''),name=document.createElement('strong');name.textContent=_bkTitle(p);
    line.append(name,' '+p.message);
    if(p.site_id){
      const pick=_bkNew('button','bk-pick','Choose…');pick.setAttribute('aria-label',`Choose which ${_bkTitle(p)} counts`);
      pick.onclick=()=>chooseVersion(s.id,p.site_id);line.append(' ',pick);
    }
    box.append(line);
  });
}
function _renderOffers(){
  const some=(_bk.sources||[]).filter(s=>(_bk.wishes||[]).includes(s.id)||(s.new+s.changed&&!s.hidden));
  _bkEl('lib-offers').hidden=!some.length;
  _renderSources(_bkEl('lib-offers-list'),some,false);
}
function _tellAdded({name,mine,added,updated,of,gone,left_out:left}){
  const n=added+updated,done=mine?'restored':'added';
  const said=!n?'':mine?`${_bkPits(n)} restored.`
    :[added?`${_bkPits(added)} added`:'',updated?`${added?updated:_bkPits(updated)} updated`:''].filter(Boolean).join(', ')+` from ${name}.`;
  if(gone)toast(`${gone} was disconnected. ${n?`${n} of ${_bkPits(of)} ${n===1?'was':'were'}`:'No pits were'} ${done}.`,'err');
  else if(left.length)toast(`${said?said+' ':''}${_bkPits(left.length)} could not be ${done}.`,'err',
    _bkOpen()?{}:{act:'Show',run:openBackup});
  else if(said)toast(said,'ok');
  if(said)pitsChanged();
}
