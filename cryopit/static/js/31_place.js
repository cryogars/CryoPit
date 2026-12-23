// WHERE THE PIT IS, IN WORDS
// Under §1's coordinates: "Colorado, United States · 39.0300° N, 108.0600° W".
// Coordinates typed in the wrong order, a minus sign left off, or a GPS's
// latitude band read as the hemisphere (Grand Mesa is "12S" on a GPS, and S
// here means south) put the pit somewhere it cannot be, and the readout
// shows where. §1's box says what looks wrong, as for any §1 warning, and the
// readout offers the one change that would put it right, when there is one.
//
// The outlines are Natural Earth's (public domain): US states, Canadian
// provinces and every country, simplified to a few km (static/places.json,
// built by tools/build_places.py). They are fetched once, when coordinates
// are first typed. Within a few km of a line the outline cannot tell which
// side a pit is on, so the readout names the border.
let _places=null,_placesWait=null;

function loadPlaces(){
  if(_places||_placesWait)return _placesWait;
  _placesWait=apiFetch('/static/places.json')
    .then(r=>r.ok?r.json():Promise.reject(new Error(String(r.status))))
    .then(d=>{_places=d.places.map(p=>_placeFrom(p,d.scale));_placeMemo={};refreshPlace();
              if(typeof tick==='function')tick();})
    .catch(()=>{_placesWait=null;});   // the next edit tries again
  return _placesWait;
}
// One ring: base64 of zigzag varints, the deltas of lon, lat x scale.
function _ring(b64,scale){
  const s=atob(b64),out=[];let v=0,mul=1,x=0,y=0,k=0;
  for(let i=0;i<s.length;i++){
    const c=s.charCodeAt(i);v+=(c&127)*mul;
    if(c&128){mul*=128;continue;}
    const d=v%2?-(v+1)/2:v/2;v=0;mul=1;
    if(k++%2===0)out.push((x+=d)/scale);else out.push((y+=d)/scale);
  }
  return Float64Array.from(out);
}
function _placeFrom(p,scale){
  const rings=p.r.map(r=>_ring(r,scale)),box=[Infinity,Infinity,-Infinity,-Infinity];
  rings.forEach(r=>{for(let i=0;i<r.length;i+=2){
    box[0]=Math.min(box[0],r[i]);box[1]=Math.min(box[1],r[i+1]);
    box[2]=Math.max(box[2],r[i]);box[3]=Math.max(box[3],r[i+1]);}});
  // how near its outline a pit must be before the outline cannot say which
  // side it is on: the simplification, plus the 0.01° the points are kept to
  return{name:p.n,rings,box,reach:p.t*111+1.5};
}
function _inside(p,lon,lat){
  let c=false;
  for(const r of p.rings)for(let i=0,j=r.length-2;i<r.length;j=i,i+=2){
    const yi=r[i+1],yj=r[j+1];
    if((yi>lat)!==(yj>lat)&&lon<(r[j]-r[i])*(lat-yi)/(yj-yi)+r[i])c=!c;
  }
  return c;
}
// km from (lat, lon) to the nearest point of an outline
function _edgeKm(p,lon,lat){
  const kx=111.32*Math.cos(lat*Math.PI/180),ky=110.57;let best=Infinity;
  for(const r of p.rings)for(let i=2;i<r.length;i+=2){
    const ax=(r[i-2]-lon)*kx,ay=(r[i-1]-lat)*ky,dx=(r[i]-r[i-2])*kx,dy=(r[i+1]-r[i-1])*ky;
    const L=dx*dx+dy*dy,t=L?Math.max(0,Math.min(1,-(ax*dx+ay*dy)/L)):0;
    const ex=ax+t*dx,ey=ay+t*dy;best=Math.min(best,ex*ex+ey*ey);
  }
  return Math.sqrt(best);
}
// {name, sea} for a point, or null until the outlines have arrived:
// "Colorado, United States" · "Montana–Idaho border, United States" ·
// "Canada–United States border" · "Switzerland" · at sea.
function placeOf(lat,lon){
  if(!_places)return null;
  const kx=111*Math.max(Math.cos(lat*Math.PI/180),.1);
  let home=null;const near=[];
  for(const p of _places){
    const m=p.reach/kx;
    if(lon<p.box[0]-m||lon>p.box[2]+m||lat<p.box[1]-m||lat>p.box[3]+m)continue;
    const inside=_inside(p,lon,lat),km=_edgeKm(p,lon,lat);
    if(inside&&!home)home=p;
    if(km<=p.reach)near.push({p,km});
  }
  near.sort((a,b)=>a.km-b.km);
  const other=near.find(x=>x.p!==home);
  if(!home)return other?{name:other.p.name,sea:false}:{name:'',sea:true};
  if(!other)return{name:home.name,sea:false};
  const[a,ca]=_split(home.name),[b,cb]=_split(other.p.name);
  return{name:ca===cb?`${a}–${b} border, ${ca}`:`${ca||a}–${cb||b} border`,sea:false};
}
const _split=n=>{const i=n.lastIndexOf(', ');return i<0?[n,'']:[n.slice(0,i),n.slice(i+2)];};

function _km(lat1,lon1,lat2,lon2){
  const r=Math.PI/180,a=Math.sin((lat2-lat1)*r/2)**2
    +Math.cos(lat1*r)*Math.cos(lat2*r)*Math.sin((lon2-lon1)*r/2)**2;
  return 12742*Math.asin(Math.min(1,Math.sqrt(a)));
}
const fmtKm=k=>k<1?'under 1 km':Math.round(k).toLocaleString('en-US')+' km';
const _deg=(v,pos,neg)=>`${Math.abs(v).toFixed(4)}° ${v<0?neg:pos}`;
const _minus=s=>String(s).replace(/^-/,'−');
const _neg=s=>{s=String(s).trim();return s.startsWith('-')?s.slice(1):'-'+s;};

// §1's Location, when it is one of the list's sites: its reference point
// (data-lat, data-lon on the option). A pit further than LOCATION_KM from it
// is worth a second look; a slip of order or sign moves it thousands of km.
const LOCATION_KM=50;
function _site(){
  const o=document.getElementById('loc')?.selectedOptions?.[0];
  return o&&o.dataset&&o.dataset.lat?{name:o.textContent,lat:+o.dataset.lat,lon:+o.dataset.lon}:null;
}
// The list's site the coordinates are at, when no Location is chosen yet.
function _siteAt(lat,lon){
  const at=[...document.querySelectorAll('#loc option')].filter(o=>o.dataset.lat)
    .map(o=>({name:o.textContent,km:_km(lat,lon,+o.dataset.lat,+o.dataset.lon)})).sort((a,b)=>a.km-b.km)[0];
  return at&&at.km<=LOCATION_KM?at:null;
}
// Locations of earlier pits join the list, each with where those pits were, so
// a site of the team's own is picked, and checked, like the four above it.
function addKnownLocations(list){
  const sel=document.getElementById('loc');if(!sel)return;
  const have=new Set([...sel.options].map(o=>o.textContent));
  const add=list.filter(l=>!have.has(l.name));
  if(!add.length)return;
  let grp=sel.querySelector('optgroup');
  if(!grp){grp=document.createElement('optgroup');grp.label='Used before';sel.insertBefore(grp,sel.querySelector('option[value="__c"]'));}
  for(const l of add){
    const o=document.createElement('option');o.textContent=o.value=l.name;
    if(l.lat!==null){o.dataset.lat=l.lat;o.dataset.lon=l.lon;}
    grp.append(o);
  }
  // a pit opened before the list arrived holds its Location as typed
  if(sel.value==='__c'&&add.some(l=>l.name===gv('loc-c').trim())){sel.value=gv('loc-c').trim();document.getElementById('loc-c').value='';onLoc();}
  refreshPlace();
}
function loadEarlierPits(){
  if(!ENABLE_EDIT)return Promise.resolve();
  return apiFetch('/api/earlier').then(r=>r.ok?r.json():null).then(r=>{
    if(!r)return;
    addKnownLocations(r.locations||[]);_lastPit=r.last||null;refreshSameCrew();
  }).catch(()=>{});
}
// A Location typed under Other that the list already has: capitals, accents
// and a slip or two aside. Three letters are enough to offer it; typed in
// full, it is taken from the list.
const _locFold=s=>String(s||'').normalize('NFD').replace(/\p{M}/gu,'').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();
function _slips(a,b){   // letters to change, add or leave out
  let row=[...b].map((_,i)=>i+1);row.unshift(0);
  [...a].forEach((x,i)=>{const next=[i+1];[...b].forEach((y,j)=>next.push(Math.min(row[j]+(x!==y),row[j+1]+1,next[j]+1)));row=next;});
  return row.at(-1);
}
function locationLike(typed){
  const t=_locFold(typed);if(t.length<3)return null;
  const names=[...document.getElementById('loc').options].filter(o=>o.value&&o.value!=='__c').map(o=>o.value);
  const exact=names.find(n=>_locFold(n)===t);if(exact)return{name:exact,exact:true};
  const slack=t.length>=8?2:t.length>=5?1:0;
  const hit=names.map(name=>{
    const f=_locFold(name),place=_locFold(name.split(',')[0]);
    const near=(' '+f).includes(' '+t)?0:Math.min(_slips(t,place),_slips(t,f.slice(0,t.length)));
    return{name,near};
  }).filter(x=>x.near<=slack).sort((a,b)=>a.near-b.near)[0];
  return hit?{name:hit.name,exact:false}:null;
}
function refreshLocGuess(){
  const b=document.getElementById('loc-guess');if(!b)return;
  const like=gv('loc')==='__c'?locationLike(gv('loc-c')):null;
  b.hidden=!like;b.textContent=like?like.name:'';
}
function takeLocation(name){
  document.getElementById('loc').value=name;document.getElementById('loc-c').value='';
  onLoc();document.getElementById('site').focus();
}
function settleLocation(){
  const like=gv('loc')==='__c'?locationLike(gv('loc-c')):null;
  if(like&&like.exact){document.getElementById('loc').value=like.name;document.getElementById('loc-c').value='';onLoc();}
}
// A new pit offers the crew and instruments of the one archived last, in the
// observers' own box while it is empty. A tap fills only what is blank, and can
// be undone.
let _lastPit=null;
function refreshSameCrew(){
  const b=document.getElementById('same-crew');if(!b)return;
  const p=_lastPit,offer=!!p&&!_loaded_site_id&&!!(p.recorded_by||p.surveyors)&&!gv('surv').trim();
  b.hidden=!offer;
  if(offer)b.title=`Crew, GPS and instruments of ${[p.site,p.date&&_shortDate(p.date)].filter(Boolean).join(', ')||'the last pit'}`;
}
const _shortDate=iso=>{const[,m,d]=iso.split('-').map(Number);return`${d} ${_MONTH[m-1]}`;};
function takeSameCrew(){
  const p=_lastPit;if(!p)return;
  const fields=[['recby',p.recorded_by],['surv',p.surveyors],['gps',p.gps_device]].filter(([id,v])=>v&&!gv(id).trim());
  // The uncertainty is the GPS's: not taken for another device than the last pit's.
  const unit=document.getElementById('gps-unc-unit'),unitWas=unit.value,
    unc=(p.gps_uncertainty??null)!==null&&!gv('gps-unc').trim()&&['',p.gps_device||''].includes(gv('gps').trim());
  if(unc)fields.push(['gps-unc',String(p.gps_uncertainty)]);
  const sensor=p.lwc_instrument&&!gv('lwc-inst');
  if(sensor)fields.push(['lwc-inst',p.lwc_instrument],['lwc-sn',p.lwc_device_sn]);
  const rows=[];
  if(!document.getElementById('none-inst')?.checked)p.instruments.forEach(({name,sn})=>{
    const i=_instRow(name);
    if(i===null||(sensor&&name===LWC_ROW)||document.querySelector(`#yy${i}.on,#yn${i}.on`))return;
    rows.push([i,name,sn]);
  });
  fields.forEach(([id,v])=>{document.getElementById(id).value=v;});
  if(unc)unit.value=p.gps_uncertainty_unit||'m';
  if(sensor)_syncLwcRows();
  rows.forEach(([i,name,sn])=>{
    setyn(i,'Y');
    const s=document.getElementById('sn'+i),other=document.getElementById('on'+i);
    if(s)s.value=sn;if(other)other.value=name;
  });
  _crewChanged();
  toast(`Crew and instruments filled in from ${p.site||'the last pit'}.`,'ok',{id:'same-crew',act:'Undo',run:()=>{
    fields.forEach(([id,v])=>{const el=document.getElementById(id);if(el.value===v)el.value='';});
    if(unc&&!gv('gps-unc'))unit.value=unitWas;
    if(sensor)_syncLwcRows();
    rows.forEach(([i])=>{const other=document.getElementById('on'+i);if(other)other.value='';setyn(i,null);});
    _crewChanged();
  }});
}
// the instrument's row in §9: its own, or the write-in's; never a task's
function _instRow(name){
  let i=0,task=false,other=null;
  for(const it of INST){
    if(it.g){task=!it.g.startsWith('Instrument');continue;}
    if(it.n===name&&!it.w)return task?null:i;
    if(it.w)other=i;
    i++;
  }
  return other!==null&&!document.getElementById('on'+other)?.value.trim()?other:null;
}
function _crewChanged(){
  if(typeof refreshLwc==='function')refreshLwc();
  document.getElementById('recby').dispatchEvent(new Event('input',{bubbles:true}));
}
// The state, province or country a typed Location ends in: "Togwotee Pass, WY".
// Two letters are read as a US state or Canadian province, which the same
// letters abroad may not be (DE), so `code` says it was read that way.
const REGION={AL:'Alabama',AK:'Alaska',AZ:'Arizona',AR:'Arkansas',CA:'California',CO:'Colorado',CT:'Connecticut',DE:'Delaware',
  FL:'Florida',GA:'Georgia',HI:'Hawaii',ID:'Idaho',IL:'Illinois',IN:'Indiana',IA:'Iowa',KS:'Kansas',KY:'Kentucky',LA:'Louisiana',
  ME:'Maine',MD:'Maryland',MA:'Massachusetts',MI:'Michigan',MN:'Minnesota',MS:'Mississippi',MO:'Missouri',MT:'Montana',NE:'Nebraska',
  NV:'Nevada',NH:'New Hampshire',NJ:'New Jersey',NM:'New Mexico',NY:'New York',NC:'North Carolina',ND:'North Dakota',OH:'Ohio',
  OK:'Oklahoma',OR:'Oregon',PA:'Pennsylvania',RI:'Rhode Island',SC:'South Carolina',SD:'South Dakota',TN:'Tennessee',TX:'Texas',
  UT:'Utah',VT:'Vermont',VA:'Virginia',WA:'Washington',WV:'West Virginia',WI:'Wisconsin',WY:'Wyoming',AB:'Alberta',
  BC:'British Columbia',MB:'Manitoba',NB:'New Brunswick',NL:'Newfoundland and Labrador',NS:'Nova Scotia',NT:'Northwest Territories',
  NU:'Nunavut',ON:'Ontario',PE:'Prince Edward Island',QC:'Quebec',SK:'Saskatchewan',YT:'Yukon',USA:'United States'};
function _regionSaid(){
  if(!_places||gv('loc')!=='__c')return null;
  const tail=gv('loc-c').split(',').slice(1).at(-1)?.trim();if(!tail)return null;
  const name=REGION[tail.toUpperCase()];
  if(name)return{name,code:tail.length===2};
  const f=tail.toLowerCase(),hit=_places.flatMap(p=>p.name.split(', ')).find(n=>n.toLowerCase()===f);
  return hit?{name:hit,code:false}:null;
}
// The coordinates as typed (UTM when latitude and longitude were converted
// from it), and the slips worth undoing, simplest first.
function _coordsTyped(){
  if(/UTM/.test(document.getElementById('lat-note')?.textContent||'')){
    const z=parseZone(gv('utmz')),e=gv('utme').trim(),n=gv('utmn').trim();
    if(!z||num(e)===null||num(n)===null)return null;
    const flip=z.hemi==='N'?'S':'N',tries=[
      {utm:[e,n,z.zn,flip],say:`In zone ${z.zn}${flip}`,act:`Use ${z.zn}${flip}`},
      {utm:[n,e,z.zn,z.hemi],say:'With easting and northing swapped',act:'Swap them'},
      {utm:[n,e,z.zn,flip],say:`With easting and northing swapped, in zone ${z.zn}${flip}`,act:`Swap, use ${z.zn}${flip}`},
      ...[z.zn-1,z.zn+1].filter(x=>x>=1&&x<=60)
        .map(x=>({utm:[e,n,x,z.hemi],say:`In zone ${x}${z.hemi}`,act:`Use ${x}${z.hemi}`}))];
    tries.forEach(t=>{const[te,tn,tz,th]=t.utm;
      try{Object.assign(t,utmToLatLon(num(te),num(tn),tz,th));}catch(x){}});
    return{utm:true,e:num(e),n:num(n),tries:tries.filter(t=>Number.isFinite(t.lat)&&Math.abs(t.lat)<=84)};
  }
  const a=gv('lat').trim(),b=gv('lon').trim();
  if(num(a)===null||num(b)===null)return null;
  const tries=[
    {ll:[a,_neg(b)],say:`With longitude ${_minus(_neg(b))}`,act:`Use ${_minus(_neg(b))}`},
    {ll:[_neg(a),b],say:`With latitude ${_minus(_neg(a))}`,act:`Use ${_minus(_neg(a))}`},
    {ll:[b,a],say:'With latitude and longitude swapped',act:'Swap them'},
    ...[[b,_neg(a)],[_neg(b),a],[_neg(b),_neg(a)],[_neg(a),_neg(b)]]
      .map(ll=>({ll,say:`As ${_minus(ll[0])}, ${_minus(ll[1])}`,act:'Use these'}))];
  tries.forEach(t=>{t.lat=num(t.ll[0]);t.lon=num(t.ll[1]);});
  return{utm:false,tries:tries.filter(t=>Math.abs(t.lat)<=90&&Math.abs(t.lon)<=180)};
}
// What §1 says about the coordinates: where they are (where, at), what looks
// wrong (warn, a line in §1's box), and the one change that would put it
// right (fix, offered under the coordinates). null when there are none.
let _placeMemo={};
function placeCheck(){
  const key=['lat','lon','utme','utmn','utmz','loc','loc-c'].map(gv).join('|')+'|'+document.getElementById('loc')?.options?.length
    +'|'+(document.getElementById('lat-note')?.textContent||'')+'|'+!!_places;
  if(!(key in _placeMemo))_placeMemo={[key]:_placeCheck()};
  return _placeMemo[key];
}
function _placeCheck(){
  const typed=_coordsTyped(),site=_site(),tries=typed?typed.tries:[];
  // where a try would put the pit, in words
  const whereIs=t=>{
    if(site)return`${fmtKm(_km(t.lat,t.lon,site.lat,site.lon))} from ${site.name}`;
    const w=placeOf(t.lat,t.lon);
    return w&&!w.sea?`in ${w.name}`:`at ${_deg(t.lat,'N','S')}, ${_deg(t.lon,'E','W')}`;
  };
  const offer=t=>t?{...t,say:`${t.say}, it is ${whereIs(t)}.`}:null;
  const lat=num(gv('lat')),lon=num(gv('lon'));
  const ok=lat!==null&&lon!==null&&Math.abs(lat)<=90&&Math.abs(lon)<=180;
  const where=ok?placeOf(lat,lon):null;
  const out={at:ok?`${_deg(lat,'N','S')}, ${_deg(lon,'E','W')}`:'',
             where:where?(where.sea?'At sea':where.name):'',tie:'',warn:'',fix:null};
  const said=ok&&where&&!site?_regionSaid():null;
  if(typed&&typed.utm&&typed.e>=1e6&&typed.n<1e6){
    out.warn='Easting and northing look swapped: an easting has 6 digits';
    out.fix=offer(tries.find(t=>t.act==='Swap them'));
  }else if(ok&&site){
    const d=_km(lat,lon,site.lat,site.lon);
    if(d>LOCATION_KM){
      out.warn=`Coordinates are ${fmtKm(d)} from ${site.name}. Check their order and signs, or the Location`;
      out.fix=offer(tries.find(t=>_km(t.lat,t.lon,site.lat,site.lon)<=LOCATION_KM));
    }else out.tie=`${fmtKm(d)} from ${site.name}`;
  }else if(said&&where.name.includes(said.name)){
    out.tie='as the Location says';
  }else if(said&&!/border/.test(where.name)&&_regionWarns(said,where,tries,out,offer)){
    // _regionWarns has filled in warn and fix
  }else if(where&&where.sea){
    out.warn='Coordinates are at sea. Check their order and signs';
    out.fix=offer(tries.find(t=>{const w=placeOf(t.lat,t.lon);return w&&!w.sea;}));
  }else if(!ok&&typed&&!typed.utm){
    // a latitude past ±90 already blocks (§1's range check); offer what fixes it
    out.fix=offer(tries.find(t=>site?_km(t.lat,t.lon,site.lat,site.lon)<=LOCATION_KM
                                    :(w=>w&&!w.sea)(placeOf(t.lat,t.lon))));
  }
  // Coordinates first, Location after: offer the site they are at.
  if(ok&&!out.warn&&!gv('loc')){
    const at=_siteAt(lat,lon);
    if(at)out.fix={site:at.name,say:`This is ${fmtKm(at.km)} from ${at.name}.`,act:'Set as Location'};
  }
  return out.at||out.warn||out.fix?out:null;
}
function _regionWarns(said,where,tries,out,offer){
  const right=tries.find(t=>{const w=placeOf(t.lat,t.lon);return w&&!w.sea&&w.name.includes(said.name);});
  if(said.code&&!right&&!/United States|Canada/.test(where.name))return false;   // DE may be Germany
  out.warn=`Location says ${said.name}, but the coordinates are ${where.sea?'at sea':'in '+where.name}. Check their order and signs, or the Location`;
  out.fix=offer(right);
  return true;
}
function refreshPlace(){
  const box=document.getElementById('place');if(!box)return;
  const c=placeCheck();
  if(c&&!_places)loadPlaces();
  box.hidden=!c;if(!c)return;
  document.getElementById('place-where').textContent=c.where;
  document.getElementById('place-at').textContent=c.at;
  document.getElementById('place-tie').textContent=c.tie;
  box.querySelector('.place-line').hidden=!c.at;
  box.classList.toggle('off',!!c.warn);
  const fix=document.getElementById('place-fix');
  fix.hidden=!c.fix;
  fix.querySelector('.place-say').textContent=c.fix?c.fix.say:'';
  const btn=fix.querySelector('button');
  btn.textContent=c.fix?c.fix.act:'';
  btn.onclick=c.fix?()=>_applyFix(c.fix):null;
}
function _applyFix(fix){
  if(fix.site){const s=document.getElementById('loc');s.value=fix.site;onLoc();s.focus();return;}
  const put=(id,v)=>{const el=document.getElementById(id);el.value=v;return el;};
  let last;
  if(fix.utm){const[e,n,z,h]=fix.utm;put('utme',e);put('utmn',n);last=put('utmz',z+h);}
  else{put('lat',fix.ll[0]);last=put('lon',fix.ll[1]);}
  last.dispatchEvent(new Event('input',{bubbles:true}));
  last.focus();
}
