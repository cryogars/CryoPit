const TABLE_ENTER_BODIES=new Set(['tb','db','lb','sb','ssab']);
let _tableEnterNavReady=false;

function _isTableEnterInput(el){
  if(!el||String(el.tagName||'').toUpperCase()!=='INPUT')return false;
  const type=String(el.type||'text').toLowerCase();
  return !el.disabled&&!el.readOnly&&!['checkbox','radio','file','button','submit','reset','hidden'].includes(type);
}

// Enter and ↓ go to the same field one row down, ↑ one row up.
function handleTableEnter(e){
  if(!['Enter','ArrowDown','ArrowUp'].includes(e.key))return;
  if(e.shiftKey||e.ctrlKey||e.altKey||e.metaKey||e.isComposing)return;
  const input=e.target;
  if(!_isTableEnterInput(input))return;
  const body=input.closest&&input.closest('tbody');
  if(!body||!TABLE_ENTER_BODIES.has(body.id))return;

  // Enter is navigation inside these tables, never implicit form submission.
  // Row creation stays explicit through each section's existing Add control.
  e.preventDefault();
  const row=input.closest('tr'),cell=input.closest('td');
  if(!row||!cell)return;
  const rows=[...(body.rows||[])].filter(tr=>!tr.classList||!tr.classList.contains('lp-row'));   // past an open photo list
  const next=rows[rows.indexOf(row)+(e.key==='ArrowUp'?-1:1)];
  if(!next){if(e.key==='Enter')keyboardAway();return;}  // first or final existing row: stay put
  const nextCell=next.cells&&next.cells[cell.cellIndex];
  if(!nextCell)return;
  const target=[...nextCell.querySelectorAll('input')].find(_isTableEnterInput);
  if(target)target.focus();
}

function initTableEnterNavigation(){
  if(_tableEnterNavReady)return;
  document.addEventListener('keydown',handleTableEnter);
  _tableEnterNavReady=true;
}

// A PHONE'S KEYBOARD ----------------------------------------------------
// It covers half the form, and the number pad has no key to put it away. Done
// does it (its Return key, but in a table's last row only: before that it goes
// down a row), a tap beside the fields, and scrolling the field off the screen.
const _touchScreen=()=>!!(window.matchMedia&&window.matchMedia('(pointer:coarse)').matches);
const _typedIn=el=>!!el&&(el.tagName==='TEXTAREA'||el.isContentEditable||_isTableEnterInput(el));
function keyboardAway(){
  const el=document.activeElement;
  if(_typedIn(el)&&_touchScreen())el.blur();
}
function initKeyboardAway(){
  document.addEventListener('keydown',e=>{
    if(e.key==='Enter'&&!e.defaultPrevented&&!e.isComposing&&_isTableEnterInput(e.target))keyboardAway();
  });
  let from=null;
  document.addEventListener('pointerdown',e=>{from=[e.clientX,e.clientY];},true);
  document.addEventListener('pointerup',e=>{
    const tap=from&&Math.hypot(e.clientX-from[0],e.clientY-from[1])<10;
    if(tap&&!e.target.closest?.('input,select,textarea,button,a,label,summary,[contenteditable="true"]'))keyboardAway();
  },true);
  if(typeof IntersectionObserver!=='function')return;
  let seen=false;   // a field may be off the screen as it takes focus: it is scrolled to then
  const watch=new IntersectionObserver(all=>{
    const last=all[all.length-1];
    if(last.target!==document.activeElement)return;
    if(seen&&!last.isIntersecting)keyboardAway();
    seen=last.isIntersecting;
  });
  document.addEventListener('focusin',e=>{watch.disconnect();seen=false;if(_typedIn(e.target))watch.observe(e.target);});
}

// NUMBER FIELDS --------------------------------------------------------
// What is recorded is what was typed. A browser steps a focused number field
// when the page is scrolled over it, and on ↑ and ↓: one flick of a trackpad
// turned a -5.5 °C reading into -7.5 without a word. Scrolling now lets go of
// the field and scrolls the page; the arrows move between a table's rows
// (handleTableEnter) and do nothing elsewhere.
//
// A decimal comma was dropped: "0,5" was kept as 05, and a latitude of
// "39,03" as 39. It is a point now. Where a comma may mark thousands instead,
// THOUSANDS holds the most digits that can come before one ("3,050" m), and
// there it is left out. A browser set to a language that writes decimals with
// a comma reads them in number fields itself.
//
// Nothing else gets in: not a letter, which Latitude and Longitude used to take,
// and not the e of 1e3.
const THOUSANDS={elev:2,utme:3,utmn:4};
const _COMMA_BROWSER=(()=>{try{return(1.5).toLocaleString().includes(',');}catch(e){return false;}})();
const _isNumberField=el=>!!el&&el.tagName==='INPUT'&&(el.type==='number'||'coord' in el.dataset);
// `text` as it goes into the field, after `before`, what the field holds
function plainNumber(text,before='',thousands=0){
  let t=text.replace(/[\u2212\u2013]/g,'-');         // − and –, as a copied minus often is
  if(/,.*[.,]/.test(t))t=t.replace(/,(?=.*[.,])/g,'');  // 1,234.5 · 4,324,220
  return t.replace(',',(m,at)=>{
    const digits=(before+t.slice(0,at)).replace(/\D/g,'').length;
    return digits<=thousands?'':'.';
  });
}
function initNumberFields(){
  document.addEventListener('wheel',e=>{
    const el=document.activeElement;
    if(el===e.target&&_isNumberField(el)&&el.type==='number')el.blur();
  },{capture:true,passive:true});
  document.addEventListener('keydown',e=>{
    if((e.key==='ArrowUp'||e.key==='ArrowDown')&&e.target.type==='number')e.preventDefault();
  });
  document.addEventListener('beforeinput',e=>{
    const el=e.target;
    if(typeof e.data!=='string'||!_isNumberField(el)||!e.cancelable)return;
    const own=el.type==='number'&&_COMMA_BROWSER;
    const t=own?e.data.replace(/[^\d.,\u2212-]/g,''):plainNumber(e.data,el.value,THOUSANDS[el.id]).replace(/[^\d.-]/g,'');
    if(t===e.data)return;
    e.preventDefault();
    if(t)document.execCommand('insertText',false,t);   // as typed: undoable, and fires input
  });
}

// PASTE FROM A SPREADSHEET ---------------------------------------------
// Copied cells land where the cursor is: down the rows, adding what is
// missing, and across the columns. A heading row is skipped, an empty cell or
// CryoPit's own -9999 changes nothing, and Undo puts it all back.
const _ADD_ROW={tb:'t',db:'d',lb:'l',sb:'s',ssab:'sa'};
const PASTE_ROWS=500;
const _pasteCells=tr=>[...tr.querySelectorAll('input:not([readonly]):not([type=file]),select')];
// What a copied cell puts in a field: '' for nothing, null when it cannot go there.
function _pasteValue(el,text){
  const s=text.trim();if(!s)return'';
  if(el.tagName==='SELECT')return [...el.options].find(o=>o.value.toLowerCase()===s.toLowerCase())?.value??null;
  if(el.type!=='number')return s;
  const n=plainNumber(s);
  return !/^[-+]?(\d+\.?\d*|\.\d+)$/.test(n)?null:+n===-9999?'':String(+n);
}
function pasteTable(body,input,text){
  const all=text.replace(/[\r\n]+$/,'').split(/\r\n|\r|\n/).map(l=>l.split('\t'));
  closeLayerPhotos();
  const start=input.closest('tr'),at=_pasteCells(start).indexOf(input),cells=_pasteCells(start).slice(at);
  const read=line=>cells.map((el,c)=>line[c]===undefined?'':_pasteValue(el,line[c]));
  const first=read(all[0]);   // headings: nothing in it can go where it would land
  if(all.length>1&&first.includes(null)&&first.every(v=>v===null||v===''))all.shift();
  const grid=all.slice(0,PASTE_ROWS),left=all.length-grid.length;
  const before=[],added=[],rows=[...body.rows];let from=rows.indexOf(start),odd=0,done=0;
  const paste=()=>withoutTicks(()=>grid.forEach((line,r)=>{
    if(!line.some(c=>c.trim()))return;
    let tr=rows[from+r];
    if(!tr){tr=addRow(_ADD_ROW[body.id],false);added.push(tr);}
    read(line).forEach((v,c)=>{
      const el=_pasteCells(tr)[at+c];
      if(v===null)odd++;
      if(!v||!el)return;
      before.push([el,el.value]);el.value=v;
    });
    done++;_afterPaste(body.id,tr);
  }));
  const layersBack=body.id==='sb'?layersPasted(paste):(paste(),()=>{});
  input.dispatchEvent(new Event('input',{bubbles:true}));
  toast(`${done} row${done===1?'':'s'} pasted.${odd?` ${odd} cell${odd===1?' was':'s were'} not understood and left as ${odd===1?'it was':'they were'}.`:''}${left?` ${left} more did not fit: ${PASTE_ROWS} at a time.`:''}`,'',
    {id:'pasted',act:'Undo',run:()=>{
      before.reverse().forEach(([el,v])=>{el.value=v;});added.forEach(tr=>tr.remove());layersBack();
      [...body.rows].forEach(tr=>_afterPaste(body.id,tr));
      input.dispatchEvent(new Event('input',{bubbles:true}));
    }});
}
// the averages a row works out for itself
function _afterPaste(id,tr){
  if(id==='db')calcAvg(tr);
  const den=id==='sb'&&tr.querySelector('.s-den input');
  if(den)calcLayerAvg(den);
}
function initTablePaste(){
  document.addEventListener('paste',e=>{
    const input=e.target,body=input.closest&&input.closest('tbody');
    if(!body||!TABLE_ENTER_BODIES.has(body.id)||!_isTableEnterInput(input))return;
    const text=(e.clipboardData&&e.clipboardData.getData('text/plain'))||'';
    if(!/[\t\r\n]/.test(text.trim()))return;   // one value: the browser's own paste
    e.preventDefault();pasteTable(body,input,text);
  });
}

// §6's two permittivity cells, each with room for the LWC worked out from
// its reading (22_lwc.js), for every way a §6 row is made
const LWC_PERM_CELLS=`<td class="perm"><input type="number" step="0.001"><span class="lwc-out"></span></td>
      <td class="perm"><input type="number" step="0.001"><span class="lwc-out"></span></td>`;

const DEL_ICON='<i class="ic ic-x" aria-hidden="true"></i>';
function addRow(t,focus){
  const map={t:'tb',d:'db',l:'lb',s:'sb',sa:'ssab'};
  const tr=document.createElement('tr');
  if(t==='t'){
    tr.innerHTML=`<td><input type="number"></td>
      <td><input type="number" step="0.1"></td>
      <td><button class="del" onclick="delRow(this)">${DEL_ICON}</button></td>`;
  } else if(t==='d'){
    tr.innerHTML=`<td><input type="number"></td>
      <td><input type="number"></td>
      <td><input type="number" oninput="calcAvg(this.closest('tr'))"></td>
      <td><input type="number" oninput="calcAvg(this.closest('tr'))"></td>
      <td><input type="number" oninput="calcAvg(this.closest('tr'))"></td>
      <td class="avg"><input readonly placeholder="—" tabindex="-1"></td>
      <td><button class="del" onclick="delRow(this)">${DEL_ICON}</button></td>`;
  } else if(t==='l'){
    tr.innerHTML=`<td><input type="number"></td>
      <td><input type="number"></td>
      ${LWC_PERM_CELLS}
      <td><button class="del" onclick="delRow(this)">${DEL_ICON}</button></td>`;
  } else if(t==='s'){
    // Each column is as narrow as its values allow — a 168.5 cm top, a
    // four-letter grain code — so the row fits a laptop's card; with the
    // optional per-layer density columns the table scrolls sideways.
    // three cells or none — setLayerDensity() inserts the same trio when the
    // toggle is flipped, and a row built while it is already on must match
    const dcell=_layerDensityOn
      ? `<td class="s-den"><input type="number" oninput="calcLayerAvg(this)"></td>`
      + `<td class="s-den"><input type="number" oninput="calcLayerAvg(this)"></td>`
      + `<td class="s-den s-den-avg"><input type="number" readonly tabindex="-1" title="mean of ρA and ρB"></td>`
      : '';
    tr.innerHTML=`<td><input type="number"></td>
      <td><input type="number"></td>
      <td><input type="number" step="0.1"></td>
      <td><input type="number" step="0.1"></td>
      <td><input type="number" step="0.1"></td>
      <td><select class="gsel" aria-label="Grain type">${grainOptions()}</select></td>
      <td><select>${so(H)}</select></td>
      <td><select>${so(W)}</select></td>
      ${dcell}
      <td class="s-note"><input type="text"></td>
      <td class="s-cam"><button class="cam" type="button" onclick="pickLayerPhotos(this)"
        title="Attach photos of this layer" aria-label="Attach photos of this layer" disabled><i class="ic ic-camera" aria-hidden="true"></i><span class="cam-n"></span></button>
        <button class="lp-toggle" type="button" onclick="toggleLayerPhotos(this)" title="Show this layer's photographs"
        aria-label="Show this layer's photographs" style="display:none"><i class="ic ic-open" aria-hidden="true"></i></button></td>
      <td><button class="del" onclick="delRow(this)">${DEL_ICON}</button></td>`;
  } else if(t==='sa'){
    tr.innerHTML=`<td><input type="number"></td>
      <td><input type="number" step="0.001"></td>
      <td><input type="number" step="0.01"></td>
      <td><input type="number" step="0.01"></td>
      <td><select class="gsel" aria-label="Grain type">${grainOptions()}</select></td>
      <td><input type="text"></td>
      <td><button class="del" onclick="delRow(this)">${DEL_ICON}</button></td>`;
  }
  document.getElementById(map[t]).appendChild(tr);
  tick();
  if(focus!==false)tr.querySelector('input,select').focus();
  return tr;
}

// MEASURED ROWS ----------------------------------------------------
// A row is a measurement when it has its position and something recorded at
// it. A position alone ("Fill every" and "Copy intervals" make them; a skipped
// height leaves one) records nothing: it raises no warning while the pit is
// being filled, it does not count towards completion, and it is left out when
// the pit is archived, after Archive has named it. The server applies the same
// rule: drop_unmeasured_rows() in repository.py.
//
// pos: the position cells; rec: the cells that hold what was recorded. Both
// index the row's editable inputs (a computed average is skipped, and so are
// dropdowns, which always hold a value). §7 has rec:null: a layer is described
// by its dropdowns, so it is never "unmeasured", only unplaced.
const ROW_PARTS={
  tb:  {pos:[0],   rec:[1],       label:'Temperature'},
  db:  {pos:[0,1], rec:[2,3,4],   label:'Density'},
  lb:  {pos:[0,1], rec:[2,3],     label:'LWC'},
  ssab:{pos:[0],   rec:[1,2,3,4], label:'SSA'},   // signal, reflectance, SSA, notes
  sb:  {pos:[0,1], rec:null,      label:'Stratigraphy'},
};
const _rowCells=tr=>[...tr.querySelectorAll('input:not([readonly])')];
const _typed=el=>!!el&&String(el.value).trim()!=='';
// 'blank' · 'unmeasured' (a position, nothing recorded) · 'unplaced'
// (something recorded, position incomplete) · 'measured'
function rowState(bodyId,tr){
  const s=ROW_PARTS[bodyId], c=_rowCells(tr);
  const pos=s.pos.map(i=>_typed(c[i]));
  if(s.rec===null){
    // a chosen grain type, hardness or wetness is a recording too
    const picked=[...tr.querySelectorAll('select')].some(_typed);
    if(!picked&&!c.some(_typed))return 'blank';
    return pos.every(Boolean)?'measured':'unplaced';
  }
  if(s.rec.some(i=>_typed(c[i])))return pos.every(Boolean)?'measured':'unplaced';
  return pos.some(Boolean)?'unmeasured':'blank';
}
function rowsWhere(bodyId,...states){
  return [...document.querySelectorAll('#'+bodyId+' tr')].filter(tr=>states.includes(rowState(bodyId,tr)));
}
// Where a row is, as the table shows it: "30", "100–90", "40–?" (cm).
function rowPlace(bodyId,tr){
  const c=_rowCells(tr);
  return ROW_PARTS[bodyId].pos.map(i=>_typed(c[i])?String(num(c[i].value)):'?').join('–');
}
// "30, 20, 10 cm" · "100–90, 90–80 cm" · the first six, then "and 7 more"
function placeList(places,unit=' cm'){
  return places.slice(0,6).join(', ')+unit+(places.length>6?` and ${places.length-6} more`:'');
}
// "a" · "a and b" · "a, b and c" · the first six, then "and 7 more"
function andList(items){
  if(items.length>6)return items.slice(0,6).join(', ')+` and ${items.length-6} more`;
  return items.length<2?items.join(''):items.slice(0,-1).join(', ')+' and '+items.at(-1);
}
// A temperature as messages print it: a warm one carries its sign ("+3"),
// since a missing minus is the usual reason it is warm.
const fmtC=t=>(t>0?'+':'')+t;

// An SSA row with no height, named by what it holds: "SSA 23.76",
// "reflectance 36.2", "signal 1.15", or "a note".
function _ssaRowName(tr){
  const c=_rowCells(tr);   // height, signal, reflectance, SSA, comments
  for(const [i,name] of [[3,'SSA'],[2,'reflectance'],[1,'signal']])
    if(_typed(c[i]))return `${name} ${num(c[i].value)}`;
  return 'a note';
}
// A reading with no position cannot be used. Named by what the table shows,
// marked on its row, and reported once per table.
function unplacedWarnings(bodyId){
  const rows=rowsWhere(bodyId,'unplaced');
  if(!rows.length)return[];
  const many=rows.length>1;
  let msg,tip;
  if(bodyId==='tb'){
    msg=`${placeList(rows.map(tr=>fmtC(num(_rowCells(tr)[1].value))),' °C')} ${many?'have':'has'} no height`;
    tip='This temperature has no height';
  }else if(bodyId==='ssab'){
    const names=andList(rows.map(_ssaRowName));
    msg=`${names[0].toUpperCase()+names.slice(1)} ${many?'have':'has'} no height`;
    tip='This row has values but no height';
  }else{
    const noun={db:'Density interval',lb:'LWC interval',sb:'Stratigraphy layer'}[bodyId];
    msg=`${noun}${many?'s':''} ${placeList(rows.map(tr=>rowPlace(bodyId,tr)))} ${many?'need':'needs'} a top and a bottom`;
    tip=`This ${bodyId==='sb'?'layer':'interval'} needs a top and a bottom`;
  }
  rows.forEach(tr=>{tr.classList.add('row-warn');tr.title=tip;});
  return [msg];
}

// Archive names the rows it leaves out, and asks first.
function unmeasuredSummary(){
  return ['tb','db','lb','ssab'].map(id=>{
    const rows=rowsWhere(id,'unmeasured');
    return rows.length?`${ROW_PARTS[id].label}: ${placeList(rows.map(tr=>rowPlace(id,tr)))}`:'';
  }).filter(Boolean);
}
async function confirmUnmeasured(){
  const lines=unmeasuredSummary(),lone=typeof loneSwe==='function'?loneSwe():[];
  if(!lines.length&&!lone.length)return true;
  const say=[];
  if(lines.length)say.push(`No reading, so left out:\n${lines.join('\n')}`);
  if(lone.length)say.push(lone.map(l=>`Interval board sample ${l.k} has ${l.has} but no ${l.needs}.`).join('\n'));
  return askFirst({title:lone.length?'Archive anyway?':'Archive without the empty rows?',text:say.join('\n\n'),main:'Archive'});
}

// Fill helpers ("↧ Fill every N cm" under the table) ----------------
// Total snow height (HS), or 0, said, when there is none to fill down from.
function _hs(){
  const hs=num(gv('depth'))||0;
  if(hs>0&&hs<=HS_MAX_CM)return hs;
  setst(hs?`Total depth is ${hs} cm: check it in Identity first.`:'Enter Total depth in Identity first.','err');
  return 0;
}
const _cm=v=>Math.round(v*100)/100;   // 87.3 − 60 is 27.299999999999997 to a computer
// Filling replaces the table. Heights are cheap to lose; readings are not, so
// ask before clearing a row that holds one. `skip` is the depth columns.
async function _okToReplace(tbodyId,skip,noun){
  const rows=[...document.querySelectorAll(`#${tbodyId} tr`)];
  const held=rows.filter(tr=>[...tr.querySelectorAll('input:not([readonly])')]
    .slice(skip).some(i=>String(i.value).trim()!=='')).length;
  return !held||askFirst({title:`Replace all ${rows.length} rows?`,
    text:`${held} ${noun}${held===1?' has':'s have'} readings that will be cleared.`,lose:'Replace'});
}

// Temperature: start at HS, snap to nearest interval boundary below, step to 0.
// e.g. HS=83, step=10 -> 83,80,70,...,0 ; step=5 -> 83,80,75,...,0
async function autofillTemp(){
  const hs=_hs(), step=parseInt(gv('t-interval'))||10;
  if(!hs||!await _okToReplace('tb',1,'row'))return;
  const depths=[hs];
  let d=Math.floor(hs/step)*step;          // snap down to interval boundary
  if(d===hs) d-=step;                       // if HS already on boundary, next one down
  for(; d>0; d-=step) depths.push(d);
  depths.push(0);
  document.getElementById('tb').innerHTML='';
  depths.forEach(h=>{
    const tr=document.createElement('tr');
    tr.innerHTML=`<td><input type="number" value="${h}"></td>
      <td><input type="number" step="0.1"></td>
      <td><button class="del" onclick="delRow(this)">${DEL_ICON}</button></td>`;
    document.getElementById('tb').appendChild(tr);
  });
  cnt('t'); tick();
}

// Density: fixed intervals from HS downward. e.g. HS=87,step=10 -> 87-77,77-67,...
async function autofillDensity(){
  const hs=_hs(), step=parseInt(gv('d-interval'))||10;
  if(!hs||!await _okToReplace('db',2,'interval'))return;
  const rows=[];
  for(let top=hs; top>0; top=_cm(top-step)) rows.push([top, Math.max(_cm(top-step),0)]);
  document.getElementById('db').innerHTML='';
  rows.forEach(([top,bot])=>{
    const tr=document.createElement('tr');
    tr.innerHTML=`<td><input type="number" value="${top}"></td>
      <td><input type="number" value="${bot}"></td>
      <td><input type="number" oninput="calcAvg(this.closest('tr'))"></td>
      <td><input type="number" oninput="calcAvg(this.closest('tr'))"></td>
      <td><input type="number" oninput="calcAvg(this.closest('tr'))"></td>
      <td class="avg"><input readonly placeholder="—" tabindex="-1"></td>
      <td><button class="del" onclick="delRow(this)">${DEL_ICON}</button></td>`;
    document.getElementById('db').appendChild(tr);
  });
  cnt('d'); tick();
}

// LWC: copy the top/bottom interval pairs from density, leaving permittivity blank.
async function copyDensityIntervals(){
  const drows=document.querySelectorAll('#db tr');
  if(!drows.length){setst('Add density intervals first.','err');return;}
  if(!await _okToReplace('lb',2,'interval'))return;
  document.getElementById('lb').innerHTML='';
  drows.forEach(dtr=>{
    const di=dtr.querySelectorAll('input');
    const top=di[0].value, bot=di[1].value;
    const tr=document.createElement('tr');
    tr.innerHTML=`<td><input type="number" value="${top}"></td>
      <td><input type="number" value="${bot}"></td>
      ${LWC_PERM_CELLS}
      <td><button class="del" onclick="delRow(this)">${DEL_ICON}</button></td>`;
    document.getElementById('lb').appendChild(tr);
  });
  cnt('l'); tick();
}

// The mean of a row's density readings, or null. Only POSITIVE values are
// densities: a 0 is physically impossible and must never drag the mean down
// (validation blocks it at export too). The mean is used as it is and shown to
// one decimal, as the CSVs write it: 251 and 252 make 251.5, not 252.
function meanDensity(inputs){
  const v=inputs.map(i=>num(i&&i.value)).filter(x=>x!==null&&x>0);
  return v.length?v.reduce((a,b)=>a+b)/v.length:null;
}
function showMean(cell,mean){if(cell)cell.value=mean===null?'':pyRound(mean,1);}
function calcAvg(tr){
  const ins=tr.querySelectorAll('input[type=number]');
  showMean(tr.querySelector('.avg input'),meanDensity([ins[2],ins[3],ins[4]]));
}

// Each table's header counts what it holds, by the measured-row rule: a
// height Fill made, with no temperature yet, is not a measurement. Refreshed
// by tick(), so it follows typing; cnt() is what row add/remove calls.
const _COUNTS=[['tb','tc-cnt','measurement'],['db','dc-cnt','interval'],
  ['lb','lc-cnt','interval'],['sb','sc-cnt','layer'],['ssab','sa-cnt','measurement']];
function refreshCounts(){
  _COUNTS.forEach(([bid,cid,noun])=>{
    const el=document.getElementById(cid);
    if(!el)return;
    const n=rowsWhere(bid,'measured').length,says=n?`${n} ${noun}${n===1?'':'s'}`:'';
    if(el.textContent!==says)el.innerHTML=says.replace(/ .*/,'<span>$&</span>');   // a phone shows the number
  });
}
function cnt(){tick();}
// × removes a row at once. One that held anything can be put back.
function delRow(btn){
  const tr=btn.closest('tr'),body=tr.parentNode;closeLayerPhotos();
  const next=tr.nextSibling,held=rowState(body.id,tr)!=='blank';
  const place=rowPlace(body.id,tr);
  const show=()=>{cnt();if(body.id==='sb')layersChanged();};
  tr.remove();show();
  if(!held)return;
  toast(`${ROW_PARTS[body.id].label} row${/\d/.test(place)?` ${place} cm`:''} removed.`,'',{id:'row-removed',act:'Undo',
    run:()=>{body.insertBefore(tr,next&&next.parentNode===body?next:null);show();}});
}

function milCheck(inp){
  // red alone isn't an explanation — a short local note says what's expected
  const v=inp.value,bad=v.length===4&&!goodTime(v);
  inp.style.color=bad?'var(--red)':'var(--ink)';
  let note=inp.nextElementSibling;
  if(!(note&&note.classList&&note.classList.contains('err-note'))){
    note=document.createElement('span');note.className='err-note';
    inp.after(note);
  }
  note.textContent=bad?'24-h HHMM, e.g. 1430':'';
  // Recompute the warning boxes here, in the handler EVERY time field shares.
  // Only Pit open used to do this, from its own inline oninput; §4's and §8's
  // times called milCheck alone. So a small-hours time typed in §4 showed
  // nothing until some unrelated edit happened to trigger a repaint, and
  // correcting it left the stale warning on screen for the same reason.
  if(typeof densityWarnings==='function')densityWarnings();
}
function goodTime(v){
  return /^\d{4}$/.test(v)&&parseInt(v.slice(0,2))<=23&&parseInt(v.slice(2))<=59;
}
// Times out of order: a profile that ends before it starts, or starts before
// the pit was open. Warned, not blocked, because a pit worked across midnight
// is real if rare. Shown in §4, which owns the profile times.
function timeOrderWarnings(){
  const t=id=>{const v=(gv(id)||'').replace(':','').trim();return goodTime(v)?v:null;};
  const po=t('po'), ts=t('ts'), te=t('te'), out=[];
  if(ts&&te&&te<ts)out.push(`Profile end (${te}) is before Profile start (${ts}). Check the times.`);
  if(po&&ts&&ts<po)out.push(`Profile start (${ts}) is before Pit open (${po}). Check the times.`);
  return out;
}

// EVERY HHMM field in the app, declared once.
//
// There are two separate checks on times: 60_api.js blocks the archive on a
// malformed one, and 80_layer_density.js warns about the small hours. Each kept
// its own hand-written list, and they had already drifted — the SSA calibration
// time was in the blocking list but not the warning one, so a mistyped 0800 as
// 0100 in §8 was silently accepted while the identical slip in §1 was flagged.
// Both now read this, so a new time field cannot be added to one and forgotten
// in the other.
// Each field also names the warning box it belongs in. A time warning is shown
// in the section that owns the field — §4's times warn inside §4 — so the
// message does not need to carry a section reference to be findable. The
// section IS still recorded, because the ARCHIVE blocker is a single global
// list where "Profile start" alone would be ambiguous.
//
//        id              label              section        warning box
const TIME_FIELDS=[
  ['po',           'Pit open',             'Identity',    'time-warn'],
  ['ts',           'Profile start',        'Temperature', 't-warn'   ],
  ['te',           'Profile end',          'Temperature', 't-warn'   ],
  ['ssa-cal-time', 'Calibration time',     'SSA',         'ssa-warn' ],
];

// Small-hours check for the fields belonging to ONE warning box.
// HHMM has no separator and the common slip is a 12-hour-clock reflex: 1:13 in
// the afternoon goes in as 0113. Flag the small hours rather than forbid them —
// pits ARE dug at night — and name the time that was probably meant, computed
// from what was actually typed rather than a fixed example.
function timeWarnings(boxId){
  const out=[];
  TIME_FIELDS.forEach(([id,lbl,sec,box])=>{
    if(box!==boxId)return;
    const el=document.getElementById(id); if(!el)return;
    const v=(el.value||'').replace(':','').trim();
    if(!/^\d{4}$/.test(v))return;
    const hh=+v.slice(0,2), mm=v.slice(2);
    // WINDOW: 00:00–06:59.
    //
    // The error this catches is one-directional. Typing a PM time on a 12-hour
    // reflex produces an AM value — 17:30 becomes 0530 — so only the small
    // hours are ambiguous. An evening time entered as 1930 is already correct
    // 24-hour and needs no warning, which is why the window does not extend
    // into the night at the other end however late the crew works.
    //
    // It runs to 06:59 rather than 04:59 so that 0500–0659 is covered, and
    // those map back to 17:00–18:59 — among the most common times to have a
    // pit open. A genuine pre-dawn start is warned about and dismissed by
    // ignoring it; the warning never blocks.
    if(hh>=7)return;
    const pm=String(hh+12).padStart(2,'0')+':'+mm;
    out.push(`${lbl} reads ${v.slice(0,2)}:${mm}. Working before dawn, or should that be ${pm}?`);
  });
  return out;
}


// Sort a table's rows surface -> ground on demand (never automatic — rows
// must not jump while someone is typing). Exports/plots sort internally
// anyway; this just tidies the on-screen order, incl. late-inserted rows.
function sortRows(t){
  const bid={t:'tb',d:'db',l:'lb',s:'sb',sa:'ssab'}[t];   // 'sa' was missing: sortRows('sa') threw
  const body=document.getElementById(bid);
  if(!body)return;
  const btn=body.closest('.pw')?.querySelector('[data-sort]'),pressed=btn&&btn===document.activeElement;
  closeLayerPhotos();
  [...body.children]
    .sort((a,b)=>(_rowTop(b)??-1e9)-(_rowTop(a)??-1e9))
    .forEach(tr=>body.appendChild(tr));
  tick();refreshSort();
  // the button goes with its reason; the keyboard's place moves to the one beside it
  if(pressed&&btn.hidden)btn.parentNode.querySelector('.add').focus({preventScroll:true});
}
const _rowTop=tr=>num(tr.querySelector('input')?.value);
// Sort is there when a table's rows are out of order. Looked at when the typing
// pauses, longer in the column it goes by: on its way to 112 a top is 1, then 11.
let _sortT;
function offerSort(){
  const at=document.activeElement,top=!!at&&at===at.closest('.pw tbody tr')?.querySelector('input');
  clearTimeout(_sortT);_sortT=setTimeout(refreshSort,top?1200:500);
}
function refreshSort(){
  document.querySelectorAll('[data-sort]').forEach(b=>{
    const tops=[...b.closest('.pw').querySelectorAll('tbody>tr:not(.lp-row)')].map(_rowTop).filter(v=>v!==null);
    b.hidden=!tops.some((v,i)=>i&&v>tops[i-1]);
  });
}

// Interval-board rows are three views of one measurement: SWE (mm) = density
// (kg m-3) x depth (cm) / 100, from water density 1000 kg m-3. Enter any two
// and the third follows, so nobody works it out on a wet notebook.
//
// The computed cell is marked .is-derived, and is the one worked out again when
// either of the others is corrected: a depth typed wrong and put right must not
// change the SWE that was weighed. It can still be typed over, which makes it a
// reading like the others. Clearing a reading clears what was worked out from it.
function ibSolve(row, edited){
  const cell={}; for(const k of 'dsr')cell[k]=document.getElementById('ib-'+k+'-'+row);
  if(!cell.d||!cell.s||!cell.r)return;
  const derived=k=>cell[k].classList.contains('is-derived'), v=k=>num(cell[k].value);
  const set=(k,x)=>{ cell[k].value=x===null?'':Math.round(x*10)/10; cell[k].classList.toggle('is-derived',x!==null); };
  cell[edited].classList.remove('is-derived');
  const rest=['r','s','d'].filter(k=>k!==edited);
  // the one worked out before, else the empty one; with three readings, the
  // density follows depth and SWE, and the SWE follows a density
  const out=rest.find(derived)||rest.find(k=>v(k)===null)||rest[0];
  const [a,b]=['d','s','r'].filter(k=>k!==out).map(v);
  if(a>0&&b>0)set(out,out==='s'?a*b/100:out==='r'?b*100/a:a*100/b);   // s: d,r · r: d,s · d: s,r
  else if(derived(out))set(out,null);
  tick();
}
