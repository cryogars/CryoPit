// §6 shows the liquid water content beside each permittivity as it is typed:
// the numbers the LWC file will hold (docs/LWC.md). The formulas repeat
// cryopit/lwc.py operation for operation, and the density and rounding repeat
// export.py, so both give the same digits; tests/test_lwc_live.mjs holds them
// to it. Change one, change the other.

function _lwcDry(density,w){return density-10*Math.max(0,w);}

function wiseLwc(permittivity,density){
  const d=density/1000;let w=0;
  for(let i=0;i<5;i++){
    const ds=d-w;
    w=(permittivity-1-1.202*ds-0.983*ds*ds)/21.3;
  }
  return Math.max(0,100*w);
}

function snowproLwc(permittivity,density){
  let w=0;
  for(let i=0;i<5;i++){
    const rho=_lwcDry(density,w)/1000;
    const c=1+1.92*rho+0.44*rho*rho-permittivity;
    w=(-0.206+Math.sqrt(Math.max(0,0.206*0.206-4*0.0046*c)))/(2*0.0046);
  }
  return Math.max(0,w);
}

function snowpro17Lwc(permittivity,density){
  let w=0;
  for(let i=0;i<5;i++){
    const rho=_lwcDry(density,w);
    // Eq. 3 is in the dry snow's ε − 1, the axis of the manual's chart
    const x=(586.514-Math.sqrt(Math.max(0,586.514*586.514-4*59.938*rho)))/(2*59.938);
    const d=permittivity-(1+x);
    w=0.271*(d*d*d)-2.688*(d*d)+10.337*d;
  }
  return Math.max(0,w);
}

// Each sensor's formula and range, % by volume, as lwc.py's LWC_FORMULAS:
// beyond the range §6 shows "> 20 %" and the LWC file has -9999.
const SENSOR_RANGE=20;
const LWC_FORMULAS={
  'SLF SnowPro-40':[snowproLwc,SENSOR_RANGE],'SLF SnowPro-30':[snowproLwc,SENSOR_RANGE],
  'SLF SnowPro-17':[snowpro17Lwc,SENSOR_RANGE],'A2 Photonic WISe':[wiseLwc,SENSOR_RANGE],
};

// Python's round(x) and round(x, 1), which the CSV uses: an exact half goes
// to the even neighbour, where Math.round and toFixed go up. Exact halves are
// the only numbers where they differ, and x*2 or x*4 finds them exactly.
function pyRound(x,digits){
  const q=digits?x*4:x*2;
  if(Number.isInteger(q)&&q%2!==0){
    const lo=Math.floor(digits?x*10:x),n=lo%2===0?lo:lo+1;
    return digits?n/10:n;
  }
  return digits?Number(x.toFixed(1)):Math.round(x);
}

// The density at a height: of the interval that starts there, to half a
// centimetre, the lower of two as near. Mirrors _density_at() in export.py.
function _densityAt(dens,top){
  let best=null;
  for(const t of dens.keys())
    if(best===null||Math.abs(t-top)<Math.abs(best-top)||(Math.abs(t-top)===Math.abs(best-top)&&t<best))best=t;
  return best!==null&&Math.abs(best-top)<=0.5?dens.get(best):undefined;
}

// Each §6 reading's LWC, with the density the LWC file uses: the §5
// interval with the same top, its profiles averaged to one decimal; when two
// share a top, the lower interval's, as the file sorts them.
function refreshLwc(){
  const[lwc,most]=LWC_FORMULAS[gv('lwc-inst')]||[];
  const dens=new Map();
  if(lwc){
    [...document.querySelectorAll('#db tr')].map(tr=>{
      const ins=tr.querySelectorAll('input');
      const mean=meanDensity([ins[2],ins[3],ins[4]]);
      return{top:num(ins[0]&&ins[0].value),avg:mean===null?null:pyRound(mean,1)};
    }).filter(r=>r.top!==null&&r.avg!==null)
      .sort((a,b)=>b.top-a.top)
      .forEach(r=>dens.set(r.top,r.avg));
  }
  document.querySelectorAll('#lb tr').forEach(tr=>{
    const ins=tr.querySelectorAll('input'),top=num(ins[0]&&ins[0].value);
    const d=top===null?undefined:_densityAt(dens,top);
    tr.querySelectorAll('td.perm').forEach((td,k)=>{
      const p=num(ins[2+k]&&ins[2+k].value),out=td.querySelector('.lwc-out');
      const shown=!!lwc&&p!==null&&p>1&&p<=12;
      const w=shown&&d!==undefined?pyRound(lwc(p,d),1):null,over=w!==null&&w>most;
      out.textContent=!shown?'':d===undefined?'—':over?'> '+most+' %':w.toFixed(1)+' %';
      out.classList.toggle('over',over);
      td.classList.toggle('has-lwc',shown);
      td.title=!shown?'':d===undefined?'No LWC: it needs a density interval with the same top'
        :over?`Beyond the sensor's range, 0–${most} % by volume: the LWC file has -9999 (docs/LWC.md)`
        :'Liquid water content, % by volume (docs/LWC.md)';
    });
  });
}
