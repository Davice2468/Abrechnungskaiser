(()=>{
 if(window.MyOfficeDialog)return;
 let queue=Promise.resolve();
 function choose(options){
  const task=queue.then(()=>new Promise(resolve=>{
   const dialog=document.createElement('dialog');dialog.className='workflow-dialog';
   const title=document.createElement('h2');title.textContent=options.title||'Bitte auswählen';
   const message=document.createElement('p');message.textContent=options.message||'';
   const actions=document.createElement('div');actions.className='actions';
   const finish=value=>{dialog.close();dialog.remove();resolve(value);};
   for(const choice of options.choices||[]){const button=document.createElement('button');button.type='button';button.className='dui-button';button.dataset.variant=choice.variant||'default';button.textContent=choice.label;button.onclick=()=>finish(choice.value);actions.append(button);}
   dialog.append(title,message,actions);document.body.append(dialog);
   dialog.addEventListener('cancel',event=>{event.preventDefault();finish(null);});
   dialog.showModal();actions.querySelector('button')?.focus();
  }));
  queue=task.catch(()=>null);return task;
 }
 window.MyOfficeDialog={choose};
})();
