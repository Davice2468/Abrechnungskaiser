/* Upgrade static and dynamically created ERP controls to the same DUI 2 components. */
(()=>{
 function add(el,name){if(!el.classList.contains(name))el.classList.add(name);}
 function upgrade(){
  for(const form of document.querySelectorAll('#modal .modal-body form')){
   if(form.matches('#documentForm,#purchaseForm,#orderForm')||form.closest('.document-pdf-preview-paper'))continue;
   add(form,'master-data-editor');
  }
  // DUI components own appearance; workspace layouts retain their geometry.
  for(const el of document.querySelectorAll('button,input,select,textarea,table')){
   if(el.closest('.document-pdf-preview-paper,.internal-document-paper,.purchase-pdf-preview-paper'))continue;
   if(el.matches('.ribbon-command')){add(el,'dui-ribbon-command');el.classList.remove('dui-button');}
   else if(el.matches('button.button,button.dui-button')){add(el,'dui-button');if(el.classList.contains('button'))el.dataset.variant=el.classList.contains('danger')?'danger':el.classList.contains('primary')?'primary':el.classList.contains('subtle')?'subtle':'standard';}
   if(el.matches('select'))add(el,'dui-select');
   if(el.matches('textarea'))add(el,'dui-textarea');
   if(el.matches('input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=file]):not([type=color]):not([type=range])'))add(el,'dui-input');
   if(el.matches('input[type=checkbox]'))add(el,'dui-checkbox');
   if(el.matches('button')){
    const label=(el.getAttribute('aria-label')||el.title||el.textContent).trim().toLocaleLowerCase('de');
    let intent='neutral';
    if(el.matches('.danger,[data-variant=danger],.removeItem,.removePurchaseItem,.removeOrderItem')||/lösch|entfern|verwerf|stornier|delete|purge/.test(label))intent='danger';
    else if(/speichern|abschließen|finalisier/.test(label))intent='green';
    else if(/abrechnen|übernehmen|weiterführ|weiterverarbeit|fortsetzen|folgebeleg|wareneingang|lieferung|lieferschein|auftragsbestätigung|rechnung erstellen|rechnungskorrektur|(?:neu|erstell).*(?:rechnung|beleg|gutschrift|mahnung|auftrag)/.test(label))intent='mint';
    else if(/aktualisieren|wiederherstell/.test(label))intent='blue';
    else if(/mahnung|rechnung|zahlung|lager/.test(label))intent='gold';
    else if(/ausgabe|export|drucken|sammel.?pdf|vorlagen|vorlage|gutschrift|corporate|belegdesign/.test(label))intent='magenta';
    else if(/^neu(?:\s|$)|anlegen|erstellen|hinzufügen|positionen|bestellung|auftrag|unternehmen|import/.test(label))intent='blue';
    else if(/produkt|artikel|stückliste/.test(label))intent='violet';
    if(el.dataset.intent!==intent)el.dataset.intent=intent;
   }
  }
  for(const el of document.querySelectorAll('.ribbon-command')){
   const label=el.querySelector(':scope > span:not(.ribbon-command-icon):last-child');
   if(!el.title)el.title=label?.textContent.trim()||el.textContent.trim();
   if(!el.getAttribute('aria-label'))el.setAttribute('aria-label',el.title);
  }
  for(const el of document.querySelectorAll('.dropdown-menu,.context-menu,.table-column-popover,.column-menu,.search-results'))add(el,'dui-menu-surface');
  for(const cell of document.querySelectorAll('.empty')){
   if(cell.dataset.guided||cell.textContent.trim()!=='Keine Daten')continue;
   cell.dataset.guided='true';
   cell.textContent='Keine Einträge für die aktuelle Auswahl.';
  }
  const nav=document.getElementById('nav'),active=nav?.querySelector('[data-tab].active');
  if(active){const scale=Number.parseFloat(getComputedStyle(document.body).zoom)||1,area=nav.getBoundingClientRect(),tab=active.getBoundingClientRect();if(tab.right>area.right)nav.scrollLeft+=(tab.right-area.right+4)/scale;else if(tab.left<area.left)nav.scrollLeft-=(area.left-tab.left+4)/scale;}
 }
 function placeMenu(details){
  const menu=details.querySelector('.table-column-popover'),anchor=details.querySelector('summary');
  if(!details.open||!menu||!anchor)return;
  const rect=anchor.getBoundingClientRect(),scale=Number.parseFloat(getComputedStyle(document.body).zoom)||1;
  const below=innerHeight-rect.bottom-17,above=rect.top-17,useBelow=below>=above;
  menu.style.position='fixed';menu.style.maxHeight=Math.max(120,Math.min(420,(useBelow?below:above)/scale))+'px';menu.style.overflow='auto';
  const box=menu.getBoundingClientRect();
  menu.style.left=(Math.max(12,Math.min(rect.right-box.width,innerWidth-box.width-12))/scale)+'px';
  menu.style.top=(Math.max(12,useBelow?rect.bottom+5:rect.top-box.height-5)/scale)+'px';
  menu.style.right='auto';
 }
 document.addEventListener('toggle',event=>{
  if(event.target.matches('.table-column-menu'))placeMenu(event.target);
 },true);
 window.addEventListener('resize',()=>document.querySelectorAll('.table-column-menu[open]').forEach(placeMenu));
 if(!window.melibillFetchProgress){
  window.melibillFetchProgress=true;const originalFetch=window.fetch.bind(window);let count=0,timer;
  const progress=document.createElement('div');progress.className='global-progress';progress.hidden=true;progress.setAttribute('role','progressbar');progress.setAttribute('aria-label','Daten werden geladen');document.body.append(progress);
  window.fetch=async(...args)=>{const url=String(args[0]?.url||args[0]);const track=url.includes('/api/');if(track){count++;clearTimeout(timer);timer=setTimeout(()=>progress.hidden=count===0,120);}try{return await originalFetch(...args);}finally{if(track){count--;if(!count){clearTimeout(timer);progress.hidden=true;}}}};
 }
 let scheduled=false;
 const observer=new MutationObserver(()=>{if(!scheduled){scheduled=true;queueMicrotask(()=>{scheduled=false;upgrade();});}});
 upgrade();observer.observe(document.body,{childList:true,subtree:true});
})();
