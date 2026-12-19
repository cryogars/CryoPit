// GRAIN PICKER ---------------------------------------------------------------
// The grain-type dropdowns (stratigraphy and SSA) stay native <select>s: they
// hold the value, show the code, and pick a code typed on the keyboard. A click,
// or Space, Enter or an arrow key, opens this list instead of the native menu:
// every ICSSG class and subclass with its symbol and name, and a search field.
// The symbols are the figure's own (cryopit/grains.py), inlined once in the
// page as <symbol id="g-CODE">. Touch screens keep the native menu.

let _gp=null;              // the open picker: {el, sel, q, rows, active}
let _gpPointer='mouse';    // the kind of the last pointer press

function initGrainPicker(){
  document.addEventListener('pointerdown',e=>{_gpPointer=e.pointerType||'mouse';},true);
  document.addEventListener('mousedown',e=>{
    const sel=e.target.closest&&e.target.closest('select.gsel');
    if(sel&&e.button===0&&_gpPointer!=='touch'&&!sel.disabled){
      e.preventDefault();                     // no native menu
      if(_gp&&_gp.sel===sel){closeGrainPicker(true);return;}
      openGrainPicker(sel);
      return;
    }
    if(_gp&&!_gp.el.contains(e.target))closeGrainPicker(false);
  },true);
  document.addEventListener('keydown',e=>{
    const sel=e.target;
    if(!sel.matches||!sel.matches('select.gsel')||sel.disabled||e.ctrlKey||e.metaKey)return;
    if(![' ','Enter','F4','ArrowDown','ArrowUp'].includes(e.key))return;
    e.preventDefault();
    openGrainPicker(sel);
  });
  // The picker hangs off its dropdown and follows it when the page moves (a
  // trackpad's momentum can still be scrolling the page when it opens). It
  // closes once the dropdown has gone off screen.
  const follow=e=>{if(_gp&&!(e.target instanceof Node&&_gp.el.contains(e.target)))_gpPlace(false);};
  addEventListener('resize',follow);
  document.addEventListener('scroll',follow,true);
}

function _gpRow(code,name,cls){
  return `<div class="gpick-it${cls?' gpick-cls':''}" role="option" id="gpo-${code}" data-v="${code}"`
    +` data-s="${(code+' '+name).toLowerCase()}" aria-selected="false">`
    +`<svg class="gpick-sym" aria-hidden="true"><use href="#g-${code}"/></svg>`
    +`<span class="gpick-code">${code}</span><span class="gpick-name">${name}</span></div>`;
}

function openGrainPicker(sel){
  closeGrainPicker(false);
  const el=document.createElement('div');
  el.className='gpick';
  el.innerHTML=`<input class="gpick-q" type="text" role="combobox" aria-expanded="true"
      aria-controls="gpick-list" aria-autocomplete="list" aria-label="Search grain types"
      placeholder="Search" autocomplete="off" spellcheck="false">
    <div class="gpick-list" id="gpick-list" role="listbox" aria-label="Grain type">
      <div class="gpick-it gpick-none" role="option" id="gpo-none" data-v="" data-s="" aria-selected="false">
        <span class="gpick-sym"></span><span class="gpick-code">–</span><span class="gpick-name">None</span></div>
      ${GRAINS.map(([c,name,subs])=>`<div class="gpick-grp" role="group" aria-label="${name}">`
        +_gpRow(c,name,true)+subs.map(([s,sname])=>_gpRow(s,sname,false)).join('')+'</div>').join('')}
      <div class="gpick-empty" hidden>No grain type matches</div>
    </div>`;
  document.body.appendChild(el);
  const q=el.querySelector('.gpick-q');
  _gp={el,sel,q,list:el.querySelector('.gpick-list'),rows:[...el.querySelectorAll('.gpick-it')],active:null};
  const cur=_gp.rows.find(r=>r.dataset.v===sel.value);
  if(cur)cur.setAttribute('aria-selected','true');
  _gpPlace(true);
  _gpActivate(cur||_gp.rows[1],'center');
  q.addEventListener('input',_gpFilter);
  q.addEventListener('keydown',_gpKey);
  el.addEventListener('mousemove',e=>{
    const r=e.target.closest('.gpick-it');
    if(r&&r!==_gp.active)_gpActivate(r,null);
  });
  // a press on a row keeps the focus in the search field
  el.addEventListener('mousedown',e=>{if(e.target!==q)e.preventDefault();});
  el.addEventListener('click',e=>{
    const r=e.target.closest('.gpick-it');
    if(r)_gpChoose(r.dataset.v);
  });
  q.focus({preventScroll:true});
}

// Below its dropdown when there is room, else above, and never under the bar.
// The side is chosen when it opens and kept while it follows the page.
function _gpPlace(opening){
  const {el,sel}=_gp;
  if(!sel.isConnected){closeGrainPicker(false);return;}
  const r=(sel.closest('td')||sel).getBoundingClientRect();
  const bar=document.querySelector('.topbar'), barBottom=bar?bar.getBoundingClientRect().bottom:0;
  // (never at the click that opens it: what was clicked was on screen)
  if(!opening&&(r.bottom<barBottom||r.top>innerHeight)){closeGrainPicker(false);return;}
  const margin=10, gap=4, ideal=440;
  const below=innerHeight-r.bottom-gap-margin, above=r.top-gap-margin-barBottom;
  if(opening)_gp.down=below>=Math.min(ideal,300)||below>=above;
  el.style.maxHeight=Math.max(160,Math.min(ideal,_gp.down?below:above))+'px';
  el.style.left=Math.max(margin,Math.min(r.left,innerWidth-el.offsetWidth-margin))+'px';
  if(_gp.down){el.style.top=(r.bottom+gap)+'px';el.style.bottom='';}
  else{el.style.bottom=(innerHeight-r.top+gap)+'px';el.style.top='';}
}

function _gpVisible(){return _gp.rows.filter(r=>!r.hidden&&!r.closest('.gpick-grp[hidden]'));}

function _gpActivate(row,scroll){
  if(_gp.active)_gp.active.classList.remove('is-active');
  _gp.active=row||null;
  if(!row){_gp.q.removeAttribute('aria-activedescendant');return;}
  row.classList.add('is-active');
  _gp.q.setAttribute('aria-activedescendant',row.id);
  // the list scrolls itself: scrollIntoView could move the page, which closes us
  const list=_gp.list, top=row.offsetTop, h=row.offsetHeight;
  if(scroll==='center')list.scrollTop=top-(list.clientHeight-h)/2;
  else if(scroll&&top<list.scrollTop)list.scrollTop=top-6;
  else if(scroll&&top+h>list.scrollTop+list.clientHeight)list.scrollTop=top+h-list.clientHeight+6;
}

// A code that starts with what was typed, or a name that contains it.
function _gpFilter(){
  const q=_gp.q.value.trim().toLowerCase();
  _gp.rows.forEach(r=>{
    const code=r.dataset.v.toLowerCase(), name=r.dataset.s.slice(code.length+1);
    r.hidden=!!q&&!(r.dataset.v&&(code.startsWith(q)||name.includes(q)));
  });
  const groups=[..._gp.el.querySelectorAll('.gpick-grp')];
  groups.forEach(g=>{g.hidden=![...g.children].some(r=>!r.hidden);});
  // the hairline separates classes, so the first one shown under the search has none
  const lead=_gp.rows[0].hidden&&groups.find(g=>!g.hidden);
  groups.forEach(g=>g.classList.toggle('gpick-lead',g===lead));
  const vis=_gpVisible();
  _gp.el.querySelector('.gpick-empty').hidden=vis.length>0;
  if(!q)_gpActivate(_gp.rows.find(r=>r.getAttribute('aria-selected')==='true')||vis[1],'center');
  else _gpActivate(vis.find(r=>r.dataset.v.toLowerCase()===q)||vis[0],'nearest');
}

function _gpKey(e){
  const vis=_gpVisible(), i=vis.indexOf(_gp.active);
  const move=n=>{e.preventDefault();_gpActivate(vis[Math.max(0,Math.min(vis.length-1,i+n))],'nearest');};
  if(e.key==='ArrowDown')move(i<0?0:1);
  else if(e.key==='ArrowUp')move(i<0?0:-1);
  else if(e.key==='PageDown')move(8);
  else if(e.key==='PageUp')move(-8);
  else if(e.key==='Enter'){e.preventDefault();if(_gp.active)_gpChoose(_gp.active.dataset.v);}
  else if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closeGrainPicker(true);}
  // Tab leaves from the dropdown, so focus moves on to its neighbour
  else if(e.key==='Tab'){const sel=_gp.sel;closeGrainPicker(false);sel.focus({preventScroll:true});}
}

function _gpChoose(v){
  const sel=_gp.sel;
  closeGrainPicker(true);
  if(sel.value===v)return;
  sel.value=v;
  sel.dispatchEvent(new Event('input',{bubbles:true}));
  sel.dispatchEvent(new Event('change',{bubbles:true}));
}

function closeGrainPicker(refocus){
  if(!_gp)return;
  const sel=_gp.sel;
  _gp.el.remove();
  _gp=null;
  if(refocus&&sel.isConnected)sel.focus({preventScroll:true});
}
