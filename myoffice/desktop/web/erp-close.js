/* Application adapter; the decision dialog itself is shared with Documents. */
(()=>{
 const original=window.MyOfficeDesktop;if(!original)return;
 let installUpdate = false;
 const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
 const controller=MyOfficeClose.create({
  dirty:()=>!!(original.closeState?.()||window.MyOfficeTabs?.hasDirty()||window.MyOfficeTabs?.hasBusy()||window.MyOfficeBelegDesign?.hasDirty()),
  async save(){
   if(window.MyOfficeTabs?.hasBusy())throw Error('Ein Vorgang läuft noch. Bitte warten oder weiterarbeiten.');
   if(window.MyOfficeTabs?.hasDirty())await window.MyOfficeTabs.saveAll();
   if(window.MyOfficeBelegDesign?.hasDirty())await window.MyOfficeBelegDesign.saveAll();
   if(original.closeState?.()){
    const form=document.querySelector('#modal:not(.hidden) form');
    if(!form||!form.reportValidity())throw Error('Bitte die offenen Eingaben prüfen und im Editor speichern.');
    form.requestSubmit();const until=Date.now()+12000;
    while(original.closeState?.()&&Date.now()<until)await delay(100);
   }
   return !original.closeState?.()&&!window.MyOfficeTabs?.hasDirty()&&!window.MyOfficeBelegDesign?.hasDirty();
  },
  close:()=>window.pywebview.api.approve_close(false, installUpdate),
  cancel:()=>{installUpdate=false;return window.pywebview.api.cancel_close();}
 });
 original.requestClose=controller.request;
 original.installUpdate=()=>{installUpdate=true;return controller.request();};
})();
