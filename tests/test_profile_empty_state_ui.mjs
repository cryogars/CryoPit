import fs from 'node:fs';
import vm from 'node:vm';

let pass=0, fail=0;
function check(cond,label){
  if(cond){pass++;console.log('PASS',label);}
  else{fail++;console.log('FAIL',label);}
}

class Classes{
  constructor(){this.values=new Set();}
  add(v){this.values.add(v);}
  remove(v){this.values.delete(v);}
  contains(v){return this.values.has(v);}
}
function node(tag='div'){
  let html='';
  const n={tagName:tag.toUpperCase(),className:'',textContent:'',style:{},children:[],classList:new Classes(),
    querySelector(sel){return sel==='img'?this.children.flatMap(x=>[x,...x.children]).find(x=>x.tagName==='IMG')||null:null;},
    appendChild(x){this.children.push(x);return x;}};
  Object.defineProperty(n,'innerHTML',{get(){return html;},set(v){html=v;if(v==='')this.children=[];}});
  return n;
}

const wrap=node();
const p10=node();
const meta=node();
let payload={temperature:[],density:[],stratigraphy:[],lwc:[]};
const shown=[];
let postCalls=0, validateCalls=0, nextResponse=null;
const context={
  console,
  document:{
    getElementById(id){return id==='profile-wrap'?wrap:id==='p10'?p10:id==='p10-meta'?meta:null;},
    createElement(tag){return node(tag);},
  },
  collect(){return payload;},
  validate(){validateCalls++;return{p:payload,e:[]};},
  post(){postCalls++;return Promise.resolve(nextResponse||{ok:true,blob:async()=>new Blob(['png'])});},
  setTimeout,clearTimeout,
  esc:s=>String(s),
  showFigure(url){shown.push(url);},
  URL:{createObjectURL(){return'blob:test';},revokeObjectURL(){}},
  Blob,
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(new URL('../cryopit/static/js/70_profile.js',import.meta.url),'utf8'),context);
// The Retry-After reader lives in 00_core.js beside apiFetch; load just it.
const core=fs.readFileSync(new URL('../cryopit/static/js/00_core.js',import.meta.url),'utf8');
vm.runInContext(core.match(/^function retryAfterSeconds[\s\S]*?^}$/m)[0],context);

// Completely blank: LWC deliberately does not count and no request is made.
payload={temperature:[],density:[],stratigraphy:[],lwc:[{top:10,bottom:0,a:3}]};
context.drawProfile();
check(postCalls===0,'LWC-only/blank profile does not call the server renderer');
check(validateCalls===0,'blank profile short-circuits before whole-form validation');
check(wrap.innerHTML.includes('No measurements yet'),'a blank profile says so');
check(meta.textContent==='','and says it once');

// Temperature-only: render and explain that stratigraphy is absent.
payload={temperature:[{height:100,temp:-5}],density:[],stratigraphy:[],lwc:[]};
context.drawProfile();
await new Promise(resolve=>setTimeout(resolve,0));
check(postCalls===1,'temperature-only profile calls the renderer');
check(wrap.children.some(x=>x.className==='pf-note'&&x.textContent.includes('without stratigraphy')),
      'temperature-only profile shows the no-stratigraphy note');
check(!!wrap.querySelector('img'),'temperature-only profile still displays an image');
check(meta.textContent==='','the title has nothing to add: the figure is there to see');
wrap.children.find(x=>x.tagName==='BUTTON').onclick();
check(shown.join()==='blob:test','a press on the figure opens it full screen');

// Complete stratigraphy: render normally, without the informational note.
payload={temperature:[],density:[],stratigraphy:[{top:100,bottom:0}],lwc:[]};
context.drawProfile();
await new Promise(resolve=>setTimeout(resolve,0));
check(postCalls===2,'stratigraphy profile calls the renderer');
check(!wrap.children.some(x=>x.className==='pf-note'),'complete stratigraphy renders without the no-stratigraphy note');
check(meta.textContent==='','and nothing beside the title');

// A 429 is pacing, not an error in the pit: the figure stays, nothing is sent
// before Retry-After has passed, whoever asks, and it then redraws by itself.
// Sharing the download limit, a minute of typing with the figure in view
// replaced it with "Too many requests; retry shortly." 18 times out of 31.
vm.runInContext('_profileOnScreen=true',context);
nextResponse={ok:false,status:429,headers:{get:n=>n==='Retry-After'?'1':null},
              json:async()=>({ok:false,msg:'Too many requests; retry shortly.'})};
const asked=postCalls;
context.drawProfile();
await new Promise(resolve=>setTimeout(resolve,0));
check(postCalls===asked+1,'the redraw was sent once');
check(!!wrap.querySelector('img'),'a refused redraw keeps the figure on screen');
check(!String(wrap.innerHTML).includes('err'),'a refused redraw shows no error');
check(meta.textContent==='redrawing shortly','the section header says it will redraw');
nextResponse=null;
context.drawProfile();   // e.g. the figure scrolls back into view at once
await new Promise(resolve=>setTimeout(resolve,0));
check(postCalls===asked+1,'nothing is sent before Retry-After has passed');
await new Promise(resolve=>setTimeout(resolve,1700));
check(postCalls===asked+2,'it redraws by itself once the server allows');
check(meta.textContent==='','the new figure replaces the old one');

if(fail){console.error(`${fail} profile empty-state UI tests failed`);process.exit(1);}
console.log(`${pass} profile empty-state UI tests passed`);
