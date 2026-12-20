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

const LWC_FORMULAS={
  'SLF SnowPro-40':snowproLwc,'SLF SnowPro-30':snowproLwc,
  'SLF SnowPro-17':snowpro17Lwc,'A2 Photonic WISe':wiseLwc,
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

// Each §6 reading's LWC, with the density the LWC file uses: the §5
// interval with the same rounded top, its profiles averaged to one decimal;
// when two share a top, the lower interval's, as the file sorts them.
function refreshLwc(){
  const lwc=LWC_FORMULAS[gv('lwc-inst')];
  const dens=new Map();
  if(lwc){
    [...document.querySelectorAll('#db tr')].map(tr=>{
      const ins=tr.querySelectorAll('input');
      const v=[ins[2],ins[3],ins[4]].map(i=>num(i&&i.value)).filter(x=>x!==null&&x>0);
      return{top:num(ins[0]&&ins[0].value),avg:v.length?pyRound(v.reduce((a,b)=>a+b,0)/v.length,1):null};
    }).filter(r=>r.top!==null&&r.avg!==null)
      .sort((a,b)=>b.top-a.top)
      .forEach(r=>dens.set(pyRound(r.top,0),r.avg));
  }
  document.querySelectorAll('#lb tr').forEach(tr=>{
    const ins=tr.querySelectorAll('input'),top=num(ins[0]&&ins[0].value);
    const d=top===null?undefined:dens.get(pyRound(top,0));
    tr.querySelectorAll('td.perm').forEach((td,k)=>{
      const p=num(ins[2+k]&&ins[2+k].value),out=td.querySelector('.lwc-out');
      const shown=!!lwc&&p!==null&&p>1&&p<=12;
      out.textContent=!shown?'':d===undefined?'—':pyRound(lwc(p,d),1).toFixed(1)+' %';
      td.classList.toggle('has-lwc',shown);
      td.title=!shown?'':d===undefined?'No LWC: it needs a §5 density interval with the same top'
        :'Liquid water content, % by volume (docs/LWC.md)';
    });
  });
}
