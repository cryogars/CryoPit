// §4 temperature chart -----------------------------------------------------
// The readings as they are typed, beside the table: a dropped minus sign or a
// height typed into the wrong row shows as a spike at once, not as a line in
// a warning box. Drawn in the browser (the §10 figure takes a server round
// trip), with the §10 figure's conventions: temperature along the top, height
// up the side, 0 °C dashed. Colours come from CSS, so both themes work.
let _tcFocus=-1;

function _tcStep(span,target){
  const raw=span/Math.max(1,target),p=Math.pow(10,Math.floor(Math.log10(raw))),m=raw/p;
  return (m<=1?1:m<=2?2:m<=5?5:10)*p;
}
function _tcTicks(lo,hi,step){
  const out=[];
  for(let v=Math.ceil(lo/step)*step;v<=hi+1e-9;v+=step)out.push(Math.round(v*1000)/1000);
  return out;
}
const _tcNum=v=>String(v).replace('-','−');

// What a point says: '' (fine), 'warn' or 'bad', from the same bands that
// colour the table's cells (80_layer_density.js).
function _tcState(h,t,hs){
  const rb=typeof tempReadingBand==='function'?tempReadingBand(t):'';
  const hb=typeof tempHeightBand==='function'?tempHeightBand(h,hs):'';
  if(rb.startsWith('too-')||hb.startsWith('too-'))return 'bad';
  if(rb||hb)return 'warn';
  return '';
}

function drawTempChart(){
  const svg=document.getElementById('t-chart');
  if(!svg)return;
  const hs=num(gv('depth'));
  const rows=[...document.querySelectorAll('#tb tr')].map((tr,i)=>{
    const ins=tr.querySelectorAll('input');
    return{i,h:num(ins[0]&&ins[0].value),t:num(ins[1]&&ins[1].value)};
  }).filter(r=>r.h!==null);
  const pts=rows.filter(r=>r.t!==null).sort((a,b)=>b.h-a.h);
  // There from the first height on: its axes, faint, wait for the readings. A
  // phone, where it takes a screen of its own, shows it from the first reading.
  const fig=svg.parentElement,none=!rows.length,empty=!pts.length;
  if(fig.hidden!==none||fig.classList.contains('is-empty')!==empty)
    holdStill(()=>{fig.hidden=none;fig.classList.toggle('is-empty',empty);});
  const box=svg.getBoundingClientRect();
  if(none||!box.width||!box.height)return;   // collapsed or hidden: drawn when shown
  const W=Math.round(box.width),H=Math.round(box.height);

  const L=60,R=18,T=36,B=18,pw=W-L-R,ph=H-T-B;
  const hsVal=hs&&hs>0?hs:null;
  const hTop=Math.max(hsVal||0,...rows.map(p=>p.h));
  const hBot=Math.min(0,...rows.map(p=>p.h));
  const hm=Math.max(3,0.04*(hTop-hBot));
  const y0=hBot-hm,y1=hTop+(hsVal?2*hm:hm);         // room for the surface's label under the axis
  const tLo=empty?-10:Math.min(-1,...pts.map(p=>p.t)),tHi=Math.max(0,...pts.map(p=>p.t));
  const tp=Math.max(0.5,0.06*(tHi-tLo));
  const x0=tLo-tp,x1=tHi+tp;
  const X=t=>L+(t-x0)/(x1-x0)*pw,Y=h=>T+(y1-h)/(y1-y0)*ph;

  let s='';
  const xs=_tcStep(x1-x0,W<360?4:6),ys=_tcStep(y1-y0,Math.max(4,Math.round(ph/70)));
  // The units ride on the last tick of each axis: "0 °C", "150 cm".
  const xt=_tcTicks(x0,x1,xs),yt=_tcTicks(y0,y1,ys);
  xt.forEach((v,k)=>{
    const last=k===xt.length-1,x=X(v),label=_tcNum(v)+(last?' °C':'');
    const end=last&&x+label.length*3.6>W-10;          // keep "°C" inside the card
    s+=`<line class="tc-grid" x1="${x}" x2="${x}" y1="${T}" y2="${T+ph}"/>`;
    s+=`<text class="tc-tick" x="${end?W-10:x}" y="${T-12}" text-anchor="${end?'end':'middle'}">${label}</text>`;
  });
  yt.forEach((v,k)=>{
    const top=k===yt.length-1;
    s+=`<line class="tc-grid" x1="${L}" x2="${L+pw}" y1="${Y(v)}" y2="${Y(v)}"/>`;
    s+=`<text class="tc-tick" x="${L-8}" y="${Y(v)+4}" text-anchor="end">${_tcNum(v)}${top?' cm':''}</text>`;
  });
  s+=`<line class="tc-zero" x1="${X(0)}" x2="${X(0)}" y1="${T}" y2="${T+ph}"/>`;
  s+=`<line class="tc-ground" x1="${L}" x2="${L+pw}" y1="${Y(0)}" y2="${Y(0)}"/>`;
  if(hsVal)s+=`<line class="tc-surface" x1="${L}" x2="${L+pw}" y1="${Y(hsVal)}" y2="${Y(hsVal)}"/>`;
  if(!empty)s+=`<polyline class="tc-line" points="${pts.map(p=>X(p.t)+','+Y(p.h)).join(' ')}"/>`;
  pts.forEach(p=>{
    const st=_tcState(p.h,p.t,hs),cur=p.i===_tcFocus?' is-current':'';
    s+=`<circle class="tc-pt${st?' '+st:''}${cur}" data-row="${p.i}" cx="${X(p.t)}" cy="${Y(p.h)}" r="${cur?6:4.5}">`
      +`<title>${_tcNum(p.t)} °C at ${_tcNum(p.h)} cm</title></circle>`;
  });
  // Line labels go on top, haloed, so a reading under one stays readable.
  s+=`<text class="tc-lbl" x="${L+6}" y="${Y(0)-7}">Ground</text>`;
  // The surface's ends before the 0 °C line when that line is near the edge.
  const end=X(0)>L+pw-140?X(0)-7:L+pw-6;
  if(hsVal)s+=`<text class="tc-lbl" x="${end}" y="${Y(hsVal)-7}" text-anchor="end">Surface · ${_tcNum(hsVal)} cm</text>`;
  svg.setAttribute('viewBox',`0 0 ${W} ${H}`);
  svg.innerHTML=s;
  const ts=pts.map(p=>p.t),lo=Math.min(...ts),hi=Math.max(...ts);
  svg.setAttribute('aria-label',empty?'Temperature profile: no readings yet'
    :`Temperature profile: ${pts.length} reading${pts.length===1?'':'s'}, `
      +(lo===hi?`${_tcNum(lo)} °C`:`${_tcNum(lo)} to ${_tcNum(hi)} °C`));
}

// The row being typed in is ringed on the chart; a point, clicked, opens its
// row's reading.
function initTempChart(){
  const svg=document.getElementById('t-chart'),tb=document.getElementById('tb');
  if(!svg||!tb)return;
  const focusRow=tr=>{
    const i=tr?[...tb.children].indexOf(tr):-1;
    if(i!==_tcFocus){_tcFocus=i;drawTempChart();}
  };
  tb.addEventListener('focusin',e=>focusRow(e.target.closest('tr')));
  tb.addEventListener('focusout',e=>{if(!tb.contains(e.relatedTarget))focusRow(null);});
  svg.addEventListener('click',e=>{
    const pt=e.target.closest&&e.target.closest('.tc-pt');
    const tr=pt&&tb.children[Number(pt.dataset.row)];
    const input=tr&&tr.querySelectorAll('input')[1];
    if(input){input.focus();input.select&&input.select();}
  });
  if(typeof ResizeObserver==='function')new ResizeObserver(()=>drawTempChart()).observe(svg);
  drawTempChart();
}
