/* Desktop integration, without an application launcher or embedded app frames. */
(()=>{
 const config=window.myofficeDesktop,root=document.documentElement;
 const printCapture=window.parent!==window&&new URLSearchParams(location.search).get('printCapture')==='1';
 if(window.parent!==window&&!window.pywebview)Object.defineProperty(window,'pywebview',{configurable:true,get:()=>window.parent.pywebview});
 if(!printCapture){
  localStorage.setItem('myoffice.theme',config.theme||'system');
  // Old custom colors no longer override the shared DUI action palette.
  localStorage.removeItem('myoffice.accentColor');
 }
 const applyUiScale=value=>{root.style.setProperty('--myoffice-ui-scale',String(value/100));config.uiScale=value;window.dispatchEvent(new Event('resize'));if(!printCapture&&window.parent!==window)window.parent.MyOfficeDesktop?.syncWorkspaceAppearance?.({uiScale:value});};
 applyUiScale([90,95,100].includes(config.uiScale)?config.uiScale:100);
 const fetchOriginal=window.fetch.bind(window);let writes=0,dirty=false;
 window.fetch=async(input,options={})=>{
  const url=new URL(typeof input==='string'?input:input.url,location.href),same=url.origin===location.origin;
  const headers=new Headers(options.headers||(input instanceof Request?input.headers:undefined));
  if(same)headers.set('X-Desktop-Token',config.token);
  const method=String(options.method||(input instanceof Request?input.method:'GET')).toUpperCase(),writing=same&&!url.pathname.startsWith('/desktop/')&&!['GET','HEAD','OPTIONS'].includes(method);
  if(writing)writes++;
  try{return await fetchOriginal(input,{...options,headers});}finally{if(writing)writes--;}
 };
 if(printCapture)return;
 let syncScheduled=false;
 function syncAppearance(){
  syncScheduled=false;const value=root.style.getPropertyValue('--accent').trim();
  if(/^#[a-f\d]{6}$/i.test(value)&&root.style.getPropertyValue('--dui-accent').trim()!==value){
   root.style.setProperty('--dui-accent',value);root.style.setProperty('--dui-accent-soft',`color-mix(in srgb, ${value} 14%, transparent)`);
   const rgb=[1,3,5].map(i=>parseInt(value.slice(i,i+2),16));root.style.setProperty('--dui-accent-fg',rgb[0]*.299+rgb[1]*.587+rgb[2]*.114>165?'#06131c':'#fff');
  }
 }
 new MutationObserver(()=>{if(!syncScheduled){syncScheduled=true;queueMicrotask(syncAppearance);}}).observe(root,{attributes:true,attributeFilter:['style','data-theme']});
 window.MyOfficeDesktop={renderDatabaseSettings:showSettings,syncWorkspaceAppearance(values){if(values.uiScale){config.uiScale=values.uiScale;root.style.setProperty('--myoffice-ui-scale',String(values.uiScale/100));}if(values.theme){config.theme=values.theme;root.dataset.theme=values.theme==='system'?(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'):values.theme;}if(values.accent){config.accent=values.accent;root.style.setProperty('--accent',values.accent);}window.MyOfficeAppearance?.apply(values);window.dispatchEvent(new Event('resize'));if(window.parent===window)window.MyOfficeTabs?.broadcastAppearance(values);},closeState:()=>dirty||writes>0,getUiScale:()=>config.uiScale,async setUiScale(value){if(![90,95,100].includes(value))throw Error('Ungültige Größe.');const response=await fetch('/desktop/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ui_scale:value})});if(!response.ok)throw Error('Größe konnte nicht gespeichert werden.');applyUiScale(value);}};
 window.addEventListener('storage',event=>{if(event.key==='myoffice.theme')window.MyOfficeDesktop.syncWorkspaceAppearance({theme:localStorage.getItem('myoffice.theme')||'system'});});
 document.addEventListener('DOMContentLoaded',()=>{
  const recovery=document.getElementById('databaseRecovery');if(recovery)void showSettings(recovery);
  if(config.mode==='local')new MutationObserver(()=>{document.getElementById('ownPasswordForm')?.closest('.card')?.remove();}).observe(document.body,{childList:true,subtree:true});
  document.addEventListener('input',event=>{if(event.target.closest('#modal form'))dirty=true;});
  const modal=document.getElementById('modal');if(modal)new MutationObserver(()=>{if(modal.classList.contains('hidden'))dirty=false;}).observe(modal,{attributes:true,attributeFilter:['class']});
  // Persist the existing MyOffice appearance controls across loopback ports.
  let last='';setInterval(()=>{const selection={theme:localStorage.getItem('myoffice.theme')||'system'};const next=JSON.stringify(selection);if(next!==last){last=next;void fetch('/desktop/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:next});}},2000);
 });
 async function showSettings(host=null){
  const state=await fetch('/desktop/settings').then(r=>r.json());
  const dialog=document.createElement(host?'section':'dialog');dialog.className='desktop-settings'+(host?' embedded-database-settings card':'');
  const title=document.createElement('h2');title.textContent='Datenbankverwaltung';
  const text=document.createElement('p');text.textContent='Wählen Sie, wo Ihre Daten gespeichert werden. Änderungen der Verbindung oder Datenbank werden nach einem Neustart aktiv.';
  const select=document.createElement('select');select.className='dui-select';select.setAttribute('aria-label','Datenbankmodus');for(const [value,label]of [['server','Datenbankserver'],['local','Lokale Datenbank']]){const option=new Option(label,value);select.add(option);}select.value=state.nextMode;
  const info=document.createElement('p');info.setAttribute('role','status');info.className='database-status';info.textContent='Aktuell aktiv: '+(config.mode==='local'?'Lokale Datenbank':'Datenbankserver');
  const local=document.createElement('section'),dbSelect=document.createElement('select');dbSelect.className='dui-select';dbSelect.setAttribute('aria-label','Lokale Datenbank');
  const label=document.createElement('label');label.textContent='Lokale Datenbank';label.append(dbSelect);const localTitle=document.createElement('h3');localTitle.textContent='Lokale Datenbanken';const explanation=document.createElement('p');explanation.textContent='Beim ersten lokalen Start wird automatisch eine leere Hauptdatenbank angelegt. Weitere Datenbanken bleiben vollständig voneinander getrennt.';local.append(localTitle,explanation,label);
  async function refreshDatabases(){const response=await fetch('/desktop/databases');if(!response.ok)return;const result=await response.json();dbSelect.replaceChildren(...result.databases.map(db=>new Option(db.name,db.id)));dbSelect.value=result.selected;const active=result.databases.find(db=>db.id===result.active);info.textContent='Aktiv: '+(active?.name||result.active)+(result.selected!==result.active?' · Andere Datenbank für den nächsten Start ausgewählt':'');}
  if(config.mode==='local')await refreshDatabases();else{local.append(document.createTextNode('Lokale Datenbanken stehen nach dem Wechsel in den lokalen Modus bereit.'));dbSelect.hidden=true;}
  const name=document.createElement('input');name.className='dui-input';name.placeholder='Name der neuen Datenbank';name.setAttribute('aria-label','Name der neuen lokalen Datenbank');name.maxLength=120;
  const create=document.createElement('button');create.className='dui-button';create.textContent='Lokale Datenbank anlegen';create.disabled=config.mode!=='local';
  const sample=document.createElement('button');sample.className='dui-button';sample.textContent='Testdatenbank erstellen';sample.disabled=config.mode!=='local';
  const creation=document.createElement('div');creation.className='database-create';const creationTitle=document.createElement('h4');creationTitle.textContent='Neue Datenbank';const hint=document.createElement('p');hint.textContent='Leer starten oder mit 3 Testfirmen, 5 Artikeln, Lagerbeständen und 3 Belegentwürfen ausprobieren. Es werden keine vorhandenen Daten verändert.';creation.append(creationTitle,hint,name);
  async function createDatabase(withSamples){create.disabled=true;sample.disabled=true;try{const response=await fetch('/desktop/databases',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:name.value.trim()||(withSamples?'Testdatenbank':''),sample_data:withSamples})});const result=await response.json();if(!response.ok)throw Error(result.error);await refreshDatabases();name.value='';info.textContent=(withSamples?'Testdatenbank mit fiktiven Beispieldaten':'Leere Datenbank')+' angelegt und für den nächsten Start ausgewählt. Bitte MyOffice neu starten.';}catch(error){info.textContent=error.message;}finally{create.disabled=false;sample.disabled=false;}}
  sample.onclick=()=>createDatabase(true);
  create.onclick=()=>createDatabase(false);const creationActions=document.createElement('div');creationActions.className='database-create-actions';creationActions.append(create,sample);creation.append(creationActions);local.append(creation);
  const remote=document.createElement('section');remote.className='desktop-connection';const summary=document.createElement('h3');summary.textContent='Serververbindung';remote.append(summary);const fields={};
  for(const [key,caption]of [['server_url','Serveradresse'],['service_id','Verbindungskennung'],['service_key','Verbindungsschlüssel'],['registry_id','Registry-Datenbank-ID'],['import_id','Import-Datenbank-ID'],['database_id','ERP-Datenbank-ID']]){const field=document.createElement('input');field.className='dui-input';field.type=key==='service_key'?'password':key==='server_url'?'url':'text';field.value=state.connection?.[key]||'';if(key==='service_key')field.placeholder=state.hasKey?'Gespeichert – leer lassen zum Beibehalten':'Verbindungsschlüssel';const label=document.createElement('label');label.textContent=caption;label.append(field);remote.append(label);fields[key]=field;}
  const updateMode=()=>{local.hidden=select.value!=='local';remote.hidden=select.value!=='server';};select.onchange=updateMode;updateMode();
  const actions=document.createElement('div');actions.className='desktop-actions';const close=document.createElement('button');close.className='dui-button';close.textContent='Schließen';close.onclick=()=>{dialog.close();dialog.remove();};const save=document.createElement('button');save.className='dui-button';save.dataset.variant='primary';save.textContent='Auswahl speichern';save.onclick=async()=>{try{const values={mode:select.value};if(select.value==='local'&&dbSelect.value)values.local_database=dbSelect.value;if(select.value==='server')values.connection=Object.fromEntries(Object.entries(fields).map(([key,field])=>[key,field.value]));const response=await fetch('/desktop/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(values)});const result=await response.json();if(!response.ok)throw Error(result.error);info.textContent='Gespeichert. Bitte MyOffice schließen und neu starten.';}catch(error){info.textContent=error.message;}};if(!host)actions.append(close);actions.append(save);const modeField=document.createElement('label');modeField.className='database-mode';modeField.textContent='Speicherort';modeField.append(select);const locationNote=document.createElement('p');locationNote.className='database-location';locationNote.textContent='Lokaler Datenordner: '+state.data;dialog.append(title,text,modeField,local,remote,info,actions,locationNote);if(host){host.replaceChildren(dialog);}else{document.body.append(dialog);dialog.showModal();}
 }
})();
