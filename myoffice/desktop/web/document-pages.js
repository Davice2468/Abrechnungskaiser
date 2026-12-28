/* One A4 pagination contract for live preview and the desktop PDF renderer. */
(()=>{
 function layout(paper){
  if(!paper||paper.dataset.paginated==='true'||!paper.isConnected)return;
  const loading=[...paper.querySelectorAll('img')].filter(img=>!img.complete);
  if(loading.length){for(const img of loading){img.addEventListener('load',()=>layout(paper),{once:true});img.addEventListener('error',()=>layout(paper),{once:true});}return;}
  const nodes=[...paper.children],footer=nodes.find(el=>el.matches('.preview-footer,.preview-footer-columns'));
  if(!nodes.length)return;
  const oldZoom=paper.style.zoom;paper.style.zoom='1';
  paper.dataset.paginated='true';paper.classList.add('document-paged-preview');paper.replaceChildren();
  let page,body;
  function next(){
   page=document.createElement('section');page.className='document-a4-page';
   body=document.createElement('div');body.className='document-a4-body';page.append(body);paper.append(page);
   if(footer){const copy=footer.cloneNode(true);copy.classList.add('document-a4-footer');page.append(copy);page.style.setProperty('--a4-footer-height',copy.offsetHeight+'px');}
  }
  const over=()=>body.scrollHeight>body.clientHeight+1;
  function block(node){
   body.append(node);
   if(over()&&body.children.length>1){node.remove();next();body.append(node);}
   if(over()&&node.matches('p')&&node.textContent.length>120)splitParagraph(node);
  }
  function splitParagraph(node){
   // Preserve inline markup while splitting exceptionally long free text.
   const walker=document.createTreeWalker(node,NodeFilter.SHOW_TEXT),leaves=[];let leaf;
   while((leaf=walker.nextNode()))leaves.push(leaf);
   const offsets=[];let size=0;for(const text of leaves){offsets.push([text,size]);size+=text.length;}
   let start=0;node.remove();
   const point=index=>{for(let i=offsets.length-1;i>=0;i--)if(index>=offsets[i][1])return [offsets[i][0],index-offsets[i][1]];return [leaves[0],0];};
   while(start<size){
    const fragment=end=>{const copy=node.cloneNode(false),range=document.createRange(),a=point(start),b=point(end);range.setStart(...a);range.setEnd(...b);copy.append(range.cloneContents());return copy;};
    let lo=start+1,hi=size,best=start;
    while(lo<=hi){const mid=Math.floor((lo+hi)/2),candidate=fragment(mid);body.append(candidate);const fits=!over();candidate.remove();if(fits){best=mid;lo=mid+1;}else hi=mid-1;}
    if(best===start){
     if(body.children.length){next();continue;}
     body.append(fragment(size));break;
    }
    if(best<size){const text=node.textContent;let word=best;while(word>start&& !/\s/.test(text[word-1]))word--;if(word>start)best=word;}
    body.append(fragment(best));start=best;if(start<size)next();
   }
  }
  function table(source){
   const rows=[...source.querySelectorAll(':scope > tbody > tr')];
   if(!rows.length){block(source);return;}
   // Measure the complete table once, so later pages don't size columns
   // according to the shorter subset of rows they happen to contain.
   body.append(source);
   const header=[...source.querySelectorAll(':scope > thead > tr:first-child > th')];
   const widths=header.map(cell=>cell.getBoundingClientRect().width);
   const total=widths.reduce((sum,width)=>sum+width,0);
   source.remove();
   const columns=!source.querySelector(':scope > colgroup')&&total>0&&widths.every(width=>width>0)
    ? document.createElement('colgroup') : null;
   if(columns){
    for(const width of widths){
     const col=document.createElement('col');
     col.style.width=(width/total*100)+'%';
     columns.append(col);
    }
   }
   let target,tb;
   function shell(){
    target=source.cloneNode(false);
    if(columns){
     target.style.tableLayout='fixed';
     target.append(columns.cloneNode(true));
    }
    for(const child of source.children){
     if(child.tagName!=='TBODY'&&child.tagName!=='TFOOT')target.append(child.cloneNode(true));
    }
    tb=document.createElement('tbody');
    target.append(tb);
    body.append(target);
   }
   shell();
   for(const row of rows){
    tb.append(row);
    if(over()&&(tb.children.length>1||body.children.length>1)){
     row.remove();
     if(!tb.children.length)target.remove();
     next();
     shell();
     tb.append(row);
    }
   }
  }
  next();
  for(const node of nodes){if(node===footer)continue;if(node.matches('table.preview-items'))table(node);else block(node);}
  paper.style.zoom=oldZoom;
 }
 window.MyOfficePages={layout,all:()=>document.querySelectorAll('.document-pdf-preview-paper:not([data-paginated])').forEach(layout)};
})();
