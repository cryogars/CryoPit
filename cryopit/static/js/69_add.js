// ADD FROM FILE
// Pits someone sent, chosen with Add from file or dropped on Home: the file as it
// came, or what the computer made of it (Safari unpacks what it downloads). It
// goes to CryoPit in pieces, receive.py finds the pits in it, and they are added
// one by one.
const _DEEP=6,_MANY=20000;
const _pieceSize=()=>Math.min(8<<20,_attachInfo.maxBytes);   // whatever its settings, a server takes a photograph at once
let _adding=false;

function chooseFiles(folder){
  if(_adding)return;
  const input=document.getElementById('add-file');
  input.webkitdirectory=!!folder;input.value='';
  input.click();
}
function filesChosen(input){addFiles([...input.files].map(file=>({name:file.webkitRelativePath||file.name,file})));}

// ---- dropping
let _dropT=null;
const _dropHere=()=>ENABLE_EDIT&&!_adding&&!_send&&document.body.classList.contains('workspace-open')&&!document.querySelector('dialog[open]');
function _dropLight(on){
  clearTimeout(_dropT);document.body.classList.toggle('dropping',on);
  if(on)_dropT=setTimeout(()=>_dropLight(false),700);     // no more of it: it left the window
}
const _dragsFiles=e=>[...((e.dataTransfer||{}).types||[])].includes('Files');
document.addEventListener('dragover',e=>{
  if(!_dragsFiles(e))return;
  e.preventDefault();       // or the browser opens the file, and the form is gone
  e.dataTransfer.dropEffect=_dropHere()?'copy':'none';
  _dropLight(_dropHere());
});
document.addEventListener('drop',async e=>{
  if(!_dragsFiles(e))return;
  e.preventDefault();_dropLight(false);
  if(!_dropHere())return;
  // Both are gone after this event, so before anything is awaited.
  const entries=[...e.dataTransfer.items].map(item=>item.webkitGetAsEntry&&item.webkitGetAsEntry()).filter(Boolean);
  const files=[...e.dataTransfer.files].map(file=>({name:file.name,file}));
  try{addFiles(entries.length?await _inFolders(entries):files);}catch(err){mailErr(err);}
});
async function _inFolders(entries){
  const out=[],get=(from,what)=>new Promise((yes,no)=>from[what](yes,no));
  const walk=async(entry,path,deep)=>{
    if(entry.isFile){out.push({name:path+entry.name,file:await get(entry,'file')});return;}
    const reader=entry.createReader();
    for(let some;deep<_DEEP&&out.length<_MANY&&(some=await get(reader,'readEntries')).length;)
      for(const one of some)await walk(one,`${path}${entry.name}/`,deep+1);
  };
  for(const entry of entries)await walk(entry,'',0);
  return out;
}
// What can be a pit: a ZIP, and the folder a cryopit.json is in. The rest of a
// folder stays where it is.
function _pitFiles(files){
  const roots=files.filter(f=>/(^|\/)cryopit\.json$/i.test(f.name)).map(f=>f.name.slice(0,-12));
  return files.filter(f=>/\.zip$/i.test(f.name)||/(^|\/)pits\.json$/i.test(f.name)||roots.some(root=>f.name.startsWith(root)));
}

// ---- adding
async function addFiles(all){
  if(_adding||!all.length)return;
  const files=_pitFiles(all),name=all[0].name.split('/')[0];
  if(!files.length){toast(`There are no pits from CryoPit in ${all.length>1&&!all[0].name.includes('/')?'these files':name}.`,'err',{id:'mail'});return;}
  _adding=true;
  let id;
  try{
    ({id}=await mailStep('/api/add',{}));
    const of=files.reduce((sum,f)=>sum+f.file.size,0),most=_pieceSize();
    let at=0;
    for(const {file} of files)for(let from=0;from<file.size;from+=most){
      _addSay(of>2*most?`Opening ${name} ${Math.floor(100*at/of)}%`:`Opening ${name}…`);
      const piece=file.slice(from,from+most);
      await mailStep(`/api/add/${id}/piece?at=${at}`,piece);
      at+=piece.size;
    }
    await addFound(id,await mailStep(`/api/add/${id}/look`,{files:files.map(f=>[f.name,f.file.size])}));
  }catch(e){mailErr(e);}
  finally{_adding=false;if(id)mailStep(`/api/add/${id}/done`,{}).catch(()=>{});}
}
const _addSay=text=>toast(text,'',{id:'mail',stay:true});
// The pits that were found, one by one. Those changed here and in the copy come
// last: they wait for someone to say which one counts.
async function addFound(id,{pits,left_out:left,deleted}){
  const was=new Map(),both=[];
  let bare=0;
  const add=async(n,keep)=>{
    const r=await mailStep(`/api/add/${id}/pit/${n}`,keep?{keep}:{}),p=pits[n];
    if(r.result==='both'){both.push({...p,...r,n});return;}
    if(r.result==='left'){left.push({...p,message:r.message});return;}
    // twice in what came: it is one pit
    if(!was.has(p.site_id)||was.get(p.site_id)==='already')was.set(p.site_id,r.result);
    bare+=r.photos_left_out;
  };
  for(let n=0;n<pits.length;n++){
    _addSay(pits.length>1?`Adding ${n+1} of ${pits.length}…`:'Adding…');
    await add(n);
  }
  const chosen=[],quiet=()=>document.querySelector('#toasts [data-tid="mail"]')?.remove();
  if(both.length)quiet();
  while(both.length){
    const p=both.shift(),keep=await _keepOne(p);
    if(keep){await add(p.n,keep);chosen.push(p);}
  }
  const many=what=>[...was.values()].filter(result=>result===what).length;
  const added=many('added'),updated=many('updated'),already=many('already');
  if(added+updated||chosen.length)pitsChanged();
  const makers=new Set(pits.map(p=>p.made_on)),from=makers.size===1&&[...makers][0]?` from ${[...makers][0]}`:'';
  const said=[added?`${_bkPits(added)} added`:'',updated?`${added?updated:_bkPits(updated)} updated`:''].filter(Boolean).join(', ');
  const without=bare?`, without ${bare===1?'a photo':`${bare} photos`}`:'';
  if(said)toast(`${said}${from}${without}.`,'ok',{id:'mail'});
  else if(already)toast(already===1?'This pit is here already.':`These ${already} pits are here already.`,'ok',{id:'mail'});
  else if(deleted&&!left.length)toast('The pits in it were deleted on the computer it is from.','err',{id:'mail'});
  else quiet();
  if(left.length)await _tellLeft(left,said||already);
}
async function _tellLeft(left,some){
  const folder=left.some(p=>/(^|\/)cryopit\.json$/i.test(p.name||'')&&/whole folder/.test(p.message));
  const say=await ask({title:some?`${left.length} could not be added`:'Nothing was added',text:_leftText(left),
    main:folder?'Choose the folder…':'OK',stay:folder?'Cancel':''});
  if(folder&&say==='archive'){_adding=false;chooseFiles(true);}
}

// ---- a pit that was changed here and in the copy
function _changedAt(at){        // the database's times are UTC
  const when=_bkWhen(/[zZ]|[+-]\d\d:?\d\d$/.test(at)?at:at.replace(' ','T')+'Z');
  return when[0].toUpperCase()+when.slice(1);
}
// 'here', 'there', or '' for not now.
function _keepOne(p){
  const box=document.getElementById('keep'),el=id=>document.getElementById(id);
  el('keep-title').textContent=_bkTitle(p);
  el('keep-here-when').textContent=_changedAt(p.here);
  el('keep-there-when').textContent=_changedAt(p.there);
  el('keep-there-name').textContent=p.made_on||'The copy';
  const rows=el('keep-rows');rows.innerHTML='';
  p.differs.forEach(({what,here,there})=>{
    const row=document.createElement('tr'),head=document.createElement('th');head.scope='row';head.textContent=what;
    row.append(head,...[here,there].map(value=>{
      const cell=document.createElement('td'),text=_libSpan('keep-value',value||'—');text.title=value;cell.append(text);return cell;}));
    rows.append(row);
  });
  el('keep-more').hidden=!p.more;el('keep-more').textContent=`and ${p.more} more`;
  return new Promise(resolve=>{
    box.returnValue='';
    box.addEventListener('close',()=>resolve(box.returnValue),{once:true});
    box.showModal();
    el('keep-title').focus();
  });
}
// The same, for a copy on a drive (the Backup page).
async function chooseVersion(source,site_id){
  if(_adding)return;
  _adding=true;
  let id;
  try{
    const found=await mailStep('/api/backup/compare',{source,site_id});
    id=found.id;
    await addFound(id,found);
  }catch(e){mailErr(e);}
  finally{_adding=false;if(id)mailStep(`/api/add/${id}/done`,{}).catch(()=>{});refreshBackup();}
}
