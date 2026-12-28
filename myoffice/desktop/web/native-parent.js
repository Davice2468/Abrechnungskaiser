/* Same-origin workspaces share the single native host. */
if(window.parent!==window){try{Object.defineProperty(window,'pywebview',{configurable:true,get:()=>window.top.pywebview});}catch{}}
