/** Upload lifecycle: failed server writes stay durable; confirmed
 * writes (including byte duplicates) remove the local outbox entry. */
import fs from 'node:fs';
import vm from 'node:vm';
import { webcrypto } from 'node:crypto';

let passed=0;
function check(cond,label){if(!cond)throw new Error(`FAIL ${label}`);passed++;console.log('PASS',label);}
const rows=new Map(),kept=new Map();   // what is known about a photo, and its bytes
const adapter={
  async open(){},async getByContext(k){return [...rows.values()].filter(r=>r.context_key===k).map(r=>({...r}));},
  async put(r,b){if(!b&&!rows.has(r.queue_id))return;rows.set(r.queue_id,{...rows.get(r.queue_id),...r});if(b)kept.set(r.queue_id,b);},async bytes(id){return kept.get(id)||null;},async del(id){rows.delete(id);kept.delete(id);},
  async clearContext(k){for(const[id,r]of rows)if(r.context_key===k)rows.delete(id);},
  async rebind(a,b){for(const[id,r]of rows)if(r.context_key===a)rows.set(id,{...r,context_key:b});},
};
const local=new Map();
let reply={ok:false,msg:'server refused'};
let shownWith=null;   // photos still waiting when the top bar's state was last set
const context={
  _openingPit:false,refreshArchiveState(){shownWith=vm.runInContext('_pendingTotal()',context);},
  console,Blob,File,FormData,crypto:webcrypto,setTimeout,clearTimeout,Date,Uint8Array,
  cryopitOutboxAdapter__test:adapter,_loaded_site_id:'site-1',API:'',
  localStorage:{getItem:k=>local.get(k)||null,setItem:(k,v)=>local.set(k,String(v)),removeItem:k=>local.delete(k)},
  navigator:{storage:{async persisted(){return true;},async persist(){return true;},async estimate(){return{quota:1e9,usage:0};}}},
  document:{getElementById(){return null;},querySelector(){return null;},querySelectorAll(){return[];}},
  addEventListener(){},
  fetchErr:e=>'error: '+e.message,
  fetch:async()=>({ok:!!reply.ok,status:reply.ok?200:409,headers:{get:()=>null},json:async()=>reply}),
  setst(){},attachMsg(){},syncChecklistFromEvidence(){},refreshStatusGlyphs(){},
  refreshLayerCams(){},tick(){},num:v=>Number(v),esc:s=>String(s),
};
context.window=context;
vm.createContext(context);
// 00_core.js (the CSRF-aware apiFetch) is not loaded here: route apiFetch to
// the stubbed fetch, looked up at call time so a test can swap it.
vm.runInContext('var apiFetch=(path,options)=>fetch(path,options);',context);
// The Retry-After reader lives in 00_core.js beside apiFetch; load just it.
const core=fs.readFileSync('cryopit/static/js/00_core.js','utf8');
vm.runInContext(core.match(/^function retryAfterSeconds[\s\S]*?^}$/m)[0],context,{filename:'00_core.js'});
let attach=fs.readFileSync('cryopit/static/js/85_attachments.js','utf8')
  .replace('__LIM_JSON__','{"pitwall":6,"sheet":3,"stratigraphy":20}')
  .replace('__LIM_TOTAL__','150').replace('__LIM_STRAT__','20').replace('__LIM_BYTES__',String(10*1024*1024));
vm.runInContext(fs.readFileSync('cryopit/static/js/83_layer_photos.js','utf8'),context,{filename:'83_layer_photos.js'});
vm.runInContext(attach,context,{filename:'85_attachments.js'});
vm.runInContext(fs.readFileSync('cryopit/static/js/84_attachment_outbox.js','utf8'),context,{filename:'84_attachment_outbox.js'});
// Avoid background attachment-list fetches; this test isolates the outbox/upload contract.
context.loadAttachList=()=>{};context.refreshAttachUI=()=>{};context.refreshLayerCams=()=>{};
await context.initAttachmentOutbox();
await context.queueAttachmentFiles('pitwall',[new File([new Uint8Array([1,3,5])],'wall.jpg',{type:'image/jpeg'})]);
check(rows.size===1,'setup stores one durable queued file');
check(shownWith===1,'adding a photo updates the top bar: it is not archived yet');
// A 429 is flow control, not rejection. Keep the bytes queued and schedule an
// automatic retry rather than frightening the field user with a failed state.
let automaticRetryMs=null;
context.setTimeout=(fn,ms)=>{automaticRetryMs=ms;return 1;};
context.clearTimeout=()=>{};
context.fetch=async()=>({ok:false,status:429,headers:{get:n=>n==='Retry-After'?'7':null},json:async()=>({ok:false,msg:'Too many requests; retry shortly.'})});
let result=await context.flushPendingAttachments();
check(result.throttled===true&&result.queued===1&&result.failed===0,'429 remains queued rather than failed');
check(rows.size===1&&vm.runInContext('_pendingAttach.pitwall[0].status',context)==='waiting','429 preserves durable queued state');
check(automaticRetryMs===7000,'429 Retry-After schedules automatic retry');

reply={ok:false,msg:'server refused'};
context.fetch=async()=>({ok:false,status:409,headers:{get:()=>null},json:async()=>reply});
result=await context.flushPendingAttachments();
check(result.failed===1,'server rejection is reported as pending failure');
check(rows.size===1,'server rejection keeps IndexedDB row');
check(vm.runInContext('_pendingAttach.pitwall[0].status',context)==='failed','server rejection marks visible item failed');

reply={ok:true,attachment_id:'att-1'};
context.fetch=async()=>({ok:true,status:200,headers:{get:()=>null},json:async()=>reply});
result=await context.flushPendingAttachments();
check(result.done===1,'retry can upload the failed item');
check(rows.size===0 && vm.runInContext('_pendingAttach.pitwall.length',context)===0,'confirmed upload deletes local queue copies');
check(shownWith===0,'the last photo to arrive updates the top bar: the pit is archived');

await context.queueAttachmentFiles('pitwall',[new File([new Uint8Array([2,4,6])],'dup.jpg',{type:'image/jpeg'})]);
reply={ok:true,duplicate:true,attachment_id:'att-existing'};
result=await context.flushPendingAttachments();
check(result.duplicates.length===1,'server duplicate confirmation is surfaced');
check(rows.size===0 && vm.runInContext('_pendingAttach.pitwall.length',context)===0,'confirmed duplicate also clears local outbox');

// Taken off with × in another tab, or here with the answer lost: it is not sent
// for ever, and is no failure.
await context.queueAttachmentFiles('pitwall',[new File([new Uint8Array([3,3])],'gone.jpg',{type:'image/jpeg'})]);
reply={ok:false,cancelled:true,msg:'This photo was removed.'};
context.fetch=async()=>({ok:false,status:409,headers:{get:()=>null},json:async()=>reply});
result=await context.flushPendingAttachments();
check(result.gone===1&&result.failed===0&&!result.rejected.length,'a photo that was taken off elsewhere is no failure');
check(rows.size===0 && vm.runInContext('_pendingAttach.pitwall.length',context)===0,'and it is off this page and its outbox too');

await context.queueAttachmentFiles('pitwall',[new File([new Uint8Array([7,7])],'network.jpg',{type:'image/jpeg'})]);
context.fetch=async()=>{throw new Error('offline');};
result=await context.flushPendingAttachments();
check(result.failed===1 && rows.size===1,'network failure retains durable queue row');
check(vm.runInContext('_pendingAttach.pitwall[0].error',context).includes('offline'),'network failure retains useful error');

// The photos were on a camera's card, and it is out. One of them this browser did not store either.
context.fetch=async()=>({ok:true,status:200,headers:{get:()=>null},json:async()=>({ok:true})});
await context.discardAttachmentQueue();
const card=(n,name)=>{const f=new File([new Uint8Array([5,n])],name,{type:'image/jpeg'});let reads=0;f.arrayBuffer=async()=>{if(reads++)throw new Error('NotFoundError');return new Uint8Array([5,n]).buffer;};return f;};
await context.queueAttachmentFiles('pitwall',[card(1,'one.jpg'),card(2,'two.jpg'),card(3,'three.jpg')]);
kept.delete(vm.runInContext('_pendingAttach.pitwall[1].queue_id',context));
const arrived=[],listed={uploads:[{queue_id:vm.runInContext('_pendingAttach.pitwall[1].queue_id',context),status:'pending'}]};
context.fetch=async(url,o)=>{if(!o||!o.body)return{ok:true,status:200,headers:{get:()=>null},json:async()=>listed};const f=o.body.get('file');arrived.push([f.name,f.type,[...new Uint8Array(await f.arrayBuffer())]]);return{ok:true,status:200,headers:{get:()=>null},json:async()=>({ok:true})};};
result=await context.flushPendingAttachments();
check(JSON.stringify(arrived)==='[["one.jpg","image/jpeg",[5,1]],["three.jpg","image/jpeg",[5,3]]]','the photos of a card that is out are sent from the browser\u2019s copy');
check(result.done===2&&result.failed===1&&result.rejected[0].name==='two.jpg'&&/no longer be read/.test(result.rejected[0].msg),'one that cannot be read holds up no other');

// Two tabs: the other one has sent this photo, and taken the next one off.
context.fetch=async()=>({ok:true,status:200,headers:{get:()=>null},json:async()=>({ok:true})});
await context.discardAttachmentQueue();
await context.queueAttachmentFiles('pitwall',[card(8,'sent.jpg'),card(9,'off.jpg')]);
const [sentId,offId]=vm.runInContext('_pendingAttach.pitwall.map(x=>x.queue_id)',context);
for(const id of [sentId,offId]){rows.delete(id);kept.delete(id);}
context.fetch=async()=>({ok:true,status:200,headers:{get:()=>null},json:async()=>({uploads:[{queue_id:sentId,status:'stored'}]})});
result=await context.flushPendingAttachments();
check(result.duplicates.length===1&&result.gone===1&&result.failed===0&&vm.runInContext('_pendingTotal()',context)===0,'what another tab sent or took off waits here no longer');

console.log(`${passed} attachment upload/outbox tests passed`);
