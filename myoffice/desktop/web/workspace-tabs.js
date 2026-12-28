/* Isolated ERP workspaces keep their live forms, handlers and scroll positions. */
(()=>{
 const child=new URLSearchParams(location.search).get('workspace')==='child';
 const channel='myoffice-workspace-v1';
 const names={dashboard:'Dashboard',overview:'Übersicht & Finanzen',companies:'Unternehmen',products:'Produkte',stock:'Lager',purchases:'Bestellungen',orders:'Aufträge',deliveries:'Lieferungen',invoices:'Rechnungen',credits:'Gutschriften',reminders:'Mahnungen',archive:'Archiv',printing:'Export',settings:'Einstellungen',importApp:'Import'};
 const descriptions={overview:'Kennzahlen, Finanzen und letzte Aktivitäten',companies:'Kunden, Lieferanten und Adressen',products:'Artikel, Preise und Stücklisten',stock:'Bestände und Lagerbewegungen',purchases:'Einkauf und Wareneingänge',orders:'Aufträge und Rahmenverträge',deliveries:'Lieferscheine und Lieferungen',invoices:'Rechnungen und Zahlungseingänge',credits:'Gutschriften und Korrekturen',reminders:'Offene Posten und Mahnungen',archive:'Abgelegte Belege und Vorgänge',printing:'PDF-Export und Sammeldruck',settings:'Darstellung, Datenbanken und Vorgaben',importApp:'Daten aus CSV und Excel übernehmen'};
 const symbols={companies:'◇',products:'▧',stock:'▤',purchases:'↓',orders:'≡',deliveries:'→',invoices:'€',credits:'↶',reminders:'!',archive:'▣',printing:'⎙',settings:'⚙',importApp:'⇥'};
 function areaIcon(area){
  const paths={companies:'<path d="M4 21V3h12v18M16 9h4v12M8 7h4M8 11h4M8 15h4M2 21h20"/>',products:'<path d="m12 2 9 5v10l-9 5-9-5V7Zm-9 5 9 5 9-5M12 12v10M7 4.8l10 5.5"/>',stock:'<path d="m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5"/>',purchases:'<path d="M2 3h3l3 12h11l3-9H6M9 21h.01M19 21h.01M12 2v7m-3-3 3 3 3-3"/>',orders:'<rect x="5" y="4" width="14" height="18" rx="2"/><path d="M9 2h6v4H9Zm0 9h6M9 15h6M9 19h4"/>',deliveries:'<path d="M2 5h12v12H2Zm12 4h4l4 5v3h-8M6 21a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm12 0a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z"/>',invoices:'<path d="M5 2h10l4 4v16H5Zm10 0v5h4M8 12h8M8 16h8M8 19h4"/>',credits:'<path d="M5 2h10l4 4v16H5Zm10 0v5h4M8 14h8"/>',reminders:'<path d="M12 3a6 6 0 0 1 6 6v6l3 3H3l3-3V9a6 6 0 0 1 6-6ZM9 21h6M12 7v5m0 3h.01"/>',archive:'<path d="M3 8h18v13H3ZM2 3h20v5H2Zm7 9h6"/>',printing:'<path d="M6 8V2h12v6M6 17H2V8h20v9h-4M6 13h12v9H6ZM17 11h2"/>',settings:'<path d="m9 3 1-2h4l1 2 3 2 2-.1 2 3-1 2v4l1 2-2 3-2-.1-3 2-1 2h-4l-1-2-3-2-2 .1-2-3 1-2v-4L2 8l2-3 2 .1Z"/><circle cx="12" cy="12" r="3"/>',importApp:'<path d="M14 2h6v20H4v-6M2 9h12m-4-4 4 4-4 4"/>'};
  return '<svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(paths[area]||paths.orders)+'</svg>';
 }
 const send=data=>parent.postMessage({channel,...data},location.origin);
 if(child){
  document.documentElement.classList.add('workspace-child');
  let hooks,init=null,internal=false,dirty=false,busy=0,saved=false,selected=0,scheduled=false,wasEditing=false;
  const postState=()=>{if(scheduled)return;scheduled=true;requestAnimationFrame(()=>{scheduled=false;publish();});};
  function publish(){
   if(!init)return;
   const designer=document.querySelector('.beleg-template-designer[open]');
   if(designer){send({type:'state',actions:[{id:'template-save',label:'Speichern',group:'Dokument',disabled:designer.querySelector('[data-save]').disabled},{id:'template-close',label:'Abbrechen',group:'Dokument'}],dirty:dirty||Boolean(window.MyOfficeBelegDesign?.hasDirty()),busy:designer.querySelector('[data-save]').disabled,editor:true});return;}
   const modal=document.getElementById('modal'),editing=!modal?.classList.contains('hidden')&&!modal?.classList.contains('print-export-capture');
   if(!editing&&wasEditing&&init.kind==='area'){dirty=false;saved=false;}wasEditing=editing;
   const roots=editing?[...modal.querySelectorAll('.modal-header-actions,.modal-actions')]:[document.getElementById('ribbonCommands')];
   const excluded=new Set(['orderCreateConfirmation','orderCreateDelivery']);
   const seen=new Set();
   const actions=roots.flatMap(root=>[...(root?.querySelectorAll('button')||[])]).filter(button=>!excluded.has(button.id)&&!seen.has(button)&&seen.add(button)).map((button,index)=>{
    if(!button.dataset.workspaceAction)button.dataset.workspaceAction='action-'+index+'-'+Math.random().toString(36).slice(2);
    return {icon:button.querySelector('.ribbon-command-icon,.button-inline-icon')?.innerHTML||'',id:button.dataset.workspaceAction,label:(button.querySelector('.button-label')?.textContent||button.textContent).replace(/^[•✓×↩↗⎙▣✎＋⇪⇧]\s*/,'').trim().replace(/^Abbrechen$/i,'Schließen'),disabled:button.disabled||button.dataset.loading==='1',loading:button.dataset.loading==='1',primary:button.classList.contains('primary')};
   });
   if(editing&&init.kind==='editor'){
    for(const action of actions)action.group=/pdf|vorschau|splitansicht/i.test(action.label)?'Ansicht':/verwerfen/i.test(action.label)?'Weitere Aktionen':'Beleg';
    actions.sort((a,b)=>(/speichern/i.test(a.label)?0:/abschließen/i.test(a.label)?1:/verwerfen/i.test(a.label)?5:4)-(/speichern/i.test(b.label)?0:/abschließen/i.test(b.label)?1:/verwerfen/i.test(b.label)?5:4));
    if(!actions.some(action=>action.label==='Schließen'))actions.push({id:'close-tab',label:'Schließen',group:'Beleg'});
    const tools=hooks?.tools?.();
    if(tools?.customActions)actions.push(...tools.customActions.filter(action=>['product-copy','product-stock'].includes(action.id)).map(action=>({...action,id:'tool-'+action.id})));
    else if(tools){
     for(const [id,label]of [['duplicate','Position duplizieren'],['up','Nach oben'],['down','Nach unten']])actions.push({id:'tool-'+id,label,group:'Positionen',disabled:tools.readonly||(['discount'].includes(id)&&!tools.discount)||(!['add','discount'].includes(id)&&!tools.count)});
     actions.push({id:'tool-template',label:'Belegvorlage wählen',group:'Vorlagen',disabled:tools.readonly});
     for(const [id,label]of [['intro','Einleitung wiederherstellen']])actions.push({id:'tool-'+id,label,group:'Vorlagen',disabled:tools.readonly});
     actions.push({id:'tool-fit',label:'Breite einpassen',group:'Ansicht'});
     actions.push({id:'tool-export',label:'PDF exportieren',group:'Ausgabe'},{id:'tool-print',label:'Drucken',group:'Ausgabe'});
    }
   }
   let title=editing?document.getElementById('modalTitle')?.textContent:null;
   if(editing&&['company','product'].includes(init.entity)){const name=modal.querySelector('input[name=name]')?.value;if(name)title=(init.entity==='company'?'Unternehmen':'Produkt')+' · '+name;}
   send({type:'state',actions,dirty:dirty||Boolean(window.MyOfficeBelegDesign?.hasDirty()),busy:busy>0,searchCounter:document.getElementById('searchResultCounter')?.textContent,searchDisabled:document.getElementById('searchNext')?.disabled,title,reference:editing?modal.querySelector('input[name=number]')?.value:null,editor:editing});
  }
  const originalFetch=window.fetch.bind(window);
  window.fetch=async(input,options={})=>{
   const url=new URL(typeof input==='string'?input:input.url,location.href),method=(options.method||input?.method||'GET').toUpperCase();
   const writing=url.origin===location.origin&&(url.pathname.startsWith('/api/')||url.pathname==='/desktop/pdf/render')&&!['GET','HEAD','OPTIONS'].includes(method);
   if(writing){busy++;postState();}
   try{
    const response=await originalFetch(input,options);
    if(writing&&response.ok){if(['POST','PUT'].includes(method)&&/^\/api\/v1\/(documents|companies|products|orders|purchases)(\/\d+)?$/.test(url.pathname))saved=true;send({type:'data-changed'});}
    if(writing&&response.ok&&/^\/api\/v1\/(companies|products)(\/\d+)?$/.test(url.pathname)){try{const result=await response.clone().json(),record=result.company||result.product;if(record?.id)send({type:'master-changed',entity:url.pathname.includes('/companies')?'company':'product',id:record.id});}catch{}}
    return response;
   }finally{if(writing){busy--;postState();}}
  };
  window.MyOfficeTabChild={
   routeEditor(entity,id,docType,payload){
    if(internal||document.getElementById('modal')?.classList.contains('print-export-capture'))return false;
    send({type:'open-editor',entity,id:id||null,docType,payload});return true;
   },
   closeEditor(){
    if(init?.kind!=='editor'||internal||document.getElementById('modal')?.classList.contains('print-export-capture'))return false;
    send({type:'close-request',saved,dirty});return true;
   },
   committed(document,finalized){dirty=false;saved=true;send({type:'committed',record:document,finalized});postState();return !finalized;},
   connect(value){hooks=value;send({type:'ready'});},
   changed:postState,openArea:(area,search='')=>send({type:'open-area',area,search}),
  };
  async function command(message){
   if(message.type==='design-updated'){window.dispatchEvent(new Event('myoffice-design-changed'));return;}
   if(message.type==='init'){
    init=message.tab;document.body.classList.toggle('workspace-editor',init.kind==='editor');
    internal=true;try{if(init.kind==='editor')await hooks.openEditor(init);else {await hooks.openArea(init.area);if(init.section)document.querySelector('[data-settings-section="'+init.section+'"]')?.click();if(init.search){const field=document.getElementById('globalSearch');field.value=init.search;field.dispatchEvent(new Event('input',{bubbles:true}));}}}catch(error){send({type:'error',message:error.message});}finally{internal=false;dirty=false;saved=false;postState();}
   }
   if(message.type==='action'){
    if(message.id==='template-save'||message.id==='template-close'){document.querySelector('.beleg-template-designer '+(message.id==='template-save'?'[data-save]':'[data-close]'))?.click();return;}
    if(message.id==='close-tab'){send({type:'close-request',dirty});return;}
    if(message.id.startsWith('tool-')){try{const action=message.id.slice(5);await hooks.tool(action,selected);if(action==='up')selected=Math.max(0,selected-1);if(['down','duplicate'].includes(action))selected=Math.min((hooks.tools()?.count||1)-1,selected+1);}catch(error){send({type:'error',message:error.message});}postState();return;}
    const button=[...document.querySelectorAll('[data-workspace-action]')].find(b=>b.dataset.workspaceAction===message.id);button?.click();postState();
   }
   if(message.type==='settings-section')document.querySelector('[data-settings-section="'+message.section+'"]')?.click();
   if(message.type==='search'){const field=document.getElementById('globalSearch');field.value=message.value;field.dispatchEvent(new Event('input',{bubbles:true}));}
   if(message.type==='refresh'&&init?.kind==='area')await hooks.refresh();
   if(message.type==='master-changed')await hooks.masterChanged?.(message);
   if(message.type==='appearance'){
    await window.MyOfficeDesktop?.syncWorkspaceAppearance?.(message.values);
   }
  }
  addEventListener('message',event=>{if(event.origin===location.origin&&event.source===parent&&event.data?.channel===channel)void command(event.data);});
  document.addEventListener('input',event=>{if(event.target.closest('#modal form')){dirty=true;saved=false;postState();}});
  document.addEventListener('change',event=>{if(event.target.closest('#modal form')){dirty=true;saved=false;postState();}});
  document.addEventListener('focusin',event=>{const row=event.target.closest('.item-row,.purchase-item-row,.order-item-row');if(row)selected=Number(row.dataset.idx||[...row.parentElement.children].indexOf(row));});
   document.addEventListener('keydown',event=>{
   if(document.querySelector('.beleg-template-designer[open]')){if(event.ctrlKey&&event.key.toLowerCase()==='w'){event.preventDefault();document.querySelector('.beleg-template-designer [data-close]')?.click();}return;}
    if(event.ctrlKey&&!event.altKey&&event.key.toLowerCase()==='w'){event.preventDefault();event.stopImmediatePropagation();send({type:'shortcut',key:'w'});}
   else if(event.key==='Escape'&&init?.kind==='editor'&&!document.querySelector('.record-context-menu')){event.preventDefault();event.stopImmediatePropagation();send({type:'close-request',dirty});}
  },true);
  addEventListener('DOMContentLoaded',()=>{new MutationObserver(postState).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled','aria-busy','class']});});
  return;
 }
  let started=false,tabs=[],active=null,sequence=0,host,bar,ribbon,closeDialog,allowed=[],database='',permissions=[],databaseName='',recentClosed=[],activeMenu=null,hooks={};
 const post=(tab,data)=>tab.frame?.contentWindow?.postMessage({channel,...data},location.origin);
 const current=()=>tabs.find(t=>t.key===active);
 const keyFor=tab=>tab.kind==='area'?'area:'+tab.area:tab.id?`${database}:${tab.entity}:${tab.id}`:`new:${++sequence}`;
 function drawTabs(){
   const visibleTabs=allowed.flatMap(area=>{
    const areaTab=tabs.find(tab=>tab.kind==='area'&&tab.area===area);
    return areaTab?[areaTab,...tabs.filter(tab=>tab.kind==='editor'&&tab.area===area)]:[];
  });
  visibleTabs.push(...tabs.filter(tab=>!allowed.includes(tab.area)&&tab.kind==='editor'));
  bar.replaceChildren(...visibleTabs.map(tab=>{
   const group=document.createElement('div');group.className='universal-ribbon-tab'+(tab.key===active?' active':'');group.setAttribute('role','presentation');
    const button=document.createElement('button');button.type='button';if(tab.kind==='area')button.dataset.tab=tab.area;button.setAttribute('role','tab');button.setAttribute('aria-selected',String(tab.key===active));button.textContent=(tab.dirty?'● ':'')+tab.title;button.title=tab.title;button.onclick=()=>activate(tab.key);group.append(button);
   if(tab.kind==='editor'){const close=document.createElement('button');close.type='button';close.className='workspace-tab-close';close.textContent='×';close.setAttribute('aria-label',tab.title+' schließen');close.onclick=()=>requestClose(tab.key);group.append(close);}
   return group;
  }));
  const activeTab=bar.querySelector('.universal-ribbon-tab.active');
  if(activeTab){
   const rail=bar.getBoundingClientRect(), tab=activeTab.getBoundingClientRect();
   if(tab.left<rail.left)bar.scrollLeft+=tab.left-rail.left;
   else if(tab.right>rail.right)bar.scrollLeft+=tab.right-rail.right;
  }
 }
 function activate(key){
  const tab=tabs.find(t=>t.key===key);if(!tab)return;
   closeRibbonMenu();active=key;for(const item of tabs)if(item.panel)item.panel.hidden=item!==tab;
   const native=tab.kind==='area';document.getElementById('content').hidden=!native;host.hidden=native;
  document.getElementById('globalSearch').value=tab.search||'';
  document.querySelector('.ribbon-search-group').hidden=tab.kind==='editor';
  document.getElementById('refreshBtn').closest('.ribbon-group').hidden=tab.kind==='editor';
   drawTabs();
   if(native){const refresh=!tab.loaded||tab.stale;tab.loaded=true;tab.stale=false;hooks.activateArea?.(tab.area,{search:tab.search||'',section:tab.section,refresh});}
   else drawRibbon(tab);
 }
 function drawRibbon(tab){
  if(tab.kind==='editor')return drawCompactEditor(tab);
  ribbon.classList.remove('ribbon-home','ribbon-editor');
  const root=document.getElementById('ribbonCommands');root.replaceChildren();root.closest('.ribbon-group').classList.remove('hidden');
  const actions=tab.actions||[];
  for(const action of actions){
   const button=document.createElement('button');button.type='button';button.className='button ribbon-command ribbon-action-button'+(action.primary?' primary':'');button.disabled=!!action.disabled;button.title=(action.group?action.group+' · ':'')+action.label;
   button.setAttribute('aria-label',action.label);
   const icon=document.createElement('span');icon.className='ribbon-command-icon';
   const marks={add:'＋',discount:'%',duplicate:'▣',remove:'×',up:'↑',down:'↓',export:'⇩',print:'⎙'};
   if(action.loading){const spinner=document.createElement('span');spinner.className='ribbon-icon-spinner';icon.append(spinner);}else if(action.icon)icon.innerHTML=action.icon;else icon.textContent=marks[action.id.replace('tool-','')]||(action.label.includes('speichern')?'✓':action.id==='close-tab'?'×':'◇');
   const label=document.createElement('span');label.textContent=action.label;button.append(icon,label);
    button.onclick=()=>action.id==='close-tab'?requestClose(tab.key):post(tab,{type:'action',id:action.id});root.append(button);
  }
  groupRibbon(root,'area');
 }
 function groupRibbon(root,mode){
  const workplace=root.querySelector(':scope > .workspace-workplace');workplace?.remove();
  const groups=new Map();
  for(const control of [...root.children]){
   if(control.classList.contains('workspace-workplace'))continue;
   for(const button of control.matches('button')?[control]:control.querySelectorAll('.ribbon-command')){
    const text=button.getAttribute('aria-label')||button.title||button.textContent;
    const hints=[[/Speichern/i,'Entwurf sichern'],[/Abschließen/i,'Beleg freigeben'],[/Positionen/i,'Zeilen bearbeiten'],[/Vorlagen/i,'Texte übernehmen'],[/Ansicht/i,'Anzeige anpassen'],[/Ausgabe|export|druck/i,'PDF und Druck'],[/Schließen/i,'Tab schließen'],[/Zuletzt geschlossen/i,'Tabs wieder öffnen'],[/Aktualisieren/i,'Daten neu laden'],[/Mehr|Weitere/i,'Weitere Werkzeuge'],[/Löschen/i,'Eintrag entfernen'],[/Abrechnen/i,'Rechnung erstellen'],[/Aus Lieferschein/i,'Beleg weiterführen'],[/Rechnungskorrektur/i,'Rechnung korrigieren'],[/Mahnung/i,'Offene Posten'],[/Rückzahlung/i,'Betrag erstatten'],[/Zahlung/i,'Zahlung erfassen'],[/Neu/i,'Eintrag anlegen'],[/Öffnen/i,'Bearbeiten']];
    const hint=hints.find(([pattern])=>pattern.test(text));
    if(!button.querySelector('.workspace-command-description')){const description=document.createElement('span');description.className='workspace-command-description';description.textContent=hint?hint[1]:'Werkzeug öffnen';button.append(description);}
   }
   const label=(control.querySelector('[aria-label]')?.getAttribute('aria-label')||control.getAttribute('aria-label')||control.title||control.textContent).trim();
   let name='Bearbeiten';
   if(mode==='editor')name=/Speichern|Abschließen/.test(label)?'Beleg':/Positionen|Vorlagen|Produkt|Adressen|Kontakte|Preise|Stückliste/.test(label)?'Bearbeiten':label==='Ausgabe'?'Ausgabe':label==='Mehr'?'Weitere':'Ansicht';
   else name=/lösch|entfern|stornier|verwerf/i.test(label)?'Verwalten':/export|druck|pdf/i.test(label)?'Ausgabe':/zahlung/i.test(label)?'Zahlungen':/abrechnen|rechnung|lieferschein|gutschrift|mahnung|bestätigung/i.test(label)?'Belege':/ansicht|öffnen/i.test(label)?'Ansicht':'Bearbeiten';
   if(!groups.has(name)){
    const buttons=window.UniversalRibbon.createGroup(root,name);
    buttons.classList.add('workspace-command-buttons');
    buttons.parentElement.classList.add('workspace-command-group');
    buttons.parentElement.dataset.commandGroup=name;
    buttons.nextElementSibling.classList.add('workspace-command-caption');
    groups.set(name,buttons);
   }
   groups.get(name).append(control);
  }
  for(const buttons of groups.values()){
   const section=buttons.parentElement;
   if([...buttons.children].every(el=>el.classList.contains('workspace-secondary-command')))section.classList.add('workspace-secondary-group');
   if([...buttons.children].every(el=>el.classList.contains('workspace-condensed-command')))section.classList.add('workspace-condensed-group');
  }
  if(workplace)root.append(workplace);
 }
 function closeRibbonMenu(){activeMenu?.__anchor?.setAttribute('aria-expanded','false');activeMenu?.remove();activeMenu=null;}
 function ribbonRoot(mode){
  closeRibbonMenu();ribbon.classList.toggle('ribbon-home',mode==='home');ribbon.classList.toggle('ribbon-editor',mode==='editor');
  const root=document.getElementById('ribbonCommands');root.replaceChildren();root.closest('.ribbon-group').classList.remove('hidden');return root;
 }
 function commandButton(label,icon,click,disabled=false){
  const button=document.createElement('button');button.type='button';button.className='button ribbon-command workspace-main-command';button.disabled=disabled;button.setAttribute('aria-label',label);
  const symbol=document.createElement('span');symbol.className='ribbon-command-icon';symbol.setAttribute('aria-hidden','true');symbol.textContent=icon;
  const paths={Speichern:'<path d="M4 3h13l4 4v14H3V3Zm3 0v6h10V3M7 21v-8h10v8"/>',Abschließen:'<circle cx="12" cy="12" r="9"/><path d="m7 12 3 3 7-7"/>',Positionen:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',Vorlagen:'<path d="M8 2h10l4 4v14H8ZM18 2v5h4M4 5H2v17h15"/>',Ansicht:'<rect x="2" y="3" width="20" height="18" rx="2"/><path d="M14 3v18"/>',Ausgabe:'<path d="M6 8V2h12v6M6 17H2V8h20v9h-4M6 13h12v9H6Z"/>',Schließen:'<path d="m5 5 14 14M19 5 5 19"/>','Zuletzt geschlossen':'<path d="M3 10a9 9 0 1 1 2 9M3 3v7h7M12 7v6l4 2"/>',Aktualisieren:'<path d="M20 7a9 9 0 0 0-15-2L2 8m0-6v6h6M4 17a9 9 0 0 0 15 2l3-3m0 6v-6h-6"/>',Mehr:'<circle cx="4" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="20" cy="12" r="1"/>'};
  const path=paths[label.replace(/ ▾$/,'')];if(path)symbol.innerHTML='<svg class="workspace-line-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+path+'</svg>';
  const text=document.createElement('span');text.textContent=label;button.append(symbol,text);button.onclick=click;return button;
 }
 function ribbonMenu(anchor,entries){
  closeRibbonMenu();const menu=document.createElement('div');menu.className='workspace-ribbon-menu';menu.setAttribute('role','menu');menu.tabIndex=-1;menu.__anchor=anchor;anchor.setAttribute('aria-expanded','true');
  for(const entry of entries){
   if(entry.heading){const heading=document.createElement('div');heading.className='workspace-menu-heading';heading.textContent=entry.heading;menu.append(heading);continue;}
   const button=document.createElement('button');button.type='button';button.setAttribute('role','menuitem');button.textContent=entry.label;button.disabled=!!entry.disabled;button.className=entry.danger?'danger':'';
   button.onclick=()=>{closeRibbonMenu();entry.run?.();};menu.append(button);
  }
  document.body.append(menu);activeMenu=menu;
  const scale=Number.parseFloat(getComputedStyle(document.body).zoom)||1,rect=anchor.getBoundingClientRect();
  menu.style.left=Math.max(8,Math.min(rect.left,innerWidth-menu.getBoundingClientRect().width-8))/scale+'px';menu.style.top=(rect.bottom+5)/scale+'px';menu.style.maxHeight=Math.max(100,(innerHeight-rect.bottom-18)/scale)+'px';
  menu.onkeydown=event=>{const buttons=[...menu.querySelectorAll('button:not(:disabled)')];if(['ArrowDown','ArrowUp'].includes(event.key)){event.preventDefault();const direction=event.key==='ArrowDown'?1:-1;buttons[(buttons.indexOf(document.activeElement)+direction+buttons.length)%buttons.length]?.focus();}if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeRibbonMenu();anchor.focus();}};
  (menu.querySelector('button:not(:disabled)')||menu).focus();
 }
 function menuCommand(label,icon,entries){let button;button=commandButton(label+' ▾',icon,()=>activeMenu?.__anchor===button?closeRibbonMenu():ribbonMenu(button,typeof entries==='function'?entries():entries));button.setAttribute('aria-label',label);button.setAttribute('aria-haspopup','menu');button.setAttribute('aria-expanded','false');return button;}
 function execute(tab,action){if(!action||action.disabled)return;if(action.id==='close-tab')requestClose(tab.key);else post(tab,{type:'action',id:action.id});}
 function actionEntries(tab,actions){return actions.map(action=>({label:action.label,disabled:action.disabled,danger:/verwerfen|löschen/i.test(action.label),run:()=>execute(tab,action)}));}
 function drawCompactEditor(tab){
  const root=ribbonRoot('editor'),actions=tab.actions||[];
  const save=actions.find(action=>/^(entwurf )?speichern$/i.test(action.label));
  const saveBox=document.createElement('div');saveBox.className='workspace-save-command';
  const saveButton=commandButton('Speichern','✓',()=>execute(tab,save),!save||save.disabled);saveButton.classList.add('primary');saveBox.append(saveButton);
  const discard=actions.filter(action=>/verwerfen/i.test(action.label));if(discard.length){const more=document.createElement('button');more.type='button';more.className='workspace-save-more';more.textContent='▾';more.setAttribute('aria-label','Weitere Speicheraktionen');more.onclick=()=>ribbonMenu(more,actionEntries(tab,discard));saveBox.append(more);}root.append(saveBox);
  const finalize=actions.filter(action=>/abschließen/i.test(action.label));if(finalize.length)root.append(menuCommand('Abschließen','✓',actionEntries(tab,finalize)));
  const documentEditor=actions.some(action=>action.group==='Positionen');
  const groupNames=documentEditor?['Positionen','Vorlagen','Ansicht','Ausgabe']:['Produkt','Adressen','Kontakte','Preise','Stückliste','Ansicht','Weitere Aktionen'];
  const overflow=[];
  for(const group of groupNames){
   let subset=actions.filter(action=>action.group===group&&!/verwerfen/i.test(action.label));
   if(group==='Ansicht'&&documentEditor)subset=[...subset,...actions.filter(action=>action.group==='Weitere Aktionen'&&!/verwerfen/i.test(action.label))];
   if(!subset.length)continue;
   const entries=actionEntries(tab,subset);if(['Vorlagen','Ansicht','Ausgabe'].includes(group))overflow.push({heading:group},...entries);
   const button=menuCommand(group==='Weitere Aktionen'?'Weitere':group,({Positionen:'≡',Vorlagen:'▤',Ansicht:'◉',Ausgabe:'⎙',Adressen:'◇',Kontakte:'◇',Preise:'€',Stückliste:'≡',Produkt:'▧'})[group]||'⋯',entries);
   if(['Vorlagen','Ansicht','Ausgabe'].includes(group))button.classList.add('workspace-secondary-command');root.append(button);
  }
  if(root.querySelector('.workspace-secondary-command')){const more=menuCommand('Mehr','⋯',overflow);more.classList.add('workspace-condensed-command');root.append(more);}
  const templateClose=actions.find(action=>action.id==='template-close');const close=commandButton('Schließen','×',()=>templateClose?execute(tab,templateClose):requestClose(tab.key));close.classList.add('workspace-close-command');root.append(close);
  groupRibbon(root,'editor');updateRibbonDensity();
 }
 function updateRibbonDensity(){if(!ribbon)return;ribbon.classList.toggle('ribbon-condensed',ribbon.clientWidth<1080);if(ribbon.classList.contains('ribbon-home')){const root=document.getElementById('ribbonCommands');if(root.scrollWidth>root.clientWidth+1)ribbon.classList.add('ribbon-condensed');}}
 function appearanceEntries(){
   return [{heading:'Größe der Oberfläche'},...[90,95,100].map(value=>({label:(window.MyOfficeDesktop.getUiScale()===value?'✓ ':'')+value+' %',run:async()=>{try{await window.MyOfficeDesktop.setUiScale(value);}catch(error){showMessage('Darstellung',error.message);}}})),{heading:'Ribbon-Größe'},...['auto','large','compact'].map((mode,index)=>({label:(window.UniversalRibbon?.get()===mode?'✓ ':'')+['Automatisch','Groß','Kompakt'][index],run:()=>window.UniversalRibbon?.set(mode)})),{heading:'Darstellung'},...['light','dark','system'].map((mode,index)=>({label:['Hell','Dunkel','Nach Systemeinstellung'][index],run:async()=>{const response=await fetch('/desktop/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({theme:mode})});if(!response.ok)return showMessage('Darstellung','Die Einstellung konnte nicht gespeichert werden.');localStorage.setItem('myoffice.theme',mode);window.MyOfficeDesktop.syncWorkspaceAppearance({theme:mode});}}))];
 }
 document.addEventListener('pointerdown',event=>{if(activeMenu&&!activeMenu.contains(event.target)&&!event.target.closest('[aria-haspopup=menu]'))closeRibbonMenu();},true);
 addEventListener('resize',()=>{closeRibbonMenu();updateRibbonDensity();});
  function openArea(area,search,section){if(!allowed.includes(area))return;const tab=tabs.find(item=>item.kind==='area'&&item.area===area);if(!tab)return;if(search!==undefined)tab.search=search;if(section!==undefined)tab.section=section;activate(tab.key);}
 function editorTitle(tab,label){return (names[tab.area]||'Belege')+' | '+label;}
 function open(spec){
  const key=keyFor(spec);const existing=tabs.find(t=>t.key===key);if(existing){if(spec.section){existing.section=spec.section;if(existing.ready)post(existing,{type:'settings-section',section:spec.section});}if(spec.search!==undefined)existing.search=spec.search;activate(key);if(spec.search!==undefined&&existing.ready)post(existing,{type:'search',value:spec.search});return;}
   if(spec.kind==='area')return openArea(spec.area,spec.search,spec.section);
   const tab={...spec,key,dirty:false,actions:[],ready:false};
  if(spec.kind==='editor'&&!spec.id){tab.draftLabel=(spec.docType||spec.title||'Beleg')+' (neu '+sequence+')';tab.title=tab.draftLabel;}
  if(tab.kind==='editor')tab.title=editorTitle(tab,tab.title);
  const panel=document.createElement('section');panel.className='workspace-panel';panel.setAttribute('role','tabpanel');tab.panel=panel;
  const activeIndex=tabs.findIndex(item=>item.key===(spec.afterKey||active));
  if(spec.kind==='editor'&&activeIndex>=0)tabs.splice(activeIndex+1,0,tab);else tabs.push(tab);host.append(panel);
  {
    const loading=document.createElement('div');loading.className='workspace-frame-loading';loading.textContent='Editor wird vorbereitet …';
    const frame=document.createElement('iframe');frame.title=tab.title;frame.className='workspace-frame';frame.src='/erp?workspace=child';tab.frame=frame;tab.loading=loading;panel.append(loading,frame);
  }
  activate(key);
 }
 function requestClose(key=(closeDialog?.open?closeDialog.dataset.key:active),force=false){
  const tab=tabs.find(t=>t.key===key);if(!tab||tab.kind==='area')return;
  if(tab.busy){showMessage('Vorgang läuft','Bitte warten, bis der laufende Vorgang abgeschlossen ist.');return;}
  if(tab.dirty&&!force){
   if(tab.key!==active)activate(tab.key);
   if(closeDialog?.open&&closeDialog.dataset.key===key){closeDialog.close();remove(tab);return;}
   closeDialog=document.createElement('dialog');closeDialog.className='workspace-close-dialog';closeDialog.dataset.key=key;
   const h=document.createElement('h2');h.textContent='Ungespeicherte Änderungen';const p=document.createElement('p');p.textContent='Änderungen speichern oder diesen Tab verwerfen? Erneutes Strg+W bestätigt das Verwerfen. Esc kehrt zum Editor zurück.';
   const stay=document.createElement('button');stay.className='button';stay.textContent='Weiterarbeiten';stay.onclick=()=>closeDialog.close();const save=document.createElement('button');save.className='button primary';save.textContent='Speichern und schließen';save.onclick=()=>{tab.closeAfterSave=true;closeDialog.close();const a=tab.actions.find(a=>/entwurf speichern|^speichern$/i.test(a.label));if(a)post(tab,{type:'action',id:a.id});else{tab.closeAfterSave=false;showMessage('Speichern','Bitte den geöffneten Editor zuerst speichern.');}};
   const discard=document.createElement('button');discard.className='button danger';discard.textContent='Verwerfen';discard.onclick=()=>{closeDialog.close();remove(tab);};closeDialog.append(h,p,stay,save,discard);closeDialog.addEventListener('close',event=>event.target.remove(),{once:true});document.body.append(closeDialog);closeDialog.showModal();stay.focus();return;
  }
  remove(tab);
 }
 function remove(tab){if(tab.kind==='area'||tab.id){recentClosed=recentClosed.filter(item=>keyFor(item)!==tab.key);recentClosed.unshift({kind:tab.kind,area:tab.area,entity:tab.entity,id:tab.id,docType:tab.docType,title:tab.title});recentClosed=recentClosed.slice(0,8);}const index=tabs.indexOf(tab);tabs.splice(index,1);tab.panel.remove();if(active===tab.key)activate(tabs[Math.max(0,index-1)].key);else drawTabs();}
 function showMessage(title,message){const dialog=document.createElement('dialog');dialog.className='workspace-close-dialog';const h=document.createElement('h2');h.textContent=title;const p=document.createElement('p');p.textContent=message;const b=document.createElement('button');b.className='button';b.textContent='Schließen';b.onclick=()=>dialog.close();dialog.append(h,p,b);document.body.append(dialog);dialog.onclose=()=>dialog.remove();dialog.showModal();}
 addEventListener('message',event=>{
  if(event.origin!==location.origin||event.data?.channel!==channel)return;
  const tab=tabs.find(t=>t.frame?.contentWindow===event.source);if(!tab)return;const m=event.data;
  if(m.type==='ready'){tab.ready=true;post(tab,{type:'init',tab:{kind:tab.kind,area:tab.area,entity:tab.entity,id:tab.id,docType:tab.docType,payload:tab.payload,search:tab.search,section:tab.section}});}
   if(m.type==='state'){Object.assign(tab,{actions:m.actions,dirty:m.dirty,busy:m.busy});if(tab.loading){tab.loading.remove();tab.loading=null;tab.frame.classList.add('ready');}if(m.title&&tab.kind==='editor')tab.title=editorTitle(tab,tab.id?(m.reference||m.title):tab.draftLabel);drawTabs();if(tab.key===active){const signature=JSON.stringify(m.actions);if(signature!==tab.ribbonSignature){tab.ribbonSignature=signature;drawRibbon(tab);}if(m.searchCounter)document.getElementById('searchResultCounter').textContent=m.searchCounter;for(const id of ['searchPrevious','searchNext'])document.getElementById(id).disabled=!!m.searchDisabled;}}
  if(m.type==='open-area')openArea(m.area,m.search);
  if(m.type==='open-editor'){const destination=m.entity==='document'?({Rechnung:'invoices',Lieferschein:'deliveries',Gutschrift:'credits',Mahnung:'reminders','Auftragsbestätigung':'orders'})[m.docType]:null;if(destination&&destination!==tab.area)openArea(destination);open({kind:'editor',afterKey:tab.key,entity:m.entity,id:m.id,docType:m.docType,payload:m.payload,area:destination||tab.area,title:m.docType||({company:'Unternehmen',product:'Produkt',purchase:'Bestellung',order:'Auftrag'}[m.entity])||'Editor'});}
  if(m.type==='close-request'){if(m.saved)tab.busy=false;requestClose(tab.key,!!m.saved);}
  if(m.type==='committed'){
   tab.dirty=false;tab.busy=false;if(m.record?.id){tab.id=m.record.id;const old=tab.key;tab.key=keyFor(tab);if(active===old)active=tab.key;tab.title=editorTitle(tab,m.record.number||tab.docType||'Beleg');}
   if(tab.closeAfterSave||m.finalized)requestClose(tab.key,true);else drawTabs();
  }
  if(m.type==='master-changed')for(const other of tabs)if(other!==tab&&other.kind==='editor'&&other.entity==='document')post(other,{type:'master-changed',entity:m.entity,id:m.id});
   if(m.type==='data-changed'){for(const other of tabs)if(other.kind==='area')other.stale=true;if(current()?.kind==='area'){current().stale=false;hooks.refreshArea?.();}}
   if(m.type==='shortcut')requestClose();
  if(m.type==='error')showMessage('Abrechnungskaiser',m.message||'Der Bereich konnte nicht geladen werden.');
 });
  document.addEventListener('keydown',event=>{if(!started)return;if(event.ctrlKey&&!event.altKey&&event.key.toLowerCase()==='w'&&current()?.kind==='editor'){event.preventDefault();event.stopImmediatePropagation();requestClose();}},true);
 window.MyOfficeTabs={
  isStarted:()=>started,
  isAreaActive:()=>current()?.kind==='area',
  start(config){
    if(started)return true;started=true;database=config.database?.id||'';databaseName=config.database?.name||'Datenbank';permissions=config.permissions;allowed=[...new Set(config.areas)];hooks={activateArea:config.activateArea,refreshArea:config.refreshArea};document.body.classList.add('workspace-tabs-app');
    const workspace=document.getElementById('workspace');ribbon=workspace.querySelector('.office-ribbon');bar=document.getElementById('nav');bar.classList.remove('hidden');bar.classList.add('universal-ribbon-nav');bar.closest('.office-tabstrip').classList.add('universal-ribbon-head');bar.setAttribute('role','tablist');host=document.createElement('div');host.className='workspace-panels';host.hidden=true;document.getElementById('content').after(host);
    tabs=allowed.map(area=>({kind:'area',area,key:'area:'+area,title:names[area]||area,search:'',dirty:false,ready:true}));
    document.getElementById('globalSearch').addEventListener('input',event=>{const tab=current();if(tab?.kind!=='editor'){if(tab)tab.search=event.target.value;return;}tab.search=event.target.value;post(tab,{type:'search',value:tab.search});},true);
    for(const [id,action]of [['searchPrevious','search-prev'],['searchNext','search-next']])document.getElementById(id).addEventListener('click',event=>{if(current()?.kind!=='editor')return;event.stopImmediatePropagation();post(current(),{type:'action',id:action});},true);
    document.getElementById('globalSearch').addEventListener('keydown',event=>{if(event.key==='Enter'&&current()?.kind==='editor'){event.preventDefault();event.stopImmediatePropagation();post(current(),{type:'action',id:event.shiftKey?'search-prev':'search-next'});}},true);
    document.getElementById('refreshBtn').addEventListener('click',event=>{if(current()?.kind!=='editor')return;event.stopImmediatePropagation();post(current(),{type:'refresh'});},true);
    openArea(allowed.includes(config.activeArea)?config.activeArea:(allowed.includes('dashboard')?'dashboard':allowed[0]));return true;
  },
  hasDirty:()=>tabs.some(tab=>tab.dirty),hasBusy:()=>tabs.some(tab=>tab.busy),
  async saveAll(){
   for(const tab of [...tabs])if(tab.dirty){
    activate(tab.key);const action=tab.actions.find(a=>/entwurf speichern|^speichern$/i.test(a.label));
    if(!action)throw Error('Bitte die Eingaben im geöffneten Editor speichern.');
    post(tab,{type:'action',id:action.id});const until=Date.now()+12000;
    await new Promise(resolve=>setTimeout(resolve,150));
    while((tab.dirty||tab.busy)&&Date.now()<until)await new Promise(resolve=>setTimeout(resolve,100));
    if(tab.dirty||tab.busy)throw Error('Die Eingaben konnten noch nicht gespeichert werden. Bitte die Meldung im Editor prüfen.');
   }
   return true;
  },
  refreshDesign(){window.dispatchEvent(new Event('myoffice-design-changed'));for(const tab of tabs)post(tab,{type:'design-updated'});},
  broadcastAppearance(values){for(const tab of tabs)post(tab,{type:'appearance',values});},
 };
})();
