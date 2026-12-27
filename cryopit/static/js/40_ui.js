// Theme --------------------------------------------------------------
// Light or dark as the device is, and changing with it, until the button says
// otherwise. Pressed back to what the device has, it follows the device again.
// base.html sets the first one before anything is drawn, by the same rule.
// The choice is not kept as 'cp-theme': 1.0.0 did not follow the device and kept
// every press there, so those browsers would stay light or dark for good.
const _deviceDark=window.matchMedia?.('(prefers-color-scheme:dark)');
function _setTheme(dark){
  document.documentElement.dataset.theme=dark?'dark':'light';
  // the phone's own bar takes the top bar's colour
  const bar=document.querySelector('meta[name="theme-color"]');if(bar)bar.content=dark?'#142433':'#ffffff';
}
function toggleTheme(){
  const dark=document.documentElement.dataset.theme!=='dark';
  _setTheme(dark);
  try{
    if(dark===!!_deviceDark?.matches)localStorage.removeItem('cp-look');
    else localStorage.setItem('cp-look',dark?'dark':'light');
  }catch(e){}
}
function followDevice(){
  let mine=null;try{mine=localStorage.getItem('cp-look');}catch(e){}
  _setTheme(mine?mine==='dark':!!_deviceDark?.matches);
}
followDevice();
_deviceDark?.addEventListener?.('change',followDevice);

// Which sections currently show a blocking / warning box.
function _blockingSections(){
  const blocking=new Set();
  document.querySelectorAll('.warn-box.has-block').forEach(box=>{
    if(box.style.display==='none')return;
    const sec=box.closest('.sec'); if(sec)blocking.add(sec.id);
  });
  return blocking;
}

// Section headers carry the same state as the sidebar pips, and are the ONLY
// thing visible when a section is collapsed.
//
// This is deliberately SEPARATE from tick(). The warning boxes are recomputed
// by densityWarnings(), which runs 300 ms after tick() via scheduleMini() — so
// a tick() that read them saw the state from BEFORE the keystroke that caused
// it. A new error appeared only on the next unrelated edit, and a corrected one
// stayed red until something else was typed. Anything that changes a warning
// box calls this directly.
let _lastPips={};
function refreshStatusGlyphs(){
  const blocking=new Set(), warning=new Set();
  document.querySelectorAll('.warn-box').forEach(box=>{
    if(box.style.display==='none')return;
    const sec=box.closest('.sec'); if(!sec)return;
    if(box.classList.contains('has-block'))blocking.add(sec.id);
    else if(box.classList.contains('has-warn'))warning.add(sec.id);
  });
  Object.entries(_lastPips).forEach(([id,v])=>{
    const e=document.getElementById(id);
    const secId='s'+id.slice(1);
    const state=blocking.has(secId)?'block':warning.has(secId)?'warn':(v?'done':'');
    if(e){e.classList.toggle('done',!!v);
      e.classList.toggle('warn',state==='warn');
      e.classList.toggle('block',state==='block');}
    setSecStatus(secId,state);
  });
  // The required-items rows are built by tick(), which does not re-run when a
  // warning box changes — so a blocking section stayed green there even once
  // its header glyph had gone red. Repaint them here rather than calling
  // tick(), which would loop back through scheduleMini -> densityWarnings.
  // The checklist carries the SAME three states as the header glyph and the
  // sidebar pip. It previously knew only about blockers, so a section with
  // warnings showed a plain green tick here while its header said ⚠ — the one
  // place a reader is most likely to be scanning for what still needs doing.
  document.querySelectorAll('#cl-items .ci').forEach(row=>{
    const bad=blocking.has(row.dataset.t);
    const warn=!bad&&warning.has(row.dataset.t);
    const dot=row.querySelector('.cd'), txt=row.querySelector('.ct');
    if(dot){
      dot.classList.toggle('bad',bad);
      dot.classList.toggle('warn',warn);
      dot.textContent=bad?'✖':(warn?'⚠':'');
    }
    if(txt){txt.classList.toggle('bad',bad);txt.classList.toggle('warn',warn);}
  });
  refreshNeeds();
  if(typeof refreshSameCrew==='function')refreshSameCrew();
}
// What stops Archive now: §1's required fields still blank, then every ✖ the
// sections show, each a way to its field. The rest of the panel is what a full
// pit holds; Archive does not wait for it.
const NEEDED=[['loc','Location'],['site','Site / transect'],['date','Date'],['recby','Recorded by'],['surv','Field observers'],['pitid','Pit ID']];
function archiveNeeds(){
  const blank=id=>id==='pitid'?!document.getElementById(id).textContent.trim()
    :id==='loc'&&gv('loc')==='__c'?!gv('loc-c').trim():!gv(id).trim();
  const need=NEEDED.filter(([id])=>blank(id)).map(([id,label])=>({sec:'s1',id:id==='loc'&&gv('loc')==='__c'?'loc-c':id,label}));
  // site and date make the Pit ID, so it is only named once they are there
  const missing=need.some(n=>n.id==='site'||n.id==='date')?need.filter(n=>n.id!=='pitid'):need;
  document.querySelectorAll('.warn-box.has-block').forEach(box=>{
    if(box.style.display==='none')return;
    const sec=box.closest('.sec');
    box.querySelectorAll('.warn-block').forEach(l=>missing.push({sec:sec.id,id:'',block:true,label:l.textContent.replace(/^✖ Blocks archive: /,'')}));
  });
  return missing;
}
function refreshNeeds(){
  const box=document.getElementById('cl-need');if(!box)return;
  const need=archiveNeeds();
  const archived=!need.length&&_loaded_site_id&&!document.getElementById('todo-panel').hidden&&!hasUnarchivedWork();
  document.getElementById('cl-need-hd').textContent=need.length?'Needed before Archive':archived?'Archived':'Ready to archive';
  document.getElementById('cl-need-hd').classList.toggle('ok',!need.length);
  box.innerHTML=need.map(n=>`<button type="button" class="ci need" data-t="${n.sec}" data-f="${n.id}" onclick="goToField(this.dataset.t,this.dataset.f)">`
    +`<div class="cd${n.block?' bad':''}">${n.block?'✖':''}</div><span class="cl-num">${n.sec.slice(1).padStart(2,'0')}</span>`
    +`<span class="ct${n.block?' bad':''}">${esc(n.label)}</span></button>`).join('');
}
function goToField(sec,id){
  toggleTodo(false);
  const el=id&&document.getElementById(id);
  if(!el){goToSection(sec);return;}
  expandSection(sec);el.focus({preventScroll:true});el.scrollIntoView?.({block:'center'});
}
// Archive was refused: say so briefly, and open the list of why.
function showNeeds(){
  toggleTodo(true);
  const n=archiveNeeds().length;
  setst(`Not archived: ${n} thing${n===1?'':'s'} to fix first.`,'err',{id:'archive'});
  document.querySelector('#cl-need .ci')?.focus();
}

// A section header carries a glyph only when something needs attention:
// ⚠ warnings · ✖ blocks archive. Complete is the sidebar's green pip and the
// top bar's %, so a ✓ on every finished header was one signal too many.
const _SEC_GLYPH={warn:['⚠','has warnings'],block:['✖','blocks archive']};
function setSecStatus(secId,state){
  const sec=document.getElementById(secId); if(!sec)return;
  const hd=sec.querySelector('.sec-hd'); if(!hd)return;
  let el=hd.querySelector('.sec-status');
  if(!el){
    el=document.createElement('span');
    el.className='sec-status';
    // the reason belongs to the glyph, so hovering a collapsed header explains
    // itself without expanding it
    el.setAttribute('role','status');
    // directly after the title, BEFORE the ⇅ sort button — it describes the
    // section, so it reads as part of the name rather than as another control
    const title=hd.querySelector('.sec-title');
    const anchor=title&&(title.closest('.sec-heading')||title);
    if(anchor&&anchor.nextSibling)hd.insertBefore(el,anchor.nextSibling);
    else hd.appendChild(el);
  }
  const g=_SEC_GLYPH[state];
  el.textContent=g?g[0]:'';
  el.className='sec-status'+(state?' is-'+state:'');
  if(g){el.title=sec.querySelector('.sec-title')?.textContent+': '+g[1];
        el.setAttribute('aria-label',g[1]);}
  else {el.removeAttribute('title');el.removeAttribute('aria-label');}
}

// Collapse the section index on wide screens. Distinct from toggleNav(), which
// is the <960px drawer: this narrows the column in place so the form gets the
// width back without the index disappearing entirely — the numbers stay
// visible as a spine you can still click.
function toggleIndex(force){
  const on=(force!==undefined)?force:!document.body.classList.contains('index-collapsed');
  document.body.classList.toggle('index-collapsed',on);
  try{localStorage.setItem('cryopit-index-collapsed',on?'1':'0');}catch(e){}
  _syncSectionsButton();
}
// One button (☰, in the top bar) for the section list at every width: wide
// screens shrink the list to its numbers and back; below 960px the list is a
// drawer, and the button opens and closes it.
const _narrowScreen=()=>!!(window.matchMedia&&window.matchMedia('(max-width:960px)').matches);
function toggleSections(){if(_narrowScreen())toggleNav();else toggleIndex();}
function _syncSectionsButton(){
  const b=document.getElementById('nav-toggle');
  if(!b)return;
  const narrow=_narrowScreen();
  const open=narrow?document.body.classList.contains('nav-open')
                   :!document.body.classList.contains('index-collapsed');
  const label=narrow?(open?'Hide':'Show')+' the section list'
                    :(open?'Collapse':'Expand')+' the section list';
  b.setAttribute('aria-expanded',String(open));
  b.setAttribute('aria-label',label);
  b.title=label+' (⌘/Ctrl + \\)';
}
if(window.matchMedia)window.matchMedia('(max-width:960px)').addEventListener?.('change',_syncSectionsButton);
document.addEventListener('keydown',e=>{
  if((e.metaKey||e.ctrlKey)&&e.key==='\\'){e.preventDefault();toggleSections();}
});

// Nav ----------------------------------------------------------------
// Below 960px the index is a drawer rather than a permanent column.
function toggleNav(force){
  const open=(force!==undefined)?force:!document.body.classList.contains('nav-open');
  document.body.classList.toggle('nav-open',open);
  _syncSectionsButton();
}
// The required items, opened from the top bar's %: what this pit still needs,
// each row a way to its section. Escape, a click elsewhere, or choosing a row
// closes it.
function toggleTodo(force){
  const panel=document.getElementById('todo-panel'),btn=document.getElementById('tb-progress');
  if(!panel)return;
  const open=(force!==undefined)?force:panel.hidden;
  panel.hidden=!open;
  if(open){   // the section checks run a moment after typing: read them as of now
    if(typeof densityWarnings==='function')densityWarnings();
    refreshNeeds();
  }
  if(btn)btn.setAttribute('aria-expanded',String(open));
}
function goToSection(id){
  toggleTodo(false);
  const item=document.querySelector(`.idx-item[data-t="${id}"]`);
  if(item)nav(item);
}
document.addEventListener('keydown',e=>{
  const panel=document.getElementById('todo-panel');
  if(e.key!=='Escape'||!panel||panel.hidden)return;
  toggleTodo(false);
  document.getElementById('tb-progress')?.focus();
});
document.addEventListener('click',e=>{
  const panel=document.getElementById('todo-panel');
  if(!panel||panel.hidden||!e.target.closest)return;
  if(e.target.closest('#todo-panel,#tb-progress,#archive-btn'))return;
  toggleTodo(false);
});

// The rail opens §10 and draws it at once. Extracted from an inline handler so
// the keyboard path and the click path run exactly the same code.
function openFullProfile(){
  const item=document.querySelector('[data-t="s10"]');
  if(item)item.click();
  if(typeof drawProfile==='function')drawProfile();
}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&document.body.classList.contains('nav-open'))toggleNav(false);
});
let _jumpedTo=null;   // until the reader moves on
['wheel','touchmove','mousedown','keydown'].forEach(type=>
  document.addEventListener(type,()=>{_jumpedTo=null;},{capture:true,passive:true}));
function nav(el){expandSection(el.dataset.t);
  _markSection(el.dataset.t);
  _jumpedTo=el.dataset.t;
  // the figure is drawn on the way to it, or past it
  if(['s10','s11'].includes(_jumpedTo)&&typeof reserveFigure==='function')reserveFigure();
  _scrollToSection(_jumpedTo);
  if(window.matchMedia('(max-width:960px)').matches)toggleNav(false);
}
function _scrollToSection(id){
  _holdSpy(1000);   // the smooth scroll passes other sections on its way
  const target=document.getElementById(id);
  const main=document.querySelector('.main');
  const top=target.getBoundingClientRect().top
            -main.getBoundingClientRect().top
            +main.scrollTop;
  main.scrollTo({top,behavior:'smooth'});
}
// A pit of many layers has a taller figure than the place kept for it.
function figureCame(){if(_jumpedTo==='s11')_scrollToSection('s11');}

// The section list follows the form: the current section is the one at the
// top of the column. It used to change only when clicked, so after scrolling
// it went on naming a section long gone.
let _spyHeld=false,_spyQueued=false,_spyRelease=null;
function _holdSpy(ms){
  _spyHeld=true;clearTimeout(_spyRelease);
  _spyRelease=setTimeout(()=>{_spyHeld=false;},ms);
}
function _markSection(id){
  document.querySelectorAll('.idx-item').forEach(n=>{
    const on=n.dataset.t===id;
    n.classList.toggle('active',on);
    if(on)n.setAttribute('aria-current','true');else n.removeAttribute('aria-current');
  });
}
function _spySection(){
  _spyQueued=false;
  const main=document.getElementById('main');
  if(!main||document.body.classList.contains('workspace-open'))return;
  const secs=[...main.querySelectorAll('.sec')];
  if(!secs.length)return;
  const line=Math.max(0,main.getBoundingClientRect().top)+140;
  let cur=secs[0];
  for(const s of secs){if(s.getBoundingClientRect().top<=line)cur=s;else break;}
  const atEnd=main.scrollHeight>main.clientHeight+4
    ?main.scrollHeight-main.scrollTop-main.clientHeight<4
    :window.innerHeight+window.scrollY>=document.documentElement.scrollHeight-4;
  if(atEnd)cur=secs[secs.length-1];
  _markSection(cur.id);
}
function initSectionSpy(){
  const main=document.getElementById('main');
  if(!main)return;
  const queue=()=>{
    if(_spyHeld){_holdSpy(160);return;}    // a section was picked: keep it until the scroll settles
    if(_spyQueued)return;_spyQueued=true;requestAnimationFrame(_spySection);
  };
  main.addEventListener('scroll',queue,{passive:true});
  window.addEventListener('scroll',queue,{passive:true});
}

// The top bar's breadcrumb (CryoPit › pit) and the tab title name the open
// pit; "New pit" until Site and Date give it an ID.
function setTopbarPit(id){
  const crumb=document.getElementById('tb-pid');
  if(crumb){
    const name=id||'New pit',cut=name.length-(name.length>12?4:0);
    crumb.replaceChildren(...[name.slice(0,cut),name.slice(cut)].filter(Boolean).map(part=>{
      const s=document.createElement('span');s.textContent=part;return s;}));
  }
  syncTitle();
}
function syncTitle(){
  const home=document.body.classList.contains('workspace-open');
  const crumb=document.getElementById('tb-pid');
  document.title=(home||!crumb)?'CryoPit':`${crumb.textContent} · CryoPit`;
}

let _pe=false;
// The Pit ID is an editable box, not a text field, so the browser would let it
// hold bold text, line breaks and whatever formatting a paste brings.
function initPitId(){
  const box=document.getElementById('pitid');if(!box)return;
  box.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();box.blur();}});
  box.addEventListener('beforeinput',e=>{if(/^(format|insertParagraph|insertLineBreak)/.test(e.inputType))e.preventDefault();});
  const plain=(e,from)=>{
    e.preventDefault();
    const text=(from?from.getData('text/plain'):'').replace(/\s+/g,' ').trim();
    if(text)document.execCommand('insertText',false,text);
  };
  box.addEventListener('paste',e=>plain(e,e.clipboardData));
  box.addEventListener('drop',e=>e.preventDefault());
}
function onPitEdit(){
  _pe=true;
  const v=document.getElementById('pitid').textContent.trim();
  setTopbarPit(v);
  // A loaded form stays bound to its immutable site_id. Correcting the visible
  // Pit ID updates that same record; CryoPit never treats an archived pit as a
  // template or silently forks it.
  const hint=document.getElementById('pidhint');
  if(hint){
    const renamed=!!(_loaded_site_id&&v&&v!==_loaded_pit_id);
    hint.textContent=renamed?'Archive Changes renames this same pit.':'';
    hint.classList.toggle('pid-new',renamed);
  }
  if(typeof refreshWorkspaceCurrent==='function')refreshWorkspaceCurrent();
  tick();
}
// What is being typed in stays where it is on the screen while something above it
// comes, goes or grows: a section's message, or the temperature chart on a phone.
// It used to slide away from under a finger on its way to the next cell.
function holdStill(change){
  const at=document.activeElement,page=at&&at.closest('.main');
  const was=page?at.getBoundingClientRect().top:0;
  change();
  const moved=page?at.getBoundingClientRect().top-was:0;
  if(moved)page.scrollBy({top:moved,behavior:'instant'});
}
function onLoc(){if(typeof refreshLocGuess==='function')refreshLocGuess();const v=document.getElementById('loc').value;document.getElementById('loc-c').style.display=v==='__c'?'block':'none';updateId();refreshPlace();tick();}
// §1's date is typed YYYYMMDD, as the file names have it, whatever the
// computer's region (the browser's own date picker showed 02/10/2026 on a US
// laptop). The form keeps it as YYYY-MM-DD, as the files and the database
// do. A date pasted as 2026-02-10, or with / or ., is taken too.
function dateISO(v){
  const m=String(v??gv('date')).trim().match(/^(\d{4})-?(\d{2})-?(\d{2})$/);
  if(!m)return'';
  const t=new Date(Date.UTC(+m[1],+m[2]-1,+m[3]));
  return +m[1]>=1900&&t.getUTCMonth()===+m[2]-1&&t.getUTCDate()===+m[3]?`${m[1]}-${m[2]}-${m[3]}`:'';
}
// Today on this device, as YYYY-MM-DD: no pit was dug after it.
function todayISO(){
  const n=new Date();
  return `${n.getFullYear()}-${String(n.getMonth()+1).padStart(2,'0')}-${String(n.getDate()).padStart(2,'0')}`;
}
const dateAhead=iso=>!!iso&&iso>todayISO();
const _WEEKDAY=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'],
      _MONTH=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
// Under the field: what it takes, the date it reads ("Tue 10 Feb 2026"), that
// it is after today, or that eight digits are not a date.
// The field has no autocomplete="off": Safari empties such a field, and only
// it, on the way Back to the page, and tells the page nothing.
function dateHint(){
  const h=document.getElementById('date-hint');if(!h)return;
  const iso=dateISO(),full=gv('date').replace(/\D/g,'').length>=8,ahead=dateAhead(iso);
  const t=iso&&new Date(iso+'T00:00:00Z');
  h.textContent=t?`${_WEEKDAY[t.getUTCDay()]} ${t.getUTCDate()} ${_MONTH[t.getUTCMonth()]} ${t.getUTCFullYear()}${ahead?', after today':''}`
    :full?'not a date: YYYYMMDD':'YYYYMMDD';
  h.classList.toggle('read',!!iso&&!ahead);
  h.classList.toggle('bad',ahead||(!iso&&full));
}
function onDate(){
  const el=document.getElementById('date'),digits=el.value.replace(/[-/.\s]/g,'');
  if(digits!==el.value&&/^\d{8}$/.test(digits))el.value=digits;
  dateHint();updateId();
}
function updateId(){
  if(_pe)return;
  const site=document.getElementById('site').value.trim();
  const d=dateISO();
  // Letters keep their base when accented (Čertovica -> CERTOVICA), as folder
  // names hold plain ones; other alphabets are kept as they are.
  const sc=site.normalize('NFD').replace(/\p{M}+/gu,'').replace(/[^\p{L}\p{N}_]+/gu,'').toUpperCase();
  // Pit ID is site + date. BOTH are required — without a site we'd generate a
  // malformed id like "PIT20260210" that could collide across pits. So if either
  // is missing, leave the id empty rather than auto-generating.
  if(!d || !sc){
    document.getElementById('pitid').textContent='';
    setTopbarPit('');
    tick();
    return;
  }
  const ds=d.replace(/-/g,'');
  // the whole site name, unless the ID would pass the Pit ID limit
  const id=sc.slice(0,TEXT_LIMITS.name-ds.length)+ds;
  document.getElementById('pitid').textContent=id;
  setTopbarPit(id);
  tick();
}
function gv(id){return(document.getElementById(id)||{}).value||''}
function gr(name){const r=document.querySelector(`input[name="${name}"]:checked`);return r?r.value:''}
function gcs(name){
  return [...document.querySelectorAll(`input[name="${name}"]:checked`)].map(r=>r.value);
}

// Text limits (TEXT_LIMITS): the browser stops typing and pasting at a field's
// maxlength. It is set when a field first takes focus, so rows added later get
// it too, and only a focused field can be typed in. The Pit ID is not an
// input; §1 shows a ✖ when it is too long (siteChecks()).
document.addEventListener('focusin',e=>{
  const el=e.target;
  if(!el||!['INPUT','TEXTAREA'].includes(el.tagName)||el.maxLength>=0)return;
  el.maxLength=el.tagName==='TEXTAREA'?TEXT_LIMITS.note
    :el.id==='campaign'?TEXT_LIMITS.name:TEXT_LIMITS.text;
});


// Every pill is a checkbox, those of a pick-one group (data-pick-one, a circle)
// too: Tab stops at each, and pressing the chosen one again takes it off.
// Real radio buttons did neither: Tab went past all but one of a group.
// Return picks as Space does, and in a pick-one group the arrows move the
// choice, as between any circles.
document.addEventListener('keydown',e=>{
  const pill=e.target;
  if(!pill.matches||!pill.matches('.tog > input')||e.metaKey||e.ctrlKey||e.altKey)return;
  if(e.key==='Enter'){e.preventDefault();pill.click();return;}
  const by={ArrowRight:1,ArrowDown:1,ArrowLeft:-1,ArrowUp:-1}[e.key],one=pill.closest('[data-pick-one]');
  if(!by||!one)return;
  e.preventDefault();
  const all=[...one.querySelectorAll('input')],next=all[(all.indexOf(pill)+by+all.length)%all.length];
  next.focus();if(!next.checked)next.click();
});

function densityMethodChanged(){
  // This is a scientific processing choice, so it takes the same draft and
  // live-update path as a density edit; tick() also redraws §10 when shown.
  tick();
}

// CAMPAIGN follows the pit's date. Without CRYOPIT_CAMPAIGN the box shows the
// water year of the pit's Date (Oct 1 - Sep 30, named for the year it ends),
// so paper sheets typed up months later land in the right year. The box is refilled
// only while it still holds the value last filled automatically (or is left
// blank), so a campaign typed by hand is never overwritten. Mirrors
// config.campaign_for() on the server, which applies the same rule to a pit
// that arrives with no campaign.
function waterYearCampaign(iso){
  const d=/^(\d{4})-(\d{2})-\d{2}$/.exec(String(iso||'').trim());
  const now=new Date();
  const y=d?+d[1]:now.getFullYear(), m=d?+d[2]:now.getMonth()+1;
  return 'WY'+(m>=10?y+1:y);
}
function defaultCampaign(){
  return CAMPAIGN_CONFIGURED?'__CAMPAIGN__':waterYearCampaign(dateISO());
}
let _campaignAuto=null;   // the value this form last filled in by itself
// Was this saved campaign filled in by the form rather than typed? True when
// it is the default for the pit's own date, or, for a draft with no date yet,
// any water-year code (it was the default on the day the draft was saved).
function isAutoCampaign(meta){
  const c=String((meta&&meta.campaign)||'').trim();
  if(!c)return true;
  if(CAMPAIGN_CONFIGURED)return c==='__CAMPAIGN__';
  const dated=/^\d{4}-\d{2}-\d{2}/.test(String((meta&&meta.date)||'').trim());
  return dated?c===waterYearCampaign(meta.date):/^WY\d{4}$/.test(c);
}
function syncCampaign(){
  const el=document.getElementById('campaign'); if(!el)return;
  if(_campaignAuto===null)_campaignAuto='__CAMPAIGN__';   // the rendered default
  const want=el.placeholder=defaultCampaign();
  // Not while it is typed in: the water year came back as its last letter went,
  // so no other name could be written. Leaving the box settles it.
  if(el===document.activeElement)return;
  const v=el.value.trim();
  if((v===''||v===_campaignAuto)&&el.value!==want)el.value=want;
  _campaignAuto=want;
}
// §1's coordinates place the pit once latitude and longitude, or easting,
// northing and zone, are all there (one gives the other). A latitude alone
// used to complete them. Part of either is unfinished, even beside the other
// whole: it is what clearing one box of a loaded pit's pair leaves.
function coordsComplete(){
  const count=ids=>ids.filter(id=>num(gv(id))!==null).length;
  const latlon=count(['lat','lon']), utm=count(['utme','utmn'])+(parseZone(gv('utmz'))?1:0);
  return (latlon===2||utm===3)&&latlon!==1&&(utm===0||utm===3);
}
// Many rows at once (a paste, an opened pit): tick() once, after the last.
let _ticksOff=0;
function withoutTicks(work){_ticksOff++;try{return work();}finally{_ticksOff--;}}
function tick(){
  if(_ticksOff)return;
  syncCampaign();
  if(typeof syncFigTitlePlaceholder==='function')syncFigTitlePlaceholder();
  refreshCounts();offerSort();
  if(typeof refreshLwc==='function')refreshLwc();
  const loc=document.getElementById('loc').value;
  const lok=loc&&loc!=='__c'||document.getElementById('loc-c').value.trim();
  const pid=document.getElementById('pitid').textContent.trim();
  // A section counts as done when it holds DATA, not when it holds a row.
  // These tested `children.length>0`, so clicking "+ add measurement" and
  // typing nothing turned the dot green — the dot certified that a button had
  // been pressed.
  const hasData=(bodyId,cols)=>[...document.querySelectorAll('#'+bodyId+' tr')]
    .some(tr=>{
      const ins=tr.querySelectorAll('input');
      return cols.every(i=>ins[i]&&ins[i].value.trim()!=='');
    });
  // A measurement is a position AND a reading (rowState() in 20_tables.js):
  // "Fill every" and "Copy intervals" alone complete nothing.
  const measured=id=>rowsWhere(id,'measured').length>0;
  const tempOK  = measured('tb');
  const densOK  = measured('db');
  const lwcOK   = measured('lb');
  const stratOK = hasData('sb',[0,1]);          // a layer: top + bottom
  const ssaOK   = measured('ssab');

  // Which measurement sections this pit NEEDS is declared in §9. A dry
  // midwinter pit has no LWC to record, and was previously stuck below 100%
  // for not reporting one; SSA was never counted at all, so a full SSA profile
  // moved the bar not at all. The checklist is where the surveyor states what
  // they did, so it decides what counts.
  const declared=n=>(typeof _checklistYes==='function')&&_checklistYes(n);
  const wantLWC = declared('Digital LWC')||lwcOK;
  const wantSSA = declared('SSA / NIR Box')||ssaOK;

  // §9 is complete when BOTH groups have been answered — a Yes somewhere, or
  // an explicit "none". Computed before chk[] because it is a member of it.
  const instDone=(typeof instChecklistDone==='function')?instChecklistDone():false;
  const chk=[
    lok&&pid,
    gv('recby').trim(), gv('surv').trim(),
    coordsComplete(),
    gcs('pr').length>0, gr('gc'),
    tempOK, densOK, stratOK,
    instDone,        // §9 counts: it is real work, and the section a crew is
                     // most likely to skip because it sits last and looks
                     // like admin. Without it the bar reached 100% with the
                     // checklist untouched.
  ];
  // conditional members join the denominator only once this pit wants them
  if(wantLWC)chk.push(lwcOK);
  if(wantSSA)chk.push(ssaOK);
  // The bar counts what was recorded. Who, where and when are not among it:
  // Archive needs them, and the panel lists those still missing (archiveNeeds).
  const rec=chk.slice(3),done=rec.filter(Boolean).length,pct=Math.round(done/rec.length*100);
  document.getElementById('tb-fill').style.width=pct+'%';
  document.getElementById('tb-pct').textContent=pct+'%';
  const prog=document.getElementById('tb-prog');
  prog.setAttribute('aria-valuenow',String(pct));
  prog.setAttribute('aria-valuetext',pct+'% complete');
  const ssaDone=ssaOK;
  // §9 is complete when BOTH groups have been answered — a Yes somewhere, or
  // an explicit "none". Previously any single Yes marked the whole section
  // done, and an all-N pit could never go green at all.
  // §11 holds DATA — photographs go into the archive — so it carries the same
  // indicator as every other data section: filled once it holds something.
  // It is deliberately absent from `chk` above: attachments are optional, so
  // counting them would mean a pit with no photographs could never reach 100%.
  //
  // §10 has no indicator ON PURPOSE. It is a viewer, not a section you fill in.
  // The figure in the archive is rendered from the payload when it is archived,
  // whether or not anyone scrolled to it, so a tick there would certify that
  // someone had looked at a preview — and its absence would suggest something
  // was missing when nothing is.
  const pips={p1:chk[0]&&chk[1]&&chk[2]&&chk[3],p2:chk[4],p3:chk[5],
    p4:tempOK,p5:densOK,p6:lwcOK,p7:stratOK,p8:ssaDone,p9:instDone,
    p11:(typeof attachCount==='function')&&attachCount()>0};
  _lastPips=pips;
  const blocking=_blockingSections();
  // NOTE: refreshStatusGlyphs() is called at the END of tick(), not here.
  // The required-items rows are rebuilt further down via innerHTML, which
  // discarded any classes painted before that point — so a warned section
  // showed a plain green tick in the checklist while its header said ⚠.
  document.getElementById('cl-pct').textContent=pct+'%';
  document.getElementById('cl-fill').style.width=pct+'%';
  // "sections" was wrong: four of these live inside §1 alone.
  document.getElementById('cl-lbl').textContent=`${done} of ${rec.length} recorded`;
  const progBtn=document.getElementById('tb-progress');
  if(progBtn)progBtn.title=`${pct}% complete (${done} of ${rec.length} recorded): show what is left`;
  // Section numbers so an unchecked item says WHERE to go, not just what is
  // missing. Order must track chk[] exactly.
  const labels=[['01','Location & Pit ID'],['01','Recorded by'],['01','Field observers'],
    ['01','Coordinates'],['02','Weather'],['03','Ground'],['04','Temperature'],
    ['05','Density'],['07','Stratigraphy'],['09','Instruments & tasks']]
    .concat(wantLWC?[['06','LWC']]:[]).concat(wantSSA?[['08','SSA']]:[]);
  // keep chk[] and labels[] paired while sorting into section order, so a
  // conditional item appears where the form actually puts it
  const rows=labels.map((l,i)=>({num:l[0],label:l[1],ok:chk[i]})).slice(3)
    .sort((a,b)=>a.num.localeCompare(b.num));
  // Each row is a button: seeing what is missing and going to fix it should
  // not be two separate acts of navigation.
  document.getElementById('cl-items').innerHTML=rows.map(({num,label:l,ok})=>{
    const bad=blocking.has('s'+ +num);
    const cls=bad?' bad':(ok?' done':'');
    return `<button type="button" class="ci" data-t="s${+num}" onclick="goToSection(this.dataset.t)"
      title="Go to section ${num}: ${esc(l)}">`
      +`<div class="cd${cls}">${bad?'✖':''}</div>`
      +`<span class="cl-num">${num}</span>`
      +`<span class="ct${cls}">${esc(l)}</span></button>`;
  }).join('');
  // after the checklist rows are built, so their state survives
  refreshStatusGlyphs();
  scheduleDraft();
  scheduleMini();
  if(typeof scheduleProfile==='function')scheduleProfile();
}


// Collapsible sections: click a section header to fold its body. Collapsed
// sections stay in the DOM, so collect(), validation, drafts, and the
// progress bar are unaffected. Nav clicks auto-expand their target.
function initCollapse(){
  document.querySelectorAll('.sec-hd').forEach(hd=>{
    hd.classList.add('collapsible');
    const sec=hd.closest('.sec');
    const body=sec&&sec.querySelector('.sec-body');
    // The header was click-only: a keyboard user could not collapse a section
    // at all, and nothing announced whether one was open. It is a real control,
    // so it gets a role, a tab stop, a state, and Enter/Space.
    hd.setAttribute('role','button');
    hd.setAttribute('tabindex','0');
    hd.setAttribute('aria-expanded','true');
    if(body){
      if(!body.id)body.id=(sec.id||'sec')+'-body';
      hd.setAttribute('aria-controls',body.id);
    }
    const isPassthrough=t=>t.closest('button,a,input,select,label,textarea');
    const toggle=()=>{
      const collapsed=sec.classList.toggle('collapsed');
      hd.setAttribute('aria-expanded',String(!collapsed));
    };
    hd.addEventListener('click',e=>{
      if(isPassthrough(e.target))return;   // §7 ρ toggle, ⇅ sort etc.
      toggle();
    });
    hd.addEventListener('keydown',e=>{
      if(e.key!=='Enter'&&e.key!==' ')return;
      if(isPassthrough(e.target))return;
      e.preventDefault();                  // Space must not scroll the page
      toggle();
    });
  });
}
function expandSection(id){
  const sec=document.getElementById(id);
  if(!sec)return;
  sec.classList.remove('collapsed');
  const hd=sec.querySelector('.sec-hd');
  if(hd)hd.setAttribute('aria-expanded','true');
}
