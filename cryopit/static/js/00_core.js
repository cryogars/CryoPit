/* Same-origin API: the page and the JSON routes come from one Flask process,
   so paths are relative — no host, no port, no CORS. */
const API = '';
const CSRF_TOKEN = '__CSRF_TOKEN__';

/* Same-origin request helper. Every state-changing call carries the stateless
   token rendered into this authenticated page; GET/HEAD stay cache-friendly.

   The token is not permanent. The server accepts it for 12-24 hours, and a
   restart without CRYOPIT_SECRET_KEY invalidates it immediately. A field tab
   outlives both, and Archive and photo uploads were then refused ("Missing or
   invalid CryoPit CSRF token") until the page was reloaded. So:
     - a token older than CSRF_REFRESH_MS is renewed BEFORE the next write,
       so an expired token normally never reaches the server (a refused 10 MB
       photo would otherwise be uploaded twice);
     - if the server still refuses it as expired (it restarted), a fresh token
       is fetched and the request is sent once more. The server refuses before
       doing anything, so resending cannot duplicate work.
   Concurrent writes share one refresh. If the refresh itself fails (server
   down), the original response is returned and callers behave as before. */
let _csrfToken=CSRF_TOKEN, _csrfAt=Date.now(), _csrfRefresh=null;
const CSRF_REFRESH_MS=10*60*1000;
function refreshCsrfToken(){
  if(!_csrfRefresh){
    _csrfRefresh=fetch(API+'/api/csrf-token',{cache:'no-store'})
      .then(r=>r.ok?r.json():null)
      .then(j=>{
        if(j&&typeof j.token==='string'&&j.token){_csrfToken=j.token;_csrfAt=Date.now();return true;}
        return false;
      })
      .catch(()=>false)
      .finally(()=>{_csrfRefresh=null;});
  }
  return _csrfRefresh;
}
function _withCsrf(options){
  const opts={...options};
  if(typeof Headers!=='undefined'&&opts.headers instanceof Headers){
    const h=new Headers(opts.headers);h.set('X-CryoPit-CSRF',_csrfToken);opts.headers=h;
  }else{
    opts.headers=Object.assign({},opts.headers||{},{'X-CryoPit-CSRF':_csrfToken});
  }
  return opts;
}
// Seconds a 429's Retry-After asks for (a number or an HTTP date), kept
// between 1 and 300; 5 when the header is missing or unreadable. Photo uploads
// and the profile preview both pace themselves by it.
function retryAfterSeconds(response){
  const raw=response&&response.headers&&response.headers.get
    ?response.headers.get('Retry-After'):null;
  if(raw){
    const seconds=Number(raw);
    if(Number.isFinite(seconds)&&seconds>=0)return Math.max(1,Math.min(300,Math.ceil(seconds)));
    const when=Date.parse(raw);
    if(Number.isFinite(when))return Math.max(1,Math.min(300,Math.ceil((when-Date.now())/1000)));
  }
  return 5;
}
// What the server says of a request it did not do; without a word of its own, what
// could not be done and the number.
async function refusal(response,what){
  const said=await response.json().catch(()=>({}));
  return new Error(said.msg||`${what}: error ${response.status}`);
}
// A request that never arrived. Each browser words that its own way ("Failed to
// fetch", "Load failed"); CryoPit says the one thing it means.
async function _request(url,options){
  try{return await fetch(url,options);}
  catch(e){
    if(e&&e.name==='TypeError')throw Object.assign(new Error('CryoPit is not answering'),{offline:true});
    throw e;
  }
}
async function apiFetch(path,options={}){
  const method=String(options.method||'GET').toUpperCase();
  if(['GET','HEAD','OPTIONS'].includes(method))return _request(API+path,options);
  if(Date.now()-_csrfAt>CSRF_REFRESH_MS)await refreshCsrfToken();
  const sent=_csrfToken;
  const response=await _request(API+path,_withCsrf(options));
  if(!response||response.status!==403)return response;
  let expired=false;
  try{expired=(await response.clone().json()).error==='csrf_invalid';}catch(e){}
  if(!expired)return response;
  // another write may already have renewed it while this one was in flight
  if(_csrfToken===sent&&!(await refreshCsrfToken()))return response;
  return _request(API+path,_withCsrf(options));
}
/* Whether archived pits can be listed and reopened (injected from config).
   Draft autosave/restore is INDEPENDENT of this — it uses localStorage, not the
   DB, so it stays active even when edit is off. */
const ENABLE_EDIT = __ENABLE_EDIT__;
// {name, text, note}: the longest Pit ID and campaign, other one-line field,
// and comment box. From text_limits.py; the server refuses anything longer.
const TEXT_LIMITS = __TEXT_LIMITS__;
/* True when CRYOPIT_CAMPAIGN is set: every pit then gets that fixed campaign.
   Otherwise the campaign follows the pit's date (syncCampaign in 40_ui.js). */
const CAMPAIGN_CONFIGURED = __CAMPAIGN_CONFIGURED__;
// ICSSG grain shapes (Fierz et al. 2009, Appendix A.1): the nine classes, each
// with its subclasses, as [code, name, [[code, name], ...]]. The dropdowns hold
// the codes; the grain picker (78_grain_picker.js) shows them with their names
// and symbols. The same list as CLASSES in cryopit/grains.py, which the server
// and the figure use: the tests keep the two identical.
const GRAINS=[
  ['PP','Precipitation particles',[['PPco','Columns'],['PPnd','Needles'],['PPpl','Plates'],
    ['PPsd','Stellars, dendrites'],['PPir','Irregular crystals'],['PPgp','Graupel'],['PPhl','Hail'],
    ['PPip','Ice pellets'],['PPrm','Rime']]],
  ['MM','Machine made snow',[['MMrp','Round polycrystalline particles'],['MMci','Crushed ice particles']]],
  ['DF','Decomposing and fragmented precipitation particles',[
    ['DFdc','Partly decomposed precipitation particles'],['DFbk','Wind-broken precipitation particles']]],
  ['RG','Rounded grains',[['RGsr','Small rounded particles'],['RGlr','Large rounded particles'],
    ['RGwp','Wind packed'],['RGxf','Faceted rounded particles']]],
  ['FC','Faceted crystals',[['FCso','Solid faceted particles'],['FCsf','Near surface faceted particles'],
    ['FCxr','Rounding faceted particles']]],
  ['DH','Depth hoar',[['DHcp','Hollow cups'],['DHpr','Hollow prisms'],['DHch','Chains of depth hoar'],
    ['DHla','Large striated crystals'],['DHxr','Rounding depth hoar']]],
  ['SH','Surface hoar',[['SHsu','Surface hoar crystals'],['SHcv','Cavity or crevasse hoar'],
    ['SHxr','Rounding surface hoar']]],
  ['MF','Melt forms',[['MFcl','Clustered rounded grains'],['MFpc','Rounded polycrystals'],['MFsl','Slush'],
    ['MFcr','Melt-freeze crust']]],
  ['IF','Ice formations',[['IFil','Ice layer'],['IFic','Ice column'],['IFbi','Basal ice'],
    ['IFrc','Rain crust'],['IFsc','Sun crust, firnspiegel']]]];
const H=['F','4F','1F','P','K','I'];
const W=['D','M','W','V','S'];
// Canonical instrument checklist — derived from the field sheet. This is a
// CLOSED list of 14 (no write-in): unlisted instruments go in the Misc field of
// the Additional Comments section, mirroring the paper sheet.
// `n` = canonical name — the DB seed contains these 14 PLUS the three §8 SSA
// devices (IceCube/IRIS/IRIS2), which are selected per-pit, not checked off.
// Saves resolve names with get-or-create, so the seed is a fast path, not a
// requirement.
// `sn:1` = takes a serial number (devices + rams), absent = Y/N only
// (survey methods & documentation render with no SN column at all).
const INST=[
  {g:'Instruments'},
  {n:'Digital LWC',sn:1},{n:'Lyte Probe',sn:1},{n:'SMP',sn:1},{n:'SSA / NIR Box',sn:1},
  {n:'Standard ram',sn:1},{n:'Powder Ram',sn:1},{n:'Force Ram',sn:1},
  {n:'Slush Ram',sn:1},{n:'Snow Scope',sn:1},{n:'Force Snow Scope',sn:1},
  {n:'Other',sn:1,w:1},   // write-in: name typed by the crew, as on the sheet
  {g:'Surveys & documentation'},
  {n:'HS Transects'},{n:'Snow Scope Transects'},
  {n:'Stratigraphy pictures'},{n:'Pit pictures'},
];

/* num(): the one number parser. Returns null for blank/garbage and PRESERVES
   legitimate zeros. Replaces both broken patterns:
     parseFloat(x)||0    -> a blank became a real 0 (fabricated measurement)
     parseFloat(x)||null -> a typed 0 became null (lost measurement)        */
function num(v){
  if(v===undefined||v===null)return null;
  const n=parseFloat(v);
  return Number.isFinite(n)?n:null;
}

/* esc(): the one HTML escaper. Any string that reaches an innerHTML template
   goes through it — filenames off the user's disk especially, since those are
   arbitrary text the app never chose. */
function esc(s){
  return String(s===null||s===undefined?'':s)
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}

let _loaded_site_id=null; /* immutable identity of the loaded/archived pit */
let _loaded_pit_id=null;  /* human identifier at the last successful load/archive */
/* the revision of the pit this form opened or last archived: Archive Changes
   names it, so a version archived elsewhere since is not replaced unseen */
let _loaded_revision_id=null;
/* the site_id a new pit is going to have. The form chooses it when it first
   sends the pit, so that CryoPit knows the same pit when it is sent again
   because the answer got lost. */
let _newSiteId=null;
let _restoring=false;   /* true while populate() runs; suppresses draft churn   */
let _openingPit=false;  /* true while loadPit() swaps pits: §9 leaves its photo rows alone */


// Official ICSSG main-class colors (Fierz et al. 2009); subtypes inherit
// their main class via 2-letter prefix. Used by the live rail; the server-
// rendered figure (cryopit/plot.py) carries the identical table.
const ICSSG_MAIN={PP:'#00FF00',MM:'#FFD700',DF:'#228B22',RG:'#FFB6C1',FC:'#ADD8E6',
  DH:'#0000FF',SH:'#FA00FF',MF:'#FF0000',IF:'#00FFFF'};
function grainColor(code){
  if(code==='MFcr')return '#ffffff';   // crust: white (striped in the figure)
  return ICSSG_MAIN[code]||ICSSG_MAIN[(code||'').slice(0,2)]||'grey';
}
