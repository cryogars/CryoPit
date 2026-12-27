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
  'record-mode-detail':el(), 'archive-btn':el(), 'archive-do':el({textContent:'Archive'}),
  'tb-st':el(),
  pitid:el({textContent:''}), tb:el({children:[]}), sb:el({children:[]}),
};
let confirmText=''; let reloaded=false; let populated=null; let fetched=''; let discarded=0; let switched=null;
const context={
  console, setTimeout, clearTimeout, AbortController,
  API:'', ENABLE_EDIT:true, _loaded_site_id:null, _loaded_pit_id:null, _loaded_revision_id:null, _newSiteId:null, _restoring:false,
  window:{removeEventListener(){}},
  document:{removeEventListener(){},
    getElementById:id=>els[id]||null,
    createElement:tag=>el({tagName:tag.toUpperCase()}),
    createTextNode:text=>({textContent:text}), body:el(),
  },
  localStorage:{setItem(){},removeItem(){},getItem(){return null;}},
  location:{reload(){reloaded=true;}},
  confirm:msg=>{confirmText=msg;return true;},
  gv:()=>'', collect:()=>({meta:{pit_id:'P'}}), populate:p=>{populated=p;},
  refreshAttachUI(){}, _pendingTotal:()=>0, clearDraft(){}, scheduleDraft(){},
  rememberLayers(){}, layersAt:()=>[], layerMoves:()=>[], async layersArchived(){},
  async discardAttachmentQueue(){discarded++;}, async switchAttachmentQueueContext(id){switched=id;},
  setst(){}, shortPath:x=>x, flushPendingAttachments:async()=>({done:0,failed:0,rejected:[],duplicates:[]}),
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
// An ordinary reopened pit gets no banner: the top bar already names the pit
// and says whether it is archived.
check(els['record-mode'].hidden===true,'an ordinary reopened pit shows no banner');
check(els['archive-do'].textContent==='Archive Changes','primary action becomes Archive Changes');
check(els['archive-do'].innerHTML.includes('tb-save-more'),'a phone can shorten it to Archive');

context.setRecordMode('site-1','PIT-1',true);
check(els['record-mode'].hidden===false,'a pit whose archive needs recovery shows the banner');
check(els['record-mode-title'].textContent==='Archive needs recovery','pending pit is labeled for recovery');
check(els['record-mode-detail'].textContent.includes('retry Archive'),'the banner says how to recover');
check(els['archive-do'].textContent==='Retry Archive','pending pit changes the primary action to retry');

context.setRecordMode(null,null,false);
check(vm.runInContext('_loaded_site_id',context)===null,'new mode clears archived identity');
check(els['record-mode'].hidden===true && els['archive-do'].textContent==='Archive','new mode restores the first-archive UI');

// New pit asks only when something would be lost, and then offers to archive
// first. askLeave() is the dialog; `choice` is the button pressed.
let askedForForm=0, opened=0, asked=0, choice='', archives=0, flash='', form='as archived';
const real={ask:context.askLeave,archive:context.doArchive,draftOf:context.draftOf,dirty:context.formDirty};
context.openFormAfterReload=()=>{askedForForm++;};
context.startBlankForm=()=>{opened++;};
context.openRecord=()=>{};
context.sessionStorage={setItem:(k,v)=>{if(k==='flash')flash=v;}};
vm.runInContext("var _FLASH_KEY='flash';",context);
context.askLeave=async()=>{asked++;return choice;};
let ready=true;context.canArchive=()=>ready;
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
  for(const id of ['ask-new-title','ask-new-text','ask-new-archive','ask-new-discard','ask-new-other','ask-new-cancel','tb-new','idx-new'])els[id]=el();
  els['ask-new']=box;
  context.setRecordMode('site-2','PIT-2',false);
  check(await real.ask(2)==='discard'&&els['ask-new-title'].textContent==='PIT-2 has changes that are not archived','the dialog names the pit');
  check(els['ask-new-text'].textContent.includes('2 photos waiting to upload go too'),'and the photographs that would go');
  await real.ask(0,'PIT-7');
  check(els['ask-new-text'].textContent.includes('before opening PIT-7')&&els['ask-new-archive'].textContent==='Archive, then open it','and the pit about to be opened instead');
  check(els['ask-new-other'].hidden&&els['ask-new-cancel'].textContent==='Cancel','with Cancel, and no fourth button');
  ready=false;await real.ask(1,'PIT-7');
  check(els['ask-new-title'].textContent==='The changes to PIT-2 cannot be archived yet'&&els['ask-new-archive'].hidden&&els['ask-new-discard'].textContent==='Discard changes'
    &&els['ask-new-text'].textContent==='If you discard them, the pit stays as it was last archived. 1 photo waiting to upload goes too.','Archive is not offered when it would be refused');
  ready=true;
  check(els['tb-new'].hidden===false&&els['idx-new'].hidden===false,'New pit is offered inside an archived pit');
  context.setRecordMode(null,null,false);
  check(els['tb-new'].hidden===true&&els['idx-new'].hidden===true,'not on a form that is still blank');
  context.formDirty=()=>true;context.refreshNewPitButtons();
  check(els['tb-new'].hidden===false,'and again once something is entered');
}
// Home's Discard: asks, then clears the form and stays on Home; two clicks on
// Archive send one archive; a message that is fading can still take the outcome.
{
  let cleared=0,left=0,question=null;
  els['workspace-current-pit']=el({textContent:'Bogus Upper'});
  const realAsk=context.askFirst,realReload=context.location.reload,realDiscard=context.discardAttachmentQueue;
  context.location.reload=()=>{left++;};
  context.discardAttachmentQueue=async()=>{cleared++;};
  context.setRecordMode(null,null,false);context._pendingTotal=()=>3;askedForForm=0;
  context.askFirst=async q=>{question=q;return false;};
  await context.discardCurrent();
  check(question.title==='Discard Bogus Upper?'&&question.text.includes('3 photos')&&!cleared&&!left,'Discard names the pit and its photos, and Cancel keeps both');
  context.askFirst=async q=>{question=q;return true;};
  await context.discardCurrent();
  check(cleared===1&&left===1&&askedForForm===0,'then clears the pit and stays on Home');
  context.setRecordMode('site-2','PIT-2',false);context._pendingTotal=()=>0;
  await context.discardCurrent();
  check(question.title==='Discard the changes to Bogus Upper?'&&question.text.includes('as it was last archived'),'for an archived pit it is the changes that go');
  vm.runInContext('_archiveBusy=true',context);question=null;
  await context.discardCurrent();
  check(question===null,'and nothing is discarded while an archive runs');
  vm.runInContext('_archiveBusy=false',context);
  context.askFirst=realAsk;context.location.reload=realReload;context.discardAttachmentQueue=realDiscard;context.setRecordMode(null,null,false);
}
// The Archive button says where the open pit stands, and a screen reader hears it.
{
  const state=()=>{context.refreshArchiveState();return els['archive-btn'].dataset.state+', '+els['tb-st'].textContent;};
  context.formDirty=()=>false;
  context.setRecordMode(null,null,false);check(state()==='wait, not archived','a blank new pit: nothing to archive yet');
  context.formDirty=()=>true;ready=false;check(state()==='wait, not archived','typed into, but something needed is missing: not yet');
  ready=true;check(state()==='ready, not archived','with everything it needs, a press archives it');
  context.setRecordMode('site-2','PIT-2',false);archivedAs('as archived');
  check(state()==='done, archived','an archived pit says so');
  form='edited';check(state()==='ready, changes not archived','and says when it has changes that are not');
  ready=false;check(state()==='wait, changes not archived','changes that cannot be archived as they are do not turn it blue');ready=true;
  archivedAs('edited');context._pendingTotal=()=>1;
  check(state()==='ready, changes not archived','a photo still waiting to upload is one');
  context._pendingTotal=()=>0;
  context.setRecordMode('site-2','PIT-2',true);
  check(state()==='ready, archive needs recovery','an archive that needs recovery can be tried again');
}
Object.assign(context,{askLeave:real.ask,doArchive:real.archive,formDirty:real.dirty});
delete context.startBlankForm; delete context.openFormAfterReload; delete context.openRecord;

// Loading is by immutable site_id, then binds the returned identity.
reloaded=false; confirmText='';
els.pitid.textContent='';
context.loadPit('site-9','PIT-9');
await new Promise(resolve=>setTimeout(resolve,0));
check(fetched==='/api/load/site-9','Load Pit requests the immutable site_id route');
check(populated?.meta?.pit_id==='PIT-9','Load Pit restores the selected form payload');
check(vm.runInContext('_loaded_site_id',context)==='site-9','Load Pit enters edit mode for the returned site_id');


// Opening another pit asks as New pit does: only when something would be lost.
const asks=[];
context.askLeave=async(queued,to)=>{asks.push([queued,to]);return choice;};
context.setRecordMode('site-9','PIT-9',false);archivedAs('as archived');fetched='';
await context.loadPit('site-8','PIT-8');
check(asks.length===0&&fetched==='/api/load/site-8','an archived pit with nothing changed gives way to another without a question');
context.setRecordMode('site-9','PIT-9',false);form='changed';fetched='';choice='';
await context.loadPit('site-8','PIT-8');
check(asks.length===1&&asks[0][1]==='PIT-8'&&fetched==='','one with changes asks, and Cancel stays');

// The open pit itself, pressed in the list with changes in it: back to them, and
// nothing is read over them. With none, its newest version is opened.
let back=0;context.openRecord=()=>{back++;};asks.length=0;fetched='';
await context.loadPit('site-9','PIT-9');
check(back===1&&fetched===''&&asks.length===0,'the open pit, pressed again, comes back with its changes');
archivedAs('changed');
await context.loadPit('site-9','PIT-9');
check(fetched==='/api/load/site-9','with nothing changed it is read again');
delete context.openRecord;

// Replacing an unarchived draft never strands its durable photo queue.
context.setRecordMode(null,null,false);
els.pitid.textContent='DIRTY';
context._pendingTotal=()=>2;choice='discard';asks.length=0;discarded=0;switched=null;
await context.loadPit('site-draft-target','PIT-DRAFT-TARGET');
check(asks[0][0]===2,'loading over an unarchived photo draft names the photographs that would go');
check(discarded===1,'Discard explicitly clears the draft photo queue');
check(switched==='site-9','loaded record switches to its site-specific photo queue');

// Switching between archived pits preserves, rather than transfers, local photos.
context.setRecordMode('site-old','PIT-OLD',false);
archivedAs('as archived');
context._pendingTotal=()=>2;asks.length=0;discarded=0;
await context.loadPit('site-new','PIT-NEW');
check(asks.length===0,'queued photos stay with their own archived pit, so nothing is asked about them');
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
context.askFirst=async q=>{confirmText=q.title+' '+q.text;return false;};
await context._archive({site_id:'site-r',base_revision_id:'rev-1',meta:{pit_id:'PIT-R'}});
check(sent.length===1&&confirmText.includes('at 10:42')&&confirmText.includes('Replace the newer version?'),
      'a pit archived elsewhere since asks before replacing that version');
check(shown.some(m=>/^Not archived: /.test(m)&&/edits are still here/.test(m)),
      'Cancel archives nothing and says the edits are still here');
check(vm.runInContext('_loaded_revision_id',context)==='rev-1','and the form still names the revision it opened');

sent.length=0;
answers=[changed,{ok:true,updated:true,site_id:'site-r',pit_id:'PIT-R',revision_id:'rev-3'}];
context.askFirst=async q=>{confirmText=q.title+' '+q.text;return true;};
await context._archive({site_id:'site-r',base_revision_id:'rev-1',meta:{pit_id:'PIT-R'}});
check(sent.length===2&&sent[1].base_revision_id==='rev-2',
      'OK archives again, naming the version it replaces');
check(vm.runInContext('_loaded_revision_id',context)==='rev-3','after archiving, the form names its own revision');
check(!vm.runInContext('_archiveBusy',context),'Archive is free again afterwards');

// After the first archive: Done is Home at that pit, New pit a new form, and
// Keep editing (or Esc) the same form.
{
  const kept={ask:context.ask,newPit:context.newPit};let q,did;
  context.newPit=async()=>{did='new pit';};context.showArchivedPit=()=>{did='home';};
  context.setRecordMode('site-n','PIT-N',false);
  for(const [answer,does] of [['archive','home'],['other','new pit'],['','stays']]){
    did='stays';context.ask=async x=>{q=x;return answer;};
    await context.askNext({lines:['Pit archived','Export: …/exports/F','CSVs: 7','Photos: 2 attached'],folder:'/data/exports/F'});
    check(did===does,`after archiving, "${answer||'Keep editing'}" goes to: ${did}`);
  }
  check(q.title==='PIT-N is archived'&&q.text==='CSVs: 7\nPhotos: 2 attached\n…/exports/F'
    &&[q.main,q.other,q.stay].join()==='Done,New pit,Keep editing'&&!q.lose,'the box names the pit, what was made and the folder');
  Object.assign(context,kept);
}

if(fail){console.error(`${fail} record-workflow UI tests failed`);process.exit(1);}
console.log(`${pass} record-workflow UI tests passed`);
