// Lightweight execution of the real Home page script without jsdom: the
// cards around the pit list. The list itself is in test_pit_list_ui.mjs.
import fs from 'node:fs';
import vm from 'node:vm';

let pass=0,fail=0;
function check(cond,label){if(cond){pass++;console.log('PASS',label);}else{fail++;console.log('FAIL',label);}}

class ClassList{
  constructor(){this.values=new Set();}
  add(...xs){xs.forEach(x=>this.values.add(x));}
  remove(...xs){xs.forEach(x=>this.values.delete(x));}
  contains(x){return this.values.has(x);}
  toggle(x,on){if(on===undefined)on=!this.contains(x);on?this.add(x):this.remove(x);return on;}
}
class El{
  constructor(tag='div'){
    this.tagName=tag.toUpperCase();this.children=[];this._text='';this.value='';
    this.hidden=false;this.disabled=false;this.className='';this.classList=new ClassList();
    this.attrs={};this.listeners={};this.focused=false;this._innerHTML='';
  }
  appendChild(x){this.children.push(x);return x;}
  // As in the DOM: setting text replaces the children, reading includes theirs.
  get textContent(){return this._text+this.children.map(c=>c.textContent).join('');}
  set textContent(v){this._text=String(v);this.children=[];}
  addEventListener(type,fn){this.listeners[type]=fn;}
  setAttribute(k,v){this.attrs[k]=String(v);}
  getAttribute(k){return this.attrs[k];}
  focus(){this.focused=true;}
  select(){}
  click(){if(this.listeners.click)return this.listeners.click({currentTarget:this});}
  scrollIntoView(){}
  set innerHTML(v){this._innerHTML=v;this.children=[];}
  get innerHTML(){return this._innerHTML;}
}
const allText=n=>n.textContent;

const ids=[
  'workspace','app-shell','main','workspace-current','workspace-current-title',
  'workspace-current-pit','workspace-current-detail','workspace-current-continue',
  'workspace-attention-card','workspace-recovery','workspace-recovery-count','workspace-photo-card',
  'workspace-photo-count','workspace-photo-summary','workspace-photo-action',
  'lib-q','loc','loc-c','site','campaign','date','pitid','s11'
];
const els=Object.fromEntries(ids.map(id=>[id,new El(id==='lib-q'?'input':'div')]));
els.workspace.hidden=false;els['app-shell'].hidden=true;els['workspace-current'].hidden=true;
els['workspace-photo-action'].hidden=true;els['workspace-attention-card'].hidden=true;
els['workspace-photo-card'].hidden=true;
els.loc.value='Grand Mesa, CO';els.site.value='Upper Ridge';els.campaign.value='WY2026';els.date.value='2026-01-20';
els.pitid.textContent='UPR20260120';
const body=new El('body');
let recovered=null,newPitCalls=0,navForce=null;
const response={
  recovery:[{site_id:'r1',pit_id:'SWAMPANGEL20260302',site:'Swamp Angel',location:'Senator Beck Basin, CO',
             date:'2026-03-02',updated_at:'2026-03-02 08:00:00'}],
  missing_attachments:1,
};
const context={
  console,setTimeout,clearTimeout,Promise,API:'',ENABLE_EDIT:true,
  _loaded_site_id:null,_loaded_pit_id:null,
  document:{
    body,getElementById:id=>els[id]||null,
    createElement:tag=>new El(tag),
    querySelectorAll:()=>[],querySelector:sel=>sel==='[data-t="s11"]'?els.s11:null,
  },
  globalThis:null,
  gv:id=>els[id]?.value||'',
  dateISO:()=>(els.date?.value||'').trim(),   // the field holds 2026-01-20, which the page reads as is
  formDirty:()=>false,
  setst(){},
  toggleNav:v=>{navForce=v;},
  recoverPit:(id,pid)=>{recovered={id,pid};return Promise.resolve({ok:true});},
  newPit:async()=>{newPitCalls++;},
  attachmentOutboxAllSummary:async()=>({total:3,contexts:2,available:true,persistence:'persistent'}),
  fetch:async url=>({ok:url==='/api/workspace',status:200,json:async()=>response}),
};
context.globalThis=context;
vm.createContext(context);
// 00_core.js (the CSRF-aware apiFetch) is not loaded here: route apiFetch to
// the stubbed fetch, looked up at call time so a test can swap it.
vm.runInContext('var apiFetch=(path,options)=>fetch(path,options);',context);
vm.runInContext(fs.readFileSync(new URL('../cryopit/static/js/65_workspace.js',import.meta.url),'utf8'),context,{filename:'65_workspace.js'});

context.initWorkspace();
await new Promise(resolve=>setTimeout(resolve,5));
check(body.classList.contains('workspace-open'),'workspace mode is marked on the body');
check(els.workspace.hidden===false&&els['app-shell'].hidden===true,'workspace is the initial view and the form shell is hidden');
check(els['workspace-attention-card'].hidden===false&&els['workspace-recovery-count'].textContent==='2',
      'Needs attention counts the interrupted archive and the missing files');
check(allText(els['workspace-recovery'].children[0]).includes('Swamp Angel')&&
      allText(els['workspace-recovery'].children[0]).includes('Archive interrupted'),
      'an interrupted pit is named by its site');
check(els['workspace-recovery'].children[1].tagName==='DIV'&&allText(els['workspace-recovery']).includes('Missing files'),
      'missing stored files are a note under Needs attention');
await new Promise(resolve=>setTimeout(resolve,5));
check(els['workspace-photo-card'].hidden===false&&els['workspace-photo-count'].textContent==='3',
      'the photo card appears with the photos queued in this browser');
check(els['workspace-photo-summary'].textContent.includes('2 pit or draft contexts'),'photo summary reports queue isolation by context');
check(!els['workspace-photo-summary'].textContent.includes('server expects'),'photos the server expects show on their pit rows, not here');

// Finding a pit happens on Home, never in the form.
context.openRecord({focus:false});
context.openPitSearch();
check(els.workspace.hidden===false&&els['app-shell'].hidden===true,'finding a pit opens Home, not the form');
check(els['lib-q'].focused,'with the cursor in the search');

// Loaded/current-record awareness.
context._loaded_site_id='s-current';context._loaded_pit_id='UPR20260120';
context.hasUnarchivedWork=()=>false;context.refreshWorkspaceCurrent();
check(els['workspace-current'].hidden===true,'an archived pit with nothing changed needs no card: its row is marked open');
context.hasUnarchivedWork=()=>true;context.refreshWorkspaceCurrent();
check(els['workspace-current'].hidden===false,'an archived pit with changes appears in the current-work card');
check(els['workspace-current-title'].textContent==='Changes not archived','which says what is unfinished about it');
check(els['workspace-current-pit'].textContent==='Upper Ridge','the open pit is named by its site, as in the list');
check(els['workspace-current-detail'].textContent==='Grand Mesa, CO · 2026-01-20'&&
      els['workspace-current-detail'].children[0]?.className==='lib-nowrap','then its location and date, the date kept on one line');
check(els['workspace-current-continue'].textContent==='Continue'&&els['workspace-current-continue'].attrs['aria-label']==='Continue record','loaded record uses a readable Continue record action');

context._loaded_site_id=null;context._loaded_pit_id=null;context.formDirty=()=>true;
context.refreshWorkspaceCurrent();
check(els['workspace-current-title'].textContent==='Not archived yet','current-work card distinguishes an unarchived draft');
check(els['workspace-current-continue'].attrs['aria-label']==='Continue draft','unarchived work uses Continue draft');

// Recovery carries the immutable identity.
const firstRecovery=els['workspace-recovery'].children[0];firstRecovery.click();
check(recovered?.id==='r1','workspace recovery action carries immutable site_id');

// A genuinely clean new record opens directly; dirty work uses the established safeguard.
context._loaded_site_id=null;context.formDirty=()=>false;
await context.workspaceStartNewPit();
check(els['app-shell'].hidden===false&&els.loc.focused,'clean New pit opens and focuses the form without a discard prompt');
context.formDirty=()=>true;
await context.workspaceStartNewPit();
check(newPitCalls===1,'dirty New pit delegates to the existing queue-and-draft safeguard');

// After New pit reloads, the page opens on the blank form, once.
{
  const store=new Map();
  context.sessionStorage={getItem:k=>store.has(k)?store.get(k):null,
    setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)};
  context.openWorkspace({focus:false});els.loc.focused=false;
  context.openFormAfterReload();
  context.initWorkspace();
  check(els.workspace.hidden===true&&els['app-shell'].hidden===false&&els.loc.focused,
        'a reload asked for by New pit opens the blank form, not Home');
  context.openWorkspace({focus:false});
  context.initWorkspace();
  check(els.workspace.hidden===false&&els['app-shell'].hidden===true,
        'the request is used once: the next load opens on Home');
}

if(fail){console.error(`${fail} workspace UI tests failed`);process.exit(1);}
console.log(`${pass} workspace UI tests passed`);
