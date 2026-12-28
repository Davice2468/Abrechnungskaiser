/* Gemeinsame Ribbon-Dichte für alle Programme im Software-Arbeitsbereich. */
(()=>{
  const STORAGE_KEY='software.ui.ribbonDensity';
  const MODES=new Set(['auto','large','compact']);
  const normalized=value=>MODES.has(value)?value:'auto';
  let hostPreference=window.officeDocumentConfig?.ribbonDensity||window.myofficeDesktop?.ribbonDensity;
  const preferred=()=>{try{return normalized(hostPreference||localStorage.getItem(STORAGE_KEY)||'auto');}catch{return normalized(hostPreference);}};
  async function saveDocuSettings(values){
    if(!window.officeDocumentConfig)return;
    const response=await fetch('/documents/settings',{method:'POST',headers:{'Content-Type':'application/json','X-Desktop-Token':window.officeDocumentConfig.token},body:JSON.stringify(values)});
    if(!response.ok)throw Error('Einstellungen konnten nicht gespeichert werden.');
  }
  async function saveDensity(mode){
    if(window.officeDocumentConfig)await saveDocuSettings({ribbonDensity:mode});
    else if(window.myofficeDesktop){
      const response=await fetch('/desktop/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ribbon_density:mode})});
      if(!response.ok)throw Error('Ribbon-Größe konnte nicht gespeichert werden.');
    }
  }
  const resolved=mode=>mode==='auto'?(matchMedia('(max-width: 1100px)').matches?'compact':'large'):mode;
  function syncControls(mode){
    document.querySelectorAll('[data-ribbon-density-select]').forEach(control=>{if(control.value!==mode)control.value=mode;});
  }
  function apply(mode=preferred(),persist=false){
    mode=normalized(mode);
    if(persist){
      hostPreference=mode;
      try{localStorage.setItem(STORAGE_KEY,mode);}catch{}
      void saveDensity(mode).catch(console.error);
    }
    const actual=resolved(mode),root=document.documentElement;
    root.dataset.ribbonDensity=actual;root.dataset.ribbonDensityPreference=mode;
    syncControls(mode);
    dispatchEvent(new CustomEvent('universal-ribbon-density',{detail:{preference:mode,density:actual}}));
    return actual;
  }
  function bind(root=document){
    root.querySelectorAll('[data-ribbon-density-select]').forEach(control=>{
      if(control.dataset.ribbonDensityBound)return;
      control.dataset.ribbonDensityBound='1';control.value=preferred();
      control.addEventListener('change',()=>apply(control.value,true));
    });
  }
  function installSettingsControl(){
    if(!['magicnotes','scriptforge'].includes(document.documentElement.dataset.app))return;
    // Only an explicitly designated settings surface may receive this row.
    // The old generic dialog selector leaked it into save/leave confirms.
    const body=document.querySelector('[data-universal-ribbon-settings-host]');
    if(!body||body.querySelector('[data-universal-ribbon-setting]'))return;
    const row=document.createElement('label');row.className='set-row';row.dataset.universalRibbonSetting='1';row.append('Ribbon-Größe');
    const select=document.createElement('select');select.className='select universal-ribbon-select';select.dataset.ribbonDensitySelect='1';
    for(const [value,label] of [['auto','Automatisch'],['large','Groß'],['compact','Kompakt']])select.add(new Option(label,value));
    row.append(select);const first=body.querySelector('.set-row');if(first)first.after(row);else body.prepend(row);bind(row);syncControls(preferred());
  }
  function createGroup(container,name){
    const group=document.createElement('section');
    group.className='universal-ribbon-group';
    const actions=document.createElement('div');
    actions.className='universal-ribbon-actions';
    const caption=document.createElement('small');
    caption.className='universal-ribbon-caption';
    caption.textContent=name;
    group.append(actions,caption);
    container.append(group);
    return actions;
  }
  function groupCommands(container, commands, groupName){
    const groups=new Map();
    for(const command of commands){
      const name=groupName(command);
      if(!groups.has(name))groups.set(name,createGroup(container,name));
      groups.get(name).append(command);
    }
  }
  const settingsSelect='<label>Ribbon-Größe <select class="universal-ribbon-select" data-ribbon-density-select><option value="auto">Automatisch</option><option value="large">Groß</option><option value="compact">Kompakt</option></select></label>';
  window.UniversalRibbon={apply,set:mode=>apply(mode,true),get:preferred,bind,createGroup,groupCommands,settingsSelect,saveDocuSettings};
  const ready=()=>{bind();apply();new MutationObserver(()=>{installSettingsControl();bind();}).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['open','hidden']});};
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true});else ready();
  matchMedia('(max-width: 1100px)').addEventListener('change',()=>{if(preferred()==='auto')apply('auto');});
})();
