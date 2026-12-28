/* One close workflow for both programs. Decisions never depend on a toast. */
(()=>{
 function create(options){
  let dialog=null,pending=null,saving=null;
  const deadline=options.timeout??15000;
  const cancelNative=async()=>{try{await options.cancel?.()}catch{}};
  async function finish(discard=false){
   try{if(discard)await options.discard?.();await options.close();dialog?.close();dialog?.remove();dialog=null;return true}
   catch(error){show('Schließen nicht möglich',error.message||String(error));await cancelNative();return false}
  }
  function show(title,message){
   if(!dialog){
    options.pause?.();dialog=document.createElement('dialog');dialog.className='myoffice-close-dialog';dialog.setAttribute('aria-labelledby','myoffice-close-title');
    dialog.innerHTML='<h2 id="myoffice-close-title"></h2><p class="close-message"></p><p role="status" aria-live="polite"></p><div class="close-actions"><button data-action="stay">Weiterarbeiten</button><button data-action="discard">Ohne Speichern schließen</button><button data-action="save">Speichern und schließen</button></div>';
    dialog.querySelector('[data-action=stay]').onclick=()=>{dialog.close();dialog.remove();dialog=null;options.resume?.();void cancelNative()};
    dialog.querySelector('[data-action=discard]').onclick=()=>void finish(true);
    dialog.querySelector('[data-action=save]').onclick=()=>void saveAndClose();
    dialog.addEventListener('cancel',event=>{event.preventDefault();dialog.querySelector('[data-action=stay]').click()});
    document.body.append(dialog);dialog.showModal();dialog.querySelector('[data-action=stay]').focus();
   }
   dialog.querySelector('h2').textContent=title;dialog.querySelector('.close-message').textContent=message;
  }
  async function saveAndClose(){
   if(saving)return;
   const current=dialog;current.querySelector('[data-action=save]').disabled=true;current.querySelector('[role=status]').textContent='Änderungen werden gespeichert …';
   let timeout;
   const task=Promise.resolve().then(()=>options.save());saving=task;
   try{
    const result=await Promise.race([task,new Promise((_,reject)=>{timeout=setTimeout(()=>reject(Error('Das Speichern dauert länger als erwartet. Sie können weiterarbeiten oder das Schließen ohne Speichern ausdrücklich bestätigen.')),deadline)})]);
    if(dialog!==current)return;
    if(result===false)throw Error(options.error?.()||'Die Änderungen konnten nicht vollständig gespeichert werden.');
    if(await options.dirty())throw Error('Es liegen weiterhin ungespeicherte Änderungen vor. Bitte erneut speichern oder weiterarbeiten.');
    await finish();
   }catch(error){if(dialog===current){show('Speichern nicht abgeschlossen',error.message||String(error));current.querySelector('[role=status]').textContent='Ihre geöffneten Eingaben bleiben erhalten.'}await cancelNative()}
   finally{clearTimeout(timeout);if(dialog===current)current.querySelector('[data-action=save]').disabled=false;saving=null;task.catch(()=>{})}
  }
  async function request(){
   if(dialog?.open){dialog.querySelector('[data-action=stay]').focus();return false}
   if(pending)return pending;
   pending=(async()=>{try{
    await options.prepare?.();
    if(await options.dirty()){show('Ungespeicherte Änderungen','Möchten Sie Ihre Änderungen vor dem Schließen speichern?');await cancelNative();return false}
    return await finish();
   }catch(error){show('Schließen nicht abgeschlossen',error.message||String(error));await cancelNative();return false}finally{pending=null}})();
   return pending;
  }
  return {request};
 }
 window.MyOfficeClose={create};
})();
