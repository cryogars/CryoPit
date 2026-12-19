// "No title" hides the title box entirely rather than leaving an input that
// does nothing — a disabled field still invites you to type in it. Unchecking
// brings the box back with whatever was in it. The redraw follows from the
// edit, like any other (scheduleProfile below).
function toggleFigTitle(){
  const off=document.getElementById('fig-notitle')?.checked;
  const row=document.getElementById('fig-title-row');
  if(row)row.style.display=off?'none':'';
}
// The title box shows the title the figure will get: pit · location · date,
// as plot.py builds it when the box is left blank.
function syncFigTitlePlaceholder(){
  const el=document.getElementById('fig-title');
  if(!el)return;
  const pid=(document.getElementById('pitid')?.textContent||'').trim();
  const loc=gv('loc')==='__c'?gv('loc-c').trim():gv('loc').trim();
  el.placeholder=[pid,loc,gv('date')].filter(Boolean).join(' · ')||'Pit · location · date';
}

// §10 draws itself. It used to wait for a "render profile" button or a click
// on the rail. The figure is drawn by the server (about 2 s), so it is drawn
// when §10's figure comes on screen, and redrawn a moment after typing pauses
// while it is on screen. Off screen, an edit only marks it out of date. tick()
// runs on every edit and calls scheduleProfile().
const PROFILE_REDRAW_MS=1200;
let _profileOnScreen=false,_profileStale=true,_profileBusy=false,_profileTimer=null;
// When the server answers a preview with 429, no redraw is sent before this
// time (ms), whatever asks for one: a pause in typing, the figure coming on
// screen, or the rail.
let _profileNotBefore=0;
function scheduleProfile(){
  _profileStale=true;
  if(!_profileOnScreen)return;
  clearTimeout(_profileTimer);
  // one request at a time: a draw still in flight picks this up when it ends
  const wait=Math.max(PROFILE_REDRAW_MS,_profileNotBefore-Date.now());
  _profileTimer=setTimeout(()=>{if(!_profileBusy)drawProfile();},wait);
}
// The figure itself is observed, not the section: a collapsed §10 hides it,
// so a folded section is never drawn. The viewport is the root, so this holds
// whichever element scrolls (the form column on a desktop, the page on a phone).
function initProfileAutoDraw(){
  const wrap=document.getElementById('profile-wrap');
  if(!wrap||typeof IntersectionObserver!=='function')return;
  new IntersectionObserver(entries=>{
    _profileOnScreen=entries.some(e=>e.isIntersecting);
    if(_profileOnScreen&&_profileStale&&!_profileBusy)drawProfile();
  },{threshold:0}).observe(wrap);
}
function _profileDone(){
  _profileBusy=false;
  if(_profileStale&&_profileOnScreen)scheduleProfile();
}


const PROFILE_EMPTY_MESSAGE='No profile data yet. Add temperature, density, or stratigraphy observations to generate a snow profile.';
const PROFILE_NO_STRAT_MESSAGE='No complete stratigraphy layers yet. Profile generated without stratigraphy.';

function profileDataState(p){
  const finite=v=>typeof v==='number'&&Number.isFinite(v);
  const hasTemp=(p.temperature||[]).some(r=>finite(r.height)&&finite(r.temp));
  const hasDensity=(p.density||[]).some(r=>
    finite(r.top)&&finite(r.bottom)&&[r.a,r.b,r.c].some(v=>finite(v)&&v>0));
  const hasStrat=(p.stratigraphy||[]).some(r=>finite(r.top)&&finite(r.bottom));
  return{hasAny:hasTemp||hasDensity||hasStrat,hasStrat};
}

// §10 profile: rendered SERVER-SIDE (cryopit/plot.py — the reference
// figure with ICSSG symbols and the documented gap-fill styling). This just
// posts the current form state and shows the returned PNG.
function drawProfile(){
  if(Date.now()<_profileNotBefore){scheduleProfile();return;}
  _profileStale=false;
  if(typeof clearTimeout==='function')clearTimeout(_profileTimer);
  const wrap=document.getElementById('profile-wrap');
  const state=profileDataState(collect());
  if(!state.hasAny){
    wrap.classList.remove('is-rendering');
    wrap.innerHTML='<p class="pf-msg">'+PROFILE_EMPTY_MESSAGE+'</p>';
    const pip=document.getElementById('p10');
    if(pip)pip.classList.remove('done');
    const pm=document.getElementById('p10-meta');
    if(pm)pm.textContent='waiting for data';
    return;
  }
  // Keep the existing figure on screen while the new one renders. It used to be
  // destroyed before the request even started, so every re-render blanked the
  // panel for the ~2 s the round trip takes — read as a "blink" when the only
  // thing that actually changed was one number. The figure is drawn by
  // matplotlib on the server (publication typography, hatching, ICSSG grain
  // symbols), so the delay is inherent; the blank was not.
  const prev=wrap.querySelector('img');
  if(prev){wrap.classList.add('is-rendering');}
  else{wrap.innerHTML='<p class="pf-msg">rendering…</p>';}
  const{p,e}=validate();
  if(e.length){wrap.classList.remove('is-rendering');
    wrap.innerHTML='<p class="pf-msg err">Render blocked: '+esc(e.join('; '))+'</p>';return;}
  _profileBusy=true;
  post('/api/profile',p)
    .then(async r=>{
      if(r.status===429){const e=new Error('wait');e.retryAfter=retryAfterSeconds(r);throw e;}
      if(!r.ok){const j=await r.json().catch(()=>({msg:'render failed'}));throw new Error(j.msg||'render failed');}
      return r.blob();
    })
    .then(b=>{
      const url=URL.createObjectURL(b);
      wrap.classList.remove('is-rendering');
      wrap.innerHTML='';
      if(!state.hasStrat){
        const note=document.createElement('p');
        note.className='pf-note';
        note.textContent=PROFILE_NO_STRAT_MESSAGE;
        wrap.appendChild(note);
      }
      const img=document.createElement('img');
      img.src=url;img.alt='Snow profile';img.style.maxWidth='100%';
      img.onload=()=>URL.revokeObjectURL(url);
      wrap.appendChild(img);
      const pip=document.getElementById('p10');
      if(pip)pip.classList.add('done');
      const pm=document.getElementById('p10-meta');
      if(pm)pm.textContent=state.hasStrat?'rendered':'rendered · no stratigraphy';
    })
    .catch(err=>{wrap.classList.remove('is-rendering');
      if(err.retryAfter){
        // Asked to slow down: not an error in the pit. Keep the figure on
        // screen and draw again when the server allows (_profileDone).
        _profileNotBefore=Date.now()+err.retryAfter*1000;
        _profileStale=true;
        if(!wrap.querySelector('img'))wrap.innerHTML='<p class="pf-msg">Drawing the figure in a moment…</p>';
        const pm=document.getElementById('p10-meta');
        if(pm)pm.textContent='redrawing shortly';
        return;
      }
      wrap.innerHTML='<p class="pf-msg err">'+esc(err.message)+'</p>';})
    .finally(_profileDone);
}

