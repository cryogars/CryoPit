// THE PHOTOGRAPHS OF A LAYER STAY WITH IT
// A photograph is filed under its layer's depths, and depths get corrected. So
// each row of Stratigraphy remembers under which its photographs are (data-at,
// "62 45") and keeps them while it is typed into. Archive files them under the
// depths the row has then (layer_photos.py). A row that takes the depths another
// one had is told apart from it: "62 45 +".
const _depthKey=(top,bottom)=>top==null||bottom==null?'':`${+top} ${+bottom}`;
const _keyDepths=key=>{const [top,bottom]=key?key.split(' ').map(Number):[null,null];return{top,bottom};};
const _layerName=l=>l.top==null||l.bottom==null?'No depth':`${+l.top}–${+l.bottom} cm`;
const _layerTrs=()=>[...document.querySelectorAll('#sb tr:not(.lp-row)')];
function _layerBounds(tr){
  const ins=tr.querySelectorAll('input[type=number]');
  const top=num(ins[0]?.value),bot=num(ins[1]?.value);
  return (top===null||bot===null||top<=bot)?null:{top,bottom:bot};
}
const _typedKey=tr=>{const b=_layerBounds(tr);return b?_depthKey(b.top,b.bottom):'';};
const _rowAt=key=>key?_layerTrs().find(tr=>tr.dataset.at===key):undefined;
// Where a row's photographs are: where it remembers, else under its depths,
// unless another row's are there.
function _rowKey(tr){
  if(tr.dataset.at)return tr.dataset.at;
  const key=_typedKey(tr);
  return _rowAt(key)?'':key;
}
// Before its first photograph is chosen.
function layerMark(tr){
  if(!tr.dataset.at){let key=_typedKey(tr);while(_rowAt(key))key+=' +';tr.dataset.at=key;}
  return tr.dataset.at;
}
// All there are, by where they are: {key: [stored, waiting here, waiting elsewhere]}.
function layerPhotos(stored=_attachInfo.attachments||[]){
  const own=new Set(_layerTrs().map(tr=>tr.dataset.at)),by=new Map();
  const put=(key,kind,x)=>{if(!by.has(key))by.set(key,[[],[],[]]);by.get(key)[kind].push(x);};
  stored.forEach(a=>{if(a.category==='stratigraphy')put(_depthKey(a.top_cm,a.bottom_cm),0,a);});
  _pendingAttach.stratigraphy.forEach(it=>put(own.has(it.key)?it.key:_depthKey(it.top,it.bottom),1,it));
  _serverPendingFor('stratigraphy').forEach(x=>put(_depthKey(x.top_cm,x.bottom_cm),2,x));
  return by;
}
// A layer was typed into, removed or put back: its photographs are named by the
// depths it has now.
function layersChanged(){refreshLayerCams();refreshLayerPhotos();paintAttachList();}
// The depths to show for a key: those its row has now, once they are whole.
const layerDepths=key=>{const tr=_rowAt(key);return tr&&_layerBounds(tr)||_keyDepths(key);};

// ---- the form is filled in, from the archive or from a draft, which kept it
function rememberLayers(at){
  _layerTrs().forEach((tr,i)=>{
    const key=at?at[i]:_typedKey(tr);
    if(key&&!_rowAt(key))tr.dataset.at=key;
  });
}
const layersAt=()=>layerRows().map(([tr])=>tr.dataset.at||'');
// A pasted table can have the layers in other rows than before. The photographs
// go where their depths are now; where they are nowhere, they stay in their row.
// Returns what puts it back.
function layersPasted(paste){
  const rows=_layerTrs(),was=rows.map(tr=>tr.dataset.at||'');
  paste();
  const all=_layerTrs(),is=all.map(_typedKey);
  rows.forEach(tr=>{delete tr.dataset.at;});
  const take=(tr,at)=>{if(tr&&at&&!tr.dataset.at&&!_rowAt(at))tr.dataset.at=at;};
  was.forEach(at=>{if(at)take(all[is.indexOf(at.replace(/ \+/g,''))],at);});
  was.forEach((at,i)=>take(rows[i],at));
  return()=>rows.forEach((tr,i)=>{if(was[i])tr.dataset.at=was[i];else delete tr.dataset.at;});
}

// ---- Archive
// The depths to send for one that waits here.
const queuedDepths=it=>_rowAt(it.key)?layerDepths(it.key):{top:it.top,bottom:it.bottom};
let _sentLayers=[];   // each row as it was sent
// [top, bottom, top, bottom] of each layer whose photographs are filed elsewhere.
function layerMoves(){
  _sentLayers=_layerTrs().map(tr=>({tr,at:tr.dataset.at||'',to:_layerBounds(tr)}));
  return _sentLayers.filter(({at,to})=>at&&to&&!at.includes('+')&&at!==_depthKey(to.top,to.bottom))
    .map(({at,to})=>{const was=_keyDepths(at);return[was.top,was.bottom,to.top,to.bottom];});
}
// It is in the archive: they are under the depths that were sent.
async function layersArchived(){
  const sent=_sentLayers.filter(l=>l.to),now=new Map(sent.map(({at,to})=>[at,to]));
  _sentLayers=[];
  sent.forEach(({tr})=>{delete tr.dataset.at;});
  sent.forEach(({tr,to})=>{const key=_depthKey(to.top,to.bottom);if(!_rowAt(key))tr.dataset.at=key;});
  [...(_attachInfo.attachments||[]),...(_attachInfo.uploads||[])].forEach(a=>{
    const to=a.category==='stratigraphy'&&now.get(_depthKey(a.top_cm,a.bottom_cm));
    if(to){a.top_cm=to.top;a.bottom_cm=to.bottom;}
  });
  for(const it of _pendingAttach.stratigraphy){
    const to=it.key&&now.get(it.key);if(!to)continue;
    it.top=to.top;it.bottom=to.bottom;it.key=_depthKey(to.top,to.bottom);
    await updateQueuedAttachment(it,'stratigraphy').catch(()=>{});
  }
}
// The server says where each belongs that waits here: the depth of its layer may
// have been corrected on another device.
function layersElsewhere(uploads){
  uploads.forEach(u=>{
    const it=_pendingAttach.stratigraphy.find(x=>x.queue_id===u.queue_id);
    if(it&&!_rowAt(it.key)){it.top=u.top_cm;it.bottom=u.bottom_cm;it.key=_depthKey(u.top_cm,u.bottom_cm);}
  });
}
