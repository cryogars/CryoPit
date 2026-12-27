/** Browser tests: manifest handoff and explicit server cancellation. */
import fs from 'node:fs';
import vm from 'node:vm';
import { webcrypto } from 'node:crypto';

let passed=0;
function check(cond,label){if(!cond)throw new Error(`FAIL ${label}`);passed++;console.log('PASS',label);}

const rows=new Map(),kept=new Map();   // what is known about a photo, and its bytes
const adapter={
  async open(){return true;},
  async getByContext(key){return [...rows.values()].filter(r=>r.context_key===key).map(r=>({...r}));},
  async put(r,b){rows.set(r.queue_id,{...rows.get(r.queue_id),...r});if(b)kept.set(r.queue_id,b);},async bytes(id){return kept.get(id)||null;},async del(id){rows.delete(id);kept.delete(id);},
  async clearContext(key){for(const [id,r] of rows)if(r.context_key===key)rows.delete(id);},
  async rebind(oldKey,newKey){for(const [id,r] of rows)if(r.context_key===oldKey)rows.set(id,{...r,context_key:newKey});},
};
const storage=new Map();
let cancelOk=true,cancelCalls=[];
const context={
  console,Blob,File,crypto:webcrypto,setTimeout,clearTimeout,Date,Uint8Array,
  cryopitOutboxAdapter__test:adapter,
  _loaded_site_id:null,_pendingAttach:{sheet:[],pitwall:[],stratigraphy:[]},
  _attachInfo:{maxBytes:10*1024*1024},API:'',
  localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,String(v)),removeItem:k=>storage.delete(k)},
  navigator:{storage:{async persisted(){return true;},async persist(){return true;},async estimate(){return{quota:1e9,usage:0};}}},
  document:{getElementById(){return null;},querySelectorAll(){return[];}},refreshAttachUI(){},repaintAttachmentQueue(){},
  attachMsg(){},
  async fetch(url,opts){cancelCalls.push({url,opts});return{ok:cancelOk,status:cancelOk?200:503,async json(){return cancelOk?{ok:true,cancelled:true}:{ok:false,msg:'server unavailable'};}};},
};
vm.createContext(context);
// 00_core.js (the CSRF-aware apiFetch) is not loaded here: route apiFetch to
// the stubbed fetch, looked up at call time so a test can swap it.
vm.runInContext('var apiFetch=(path,options)=>fetch(path,options);',context);
vm.runInContext(fs.readFileSync('cryopit/static/js/83_layer_photos.js','utf8'),context,{filename:'83_layer_photos.js'});
vm.runInContext(fs.readFileSync('cryopit/static/js/84_attachment_outbox.js','utf8'),context,{filename:'84_attachment_outbox.js'});
await context.initAttachmentOutbox();
const file=new File([new Uint8Array([1,2,3,4])],'layer.jpg',{type:'image/jpeg'});
await context.queueAttachmentFiles('stratigraphy',[file],{top:50,bottom:49,key:'050-049cm'});
const manifest=context.attachmentUploadManifest();
check(manifest.length===1,'durable queue produces one archive manifest row');
check(manifest[0].queue_id===context._pendingAttach.stratigraphy[0].queue_id,'manifest preserves queue_id');
check(manifest[0].category==='stratigraphy'&&manifest[0].top_cm===50&&manifest[0].bottom_cm===49,'manifest preserves category and layer interval');
check(manifest[0].sha256?.length===64&&manifest[0].size_bytes===4,'manifest carries checksum and size');

context._loaded_site_id='site-8';
await context.bindAttachmentQueueToSite('site-8');
const item=context._pendingAttach.stratigraphy[0];
cancelOk=false;
let removed=await context.removeQueuedAttachment(item,'stratigraphy');
check(removed===false&&rows.size===1&&context._pendingAttach.stratigraphy.length===1,'failed server cancellation keeps the durable local file');
cancelOk=true;
removed=await context.removeQueuedAttachment(item,'stratigraphy');
check(removed===true&&rows.size===0&&context._pendingAttach.stratigraphy.length===0,'confirmed cancellation removes the local outbox row');
check(cancelCalls.at(-1).url.includes('/api/attachment-queue/site-8/')&&cancelCalls.at(-1).url.endsWith('/cancel'),'cancellation targets site_id and queue_id');

// If the upload succeeded but its response was lost, cancellation correctly
// refuses to delete the stored attachment; that refusal still confirms the
// local recovery copy is safe to remove.
await context.queueAttachmentFiles('pitwall',[new File([new Uint8Array([8,8])],'stored.jpg',{type:'image/jpeg'})]);
await context.bindAttachmentQueueToSite('site-8');
context.fetch=async()=>({ok:false,status:409,async json(){return{ok:false,stored:true,msg:'already stored'};}});
const storedItem=context._pendingAttach.pitwall[0];
removed=await context.removeQueuedAttachment(storedItem,'pitwall');
check(removed===true&&rows.size===0,'server-confirmed stored attachment allows local recovery copy cleanup');

// Bulk discard cancels/removes each item individually. A later cancellation
// failure keeps only the unresolved local blob instead of erasing the queue.
await context.queueAttachmentFiles('pitwall',[
  new File([new Uint8Array([9])],'discard-a.jpg',{type:'image/jpeg'}),
  new File([new Uint8Array([10])],'discard-b.jpg',{type:'image/jpeg'})
]);
await context.bindAttachmentQueueToSite('site-8');
let bulkCall=0;
context.fetch=async()=>{bulkCall++;return bulkCall===1
  ?{ok:true,status:200,async json(){return{ok:true,cancelled:true};}}
  :{ok:false,status:503,async json(){return{ok:false,msg:'server unavailable'};}};};
let discardFailed=false;
try{await context.discardAttachmentQueue();}catch(e){discardFailed=true;}
check(discardFailed,'bulk discard reports an unresolved server cancellation');
check(context._pendingAttach.pitwall.length===1&&context._pendingAttach.pitwall[0].file.name==='discard-b.jpg','bulk discard retains only the unresolved local photograph');
rows.clear();context._pendingAttach.pitwall.length=0;

// The archive button registers metadata before it sends the form payload.
let sent=null;
const apiContext={
  console,setTimeout,clearTimeout,AbortController,API:'',_archiveBusy:false,_loaded_site_id:null,_loaded_revision_id:null,_newSiteId:null,_attachmentUuid:()=>'new-pit',
  async awaitAttachmentQueueReady(){},attachmentUploadManifest(){return[{queue_id:'q'}];},layerMoves(){return[[62,45,62,40]];},
  validate(){return{p:{meta:{pit_id:'P'}},e:[]};},_archive(p){sent=p;},
  document:{getElementById(){return null;}},window:{},localStorage:{},location:{},
};
vm.createContext(apiContext);
vm.runInContext('var apiFetch=(path,options)=>fetch(path,options);',apiContext);
vm.runInContext(fs.readFileSync('cryopit/static/js/60_api.js','utf8'),apiContext,{filename:'60_api.js'});
apiContext.validate=()=>({p:{meta:{pit_id:'P'}},e:[]});
apiContext.confirmDate=async()=>true;   // the date is not what is tested here
apiContext._archive=p=>{sent=p;};
apiContext.writeDraft=()=>{};
await apiContext.doArchive();
check(sent&&sent.attachment_manifest?.[0].queue_id==='q','Archive sends the expected-photo manifest with the pit payload');
check(sent.new_site_id==='new-pit','and the identity that the form gave its new pit');
check(sent.photo_moves.layers.length===1&&sent.photo_moves.since===null,'and which layers have another depth now, since the version it opened');

// A pending expectation from another/lost browser remains visible after loading.
const listEl={innerHTML:''},countEl={textContent:''},pipEl={classList:{toggle(){}}};
const uiContext={
  console,setTimeout,clearTimeout,API:'',_loaded_site_id:'site-8',
  __LIM_JSON__:{sheet:3,pitwall:6,stratigraphy:20},
  __LIM_TOTAL__:150,__LIM_STRAT__:20,__LIM_BYTES__:10*1024*1024,
  _pendingAttach:{sheet:[],pitwall:[],stratigraphy:[]},
  _attachInfo:{counts:{},limits:{sheet:3,pitwall:6,stratigraphy:20},uploads:[{
    queue_id:'11111111-1111-4111-8111-111111111111',category:'pitwall',filename:'lost.jpg',status:'pending'
  }],stratPerLayer:20,total:150},
  INST:[],esc:s=>String(s),syncChecklistFromEvidence(){},renderAttachmentOutboxState(){},
  refreshLayerCams(){},loadAttachList(){uiContext.loaded=(uiContext.loaded||0)+1;},setst(){},attachMsg(msg,kind){uiContext.lastMsg={msg,kind};},num:v=>Number(v),
  async askFirst(){return true;},
  async fetch(url,opts){(uiContext.deleteCalls=uiContext.deleteCalls||[]).push({url,opts});return{ok:true,status:200,async json(){return{ok:true,deleted:true};}};},
  document:{
    getElementById(id){return id==='attach-list'?listEl:id==='att-cnt'?countEl:id==='p11'?pipEl:null;},
    querySelector(){return null;},querySelectorAll(){return[];},createElement(){return{};}
  },window:{addEventListener(){}},
};
vm.createContext(uiContext);
vm.runInContext('var apiFetch=(path,options)=>fetch(path,options);',uiContext);
vm.runInContext(fs.readFileSync('cryopit/static/js/83_layer_photos.js','utf8'),uiContext,{filename:'83_layer_photos.js'});
vm.runInContext(fs.readFileSync('cryopit/static/js/85_attachments.js','utf8'),uiContext,{filename:'85_attachments.js'});
vm.runInContext(`_attachInfo={counts:{},limits:{sheet:3,pitwall:6,stratigraphy:20},uploads:[{
  queue_id:'11111111-1111-4111-8111-111111111111',category:'pitwall',filename:'lost.jpg',status:'pending'
}],stratPerLayer:20,total:150};`,uiContext);
uiContext.renderAttachList({attachments:[],counts:{},limits:{sheet:3,pitwall:6,stratigraphy:20}});
check(listEl.innerHTML.includes('in another browser'),'server-only expected photo is visible in the attachment UI');
check(countEl.textContent.includes('1 in another browser'),'attachment summary reports server-only expectations');

vm.runInContext(`_pendingAttach.pitwall=[{file:{name:'queued.jpg'},status:'queued',key:''}];`,uiContext);
uiContext.renderAttachList({attachments:[],counts:{},limits:{sheet:3,pitwall:6,stratigraphy:20}});
check(listEl.innerHTML.includes('queued.jpg'),'durably queued photo remains visible as a pending chip');
check(!listEl.innerHTML.includes('safely queued'),'normal queued chip has no redundant success label');
vm.runInContext(`_pendingAttach.pitwall=[{file:{name:'memory.jpg'},status:'volatile',key:''}];`,uiContext);
uiContext.renderAttachList({attachments:[],counts:{},limits:{sheet:3,pitwall:6,stratigraphy:20}});
check(listEl.innerHTML.includes('keep this page open'),'non-durable queue state remains explicit');
vm.runInContext(`_pendingAttach.pitwall=[];`,uiContext);

uiContext.renderAttachList({attachments:[{attachment_id:7,category:'pitwall',filename:'stored.jpg',storage_status:'stored',v:'abc'}],counts:{pitwall:1},limits:{sheet:3,pitwall:6,stratigraphy:20}});
check(listEl.innerHTML.includes('src="/api/attachment/site-8/7?v=abc&small"')&&listEl.innerHTML.includes('data-full="/api/attachment/site-8/7?v=abc"'),
      'a stored photo shows its small picture and opens whole');
check(listEl.innerHTML.includes('data-name="stored.jpg"')&&listEl.innerHTML.includes('onclick="deleteStoredAttachment(7,this.dataset.name)"'),'stored attachment renders an explicit delete control');
await uiContext.deleteStoredAttachment('7','stored.jpg');
check(uiContext.deleteCalls.some(c=>c.url==='/api/attachment/site-8/7/delete'&&c.opts?.method==='POST'),'stored attachment deletion targets immutable site and attachment IDs');
check(uiContext.deleteCalls.some(c=>c.url==='/api/attachments/site-8'),'successful deletion refreshes the server attachment list');

// Layer photographs show in Attachments too, by layer from the surface down.
{
  const layer=(id,top,bottom,x={})=>({attachment_id:id,category:'stratigraphy',filename:`s${id}.jpg`,top_cm:top,bottom_cm:bottom,storage_status:'stored',v:'v',...x});
  uiContext.renderAttachList({attachments:[layer(1,40,20),layer(2,100,60.5),layer(3,40,20,{storage_status:'missing'}),
    {attachment_id:4,category:'sheet',filename:'sheet.pdf',storage_status:'stored',v:'v'}],counts:{},limits:{sheet:3,pitwall:6,stratigraphy:20}});
  const h=listEl.innerHTML,at=t=>h.indexOf(t);
  check(at('100–60.5 cm')>0&&at('100–60.5 cm')<at('/2?v')&&at('/2?v')<at('40–20 cm')&&at('40–20 cm')<at('/1?v'),'each under its own layer, the surface first');
  check(h.includes('missing file')&&!h.includes('/3?v'),'a file that is gone says so and asks for no picture');
  check(h.includes('data-full="/api/attachment/site-8/4?v=v"')&&!h.includes('/4?v=v&small'),'a PDF opens but has no picture');
}

console.log(`${passed} browser manifest tests passed`);
