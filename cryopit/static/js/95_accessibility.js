// Accessibility and presentation enhancement -------------------------------
// This module does not collect, validate, calculate, archive or upload data.
// It gives the existing controls dependable accessible names without changing
// form values.
(function(){
  function cleanLabel(text){
    return String(text||'').replace(/\s*\*\s*/g,' ').replace(/\s+/g,' ').trim();
  }
  function labelFieldCards(){
    document.querySelectorAll('.ri').forEach((card,index)=>{
      const label=card.querySelector(':scope > .rl');
      if(!label)return;
      if(!label.id)label.id='field-label-'+(index+1);
      const name=cleanLabel(label.textContent);
      // so that "Yes" is heard as Standing water's
      card.querySelectorAll('.toggles').forEach(set=>{set.setAttribute('role','group');set.setAttribute('aria-labelledby',label.id);});
      card.querySelectorAll('input,select,textarea,[contenteditable="true"]').forEach(control=>{
        const wrapped=control.closest&&control.closest('label,table');   // a table's: labelTableControls()
        if(!wrapped&&!control.getAttribute('aria-label')&&!control.getAttribute('aria-labelledby')){
          control.setAttribute('aria-labelledby',label.id);
        }
        if(name&&!control.title&&control.type!=='file')control.dataset.fieldName=name;
      });
    });
  }
  function labelTableControls(){
    document.querySelectorAll('table').forEach(table=>{
      // a hidden heading (density per layer, when it is off) has no cell under it
      const headers=[...table.querySelectorAll('thead th')].filter(h=>h.style.display!=='none').map(h=>cleanLabel(h.textContent));
      let number=0;
      table.querySelectorAll('tbody tr').forEach(row=>{
        if(!row.classList.contains('lp-row'))number++;   // a layer's photos are not a row of their own
        const first=row.firstElementChild,named=first&&!first.querySelector('input,select,textarea,button')&&cleanLabel(first.textContent);
        const which=named?`${headers[0]||''} ${named}`.trim():`row ${number}`;   // "Sample A" of the interval board
        [...row.children].forEach((cell,colIndex)=>{
          const heading=headers[colIndex],del=cell.querySelector('.del');
          if(del)del.setAttribute('aria-label',`Remove row ${number}`);
          if(!heading)return;
          if(!cell.dataset.h&&!row.classList.contains('lp-row'))cell.dataset.h=heading;   // its label when the row is a card
          cell.querySelectorAll('input,select,textarea,button').forEach(control=>{
            // its own row's number still, after rows are removed or sorted
            const name=`${heading}, ${which}`,had=control.getAttribute('aria-label');
            if(had===name||had&&control.dataset.rowName!==had||control.getAttribute('aria-labelledby'))return;
            control.setAttribute('aria-label',name);control.dataset.rowName=name;
          });
        });
      });
    });
  }
  // What a box cuts short is whole in its tooltip.
  function nameWhatIsCut(e){
    const el=e.target;
    if(el.tagName!=='INPUT'||el.title&&!el.dataset.cut)return;
    const cut=el.scrollWidth>el.clientWidth+1;
    el.title=cut?el.value||el.placeholder:'';
    if(cut)el.dataset.cut='1';else delete el.dataset.cut;
  }
  // A focus ring is round where its card is, and square at every other corner.
  // Which box has a corner of the card changes with the width, so it is measured.
  function followTheCard(){
    const el=document.activeElement,box=el&&el.closest('.ri,.add,.tbl-act,.lib-row,.workspace-recovery-item,.bk-press');
    const card=box&&box.closest('.row,.pw,.lib-card');if(!card)return;
    const a=box.getBoundingClientRect(),b=card.getBoundingClientRect(),meet=side=>Math.abs(a[side]-b[side])<3;
    box.style.setProperty('--corners',[['top','left'],['top','right'],['bottom','right'],['bottom','left']]
      .map(corner=>corner.every(meet)?'var(--round)':'0px').join(' '));
  }
  // A phone's number pad has far larger keys than its keyboard, but no minus:
  // for every number except §4's (soil heights, temperatures) and an elevation.
  function numberPad(){
    document.querySelectorAll('.pt input[type=number]:not([inputmode]),input[type=number][min="0"]:not([inputmode])')
      .forEach(el=>{if(!el.closest('#tb'))el.setAttribute('inputmode','decimal');});
  }
  // Its Return key says what it does: a row down in a table, else Done (keyboardAway()).
  function returnKey(){
    document.querySelectorAll('.sec input').forEach(el=>{
      const row=el.closest('.pt tbody tr');let next=row&&row.nextElementSibling;
      if(next&&next.classList.contains('lp-row'))next=next.nextElementSibling;
      el.setAttribute('enterkeyhint',next?'next':'done');
    });
  }
  function syncLifecycleBanners(){
    const record=document.getElementById('record-mode');
    const recordOpen=!!record&&!record.hidden;
    document.body.classList.toggle('record-banner-open',recordOpen);
    const active=recordOpen?record:null;
    const measure=()=>{
      const h=active&&active.getBoundingClientRect?Math.ceil(active.getBoundingClientRect().height):0;
      if(h&&document.body.style&&document.body.style.setProperty){
        document.body.style.setProperty('--lifecycle-banner-h',h+'px');
      }
    };
    if(typeof requestAnimationFrame==='function')requestAnimationFrame(measure);else measure();
  }
  // Safari's Tab stops only at fields unless a control has a tabindex: it went
  // past every button, link and choice, on Home as in the form. With one, Tab
  // stops where it does in other browsers. What has its own is left alone.
  const page=document;
  function reachByTab(){
    page.querySelectorAll('button:not([tabindex]),a[href]:not([tabindex]),summary:not([tabindex]),'
      +'input[type=checkbox]:not([tabindex]),input[type=file]:not([tabindex])')
      .forEach(el=>el.setAttribute('tabindex','0'));
  }
  function enhanceCryoPitUI(){
    reachByTab();labelFieldCards();labelTableControls();numberPad();returnKey();syncLifecycleBanners();
    document.body.classList.add('ui-ready');
    // Dynamic table rows are added after startup; refresh their accessible
    // names when the DOM changes, but batch work into one microtask.
    let queued=false;
    const observer=new MutationObserver(()=>{
      if(queued)return;queued=true;
      queueMicrotask(()=>{queued=false;labelFieldCards();labelTableControls();numberPad();returnKey();});
    });
    const main=document.getElementById('main');if(main)observer.observe(main,{childList:true,subtree:true});
    new MutationObserver(reachByTab).observe(page.body,{childList:true,subtree:true});   // rows, pits and photos come later
    page.addEventListener('mouseover',nameWhatIsCut);
    page.addEventListener('focusin',followTheCard);page.defaultView?.addEventListener('resize',followTheCard);
    const bannerObserver=new MutationObserver(syncLifecycleBanners);
    const record=document.getElementById('record-mode');if(record)bannerObserver.observe(record,{attributes:true,attributeFilter:['hidden']});
  }
  enhanceCryoPitUI();
  globalThis.enhanceCryoPitUI=enhanceCryoPitUI;
})();
