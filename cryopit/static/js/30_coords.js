// Pure JS UTM <-> WGS84 --------------------------------------------
// The zone a GPS gives. Each is 6° wide, but for south-west Norway (32 reaches
// to 3° E) and Svalbard (31, 33, 35 and 37 only).
function utmZone(lat,lon){
  if(lat>=56&&lat<64&&lon>=3&&lon<12)return 32;
  if(lat>=72&&lat<=84&&lon>=0&&lon<42)return lon<9?31:lon<21?33:lon<33?35:37;
  return Math.min(60,Math.floor((lon+180)/6)+1);   // 180° E is still zone 60
}
function latLonToUtm(lat,lon){
  // Transverse Mercator forward (Snyder 1987, full terms through A^6) —
  // cm-accurate across a UTM zone. CryoPit represents UTM location as
  // zone number + hemisphere (N/S), never as a latitude-band letter.
  const a=6378137,f=1/298.257223563,b=a*(1-f),e2=1-(b*b)/(a*a),ep2=e2/(1-e2);
  const zn=utmZone(lat,lon),lcm=(zn-1)*6-180+3;
  const k0=0.9996,lr=lat*Math.PI/180,dl=(lon-lcm)*Math.PI/180;
  const n=(a-b)/(a+b);
  const A_=a*(1-n+(5/4)*(n*n-n**3)+(81/64)*(n**4-n**5));
  const B_=(3*a/2)*(n-n**2+(7/8)*(n**3-n**4)+(55/64)*n**5);
  const C_=(15*a/16)*(n*n-n**3+(3/4)*(n**4-n**5));
  const D_=(35*a/48)*(n**3-n**4+(11/16)*n**5);
  const E_=(315*a/512)*n**4;
  const M=A_*lr-B_*Math.sin(2*lr)+C_*Math.sin(4*lr)-D_*Math.sin(6*lr)+E_*Math.sin(8*lr);
  const sL=Math.sin(lr),cL=Math.cos(lr),tL=Math.tan(lr);
  const nu=a/Math.sqrt(1-e2*sL*sL),T=tL*tL,C=ep2*cL*cL,A=dl*cL;
  const east=k0*nu*(A+(1-T+C)*A**3/6+(5-18*T+T*T+72*C-58*ep2)*A**5/120)+500000;
  const north=k0*(M+nu*tL*(A*A/2+(5-T+9*C+4*C*C)*A**4/24
              +(61-58*T+T*T+600*C-330*ep2)*A**6/720))+(lat>=0?0:10000000);
  const hemisphere=lat>=0?'N':'S';
  return{e:Math.round(east*10)/10,n:Math.round(north*10)/10,zn,hemisphere};
}
function utmToLatLon(e,n,zn,hemisphere){
  // hemisphere is explicitly N or S. Northing alone cannot determine it
  // because southern UTM coordinates use a 10,000,000 m false northing.
  const a=6378137,f=1/298.257223563,b=a*(1-f),e2=1-(b*b)/(a*a),ep2=e2/(1-e2);
  const N0=hemisphere.toUpperCase()==='S'?10000000:0,k0=0.9996;
  const x=e-500000,y=n-N0,lcm=((zn-1)*6-180+3)*Math.PI/180;
  const M=y/k0,mu=M/(a*(1-e2/4-3*e2*e2/64-5*e2**3/256));
  const e1=(1-Math.sqrt(1-e2))/(1+Math.sqrt(1-e2));
  const phi1=mu+(3*e1/2-27*e1**3/32)*Math.sin(2*mu)+(21*e1*e1/16-55*e1**4/32)*Math.sin(4*mu)+(151*e1**3/96)*Math.sin(6*mu)+(1097*e1**4/512)*Math.sin(8*mu);
  const sP=Math.sin(phi1),cP=Math.cos(phi1),tP=Math.tan(phi1);
  const N1=a/Math.sqrt(1-e2*sP*sP),T1=tP*tP,C1=ep2*cP*cP,R1=a*(1-e2)/Math.pow(1-e2*sP*sP,1.5);
  const D=x/(N1*k0);
  const lat=phi1-(N1*tP/R1)*(D*D/2-(5+3*T1+10*C1-4*C1*C1-9*ep2)*D**4/24+(61+90*T1+298*C1+45*T1*T1-252*ep2-3*C1*C1)*D**6/720);
  const lon=lcm+(D-(1+2*T1+C1)*D**3/6+(5-2*C1+28*T1-3*C1*C1+8*ep2+24*T1*T1)*D**5/120)/cP;
  return{lat:Math.round(lat*180/Math.PI*1e6)/1e6,lon:Math.round(lon*180/Math.PI*1e6)/1e6};
}

// The zone: its number, and N or S for the hemisphere, as the CSV writes it.
// A GPS shows a latitude band instead ("11T" in Idaho), which used to be
// dropped without a word. Bands C to M lie south of the equator and P to X
// north, so a band is taken as its hemisphere and the field's hint says so.
// S is both a band (32–40° N) and "south"; it is taken as south, the field's
// own meaning, and §1's readout shows the pit far away when the band was meant.
function parseZone(v){
  const m=String(v||'').trim().toUpperCase().match(/^(\d{1,2})([C-HJ-NP-X])$/);
  if(!m||+m[1]<1||+m[1]>60)return null;
  const L=m[2];
  return{zn:+m[1],hemi:L==='S'||L<'N'?'S':'N',band:L==='N'||L==='S'?'':L};
}
function zoneHint(){
  const z=parseZone(gv('utmz')),h=document.getElementById('utmz-hint');
  if(h)h.textContent=z&&z.band?`band ${z.band}: ${z.hemi==='N'?'north':'south'} of the equator`:'';
}
// Latitude/longitude and UTM each fill in the other on every keystroke, so what
// is saved comes from the whole number typed. Setting a field here fires no
// input event, so one conversion cannot set off the other. (A 0.2 s rest after
// each conversion used to guard against that. It ignored the keys pressed
// meanwhile, and at typing speed kept the UTM of a longitude missing its last
// digits.)
// A field noted as converted was never typed: once what it came from is no
// longer whole it is emptied, not left at what the last digit gave.
const LATLON=['lat','lon'],UTM=['utme','utmn','utmz'];
function _coordNote(id,text){
  const el=document.getElementById(id+'-note');   // the zone has no note
  if(el)el.textContent=text;
}
function _fillCoords(from,to,values,note){
  if(!values){
    if(!document.getElementById(to[0]+'-note').textContent)return;
    values=to.map(()=>'');note='';
  }
  to.forEach((id,i)=>{document.getElementById(id).value=values[i];_coordNote(id,note);});
  from.forEach(id=>_coordNote(id,''));
  zoneHint();
}
// Coordinates as a map or a compass copies them, pasted in either box, fill both:
//   43.615, -116.202  ·  43.61500° N, 116.20200° W  ·  43°36′54″ N  116°12′9″ W
// Gives {lat, lon}, {lat} or {lon}, and null for any other text.
const _DEG=String.raw`([-\u2212\u2013]?\d+(?:[.,]\d+)?)\s*°?(?:\s*(\d+(?:[.,]\d+)?)\s*['′’](?!'))?(?:\s*(\d+(?:[.,]\d+)?)\s*(?:["″”]|''))?`;
const _COORD=new RegExp(String.raw`\b([NSEW])\s*${_DEG}|${_DEG}(?:\s*([NSEW])(?:orth|outh|ast|est)?\b)?`,'gi');
function readCoords(text,box){
  const found=[...text.matchAll(_COORD)].map(m=>{
    const [deg,min,sec]=(m[1]?m.slice(2,5):m.slice(5,8)).map(x=>num((x||'0').replace(',','.').replace(/^\D/,'')));
    const letter=(m[1]||m[8]||'').toUpperCase(),minus=/^\D/.test(m[1]?m[2]:m[5])||letter==='S'||letter==='W';
    return{letter,value:Math.round((deg+min/60+sec/3600)*1e6)/1e6*(minus?-1:1)};
  });
  if(found.length!==1&&found.length!==2)return null;
  const out={};
  found.forEach(({letter,value},k)=>{out[letter?'NS'.includes(letter)?'lat':'lon':found.length===1?box:LATLON[k]]=value;});
  return Object.keys(out).length===found.length&&Math.abs(out.lat??0)<=90&&Math.abs(out.lon??0)<=180?out:null;
}
function initCoordPaste(){
  document.addEventListener('paste',e=>{
    if(!LATLON.includes(e.target.id))return;
    const text=(e.clipboardData&&e.clipboardData.getData('text/plain')||'').trim();
    if(/^[-\u2212\u2013]?\d*[.,]?\d*$/.test(text))return;   // one plain number: the browser's own paste
    e.preventDefault();
    Object.entries(readCoords(text,e.target.id)||{}).forEach(([id,v])=>{
      const el=document.getElementById(id);el.value=v;el.dispatchEvent(new Event('input',{bubbles:true}));
    });
  });
}
function onUTM(){
  zoneHint();
  const e=num(gv('utme')),n=num(gv('utmn')),z=parseZone(gv('utmz'));
  const r=e===null||n===null||!z?null:utmToLatLon(e,n,z.zn,z.hemi);
  _fillCoords(UTM,LATLON,r&&[r.lat,r.lon],'from UTM');
}
function onLatLon(){
  const lat=num(gv('lat')),lon=num(gv('lon'));
  const r=lat===null||lon===null?null:latLonToUtm(lat,lon);
  _fillCoords(LATLON,UTM,r&&[r.e,r.n,r.zn+r.hemisphere],'from lat/lon');
}
