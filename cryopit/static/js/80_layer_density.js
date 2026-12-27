// §7 per-layer density toggle. Reveals/hides the density columns; hiding is a
// guard against accidentally typing interval densities into layers, so it
// CLEARS values with a confirm. Loading a pit/draft with values flips it on.
//
// All or nothing: the toggle shows ρA, ρB and a computed average together.
// Layer density is a genuinely separate measurement from the §5 interval
// profile — which is the whole reason it lives behind a toggle rather than in
// §5 — so it gets the same duplicate-reading treatment, or none.
let _layerDensityOn=false;
function setLayerDensity(on){
  if(on===_layerDensityOn){_syncLayerDensityUI();return;}
  _layerDensityOn=!!on;closeLayerPhotos();
  const body=document.getElementById('sb');
  const rows=[...body.querySelectorAll('tr')];
  rows.forEach(tr=>{
    if(_layerDensityOn){
      const mk=(cls,html)=>{const td=document.createElement('td');td.className=cls;td.innerHTML=html;return td;};
      const at=tr.children[8];
      tr.insertBefore(mk('s-den','<input type="number" oninput="calcLayerAvg(this)">'),at);
      tr.insertBefore(mk('s-den','<input type="number" oninput="calcLayerAvg(this)">'),at);
      tr.insertBefore(mk('s-den s-den-avg','<input type="number" readonly tabindex="-1" title="mean of ρA and ρB">'),at);
    }else{
      tr.querySelectorAll('.s-den').forEach(td=>td.remove());
    }
  });
  _syncLayerDensityUI(); tick();
}
// The mean of whatever readings are present, as §5's.
function calcLayerAvg(el){
  const tr=el.closest('tr'); if(!tr)return;
  const cells=[...tr.querySelectorAll('.s-den input')];
  showMean(cells[2],meanDensity(cells.slice(0,2)));
  if(typeof densityWarnings==='function')densityWarnings();
  tick();
}
function _syncLayerDensityUI(){
  document.querySelectorAll('.s-den-th').forEach(th=>{th.style.display=_layerDensityOn?'':'none';});
  const btn=document.getElementById('ld-toggle');
  if(btn){btn.classList.toggle('on',_layerDensityOn);
    btn.firstElementChild.className=`ic ic-${_layerDensityOn?'minus':'plus'}`;}
}
async function toggleLayerDensity(){
  if(_layerDensityOn){
    const any=[...document.querySelectorAll('#sb .s-den input')].some(i=>i.value.trim());
    if(any&&!await askFirst({title:'Remove layer densities?',text:'The densities entered for layers are cleared.',lose:'Remove'}))return;
  }
  setLayerDensity(!_layerDensityOn);
}

// §1 site measurements: values that cannot be real block the archive; an
// unusually deep pack only warns. The deepest seasonal snowpack on record is
// about 11.8 m, so 1200 cm is a hard ceiling; anything over 500 cm is most
// likely a unit slip (mm typed as cm). Mirrors _site_limit_error() in
// cryopit/repository.py, wording included.
const HS_WARN_CM=500, HS_MAX_CM=1200;
const SITE_RANGES=[
  ['slope','Slope',0,90,'°'],
  ['lat','Latitude',-90,90,'°'],
  ['lon','Longitude',-180,180,'°'],
  ['elev','Elevation',-430,8850,' m'],
];
function siteChecks(gate){
  const hard=[],soft=[];
  const pid=(document.getElementById('pitid')?.textContent||'').trim();
  if(pid.length>TEXT_LIMITS.name)hard.push(`Pit ID is longer than ${TEXT_LIMITS.name} characters`);
  // A date, like a time: eight digits that are no date at once, fewer once
  // the field is left.
  const dv=gv('date').trim();
  if(dv&&!dateISO()&&(dv.replace(/\D/g,'').length>=8||document.activeElement!==document.getElementById('date')))
    hard.push(`Date (${dv}) must be a real date, typed YYYYMMDD such as 20260210`);
  // A question at Archive (confirmDate), not a refusal: it may be the clock that
  // is wrong, on a laptop its user may not set. It names today, to show that.
  else if(dateAhead(dateISO()))
    soft.push(`Date (${dv}) is after today, ${todayISO().replace(/-/g,'')}`);
  const hs=num(gv('depth'));
  if(hs!==null&&hs<0)hard.push(`Total depth (${hs} cm) cannot be negative`);
  else if(hs!==null&&hs>HS_MAX_CM)
    hard.push(`Total depth (${hs} cm) exceeds ${HS_MAX_CM} cm, deeper than any recorded seasonal snowpack`);
  else if(hs!==null&&hs>HS_WARN_CM)
    soft.push(`Total depth (${hs} cm) is unusually deep. Check the units (cm, not mm)`);
  // SWE then goes by what was recorded: snowSurface(), density.py surface()
  else if(!hs&&(rowsWhere('db','measured').length||[...document.querySelectorAll('#sb .s-den-avg input')].some(i=>i.value)))
    soft.push('Total depth is missing. SWE counts from the highest cut or layer instead');
  SITE_RANGES.forEach(([id,lbl,lo,hi,unit])=>{
    const v=num(gv(id));
    if(v!==null&&(v<lo||v>hi))hard.push(`${lbl} (${v}${unit}) must be between ${lo} and ${hi}${unit}`);
  });
  const zone=gv('utmz').trim();
  if(zone&&!parseZone(zone)&&(gate||!_typingIn('utmz')))
    hard.push(`UTM zone (${zone}) must be a number from 1 to 60 and N or S, such as 12N`);
  // coordinates far from the Location, at sea, or easting and northing
  // swapped (31_place.js; the readout under them offers the fix)
  const place=typeof placeCheck==='function'?placeCheck():null;
  if(place&&place.warn)soft.push(place.warn);
  return{hard,soft};
}

// §3 INTERVAL BOARD. A sample's depth and SWE are above 0, and its density is
// snow's, as in §5, whether typed or worked out from the other two (ibSolve).
// No depth passes the total depth's own ceiling. One deeper than the pit only
// warns: the board stands beside it, where the wind may leave more snow.
// Read by §3's box, its cells and the Archive gate; the server mirrors the
// wording (_swe_sample_error in repository.py).
function sweSampleChecks(){
  const hard=[],soft=[],red=[],amber=[],hs=num(gv('depth'));
  ['a','b','c'].forEach(k=>{
    [['d','depth',' cm',v=>v>0,'must be above 0'],
     ['d','depth',' cm',v=>v<=HS_MAX_CM,`exceeds ${HS_MAX_CM} cm, deeper than any recorded seasonal snowpack`],
     ['s','SWE',' mm',v=>v>0,'must be above 0'],
     ['r','density',' kg/m³',v=>v>0&&v<=DENSITY_MAX,'is '+_IV.db.outside]].forEach(([f,name,unit,ok,says])=>{
      const el=document.getElementById(`ib-${f}-${k}`),v=num(el?.value);
      if(v!==null&&!ok(v)){hard.push(`Interval board sample ${k.toUpperCase()}: ${name} (${v}${unit}) ${says}`);red.push(el);}
    });
    const el=document.getElementById(`ib-d-${k}`),d=num(el?.value);
    if(d!==null&&hs&&d>hs+0.51&&d<=HS_MAX_CM){
      soft.push(`Interval board sample ${k.toUpperCase()}: depth (${d} cm) is more than the ${hs} cm total depth. Check the reading.`);amber.push(el);
    }
  });
  loneSwe().forEach(({k,has,needs})=>soft.push(`Interval board sample ${k} has ${has} but no ${needs}`));
  return{hard,soft,red,amber};
}
// A sample with one of its three values: the other two cannot be worked out.
function loneSwe(){
  const one={d:['a depth','SWE or density'],s:['SWE','depth or density'],r:['a density','depth or SWE']};
  return ['a','b','c'].flatMap(k=>{
    const held=['d','s','r'].filter(f=>num(document.getElementById(`ib-${f}-${k}`)?.value)!==null);
    return held.length===1?[{k:k.toUpperCase(),has:one[held[0]][0],needs:one[held[0]][1]}]:[];
  });
}

// The Archive gate's measurement rules, in the order the server checks them:
// site limits, §3, §5, §6, §7, §4. Each section's blocking lines are computed
// once and read by both this gate and the section's own box, so the two cannot
// drift; the server mirrors them word for word.
function _physicalBounds(){
  return [...['s1','s3','s4','s5','s6','s7','s8'].flatMap(sec=>numberErrors(sec,true)),
          ...siteChecks(true).hard,
          ...sweSampleChecks().hard,
          ...['db','lb','sb'].flatMap(id=>intervalChecks(id).hard),
          ...temperatureChecks().hard,
          ...ssaChecks().hard];
}

// §5 DENSITY, §6 LWC, §7 STRATIGRAPHY. Like temperatureChecks(): each table's
// problems, one line per rule. An interval is named as the table shows it
// ("100–90 cm") and a reading by its value, profile and interval, so a slip
// repeated down a column is one line, not one per row. The cell colours, the
// §5–§7 boxes and the Archive gate read this; the server mirrors the blocking
// lines word for word (_interval_error in repository.py).
const DENSITY_MAX=917;  // kg/m³, solid ice
const _IV={
  db:{noun:'Density interval',value:['Density','Densities'],unit:' kg/m³',unusual:true,
      ok:v=>v>0&&v<=DENSITY_MAX, outside:'outside 1–917 kg/m³ (ice is 917)'},
  // permittivity: snow sits above air (1) and far below water (88); above 12
  // is beyond even saturated slush, so outside (1, 12] is a typo
  lb:{noun:'LWC interval',value:['Permittivity','Permittivities'],unit:'',
      ok:v=>v>1&&v<=12, outside:"outside snow's range: above 1 (air), up to 12 (slush)"},
  sb:{noun:'Stratigraphy layer',value:['Layer density','Layer densities'],unit:' kg/m³',unusual:true,
      ok:v=>v>0&&v<=DENSITY_MAX, outside:'outside 1–917 kg/m³ (ice is 917)'},
};
// A row's reading cells, each with the name a message gives it.
function _readingCells(bodyId,tr){
  if(bodyId==='sb'){
    if(!_layerDensityOn)return[];
    return [...tr.querySelectorAll('.s-den:not(.s-den-avg) input')].map((inp,k)=>[inp,k?'ρB':'ρA']);
  }
  const ins=tr.querySelectorAll('input[type=number]');
  return (bodyId==='db'?['A','B','Extra']:['A','B']).map((l,k)=>[ins[2+k],'profile '+l]).filter(([inp])=>inp);
}
// "100–90" · "40–?" (cm)
const _place=(t,b)=>`${t===null?'?':t}–${b===null?'?':b}`;
// "Density interval 50–60 cm needs …" · "Density intervals 50–60, 30–40 cm need …"
const _intervalsAre=(noun,places,one,many,what)=>
  `${noun}${places.length>1?'s':''} ${placeList(places)} ${places.length>1?many:one} ${what}`;
// "Density 1000 kg/m³ in profile A at 100–90 cm is …" · "Densities … and … are …"
const _readingsAre=([one,many],items,what)=>
  `${items.length>1?many:one} ${andList(items)} ${items.length>1?'are':'is'} ${what}`;
const _checkThe=xs=>`. Check the reading${xs.length>1?'s':''}.`;
const UNUSUAL='unusual for snow (typical 50–700 kg/m³; ice layers reach 917)';

function intervalChecks(bodyId){
  const s=_IV[bodyId], hs=num(gv('depth'));
  const by={inverted:[],tooHigh:[],above:[],below:[],outside:[],unusual:[]};
  const red=[], amber=[], spans=[];
  [...document.querySelectorAll('#'+bodyId+' tr')].forEach(tr=>{
    const ins=tr.querySelectorAll('input');
    const t=num(ins[0]?.value), b=num(ins[1]?.value), place=_place(t,b);
    // a top up to ABOVE_SURFACE_CM over the surface warns (an uneven pit
    // wall, as in §4); beyond, it blocks
    const inverted=t!==null&&b!==null&&t<=b,
          tooHigh=t!==null&&hs&&t>hs+ABOVE_SURFACE_CM,
          above=!tooHigh&&t!==null&&hs&&t>hs+0.51;
    if(inverted)by.inverted.push(place);
    if(tooHigh)by.tooHigh.push(place);
    if(above)by.above.push(place);
    if((t!==null&&t<0)||(b!==null&&b<0))by.below.push(place);
    if(inverted||tooHigh||(t!==null&&t<0))red.push(ins[0]);
    else if(above)amber.push(ins[0]);
    if(inverted||(b!==null&&b<0))red.push(ins[1]);
    const vals=[];
    let read=false;
    _readingCells(bodyId,tr).forEach(([inp,name])=>{
      const v=num(inp.value); if(v===null)return;
      read=true;
      const item=`${v}${s.unit} in ${name} at ${place} cm`;
      if(!s.ok(v)){by.outside.push(item);red.push(inp);return;}
      vals.push(v);
      if(s.unusual&&(v<50||v>700)){by.unusual.push(item);amber.push(inp);}
    });
    if(read&&t!==null&&b!==null&&t>b)spans.push({t,b,place,vals});
  });
  const hard=[], soft=[];
  if(by.inverted.length)hard.push(_intervalsAre(s.noun,by.inverted,'needs','need','a top greater than the bottom'));
  if(by.tooHigh.length)hard.push(_intervalsAre(s.noun,by.tooHigh,'starts','start',`more than ${ABOVE_SURFACE_CM} cm above the ${hs} cm snow surface`));
  if(by.below.length)hard.push(_intervalsAre(s.noun,by.below,'goes','go','below the ground (0 cm)'));
  if(by.outside.length)hard.push(_readingsAre(s.value,by.outside,s.outside));
  // SWE counts from the total depth down (density.py _below_surface)
  if(by.above.length)soft.push(_intervalsAre(s.noun,by.above,'starts','start',`above the ${hs} cm snow surface`)
    +(bodyId==='db'?`; SWE counts ${by.above.length>1?'them':'it'} from ${hs} cm down`:''));
  if(bodyId==='db')soft.push(..._densityProfileWarnings(spans));
  if(by.unusual.length)soft.push(_readingsAre(s.value,by.unusual,UNUSUAL)+_checkThe(by.unusual));
  return{hard,soft,red,amber};
}
// §5 only, and only advisory: the export resolves overlaps by the chosen
// method, and profiles that disagree may both be right.
function _densityProfileWarnings(spans){
  const out=[], sorted=[...spans].sort((a,b)=>b.t-a.t), lower=[];
  for(let k=1;k<sorted.length;k++)if(sorted[k].t>sorted[k-1].b+0.001)lower.push(sorted[k].place);
  if(lower.length){
    const many=lower.length>1;
    const clips=gv('density-method')==='interval_precedence'
      ? `interval precedence clips ${many?'them':'it'}`
      : `the selected method averages the overlap${many?'s':''}`;
    out.push(_intervalsAre('Density interval',lower,'overlaps','overlap',
      `the interval${many?'s':''} above ${many?'them':'it'}; ${clips}`));
  }
  const split=spans.filter(r=>{
    if(r.vals.length<2)return false;
    const mean=r.vals.reduce((a,b)=>a+b)/r.vals.length, half=(Math.max(...r.vals)-Math.min(...r.vals))/2;
    return half>0.25*mean;
  }).map(r=>r.place);
  if(split.length)out.push(`Density profiles disagree by more than 25% at ${placeList(split)}. Check the readings.`);
  return out;
}

// HHMM fields, per warning box. A value being typed is not yet wrong: a field
// that still has focus and fewer than four characters is skipped, and is
// checked again when focus leaves it (initFormAutosave listens for focusout).
function timeErrors(boxId){
  return TIME_FIELDS.filter(f=>f[3]===boxId).flatMap(([id,lbl])=>{
    const el=document.getElementById(id); if(!el)return[];
    const v=el.value;
    if(!v||goodTime(v))return[];
    if(v.length<4&&document.activeElement===el)return[];
    return[`${lbl} (${v}) must be a valid 24-hour time such as 0830`];
  });
}
const _typingIn=id=>document.activeElement===document.getElementById(id);

// WHAT IS NO NUMBER. A number box shows "0.5-1", and gives the page nothing: the
// reading was left out without a word. It is red now, its section names it, and
// Archive waits. Not while it is typed, since a minus comes before its digits;
// `gate` asks about that one too. The server never sees any of this.
const _CELL_NAMES={
  tb:['temperature height','temperature'],
  db:['density top','density bottom','density A','density B','extra density'],
  lb:['LWC top','LWC bottom','permittivity A','permittivity B'],
  sb:['layer top','layer bottom','grain min','grain max','grain avg','layer density A','layer density B'],
  ssab:['SSA height','signal','reflectance','SSA'],
};
const _FIELD_NAMES={depth:'total depth',slope:'slope','gps-unc':'GPS uncertainty',elev:'elevation',
  lat:'latitude',lon:'longitude',vh:'vegetation height'};
const _noNumber=el=>!!(el.validity&&el.validity.badInput);
function _numberName(el){
  const body=el.closest('tbody')?.id,tr=el.closest('tr');
  if(_CELL_NAMES[body]){
    const place=rowPlace(body,tr);
    return _CELL_NAMES[body][_rowCells(tr).indexOf(el)]+(/\d/.test(place)?` at ${place} cm`:'');
  }
  const[,f,k]=/^ib-(.)-(.)$/.exec(el.id)||[];
  return f?`interval board sample ${k.toUpperCase()} ${{d:'depth',s:'SWE',r:'density'}[f]}`:_FIELD_NAMES[el.id]||'a value';
}
function numberErrors(sec,gate){
  const names=[...document.querySelectorAll(`#${sec} input[type=number]`)]
    .filter(el=>_noNumber(el)&&(gate||el!==document.activeElement)).map(_numberName);
  if(!names.length)return[];
  const says=`${andList(names)} must be ${names.length>1?'single numbers':'a single number'}`;
  return[says[0].toUpperCase()+says.slice(1)];
}

// §8 calibration data must name its device; validate() and the §8 box share it.
function ssaCalibrationErrors(gate){
  const out=((gv('ssa-spec').trim()||gv('ssa-calv').trim())&&!gv('ssa-inst'))
    ? ['Select the SSA instrument before archiving calibration data'] : [];
  [['ssa-spec','Spectralon levels','99, 50, 20'],['ssa-calv','Calibration values','1.1, 2.2']].forEach(([id,name,such])=>{
    const{odd}=numList(gv(id));
    if(odd.length&&(gate||!_typingIn(id)))out.push(`${name} (${andList(odd)}) must be numbers, such as ${such}`);
  });
  return out;
}

// Cells are coloured from the same checks as the messages, so a cell is red or
// amber exactly when a line in its section's box says why.
function _markCells(iv){
  const paint=(inp,cls,on)=>{if(inp)inp.classList.toggle(cls,!!on);};
  Object.entries(iv).forEach(([id,{red,amber}])=>{
    document.querySelectorAll('#'+id+' input').forEach(inp=>{
      paint(inp,'inp-bad',red.includes(inp));paint(inp,'inp-warn',amber.includes(inp));
    });
  });
  const hs=num(gv('depth'));
  [...document.querySelectorAll('#tb tr')].forEach(tr=>{
    const ins=tr.querySelectorAll('input');
    const hb=tempHeightBand(num(ins[0]?.value),hs), rb=tempReadingBand(num(ins[1]?.value));
    paint(ins[0],'inp-bad',hb==='too-high'||hb==='too-low');
    paint(ins[0],'inp-warn',hb==='above');
    paint(ins[1],'inp-bad',rb==='too-cold'||rb==='too-warm');
    paint(ins[1],'inp-warn',rb==='cold'||rb==='warm');
  });
}

// §4 TEMPERATURE. One set of bands, read by the cell colours
// (_markCells), the §4 box and the Archive gate (temperatureChecks), and
// mirrored with the same wording by the server (_temperature_error in
// repository.py).
const GROUND_MIN=-10;   // mirrors repository.GROUND_PROBE_MIN_CM
const TEMP_MIN_C=-40;   // colder blocks; mirrors repository.TEMP_MIN_C
const TEMP_COLD_C=-25;  // colder warns: extreme, but real in some climates
const TEMP_WARM_C=1;    // warmer warns. Not 0: wet snow sits AT zero and
                        // instruments read either side of it
const TEMP_MAX_C=10;    // warmer blocks: a dropped minus sign, °F, or a typo,
                        // never snow; mirrors repository.TEMP_MAX_C
// Where a height sits. Down to 10 cm below the ground is a soil reading: a
// real measurement, labelled in the CSV header, so it raises nothing. Up to
// 10 cm above the recorded surface warns, because HS is measured at one spot
// and the pit-wall surface is rarely flat. Beyond either blocks.
function tempHeightBand(h,hs){
  if(h===null)return'';
  if(h<GROUND_MIN)return'too-low';
  if(hs&&h>hs+ABOVE_SURFACE_CM)return'too-high';
  if(hs&&h>hs+0.51)return'above';
  return'';
}
// What a reading is: '' (fine), 'cold' or 'warm' (warn), 'too-cold' or
// 'too-warm' (block). The limits themselves are fine: -40 and +10 warn.
function tempReadingBand(t){
  if(t===null)return'';
  if(t<TEMP_MIN_C)return'too-cold';
  if(t>TEMP_MAX_C)return'too-warm';
  if(t<TEMP_COLD_C)return'cold';
  if(t>TEMP_WARM_C)return'warm';
  return'';
}
// "+3 °C at 40 cm" · "-3.5 °C with no height"
const _tempAt=(t,h)=>`${fmtC(t)} °C ${h===null?'with no height':`at ${h} cm`}`;
// The §4 table's problems, one line per rule, naming each row by its height
// and reading. A row is named once per rule it breaks, however many rows break
// it, so a dropped minus sign down a whole profile is one line, not twenty.
function temperatureChecks(){
  const hs=num(gv('depth'));
  const by={'too-low':[],'too-high':[],above:[],'too-cold':[],'too-warm':[],cold:[],warm:[]};
  [...document.querySelectorAll('#tb tr')].forEach(tr=>{
    const ins=tr.querySelectorAll('input');
    const h=num(ins[0]?.value), t=num(ins[1]?.value);
    const hb=tempHeightBand(h,hs), rb=tempReadingBand(t);
    if(hb)by[hb].push(String(h));
    if(rb)by[rb].push(_tempAt(t,h));
  });
  const heights=(xs,what)=>`Temperature height${xs.length>1?'s':''} ${placeList(xs)} ${xs.length>1?'are':'is'} ${what}`;
  const readings=(xs,what)=>`${andList(xs)} ${xs.length>1?'are':'is'} ${what}`;
  const check=xs=>`. Check the reading${xs.length>1?'s':''}.`;
  const hard=[], soft=[];
  if(by['too-high'].length)hard.push(heights(by['too-high'],`more than ${ABOVE_SURFACE_CM} cm above the ${hs} cm snow surface`));
  if(by['too-low'].length)hard.push(heights(by['too-low'],`more than ${-GROUND_MIN} cm below the ground`));
  if(by['too-cold'].length)hard.push(readings(by['too-cold'],'below any plausible snow temperature'));
  if(by['too-warm'].length)hard.push(readings(by['too-warm'],'above any plausible snow temperature'));
  if(by.above.length)soft.push(heights(by.above,`above the ${hs} cm snow surface`)+check(by.above));
  if(by.warm.length)soft.push(readings(by.warm,'above freezing')+check(by.warm));
  if(by.cold.length)soft.push(readings(by.cold,'unusually cold for snow')+check(by.cold));
  return{hard,soft};
}

// §8 SSA heights. The §5–§7 band: up to ABOVE_SURFACE_CM over the recorded
// surface warns (an uneven pit wall), beyond blocks. SSA measures snow, so a
// height below the ground blocks too: only §4 takes soil readings. Mirrored
// word for word by the server (_ssa_error in repository.py).
function ssaChecks(){
  const hs=num(gv('depth'));
  const by={tooHigh:[],below:[],above:[]}, red=[], amber=[];
  [...document.querySelectorAll('#ssab tr')].forEach(tr=>{
    const inp=tr.querySelector('input'), h=num(inp?.value);
    if(h===null)return;
    if(hs&&h>hs+ABOVE_SURFACE_CM){by.tooHigh.push(String(h));red.push(inp);}
    else if(hs&&h>hs+0.51){by.above.push(String(h));amber.push(inp);}
    if(h<0){by.below.push(String(h));red.push(inp);}
  });
  const heights=(xs,what)=>`SSA height${xs.length>1?'s':''} ${placeList(xs)} ${xs.length>1?'are':'is'} ${what}`;
  const hard=[], soft=[];
  if(by.tooHigh.length)hard.push(heights(by.tooHigh,`more than ${ABOVE_SURFACE_CM} cm above the ${hs} cm snow surface`));
  if(by.below.length)hard.push(heights(by.below,'below the ground (0 cm)'));
  if(by.above.length)soft.push(heights(by.above,`above the ${hs} cm snow surface`)+`. Check the reading${by.above.length>1?'s':''}.`);
  return{hard,soft,red,amber};
}

// Every section's box (§1, §3–§8) and every measurement cell's colour, redrawn
// together. Despite the name it is not only §5's.
function densityWarnings(){
  document.querySelectorAll('#db tr,#lb tr,#sb tr,#tb tr,#ssab tr').forEach(tr=>{
    tr.classList.remove('row-warn');
    // clear the tooltip too, or a row that has since been completed keeps
    // claiming it is unfinished on hover
    if(tr.title)tr.removeAttribute('title');
  });
  const iv={db:intervalChecks('db'),lb:intervalChecks('lb'),sb:intervalChecks('sb'),ssab:ssaChecks()};
  _markCells(iv);
  document.querySelectorAll('.sec input[type=number]').forEach(el=>
    el.classList.toggle('inp-odd',_noNumber(el)&&el!==document.activeElement));
  // Every time warning is rendered in the section that owns the field, so §1
  // shows only Pit open. §4 appends its two to the temperature box below, and
  // §8 has its own. See timeWarnings() in 20_tables.js.
  // §1's box also carries the site-measurement limits (depth, slope,
  // coordinates, elevation), so a bad value is flagged beside its field.
  const gEl=document.getElementById('g-warn');
  if(gEl){
    const g=sweSampleChecks();
    _paintBox(gEl,[...numberErrors('s3'),...g.hard],g.soft);
    document.querySelectorAll('#s3 [id^="ib-"]').forEach(inp=>{
      inp.classList.toggle('inp-bad',g.red.includes(inp));inp.classList.toggle('inp-warn',g.amber.includes(inp));
    });
  }
  const tmEl=document.getElementById('time-warn');
  if(tmEl){
    const site=siteChecks();
    _paintBox(tmEl,[...numberErrors('s1'),...site.hard,...timeErrors('time-warn')],[...site.soft,...timeWarnings('time-warn')]);
  }
  // §8: the calibration time, the calibration device, and unfinished rows.
  // A height with no values is quiet (it is left out at Archive); values with
  // no height are not.
  const saEl=document.getElementById('ssa-warn');
  if(saEl)_paintBox(saEl,[...numberErrors('s8'),...iv.ssab.hard,...timeErrors('ssa-warn'),...ssaCalibrationErrors()],
                    [...iv.ssab.soft,...timeWarnings('ssa-warn'),...unplacedWarnings('ssab')]);
  const tEl=document.getElementById('t-warn');
  if(tEl){
    const hs=num(gv('depth'));
    const {hard,soft}=temperatureChecks();
    // COVERAGE — the temperature analogue of §7's layers reaching the ground.
    // §7 can demand an exact partition of the pack; a temperature profile is
    // a set of point readings, so the question is only whether they span it.
    // The thresholds are the app's own generator: autofillTemp() builds
    // [HS, …, 0], starting at the surface and ending at the ground, so a
    // profile is covered when its lowest reading reaches 0 (a soil reading,
    // below 0, does too) and its highest reaches HS. An earlier version
    // cleared one sampling step above the ground, which let a profile stopping
    // at 10 cm read as finished without the basal reading, the one that says
    // whether the pack is isothermal at its base. Soft only.
    // Measured heights only: a height with no temperature is left out at
    // Archive, so it cannot be what makes the profile reach the ground.
    const hts=rowsWhere('tb','measured')
      .map(tr=>num(tr.querySelectorAll('input')[0]?.value));
    const reach=hts.length?_reach('Temperature readings',Math.min(...hts),Math.max(...hts),hs):[];
    // §4 owns Profile start/end, so their time warnings belong here rather
    // than under Identity.
    _paintBox(tEl,[...numberErrors('s4'),...hard,...timeErrors('t-warn')],
              [...soft,...unplacedWarnings('tb'),...reach,...timeWarnings('t-warn'),...timeOrderWarnings()]);
  }
  // LWC readings with no sensor at all: none chosen in §6, and Digital LWC not
  // marked Used in §9.
  const lEl=document.getElementById('l-warn');
  if(lEl){
    // intervals copied from §5 with no permittivity are not readings
    const rows=rowsWhere('lb','measured','unplaced');
    const declared=(typeof _checklistYes==='function')&&_checklistYes('Digital LWC');
    const named=typeof gv==='function'&&gv('lwc-inst');
    const noInstrument=rows.length&&!declared&&!named
      ? ['LWC readings recorded, but no sensor is given. Choose it above, or for another sensor mark Digital LWC in Instruments.'] : [];
    _paintBox(lEl,[...numberErrors('s6'),...iv.lb.hard],[...iv.lb.soft,...noInstrument,...unplacedWarnings('lb'),..._coverage('lb','LWC intervals')]);
  }
  // A stratigraphy profile describes the WHOLE pack, so it is not finished
  // until the layers reach the ground, and the first layer starts at the
  // surface. Without this, 112–96 of a 130 cm pit read as complete.
  const sEl=document.getElementById('s-warn');
  if(sEl)_paintBox(sEl,[...numberErrors('s7'),...iv.sb.hard],[...iv.sb.soft,..._coverage('sb','Stratigraphy layers'),
    ...unplacedWarnings('sb'),..._stratUnset()]);
  // An interval with no reading is quiet (it is left out at Archive); a
  // reading whose interval lacks a top or a bottom is not.
  const el=document.getElementById('d-warn');
  if(el)_paintBox(el,[...numberErrors('s5'),...iv.db.hard],[...iv.db.soft,...unplacedWarnings('db'),..._coverage('db','Density intervals')]);
  // the boxes just changed; the header glyphs must not wait for the next tick()
  if(typeof refreshStatusGlyphs==='function')refreshStatusGlyphs();
  return iv.db.soft;
}
// Layer choices start blank, so one can be left unset by mistake. Name it
// (a warning: a layer may honestly have no wetness call) rather than archive
// a gap nobody noticed.
function _stratUnset(){
  const rows=rowsWhere('sb','measured');
  return [['grain type',0],['hand hardness',1],['wetness',2]].flatMap(([what,k])=>{
    const missing=rows.filter(tr=>!tr.querySelectorAll('select')[k]?.value);
    if(!missing.length)return [];
    const many=missing.length>1;
    return [`${many?'Layers':'Layer'} ${placeList(missing.map(tr=>rowPlace('sb',tr)))} ${many?'have':'has'} no ${what}.`];
  });
}
// A blocker and a warning must not look the same: one stops the archive, the
// other is advisory. They once shared the amber styling, so "Blocks archive:
// top (120) exceeds total depth (100)" read like a suggestion.
function _paintBox(el,hard,soft){
  const lines=[...hard.map(x=>`<span class="warn-block"><span class="mark">✖</span> Blocks archive: ${esc(x)}</span>`),
               ...soft.map(x=>`<span class="warn-soft"><span class="mark">⚠</span> ${esc(x)}</span>`)],html=lines.join('');
  if(html===el._says)return;
  el._says=html;
  holdStill(()=>{
    el.innerHTML=html;
    el.className='warn-box'+(hard.length?' has-block':(soft.length?' has-warn':''));
    el.style.display=lines.length?'':'none';
  });
}

// Does an interval profile span the pack?
//
// The same question in §5, §6 and §7: all describe the pack from the snow
// surface down to the ground, so intervals that start below the surface or stop
// above it have left part of the pack undescribed. §4 asks the same thing of
// point readings. Soft only — it never blocks the archive.
function _coverage(bodyId,noun){
  // measured rows only: an interval with no reading is left out at Archive
  const rows=rowsWhere(bodyId,'measured')
    .map(tr=>tr.querySelectorAll('input'))
    .map(ins=>({t:num(ins[0]?.value),b:num(ins[1]?.value)}));
  if(!rows.length)return[];
  return _reach(noun,Math.min(...rows.map(r=>r.b)),Math.max(...rows.map(r=>r.t)),num(gv('depth')));
}
// The two coverage sentences, worded once for §4 to §7. "the ground (0 cm)"
// and "snow surface", because "the ground surface" read as the snow's surface.
function _reach(noun,lowest,highest,hs){
  const out=[];
  if(lowest>0.51)out.push(`${noun} stop at ${lowest} cm, above the ground (0 cm)`);
  if(hs&&hs-highest>0.51)out.push(`${noun} start at ${highest} cm, below the ${hs} cm snow surface`);
  return out;
}

