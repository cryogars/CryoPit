// Lightweight execution of the real record-mode functions without jsdom.
import fs from 'node:fs';
import vm from 'node:vm';

let pass=0, fail=0;
function check(cond,label){if(cond){pass++;console.log('PASS',label);}else{fail++;console.log('FAIL',label);}}

function el(extra={}){
  return {hidden:false,textContent:'',className:'',disabled:false,children:[],dataset:{},
    classList:{add(){},remove(){},toggle(){},contains(){return false;}},
    setAttribute(){},appendChild(x){this.children.push(x);return x;},
    addEventListener(){},querySelector(){return null;},remove(){},
    // as in the DOM, markup written to innerHTML is what textContent reads
    get innerHTML(){return this._html||'';},
    set innerHTML(v){this._html=String(v);this.textContent=this._html.replace(/<[^>]*>/g,'');},
    ...extra};
}
const els={
  'record-mode':el({hidden:true}), 'record-mode-title':el(),
  'record-mode-detail':el(), 'archive-btn':el({textContent:'Archive'}),
  'post-archive':el({hidden:true}), 'tb-st':el(),
  pitid:el({textContent:''}), tb:el({children:[]}), sb:el({children:[]}),
};
let confirmText=''; let reloaded=false; let populated=null; let fetched=''; let discarded=0; let switched=null;
const context={
  console, setTimeout, clearTimeout, AbortController,
  API:'', ENABLE_EDIT:true, _loaded_site_id:null, _loaded_pit_id:null, _loaded_revision_id:null, _restoring:false,
  document:{
    getElementById:id=>els[id]||null,
    createElement:tag=>el({tagName:tag.toUpperCase()}),
    createTextNode:text=>({textContent:text}), body:el(),
  },
  localStorage:{setItem(){},removeItem(){},getItem(){return null;}},
  location:{reload(){reloaded=true;}},
  confirm:msg=>{confirmText=msg;return true;},
  gv:()=>'', collect:()=>({meta:{pit_id:'P'}}), populate:p=>{populated=p;},
  refreshAttachUI(){}, _pendingTotal:()=>0, clearDraft(){}, scheduleDraft(){},
  async discardAttachmentQueue(){discarded++;}, async switchAttachmentQueueContext(id){switched=id;},
  setchip(){}, setst(){}, shortPath:x=>x, flushPendingAttachments:async()=>({done:0,failed:0,rejected:[],duplicates:[]}),
  downloadZip(){}, URL:{createObjectURL(){return'x';},revokeObjectURL(){}},
  fetch:async url=>{fetched=url;return {json:async()=>({ok:true,site_id:'site-9',pit_id:'PIT-9',pit:{meta:{pit_id:'PIT-9'}}})};},
};
vm.createContext(context);
// 00_core.js (the CSRF-aware apiFetch) is not loaded here: route apiFetch to
// the stubbed fetch, looked up at call time so a test can swap it.
vm.runInContext('var apiFetch=(path,options)=>fetch(path,options);',context);
const source=fs.readFileSync(new URL('../cryopit/static/js/60_api.js',import.meta.url),'utf8');
vm.runInContext(source,context,{filename:'60_api.js'});

context.setRecordMode('site-1','PIT-1',false);
check(vm.runInContext('_loaded_site_id',context)==='site-1','edit mode binds immutable site_id');
// An ordinary reopened pit gets no banner: the top bar already names the pit,
// says "editing archived pit" and offers Archive Changes.
check(els['record-mode'].hidden===true,'an ordinary reopened pit shows no banner');
check(els['archive-btn'].textContent==='Archive Changes','primary action becomes Archive Changes');
check(els['archive-btn'].innerHTML.includes('tb-save-more'),'a phone can shorten it to Archive');

context.setRecordMode('site-1','PIT-1',true);
check(els['record-mode'].hidden===false,'a pit whose archive needs recovery shows the banner');
check(els['record-mode-title'].textContent==='Archive needs recovery','pending pit is labeled for recovery');
check(els['record-mode-detail'].textContent.includes('retry Archive'),'the banner says how to recover');
check(els['archive-btn'].textContent==='Retry Archive','pending pit changes the primary action to retry');

context.setRecordMode(null,null,false);
check(vm.runInContext('_loaded_site_id',context)===null,'new mode clears archived identity');
check(els['record-mode'].hidden===true && els['archive-btn'].textContent==='Archive','new mode restores the first-archive UI');

// New pit asks only when something would be lost, and then offers to archive
// first. askNewPit() is the dialog; `choice` is the button pressed.
let askedForForm=0, opened=0, asked=0, choice='', archives=0, flash='', form='as archived';
const real={ask:context.askNewPit,archive:context.doArchive,draftOf:context.draftOf,dirty:context.formDirty};
context.openFormAfterReload=()=>{askedForForm++;};
context.startBlankForm=()=>{opened++;};
context.openRecord=()=>{};
context.sessionStorage={setItem:(k,v)=>{flash=v;}};
vm.runInContext("var _FLASH_KEY='flash';",context);
context.askNewPit=async()=>{asked++;return choice;};
context.draftOf=()=>({site_id:'x',base_revision_id:'y',meta:{comments:form}});
const press=async what=>{choice=what;reloaded=false;asked=0;flash='';askedForForm=0;await context.newPit();};
const archivedAs=text=>{form=text;vm.runInContext('_archivedForm=_formText()',context);};

context.setRecordMode('site-2','PIT-2',false); archivedAs('as archived');
await press('');
check(asked===0&&reloaded&&askedForForm===1,'an archived pit with nothing changed is left without a question, for the new form');
form='one more note';
await press('');
check(asked===1&&!reloaded,'one with changes asks, and Cancel or Escape stays');
await press('discard');
check(asked===1&&reloaded&&askedForForm===1&&flash==='','Discard starts the new pit');
context.doArchive=async()=>{archives++;archivedAs(form);};
await press('archive');
check(archives===1&&reloaded&&flash.startsWith('PIT-2 archived'),'Archive archives first, and the new form says so');
form='refused';context.doArchive=async()=>{};
await press('archive');
check(!reloaded,'an archive that is blocked or refused stays on the pit');
context._pendingTotal=()=>1;archivedAs('as archived');
await press('archive');
check(asked===1&&!reloaded,'so do photographs still waiting to upload');
context._pendingTotal=()=>0;

context.setRecordMode(null,null,false); context.formDirty=()=>true;
await press('');
check(asked===1&&!reloaded,'an unarchived pit asks');
await press('discard');
check(reloaded&&askedForForm===1,'and is cleared only when told to');
// Nothing to lose: no question and no reload; the blank form just opens.
context.formDirty=()=>false;
await press('');
check(opened===1&&!reloaded&&asked===0,'New pit on an empty form opens it without asking');

// What the dialog says, and the buttons that open it.
{
  const box=el({showModal(){this.returnValue='discard';this.done();},addEventListener(_t,fn){this.done=fn;}});
  for(const id of ['ask-new-title','ask-new-text','ask-new-discard','tb-new','idx-new'])els[id]=el();
  els['ask-new']=box;
  context.setRecordMode('site-2','PIT-2',false);
  check(await real.ask(2)==='discard'&&els['ask-new-title'].textContent==='PIT-2 has changes that are not archived','the dialog names the pit');
  check(els['ask-new-text'].textContent.includes('2 photographs waiting to upload'),'and the photographs that would go');
  check(els['tb-new'].hidden===false&&els['idx-new'].hidden===false,'New pit is offered inside an archived pit');
  context.setRecordMode(null,null,false);
  check(els['tb-new'].hidden===true&&els['idx-new'].hidden===true,'not on a form that is still blank');
  context.formDirty=()=>true;context.refreshNewPitButtons();
  check(els['tb-new'].hidden===false,'and again once something is entered');
}
Object.assign(context,{askNewPit:real.ask,doArchive:real.archive,draftOf:real.draftOf,formDirty:real.dirty});
delete context.startBlankForm; delete context.openFormAfterReload; delete context.openRecord;

// Loading is by immutable site_id, then binds the returned identity.
reloaded=false; confirmText='';
els.pitid.textContent='';
context.loadPit('site-9','PIT-9');
await new Promise(resolve=>setTimeout(resolve,0));
check(fetched==='/api/load/site-9','Load Pit requests the immutable site_id route');
check(populated?.meta?.pit_id==='PIT-9','Load Pit restores the selected form payload');
check(vm.runInContext('_loaded_site_id',context)==='site-9','Load Pit enters edit mode for the returned site_id');


// Replacing an unarchived draft never strands its durable photo queue.
context.setRecordMode(null,null,false);
els.pitid.textContent='DIRTY';
context._pendingTotal=()=>2;confirmText='';discarded=0;switched=null;
context.loadPit('site-draft-target','PIT-DRAFT-TARGET');
await new Promise(resolve=>setTimeout(resolve,0));
check(confirmText.includes('will be discarded'),'loading over an unarchived photo draft warns about discard');
check(discarded===1,'confirmed replacement explicitly clears the draft photo queue');
check(switched==='site-9','loaded record switches to its site-specific photo queue');

// Switching between archived pits preserves, rather than transfers, local photos.
context.setRecordMode('site-old','PIT-OLD',false);
els.pitid.textContent='DIRTY';
context._pendingTotal=()=>2;confirmText='';discarded=0;
context.loadPit('site-new','PIT-NEW');
await new Promise(resolve=>setTimeout(resolve,0));
check(confirmText.includes('remain associated with the pit currently open'),'switching pits explains queued photos remain with their original pit');
check(discarded===0,'switching archived pits does not delete the original pit queue');


// Without durable storage, switching would transfer a memory-only queue; block it.
context.setRecordMode('site-memory','PIT-MEMORY',false);
context._pendingTotal=()=>1;context.attachmentOutboxIsAvailable=()=>false;fetched='';
await context.loadPit('site-other-memory','PIT-OTHER');
await new Promise(resolve=>setTimeout(resolve,0));
check(fetched==='','memory-only queued photos block a pit switch instead of transferring');
delete context.attachmentOutboxIsAvailable;

// Archive Changes names the revision this form opened. One archived from
// another window or device since is replaced only when the user says so.
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
context._pendingTotal=()=>0;
context.setRecordMode(null,null,false);
context.fetch=async()=>({json:async()=>({ok:true,site_id:'site-r',pit_id:'PIT-R',revision_id:'rev-1',
                                        pit:{meta:{pit_id:'PIT-R'}}})});
await context.loadPit('site-r','PIT-R'); await tick();
check(vm.runInContext('_loaded_revision_id',context)==='rev-1','Load Pit keeps the revision it opened');

const sent=[]; let answers=[]; const shown=[];
context.fetch=async(url,options)=>{sent.push(JSON.parse(options.body));const a=answers.shift();return{json:async()=>a};};
context.setst=m=>shown.push(m); context.toast=m=>shown.push(m);
const changed={ok:false,changed:true,site_id:'site-r',pit_id:'PIT-R',revision_id:'rev-2',
               msg:'PIT-R was archived from another window or device at 10:42, after this form opened it.'};
answers=[changed];
context.confirm=msg=>{confirmText=msg;return false;};
await context._archive({site_id:'site-r',base_revision_id:'rev-1',meta:{pit_id:'PIT-R'}});
check(sent.length===1&&confirmText.includes('at 10:42')&&confirmText.includes('Replace that version'),
      'a pit archived elsewhere since asks before replacing that version');
check(shown.some(m=>/not archived/.test(m)&&/edits are still here/.test(m)),
      'Cancel archives nothing and says the edits are still here');
check(vm.runInContext('_loaded_revision_id',context)==='rev-1','and the form still names the revision it opened');

sent.length=0;
answers=[changed,{ok:true,updated:true,site_id:'site-r',pit_id:'PIT-R',revision_id:'rev-3'}];
context.confirm=msg=>{confirmText=msg;return true;};
await context._archive({site_id:'site-r',base_revision_id:'rev-1',meta:{pit_id:'PIT-R'}});
check(sent.length===2&&sent[1].base_revision_id==='rev-2',
      'OK archives again, naming the version it replaces');
check(vm.runInContext('_loaded_revision_id',context)==='rev-3','after archiving, the form names its own revision');
check(!vm.runInContext('_archiveBusy',context),'Archive is free again afterwards');

if(fail){console.error(`${fail} record-workflow UI tests failed`);process.exit(1);}
console.log(`${pass} record-workflow UI tests passed`);
