// Live core rail — miniature of the snowpack, redrawn as you type ------
let _miniT=null;
function scheduleMini(){clearTimeout(_miniT);_miniT=setTimeout(drawMini,300);}

const DENSITY_GRID_DZ_CM=1;
// Any height may sit up to 10 cm above the recorded total depth: the surface
// along a pit wall is rarely flat. The §4–§8 checks (80_layer_density.js) warn
// within it and block beyond; mirrors repository.ABOVE_SURFACE_CM. Here, not
// there, because this file loads first and keeps blocked rows out of SWE.
const ABOVE_SURFACE_CM=10;
function _densityBulk(column){
  if(!column.length)return{bulk:null,swe:null};
  let rt=0,t=0;
  column.forEach(r=>{const th=r.top-r.bottom;if(th>1e-9){rt+=r.rho*th;t+=th;}});
  return t>1e-9?{bulk:rt/t,swe:rt/100}:{bulk:null,swe:null};
}
function _neighborFillExact(column,hs){
  const col=column.map(r=>({...r})).sort((a,b)=>b.top-a.top);
  if(!col.length||!hs)return{column:[],filledCm:0};
  let filledCm=0;
  if(hs-col[0].top>1e-9){filledCm+=hs-col[0].top;col[0].top=hs;}
  const full=[];
  for(let i=0;i<col.length;i++){
    full.push(col[i]);
    if(i+1<col.length){
      const gap=col[i].bottom-col[i+1].top;
      if(gap>1e-9){full.push({top:col[i].bottom,bottom:col[i+1].top,
        rho:(col[i].rho+col[i+1].rho)/2});filledCm+=gap;}
    }
  }
  const last=col[col.length-1];
  if(last.bottom>1e-9){filledCm+=last.bottom;last.bottom=0;}
  return{column:full,filledCm};
}
function _refinedGridEdges(meas,hs){
  const dz=DENSITY_GRID_DZ_CM,n=Math.floor(hs/dz),edges=[];
  for(let i=0;i<=n;i++)edges.push(i*dz);
  if(!edges.length)edges.push(0);
  if(hs-edges[edges.length-1]>1e-9)edges.push(hs);
  else edges[edges.length-1]=hs;
  const spans=meas.map(r=>[Math.max(0,r.bottom),Math.min(hs,r.top)])
    .filter(([lo,hi])=>hi-lo>1e-9).sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
  spans.forEach(([lo,hi])=>edges.push(lo,hi));
  const merged=[];
  spans.forEach(([lo,hi])=>{
    if(merged.length&&lo<=merged[merged.length-1][1]+1e-9)
      merged[merged.length-1][1]=Math.max(merged[merged.length-1][1],hi);
    else merged.push([lo,hi]);
  });
  for(let i=0;i+1<merged.length;i++)edges.push((merged[i][1]+merged[i+1][0])/2);
  const out=[];
  edges.filter(e=>e>=-1e-9&&e<=hs+1e-9).sort((a,b)=>a-b)
    .forEach(e=>{if(!out.length||e-out[out.length-1]>1e-9)out.push(e);});
  return out;
}
function _gridResolve(meas,hs){
  if(!meas.length||!hs)return{column:[],filledCm:0};
  const edges=_refinedGridEdges(meas,hs);
  const cells=[];
  for(let i=0;i+1<edges.length;i++){
    const bottom=edges[i],top=edges[i+1],z=(top+bottom)/2;
    const covers=meas.filter(r=>z>=r.bottom&&z<r.top);
    cells.push({top,bottom,z,rho:covers.length?
      covers.reduce((sum,r)=>sum+r.rho,0)/covers.length:null,measured:covers.length>0});
  }
  const good=cells.map((c,i)=>c.rho!=null?i:-1).filter(i=>i>=0);
  if(!good.length)return{column:[],filledCm:0};
  let filledCm=0;
  cells.forEach((c,i)=>{
    if(c.rho!=null)return;
    // distance to the populated cell's nearest EDGE (see density.py)
    const dist=j=>Math.max(0,cells[j].bottom-c.z,c.z-cells[j].top);
    let best=good[0],bestD=dist(best);
    good.slice(1).forEach(j=>{const d=dist(j);
      if(d<bestD-1e-12||(Math.abs(d-bestD)<=1e-12&&j<best)){best=j;bestD=d;}});
    c.rho=cells[best].rho;c.measured=false;filledCm+=c.top-c.bottom;
  });
  return{column:cells.map(({top,bottom,rho})=>({top,bottom,rho})),filledCm};
}
function resolveDensityLive(measurements,hs,method='interval_precedence'){
  const meas=(measurements||[]).map(r=>({...r})).sort((a,b)=>b.top-a.top||b.bottom-a.bottom);
  if(!meas.length||!hs)return{column:[],bulk:null,swe:null,filledCm:0};
  let result;
  if(method==='depth_grid_averaging'){
    result=_gridResolve(meas,hs);
  }else{
    // Historical interval precedence: resolve against the last interval that
    // actually survived clipping. A swallowed interval must not constrain the
    // next measurement (mirrors cryopit/density.py clean_intervals()).
    const clipped=[];
    meas.forEach(src=>{
      const r={...src};
      if(clipped.length&&r.top>clipped[clipped.length-1].bottom+1e-9)
        r.top=clipped[clipped.length-1].bottom;
      if(r.top>r.bottom+1e-9)clipped.push(r);
    });
    // Then the surface: SWE describes the pit from its total depth down, so
    // a top above it is cut there and an interval wholly above drops out.
    // After precedence, as in density.py _below_surface().
    const below=clipped.filter(r=>r.bottom<hs-1e-9).map(r=>({...r,top:Math.min(r.top,hs)}));
    result=_neighborFillExact(below,hs);
  }
  return{...result,..._densityBulk(result.column)};
}
// Where the rail is hidden, on a phone or an iPad, what the densities come to
// stands under the table that holds them: §5's, or §7's when the layers do.
function _liveLine(from){
  document.querySelectorAll('.live').forEach(l=>{
    l.hidden=l.dataset.from!==from;
    if(l.hidden)return;
    const says=id=>document.getElementById(id).textContent;
    l.querySelectorAll('[data-live]').forEach(b=>{b.textContent=says(b.dataset.live);});
    l.querySelector('small').textContent=[says('mc-cov-lbl'),says('mc-cov')].filter(Boolean).join(' · ');
  });
}
// The height everything is counted from: the total depth or, in a pit without
// one, the top of its highest cut or layer. Mirrors density.py surface().
function snowSurface(hs,...tables){
  return hs>0?hs:Math.max(0,...tables.flat().filter(r=>r.top!=null&&r.bottom!=null).map(r=>r.top));
}
function drawMini(){
  // §4's chart rides on the same 300 ms pause; it has readings before there is
  // any stratigraphy, so it goes before the returns below.
  if(typeof drawTempChart==='function')drawTempChart();
  const el=document.getElementById('mini-core');
  if(!el)return;
  const p=collect();
  const HS=p.meta.total_depth||0;
  const strat=(p.stratigraphy||[]).filter(l=>l.top!=null&&l.bottom!=null);
  const from=snowSurface(HS,p.density||[],strat);
  document.getElementById('mc-hs').textContent=HS?HS+' cm':'—';
  document.getElementById('mc-lay').textContent=strat.length||'—';
  // Bulk density and SWE use the pit's selected density-resolution method.
  // The backend implementation in cryopit/density.py is authoritative; this
  // browser mirror exists so the rail updates immediately while data are typed.
  if(typeof densityWarnings==='function')densityWarnings();
  // what Archive refuses stays out; resolveDensityLive() cuts the rest at HS
  const inBounds=d=>d.bottom>=0&&(!HS||d.top<=HS+ABOVE_SURFACE_CM);
  let meas=(p.density||[])
    .filter(d=>d.top!=null&&d.bottom!=null&&d.top>d.bottom&&inBounds(d)&&[d.a,d.b,d.c].some(x=>x!=null&&x>0))
    .map((d,i)=>{const v=[d.a,d.b,d.c].filter(x=>x!=null&&x>0);
      return{top:d.top,bottom:d.bottom,rho:v.reduce((a,b)=>a+b)/v.length,rowId:i};});
  let fromLayers=false;
  if(!meas.length){
    meas=(p.stratigraphy||[])
      .filter(l=>l.top!=null&&l.bottom!=null&&l.top>l.bottom&&inBounds(l)&&l.layer_density!=null&&l.layer_density>0)
      .map((l,i)=>({top:l.top,bottom:l.bottom,rho:l.layer_density,rowId:i}));
    fromLayers=meas.length>0;
  }
  const method=p.meta.density_resolution_method;
  const resolved=resolveDensityLive(meas,from,method);
  const bulk=resolved.bulk,swe_mm=resolved.swe,filledCm=resolved.filledCm;

  document.getElementById('mc-den').textContent = bulk!=null ? Math.round(bulk)+' kg/m³' : '—';
  document.getElementById('mc-swe').textContent = swe_mm!=null ? Math.round(swe_mm)+' mm' : '—';
  // Coverage / honesty line: say explicitly that DENSITY (not depth) was filled.
  if(swe_mm!=null && !HS){
    document.getElementById('mc-cov-lbl').textContent='no total depth';
    document.getElementById('mc-cov').textContent=`from ${from} cm`;
  } else if(swe_mm!=null){
    if(filledCm>=0.5){
      document.getElementById('mc-cov-lbl').textContent='gap-filled '+(fromLayers?'layer ':'')+'density';
      document.getElementById('mc-cov').textContent=Math.round(filledCm)+' cm';
    } else {
      document.getElementById('mc-cov-lbl').textContent='measured '+(fromLayers?'layer ':'')+'density';
      document.getElementById('mc-cov').textContent='full depth';
    }
  } else {
    document.getElementById('mc-cov-lbl').textContent='';
    document.getElementById('mc-cov').textContent='';
  }
  _liveLine(swe_mm==null?'':fromLayers?'s':'d');
  const temps=(p.temperature||[]).map(t=>t.temp).filter(t=>t!=null);
  document.getElementById('mc-tmin').textContent=
    temps.length?Math.min(...temps).toFixed(1)+' °C':'—';
  // The mini column is drawn on the sheet, so it takes the sheet's ink and
  // follows the theme along with everything else below the command bar.
  const css=getComputedStyle(document.documentElement);
  const ink3=css.getPropertyValue('--ink3').trim()||'#56697d';
  const rule2=css.getPropertyValue('--rule2').trim()||'#c3d1de';
  const Wm=84,Hm=252,cx=22,cw=40,pad=10,col=Hm-2*pad;
  if(!strat.length||!from){
    el.innerHTML=`<svg width="${Wm}" height="${Hm}" viewBox="0 0 ${Wm} ${Hm}" xmlns="http://www.w3.org/2000/svg">`+
      `<rect x="${cx}" y="${pad}" width="${cw}" height="${col}" fill="none" stroke="${rule2}" stroke-width="1" stroke-dasharray="3,3" rx="2"/>`+
      `<text x="${cx+cw/2}" y="${Hm/2}" text-anchor="middle" font-size="8" font-family="var(--sans)" fill="${ink3}">empty</text></svg>`;
    return;
  }
  const y=h=>pad+(1-(h/from))*col;
  let s2=`<svg width="${Wm}" height="${Hm}" viewBox="0 0 ${Wm} ${Hm}" xmlns="http://www.w3.org/2000/svg" style="font-family:var(--sans)">`;
  s2+=`<text x="${cx+cw/2}" y="${pad-2}" text-anchor="middle" font-size="7" fill="${ink3}">${from}</text>`;
  s2+=`<text x="${cx+cw/2}" y="${Hm-1}" text-anchor="middle" font-size="7" fill="${ink3}">0</text>`;
  strat.forEach(l=>{
    const yT=y(Math.min(l.top,from)),yB=y(Math.max(l.bottom,0));
    const c=grainColor(l.gtype)||ink3;
    // hover tooltip: the mini can't label layers (esp. thin ones), so each
    // rect carries its facts — grain type, extent, hardness, wetness
    // the tooltip's ρ is THIS LAYER's recorded density (§7) — nothing else.
    // No layer density recorded = no ρ shown; interval densities from §5
    // stay in the SWE/bulk numbers where they belong.
    const tip=`${l.gtype||'?'} · ${l.top}-${l.bottom} cm${l.hardness?' · '+l.hardness:''}${l.wetness?' · '+l.wetness:''}${(l.layer_density!=null&&l.layer_density>0)?' · ρ '+Math.round(l.layer_density)+' kg/m³':''}`;
    s2+=`<rect x="${cx}" y="${yT}" width="${cw}" height="${Math.max(1,yB-yT)}" fill="${c}" fill-opacity="0.8" stroke="${rule2}" stroke-width="0.5"><title>${tip}</title></rect>`;
    if(yB-yT>10)s2+=`<text x="${cx+cw+4}" y="${(yT+yB)/2+2}" font-size="7" fill="${ink3}">${l.gtype||''}</text>`;
  });
  s2+=`<rect x="${cx}" y="${y(from)}" width="${cw}" height="${y(0)-y(from)}" fill="none" stroke="${rule2}" stroke-width="1" rx="2"/>`;
  s2+=`</svg>`;
  el.innerHTML=s2;
}

// No precipitation is of no type, and precipitation is of some type: the rate
// decides which types can be picked. `picked` when the rate was just changed,
// and the type follows it; a pit being opened keeps what it was archived with.
function syncPrecipType(picked){
  const rate=gcs('pr'),dry=rate.includes('None'),types=[...document.querySelectorAll('input[name="pt"]')];
  const none=types.find(t=>t.value==='None');if(!none)return;
  if(picked&&dry)types.forEach(t=>{t.checked=t===none;});
  else if(picked&&(rate.length||none.disabled))none.checked=false;   // a None the rate put there goes with it
  types.forEach(t=>{
    t.disabled=dry?(t===none)===t.checked:!!rate.length&&t===none&&!t.checked;
    t.closest('.tog').classList.toggle('on',t.checked);
  });
}
document.querySelectorAll('.toggles input').forEach(inp=>{
  inp.addEventListener('change',()=>{
    // Weather is multi-select, except that “None” remains exclusive. Selecting
    // None clears specific precipitation observations; selecting a specific
    // observation clears None. This preserves a coherent scientific value
    // while still allowing weather to change during the pit.
    const multi=inp.closest('[data-weather-multi]'),one=inp.closest('[data-pick-one]');
    if(one&&inp.checked)one.querySelectorAll('input').forEach(r=>{r.checked=r===inp;});
    if(multi&&inp.checked){
      const exclusive=multi.dataset.exclusiveValue||'';
      const peers=[...multi.querySelectorAll('input[type="checkbox"]')];
      if(exclusive){
        if(inp.value===exclusive)peers.forEach(r=>{if(r!==inp)r.checked=false;});
        else peers.forEach(r=>{if(r.value===exclusive)r.checked=false;});
      }
    }
    if(inp.name){document.querySelectorAll(`input[name="${inp.name}"]`).forEach(r=>r.closest('.tog').classList.toggle('on',r.checked));}
    else{inp.closest('.tog').classList.toggle('on',inp.checked);}
    if(inp.name==='pr')syncPrecipType(true);
    tick();
  });
});

// Live redraw on ANY edit to a measurement table — including the last/only row.
// Event delegation on the <tbody> elements catches input/change from every
// current and future cell with one listener each.
['tb','db','lb','sb','ssab'].forEach(id=>{
  const body=document.getElementById(id);
  if(!body)return;
  // Validation runs IMMEDIATELY; only the profile redraw is debounced.
  // Both used to share the 300 ms timer, so a typo sat unmarked for a third of
  // a second and a correction stayed red just as long — long enough to read as
  // "it didn't fire". Recomputing the warning boxes is a handful of DOM reads;
  // rendering the mini profile is the expensive part worth throttling.
  // densityWarnings() paints BOTH #d-warn and #s-warn, despite the name
  const liveValidate=()=>{
    if(typeof densityWarnings==='function')densityWarnings();
    // a layer's camera unlocks the moment its interval is complete
    if(id==='sb')layersChanged();
    if(typeof syncChecklistFromEvidence==='function')syncChecklistFromEvidence();
  };
  body.addEventListener('input', ()=>{liveValidate();scheduleMini();});
  body.addEventListener('change', ()=>{liveValidate();scheduleMini();});   // <select> grain-type etc.
});


