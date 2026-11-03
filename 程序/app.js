'use strict';
let schema, products=[], current=0, timer, revision=0, busy=false, drag=null;
const $=id=>document.getElementById(id);
const savedSignatures=new Map();
const selectedKeys=new Set();let deletingProducts=false;
function selectionKey(row){return row._savedId?'saved:'+row._savedId:'draft:'+row.SKU;}
function orderedSelection(items,visible,keys){
  const visibleSet=new Set(visible);const order=[...visible,...items.map((_,i)=>i).filter(i=>!visibleSet.has(i))];
  return order.filter(i=>keys.has(selectionKey(items[i]))).map(i=>items[i]);
}
function selectedProducts(){return orderedSelection(products,searchProducts(products,$('search').value).indices,selectedKeys);}
let draftTrash=[];
let workspaceStateRevision=0,workspaceReady=false,workspacePreferences={},workspaceDraftExtra={},applyWorkspacePreferences=()=>{};
let workspacePending='',workspaceAcknowledged='',workspaceWrite=null,workspaceWriteTimer,workspaceConflict=false,workspaceConflictArchived='',workspacePollTimer,workspaceRefreshTimer;
function editorValue(key,value){
  if(value==null||value==='')return '';
  if(nutrientLabels[key]){const n=Number(value),rounded=Math.floor(n*(key==='Calories'?1:10)+.500000001)/(key==='Calories'?1:10);return rounded===0?'0':rounded.toFixed(key==='Calories'?0:1);}
  if(key==='NetWeight')return String(value).replace(/\s*g$/i,'');
  if(key==='ShelfLife')return String(value).replace(/\s*months?$/i,'');
  return value;
}
const formatPanel=document.querySelector('.text-designer');formatPanel.hidden=true;
const compactView=matchMedia('(max-width:760px)'),compactLibrary=matchMedia('(max-width:1100px)');
let previewZoom=1,previewPan={x:0,y:0},previewPanning=false,panDrag=null,previewDesign='',panClick=null,navigationFrame;
let previewBaseSize={width:0,height:0};
let previewPages=[],previewPageIndex=0;
const previewStage=document.querySelector('.stage');
function paintPreviewView(){
 // Resize the SVG viewport itself so text and rules repaint at the current zoom.
 // Scaling a composited layer can stretch its cached pixels instead.
 const width=previewBaseSize.width*previewZoom,height=previewBaseSize.height*previewZoom;
 const label=$('label');label.style.width=width+'px';label.style.height=height+'px';
 label.style.left=`calc(50% + ${previewPan.x-width/2}px)`;
 label.style.top=`calc(50% + ${previewPan.y-height/2}px)`;
 $('preview-scale').textContent=`屏幕预览 ${Math.round(width/(dimensions().w*96/25.4)*100)}%`;
}
function resetPreviewView(){previewZoom=1;previewPan={x:0,y:0};fitPreview();}
function previewPageSources(result){const pages=Array.isArray(result.pages)?result.pages.filter(page=>typeof page==='string'&&page.trim()):[];return pages.length?pages:typeof result.svg==='string'&&result.svg.trim()?[result.svg]:[];}
function updatePageControls(){
 const count=previewPages.length,inactive=$('label').classList.contains('stale')||drag;$('preview-pages').hidden=true;$('preview-page-count').textContent=count?`第 ${previewPageIndex+1} / ${count} 页`:'';
 $('preview-previous').disabled=Boolean(inactive)||previewPageIndex<=0;$('preview-next').disabled=Boolean(inactive)||previewPageIndex>=count-1;
}
function updateTextFeedback(){const sizes=Array.from($('label').querySelectorAll('text[data-field]')).filter(n=>styleKey(n.dataset.field)===$('style-target').value).map(n=>Number(n.getAttribute('font-size')));$('text-feedback').textContent=sizes.length?'当前实际字号 '+Math.min(...sizes).toFixed(2)+(Math.max(...sizes)-Math.min(...sizes)>.05?'–'+Math.max(...sizes).toFixed(2):'')+' pt（含自动适配）':'';}
function displayPreviewPage(index){
 if(!previewPages.length){$('label').replaceChildren();updatePageControls();return;}
 previewPageIndex=Math.max(0,Math.min(index,previewPages.length-1));$('label').innerHTML=previewPages[previewPageIndex];updatePageControls();paintPreviewView();updateTextFeedback();
}
$('preview-previous').onclick=()=>{if(!drag&&!$('label').classList.contains('stale'))displayPreviewPage(previewPageIndex-1);};
$('preview-next').onclick=()=>{if(!drag&&!$('label').classList.contains('stale'))displayPreviewPage(previewPageIndex+1);};
function fitPreview(){
 const stage=previewStage;if(!stage.clientWidth||!stage.clientHeight)return;
 const css=getComputedStyle(stage),w=stage.clientWidth-parseFloat(css.paddingLeft)-parseFloat(css.paddingRight),h=stage.clientHeight-parseFloat(css.paddingTop)-parseFloat(css.paddingBottom);
 const dim=dimensions(),ratio=dim.w/dim.h,width=Math.max(1,Math.min(w,h*ratio));
 previewBaseSize={width,height:width/ratio};
 paintPreviewView();
}
function setView(view){document.body.dataset.view=view;$('view-edit').setAttribute('aria-pressed',String(view==='edit'));$('view-preview').setAttribute('aria-pressed',String(view==='preview'));requestAnimationFrame(fitPreview);}
$('view-edit').onclick=()=>setView('edit');$('view-preview').onclick=()=>setView('preview');
function syncWorkspace(){ $('library-panel').open=!compactLibrary.matches;requestAnimationFrame(fitPreview); }
compactLibrary.addEventListener('change',syncWorkspace);compactView.addEventListener('change',()=>requestAnimationFrame(fitPreview));syncWorkspace();
let previewFitFrame;
new ResizeObserver(()=>{cancelAnimationFrame(previewFitFrame);previewFitFrame=requestAnimationFrame(fitPreview);}).observe(previewStage);
window.addEventListener('resize',resetPreviewView);
$('preview-fit').onclick=()=>{resetPreviewView();previewPanning=false;previewStage.classList.remove('panning');$('preview-pan').setAttribute('aria-pressed','false');};
$('preview-pan').onclick=()=>{previewPanning=!previewPanning;previewStage.classList.toggle('panning',previewPanning);$('preview-pan').setAttribute('aria-pressed',String(previewPanning));};
previewStage.addEventListener('wheel',e=>{
 if(!$('label').querySelector('svg'))return;
 e.preventDefault();const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?previewStage.clientHeight:1),next=Math.max(.35,Math.min(8,previewZoom*Math.exp(-Math.max(-120,Math.min(120,delta))*.0025)));
 const rect=previewStage.getBoundingClientRect(),x=e.clientX-rect.left-rect.width/2,y=e.clientY-rect.top-rect.height/2,ratio=next/previewZoom;
 previewPan={x:x-(x-previewPan.x)*ratio,y:y-(y-previewPan.y)*ratio};previewZoom=next;paintPreviewView();
},{passive:false});
previewStage.addEventListener('pointerdown',e=>{
 if(!previewPanning||e.button!==0)return;
 e.preventDefault();e.stopPropagation();panClick=null;
 panDrag={id:e.pointerId,x:e.clientX,y:e.clientY,pan:{...previewPan},field:e.target.closest('text[data-field]')?.dataset.field,moved:false};
 previewStage.setPointerCapture(e.pointerId);
},true);
previewStage.addEventListener('pointermove',e=>{
 if(!panDrag||panDrag.id!==e.pointerId)return;
 e.preventDefault();e.stopPropagation();const dx=e.clientX-panDrag.x,dy=e.clientY-panDrag.y;
 if(!panDrag.moved&&Math.hypot(dx,dy)<4)return;
 panDrag.moved=true;previewPan={x:panDrag.pan.x+dx,y:panDrag.pan.y+dy};paintPreviewView();
},true);
for(const event of ['pointerup','pointercancel','lostpointercapture'])previewStage.addEventListener(event,e=>{
 if(!panDrag||panDrag.id!==e.pointerId)return;
 panClick=e.type==='pointerup'?{field:panDrag.field,moved:panDrag.moved}:null;
 panDrag=null;e.stopPropagation();
},true);
previewStage.addEventListener('click',e=>{
 if(!previewPanning)return;
 e.preventDefault();e.stopPropagation();const gesture=panClick;panClick=null;
 if(gesture&&!gesture.moved&&gesture.field)selectPreviewField(gesture.field);
},true);
for(const id of ['size-settings','prop-settings'])$(id).addEventListener('toggle',()=>{if($(id).open)$(id==='size-settings'?'prop-settings':'size-settings').open=false;requestAnimationFrame(fitPreview);});
function showFormat(open=true,{scroll=true}={}){
 formatPanel.hidden=!open;document.body.classList.toggle('format-open',open);$('format-toggle').setAttribute('aria-expanded',String(open));
 $('format-toggle-state').textContent=open?'收起':'展开';
 if(open){if(compactView.matches)setView('edit');formatPanel.scrollTop=0;if(scroll)document.querySelector('.editor-body').scrollTo({top:0,behavior:'auto'});}
}
$('format-toggle').onclick=()=>showFormat(formatPanel.hidden);$('format-close').onclick=()=>showFormat(false);
const labels={SKU:'SKU',ProductName:'英文品名',ChineseName:'中文品名',ChineseNameEnabled:'显示中文品名',NetWeight:'净含量',Ingredients:'配料 Ingredients',Manufacturer:'制造商',Address:'制造商地址',ProductionDateText:'生产日期文字',ShelfLife:'保质期',CountryOfOrigin:'原产国',Storage:'储存方式',ServingsPerContainer:'每包装份数',ServingSize:'每份大小',Prop65:'显示 Prop 65 图片',Prop65X_mm:'Prop65 左边距 X（mm）',Prop65Y_mm:'Prop65 上边距 Y（mm）',Prop65Width_mm:'Prop65 图片宽度（mm）',AllergenEnabled:'显示过敏源提醒',Contains:'Contains（直接含有）',MayContain:'May contain（可能含有）',AllergenCustomText:'自定义过敏源文字',DataNote:'数据来源 / 备注（不印在标签上）'};
const nutrientLabels={Calories:'热量（千卡）',TotalFat_g:'总脂肪（克）',SaturatedFat_g:'饱和脂肪（克）',TransFat_g:'反式脂肪（克）',Cholesterol_mg:'胆固醇（毫克）',Sodium_mg:'钠（毫克）',TotalCarbohydrate_g:'总碳水化合物（克）',DietaryFiber_g:'膳食纤维（克）',TotalSugars_g:'总糖（克）',Protein_g:'蛋白质（克）',VitaminD_mcg:'维生素D（微克）',Calcium_mg:'钙（毫克）',Iron_mg:'铁（毫克）',Potassium_mg:'钾（毫克）'};
const fieldLabels={...labels,...nutrientLabels,SKU:'产品编号',Ingredients:'配料',NetWeight:'净含量（g）',ShelfLife:'保质期（months）',Contains:'直接含有的过敏源',MayContain:'可能含有的过敏源',DataNote:'数据来源及备注（不印在标签上）'};
const chinaMap={ChinaEnergy_kJ_100g:'Calories',...Object.fromEntries(Object.keys(nutrientLabels).filter(k=>k!=='Calories').map(k=>['China'+k+'_100g',k]))};
Object.assign(fieldLabels,{ChinaNutritionEnabled:'中国营养自动换算',ChinaServingBasis:'换算依据',ChinaEnergy_kJ_100g:'能量（kJ / 每100g）'});
Object.assign(fieldLabels,{LabelMode:'标签类型',ComboColumns:'营养表每行列数',ComboPrintMode:'打印版式',ComponentName:'子食品英文名称',ComponentChineseName:'子食品中文名称'});
for(const [source,target] of Object.entries(chinaMap))if(target!=='Calories')fieldLabels[source]=nutrientLabels[target]+' / 每100g';
function fieldTitle(key){const name=key==='Prop65'&&readablePrint()?'显示 Prop 65 警示':key.endsWith('_DV')?nutrientLabels[key.slice(0,-3)].split('（')[0]+' %DV 手动覆盖':fieldLabels[key];return `${name} / ${key}`;}
const selectedComponents=new WeakMap();
function isCombo(row=products[current]){return row?.LabelMode==='combo';}
function componentRows(row=products[current]){try{const list=typeof row?.Components==='string'?JSON.parse(row.Components||'[]'):row?.Components;return Array.isArray(list)?list:[];}catch{return [];}}
function componentField(id,key){return `Components.${id}.${key}`;}
function splitField(name){const match=String(name).match(/^Components\.([^.]+)\.(.+)$/);return match?{id:match[1],key:match[2]}:{id:null,key:name};}
function currentComponent(row=products[current]){const list=componentRows(row),id=selectedComponents.get(row);return list.find(c=>c.id===id)||list[0];}
function fieldRecord(name,row=products[current]){const {id}=splitField(name);return id?componentRows(row).find(c=>c.id===id):row;}
function fieldInput(name){return Array.from(document.querySelectorAll('#form [name]')).find(input=>input.name===name);}
function updateComponent(row,id,updates){const list=componentRows(row),item=list.find(c=>c.id===id);if(!item)return;Object.assign(item,updates);row.Components=JSON.stringify(list);}
function writeField(name,value,row=products[current]){const {id,key}=splitField(name);if(id)updateComponent(row,id,{[key]:value});else row[key]=value;}
function refreshInputs(row=products[current]){for(const input of document.querySelectorAll('#form [name]')){const {key}=splitField(input.name);input.value=editorValue(key,fieldRecord(input.name,row)?.[key]);}}
function newComponent(source={},number=1){
 const keys=['NetWeight','ServingsPerContainer','ServingSize',...Object.keys(nutrientLabels),...Object.keys(chinaMap),'ChinaNutritionEnabled','ChinaServingBasis',...schema.fields.filter(k=>k.endsWith('_DV'))];
 const item=Object.fromEntries(keys.map(key=>[key,source[key]??'']));
 const styleKeys=new Set(['Ingredients','NutritionTitle','DailyValueHeader','NutritionFootnote','ServingsPerContainer','ServingSize',...Object.keys(nutrientLabels)]);let initialStyles={};
 try{const sourceStyles=typeof source.TextStyles==='string'?JSON.parse(source.TextStyles||'{}'):source.TextStyles||{};initialStyles=Object.fromEntries(Object.entries(sourceStyles).filter(([key])=>styleKeys.has(key)));}catch{}
 return {...item,id:crypto.randomUUID(),ComponentName:`Component ${number}`,ComponentChineseName:'',Ingredients:source.Ingredients||'',ServingsPerContainer:source.ServingsPerContainer||'1',ServingSize:source.ServingSize||source.NetWeight||'',ChinaNutritionEnabled:source.ChinaNutritionEnabled||'NO',ChinaServingBasis:source.ChinaServingBasis||'package',TextStyles:JSON.stringify(initialStyles)};
}
function switchLabelMode(next){
 const row=products[current];if((row.LabelMode||'single')===next)return;
 row[isCombo(row)?'ComboProp65Placement':'SingleProp65Placement']=JSON.stringify(placement());
 if(next==='combo'&&!componentRows(row).length){row.Components=JSON.stringify([newComponent(row,1),newComponent({},2)]);row.ComboColumns='auto';}
 row.LabelMode=next;
 let geometry;try{geometry=JSON.parse(row[next==='combo'?'ComboProp65Placement':'SingleProp65Placement']||'null');}catch{}
 if(!geometry)geometry=defaultPlacement();
 setPlacement(geometry);render();
}
function message(text,error=false){$('messages').textContent=text;$('messages').classList.toggle('error',error);}
async function request(path,data,raw=false,extraHeaders={},options={}){
  const send=()=>fetch(path,{method:'POST',headers:{'X-Local-Token':schema.token,'Content-Type':raw?'application/octet-stream':'application/json',...extraHeaders},body:raw?data:JSON.stringify(data),...options});
  let response=await send();
  if(response.status===403){
    const refreshed=await fetch('/api/schema');
    if(refreshed.ok){schema.token=(await refreshed.json()).token;response=await send();}
  }
  if(!response.ok){let detail;try{detail=await response.json();}catch{detail={error:'本地服务暂时无法处理请求'};}const error=Error(detail.error||'处理失败');Object.assign(error,detail,{status:response.status});throw error;}return response;
}
function searchProducts(items,query){
  const clean=value=>String(value??'').normalize('NFKC').trim().replace(/^"(.*)"$/,'$1').replace(/\s+/g,' ').toLowerCase();
  const headings=new Set(['sku','productname','chinesename','产品编号','英文品名','中文品名','品名','商品名称','产品名称']);
  const rows=String(query).split(/\r\n|\n|\r/).map(line=>line.split('\t').map(clean).filter(Boolean)).filter(cells=>cells.length&&!cells.every(cell=>headings.has(cell.split('/')[0].trim())));
  if(!rows.length)return {indices:items.map((_,i)=>i),matched:0,total:0,missing:[]};
  const indexed=items.map((p,i)=>({i,sku:clean(p.SKU),names:[clean(p.ProductName),clean(p.ChineseName)]}));
  const indices=[],seen=new Set(),missing=[];let matched=0;
  for(const cells of rows){
    let hits=indexed.filter(p=>p.sku&&cells.includes(p.sku));
    if(!hits.length)hits=indexed.filter(p=>p.names.some(name=>name&&cells.includes(name)));
    if(!hits.length)hits=indexed.filter(p=>cells.every(cell=>[p.sku,...p.names].some(value=>value.includes(cell))));
    if(hits.length){matched++;for(const p of hits)if(!seen.has(p.i)){seen.add(p.i);indices.push(p.i);}}
    else missing.push(cells.join(' / '));
  }
  return {indices,matched,total:rows.length,missing};
}
function productList(){
  const result=searchProducts(products,$('search').value);$('products').replaceChildren();
  const existing=new Set(products.map(selectionKey));for(const key of selectedKeys)if(!existing.has(key))selectedKeys.delete(key);
  $('search-clear').hidden=!$('search').value;
  $('search-results').textContent=result.total?`匹配 ${result.matched} / ${result.total} 行 · 显示 ${result.indices.length} 款（按粘贴顺序，重复产品只显示一次）`+(result.missing.length?'。未找到：'+result.missing.slice(0,6).join('；')+(result.missing.length>6?`；另有 ${result.missing.length-6} 行`:''):''):'';
  result.indices.forEach(i=>{const p=products[i];
    const row=document.createElement('div');row.className='product-row';
    const checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.checked=selectedKeys.has(selectionKey(p));checkbox.setAttribute('aria-label',`勾选 ${p.SKU} ${p.ChineseName||p.ProductName||'未命名'}`);
    checkbox.onchange=()=>{if(checkbox.checked)selectedKeys.add(selectionKey(p));else selectedKeys.delete(selectionKey(p));productList();saveDraft();};
    const button=document.createElement('button');button.className='product'+(i===current?' active':'');
    const sku=document.createElement('b');sku.textContent=p.SKU||'新产品';const name=document.createElement('span');name.textContent=p.ChineseName||p.ProductName||'未命名';const status=document.createElement('small');status.textContent=savedStatus(p);button.append(sku,name,status);button.onclick=()=>{current=i;if(compactView.matches)setView('edit');if(compactLibrary.matches)$('library-panel').open=false;render();};row.append(checkbox,button);$('products').append(row);
  });$('count').textContent=`${products.length} 款产品 · 当前 ${products.length?current+1:0}`;$('sku').textContent=products[current]?.SKU||'';
  const visibleSelected=result.indices.filter(i=>selectedKeys.has(selectionKey(products[i]))).length;
  $('select-visible').checked=result.indices.length>0&&visibleSelected===result.indices.length;
  $('select-visible').indeterminate=visibleSelected>0&&visibleSelected<result.indices.length;
  $('select-visible').disabled=!result.indices.length;
  $('clear-selected').disabled=!selectedKeys.size;
  $('selection-status').textContent=`已勾选 ${selectedKeys.size} 款`+(selectedKeys.size>visibleSelected?`，其中 ${selectedKeys.size-visibleSelected} 款不在当前结果`:'');
  $('export-selected').disabled=!selectedKeys.size||deletingProducts;
  $('delete-selected').disabled=!selectedKeys.size||deletingProducts;
  $('delete-product').disabled=!products.length||deletingProducts;
  $('save').textContent=selectedKeys.size?`导出勾选的 Excel（${selectedKeys.size}）`:'导出编辑后的 Excel';
  $('batch').textContent=selectedKeys.size?`导出勾选 PDF（${selectedKeys.size}）`:'批量 PDF';
}
function field(key,parent,componentId=null){
  const row=products[current],name=componentId?componentField(componentId,key):key,record=fieldRecord(name,row)||{};
  const label=document.createElement('label');label.className='field';const title=document.createElement('span');
  const nutrient=schema.nutrients.find(x=>x[0]===key);
  title.textContent=fieldTitle(key);
  let input;
  const sharedChoices=schema.editorChoices?.[key];
  if(sharedChoices){
    input=document.createElement('select');
    for(const [value,text] of sharedChoices){
      const option=document.createElement('option');option.value=value;
      option.textContent=schema.flags.includes(key)&&key!=='ChinaNutritionEnabled'&&value?value+' · '+text:text;
      input.append(option);
    }
  }
  else if(key==='LabelMode'||key==='ComboColumns'||key==='ComboPrintMode'){
    input=document.createElement('select');
    const options=key==='LabelMode'?[['single','单食品 · 一张营养表'],['combo','组合食品 · 多张营养表']]:key==='ComboPrintMode'?[['panels','原版 · 同页多张营养表'],['readable','清晰打印 · 同页独立营养表']]:[['auto','自动适配'],['1','每行 1 张'],['2','每行 2 张'],['3','每行 3 张'],['4','每行 4 张']];
    for(const [value,text] of options){const option=document.createElement('option');option.value=value;option.textContent=text;input.append(option);}
  }
  else if(key==='ChinaNutritionEnabled'||key==='ChinaServingBasis'){
    input=document.createElement('select');
    const options=key==='ChinaNutritionEnabled'?[['NO','关闭 · 直接填写英文营养数据'],['YES','开启 · 中国每100g自动换算']]:[['package','整包 · 按净含量换算'],['serving','每份 · 按每份大小的克数换算']];
    for(const [value,text] of options){const option=document.createElement('option');option.value=value;option.textContent=text;input.append(option);}
  }
  else if(schema.flags.includes(key)){input=document.createElement('select');
    for(const [v,text] of [['','自动 / 默认'],['YES','YES · 显示'],['NO','NO · 隐藏']]){const o=document.createElement('option');o.value=v;o.textContent=text;input.append(o);}}
  else if(['Ingredients','Address','Prop65Text','AllergenCustomText','DataNote'].includes(key)){input=document.createElement('textarea');}
  else{input=document.createElement('input');if(nutrient||chinaMap[key]||key.endsWith('_DV')||key.endsWith('_mm')){input.type='number';input.min=key==='Prop65Width_mm'?'2':'0';input.step=key.endsWith('_mm')?'0.1':'any';if(key.endsWith('_mm'))input.max=String(Math.max(dimensions().w,dimensions().h));}}
  input.name=name;input.value=nutrient?editorValue(key,record[key]):record[key]??'';input.setAttribute('aria-label',componentId?`当前子食品 · ${title.textContent}`:title.textContent);
  if(nutrient){input.placeholder='0（空白按0）';input.addEventListener('blur',()=>{input.value=editorValue(key,input.value||0);});}
  if(key==='ChinaNutritionEnabled'&&!input.value)input.value='NO';
  if(key==='ChinaServingBasis'&&!input.value)input.value='package';
  if(key==='LabelMode'&&!input.value)input.value='single';
  if(key==='ComboColumns'&&!input.value)input.value='auto';
  if(key==='ComboPrintMode'&&!input.value)input.value='panels';
  const unit=key==='NetWeight'?'g':key==='ShelfLife'?'months':'';
  if(unit){
    const numeric=String(input.value).trim().match(key==='NetWeight'?/^(\d+(?:\.\d+)?)\s*g?$/i:/^(\d+(?:\.\d+)?)\s*(?:months?)?$/i);
    if(numeric||input.value===''){input.type='number';input.min='0';input.step=key==='NetWeight'?'any':'1';input.value=numeric?numeric[1]:'';}
  }
  if(key==='ProductionDateText'&&!input.value)input.value='See package';
  input.addEventListener('input',()=>{
    if(key==='LabelMode'){switchLabelMode(input.value);return;}
    if(key==='ComboPrintMode'){writeField(name,input.value,row);render();fieldInput(name)?.focus({preventScroll:true});return;}
    const oldSelectionKey=selectionKey(products[current]);
    const previous=fieldRecord(name,row)?.[key];
    writeField(name,input.value&&unit&&input.type==='number'?input.value+(unit==='g'?'g':' months'):input.value,row);
    if(selectedKeys.delete(oldSelectionKey))selectedKeys.add(selectionKey(products[current]));
    if(chinaMap[key]){
      const prefix=k=>componentId?componentField(componentId,k):k;
      writeField(prefix('ChinaNutritionEnabled'),'YES',row);const toggle=fieldInput(prefix('ChinaNutritionEnabled'));if(toggle)toggle.value='YES';
      if(input.value===''&&previous!==''&&previous!=null){const target=chinaMap[key];writeField(prefix(target),'',row);writeField(prefix(target+'_DV'),'',row);const targetInput=fieldInput(prefix(target));if(targetInput)targetInput.value='';}
    }
    syncConversionLocks();
    if(componentId&&['ComponentName','ComponentChineseName'].includes(key)){syncComponentTabs();syncStyleTargets();}
    if(['SKU','ProductName','ChineseName'].includes(key))productList();if(key.startsWith('Prop65'))syncPlacementControls();schedulePreview();
  });
  label.append(title,input);parent.append(label);
}
function group(title,keys,open=false,grid=false,parent=$('form'),componentId=null){const d=document.createElement('details');d.className='field-group';d.open=open;const s=document.createElement('summary');s.textContent=title;d.append(s);const body=document.createElement('div');if(grid)body.className='grid';keys.forEach(k=>field(k,body,componentId));d.append(body);parent.append(d);return d;}
function allergenPicker(parent,key){
  const headline=document.createElement('p');headline.className='muted';headline.textContent=key==='Contains'?'快速勾选 Contains':'快速勾选 May contain';parent.append(headline);
  const grid=document.createElement('div');grid.className='allergen-grid';
  schema.allergens.forEach(a=>{const l=document.createElement('label');l.className='check';const c=document.createElement('input');c.type='checkbox';c.checked=String(products[current][key]||'').split(',').map(x=>x.trim()).includes(a);c.setAttribute('aria-label',key+' '+a);
    c.onchange=()=>{let parts=String(products[current][key]||'').split(',').map(x=>x.trim()).filter(Boolean);parts=parts.filter(x=>x!==a);if(c.checked)parts.push(a);products[current][key]=parts.join(', ');document.querySelector(`[name="${key}"]`).value=products[current][key];schedulePreview();};l.append(c,document.createTextNode(a));grid.append(l);});parent.append(grid);
}
function nutritionGroups(parent=$('form'),componentId=null){
 const record=componentId?componentRows().find(c=>c.id===componentId):products[current];
 const china=group('中国营养数据（每100g，自动换算）',['ChinaNutritionEnabled','ChinaServingBasis',...Object.keys(chinaMap)],record?.ChinaNutritionEnabled==='YES',true,parent,componentId);
 const help=document.createElement('p');help.className='muted';help.textContent=componentId?'按当前子食品的净含量或每份克数换算，不使用整款产品的总净含量。中国区填写每100g数值；kJ自动转为Calories，%DV自动重算。':'中国区填写每100g数值；未提供的项目使用英文区数值，英文营养区空白按0。填写即开启换算。整包模式将英文每份大小设为净含量、每包设为1份；每份模式使用英文每份大小的克数。NRV% 无需填写，英文 %DV 按美国参考值重算。';china.insertBefore(help,china.children[1]);
 const note=document.createElement('p');note.id='conversion-note';note.className='muted';china.append(note);
 group('每份与英文营养数据',['ServingsPerContainer','ServingSize',...schema.nutrients.map(n=>n[0])],true,true,parent,componentId);
 group('%DV 手动覆盖（可选）',schema.fields.filter(k=>k.endsWith('_DV')),false,true,parent,componentId);
}
function selectComponent(id,{renderFields=true,style=false}={}){
 const row=products[current];if(!componentRows(row).some(c=>c.id===id))return;
 selectedComponents.set(row,id);
 if(style)$('style-target').value=componentField(id,'ComponentName');
 if(renderFields)renderComponentEditor();
 syncComponentTabs();syncConversionLocks();syncTextControls();schedulePreview();
}
function syncComponentTabs(){
 const tablist=$('component-tabs');if(!tablist)return;const selected=currentComponent();
 const list=componentRows();for(const button of tablist.children){const component=list.find(c=>c.id===button.dataset.componentId);if(!component)continue;button.textContent=component.ComponentChineseName||component.ComponentName||'未命名子食品';button.setAttribute('aria-selected',String(component.id===selected?.id));button.tabIndex=component.id===selected?.id?0:-1;}
 $('component-count').textContent=`${list.length} 个子食品`;
}
function renderComponentEditor(){
 const holder=$('component-fields');if(!holder)return;holder.replaceChildren();const component=currentComponent();if(!component)return;
 group('子食品资料',['ComponentName','ComponentChineseName','NetWeight','Ingredients'],true,false,holder,component.id);
 nutritionGroups(holder,component.id);
 const list=componentRows(),index=list.findIndex(c=>c.id===component.id);
 $('component-add').disabled=list.length>=8;$('component-copy').disabled=list.length>=8;$('component-delete').disabled=list.length<=1;$('component-up').disabled=index===0;$('component-down').disabled=index===list.length-1;
}
function renderComponents(){
 const section=document.createElement('section');section.className='combo-editor';section.setAttribute('aria-label','子食品与营养表');
 const head=document.createElement('div');head.className='combo-heading';const title=document.createElement('strong');title.textContent='子食品与营养表';const count=document.createElement('span');count.id='component-count';head.append(title,count);
 const help=document.createElement('p');help.className='muted';help.textContent='每个子食品分别填写配料、净含量及营养数据；全部营养表排在同一张标签上。';
 const tabs=document.createElement('div');tabs.id='component-tabs';tabs.className='component-tabs';tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label','选择子食品');
 for(const component of componentRows()){const button=document.createElement('button');button.type='button';button.dataset.componentId=component.id;button.setAttribute('role','tab');button.setAttribute('aria-controls','component-fields');button.onclick=()=>selectComponent(component.id,{style:true});button.onkeydown=e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const list=componentRows(),at=list.findIndex(c=>c.id===component.id),next=e.key==='Home'?0:e.key==='End'?list.length-1:(at+(e.key==='ArrowRight'?1:-1)+list.length)%list.length;selectComponent(list[next].id,{style:true});$('component-tabs').children[next].focus();};tabs.append(button);}
 const actions=document.createElement('div');actions.className='component-actions';
 const action=(id,text,run)=>{const button=document.createElement('button');button.id=id;button.type='button';button.textContent=text;button.onclick=run;actions.append(button);};
 function change(run){const row=products[current],list=componentRows(row);run(list,row);row.Components=JSON.stringify(list);render();}
 action('component-add','+ 新增子食品',()=>change((list,row)=>{if(list.length>=8)return;const item=newComponent({},list.length+1);list.push(item);selectedComponents.set(row,item.id);}));
 action('component-copy','复制当前',()=>change((list,row)=>{if(list.length>=8)return;const item=structuredClone(currentComponent(row));item.id=crypto.randomUUID();function copyName(key,suffix){const base=item[key]||'Component',used=new Set(list.map(c=>c[key]));let name=base+suffix,number=2;while(used.has(name))name=base+suffix+' '+number++;return name;}item.ComponentName=copyName('ComponentName',' Copy');if(item.ComponentChineseName)item.ComponentChineseName=copyName('ComponentChineseName','（副本）');list.push(item);selectedComponents.set(row,item.id);}));
 action('component-up','前移',()=>change(list=>{const at=list.findIndex(c=>c.id===currentComponent()?.id);if(at>0)[list[at-1],list[at]]=[list[at],list[at-1]];}));
 action('component-down','后移',()=>change(list=>{const at=list.findIndex(c=>c.id===currentComponent()?.id);if(at<list.length-1)[list[at+1],list[at]]=[list[at],list[at+1]];}));
 action('component-delete','删除当前子食品',()=>change((list,row)=>{if(list.length<=1)return;const at=list.findIndex(c=>c.id===currentComponent(row)?.id);list.splice(at,1);selectedComponents.set(row,list[Math.min(at,list.length-1)].id);}));
 const fields=document.createElement('div');fields.id='component-fields';fields.setAttribute('role','tabpanel');section.append(head,help,tabs,actions,fields);$('form').append(section);syncComponentTabs();renderComponentEditor();
}
function render(){
  for(const id of ['save-product','delete-product','save','batch'])$(id).disabled=!products.length;
  if(!products.length){clearTimeout(timer);revision++;productList();$('form').textContent='产品列表为空，可新增产品、导入 Excel 或从回收站恢复。';previewPages=[];previewPageIndex=0;updatePageControls();$('label').replaceChildren();$('pdf').disabled=true;$('print').disabled=true;showFormat(false);saveDraft();return;}
  syncDesign();productList();$('form').replaceChildren();
  group('01 产品信息',['SKU','ProductName','ChineseName','ChineseNameEnabled','NetWeight','LabelMode',...(isCombo()?['ComboPrintMode',...(readablePrint()?[]:['ComboColumns'])]:['Ingredients'])],true);
  if(isCombo())renderComponents();
  group('02 制造与储存',['Manufacturer','Address','ProductionDateText','ShelfLife','CountryOfOrigin','Storage'],true);
  const allergy=group('03 过敏源（可选）',['AllergenEnabled','Contains','MayContain','AllergenCustomText']);
  allergenPicker(allergy,'Contains');allergenPicker(allergy,'MayContain');
  if(!isCombo())nutritionGroups();
  group(readablePrint()?'06 Prop 65 警示与数据备注':'06 Prop 65 图片与数据备注',['Prop65','Prop65X_mm','Prop65Y_mm','Prop65Width_mm','DataNote']);syncPlacementControls();syncConversionLocks();schedulePreview();
}
function syncConversionLocks(){
  const component=isCombo()?currentComponent():null,p=component||products[current];if(!p)return;const enabled=p.ChinaNutritionEnabled==='YES',prefix=key=>component?componentField(component.id,key):key;
  for(const [source,target] of Object.entries(chinaMap)){
    const supplied=p[source]!==''&&p[source]!=null;
    for(const key of [target,target+'_DV']){const input=fieldInput(prefix(key));if(input)input.readOnly=enabled&&supplied;}
  }
  for(const key of ['ServingSize','ServingsPerContainer']){const input=fieldInput(prefix(key));if(input)input.readOnly=enabled&&(p.ChinaServingBasis||'package')==='package';}
  if(!enabled&&$('conversion-note'))$('conversion-note').textContent='自动换算已关闭，可以直接编辑英文数据。中国原始数值仍会随产品保存。';
}
function schedulePreview(){if(!$('save-notice').classList.contains('error'))$('save-notice').hidden=true;saveDraft();productList();clearTimeout(timer);revision++;$('label').classList.add('stale');updatePageControls();$('pdf').disabled=true;$('print').disabled=true;const v=revision;timer=setTimeout(()=>preview(v),180);}
async function preview(v){
  try{
    const row=products[current],targets=isCombo(row)?componentRows(row):[row];
    for(const record of targets.filter(item=>item.ChinaNutritionEnabled==='YES')){
      let conversion;try{conversion=await(await request('/api/convert-nutrition',record)).json();}catch(e){throw Error((isCombo(row)?(record.ComponentChineseName||record.ComponentName)+': ':'')+e.message);}if(v!==revision)return;
      if(isCombo(row))updateComponent(row,record.id,conversion.updates);else Object.assign(row,conversion.updates);
      for(const [key,value] of Object.entries(conversion.updates)){const input=fieldInput(isCombo(row)?componentField(record.id,key):key);if(input)input.value=editorValue(key,value);}
      if(!isCombo(row)||currentComponent(row)?.id===record.id)$('conversion-note').textContent=`按 ${conversion.grams}g ${conversion.basis==='package'?'整包':'每份'}换算，系数 ${conversion.grams/100}。Calories = kJ ÷ 4.184 × 系数；Calories四舍五入为整数，其余营养含量保留1位小数，0不带小数。已换算 ${conversion.converted.length} 项。`+(conversion.missing.length?' 以下项目使用英文区数值，空白按0：'+conversion.missing.map(k=>nutrientLabels[k]).join('、')+'。':'')+' 关闭自动换算后可以手动调整。';
    }
    if(targets.some(item=>item.ChinaNutritionEnabled==='YES')){saveDraft();productList();syncConversionLocks();}
    const result=await (await request('/api/preview',products[current])).json();if(v!==revision)return;
    previewPages=previewPageSources(result);$('label').classList.remove('stale');displayPreviewPage(previewPageIndex);message((result.warnings||[]).join('\n')||'标签排版完成');$('pdf').disabled=!previewPages.length;$('print').disabled=!previewPages.length;
  }catch(e){if(v!==revision)return;if((isCombo()?currentComponent():products[current])?.ChinaNutritionEnabled==='YES'&&$('conversion-note'))$('conversion-note').textContent='请检查换算依据和数值；'+e.message;previewPages=[];previewPageIndex=0;updatePageControls();$('label').replaceChildren();message(e.message,true);}
}
function dimensions(){const p=products[current];return{w:Number(p?.LabelWidth_mm)||100,h:Number(p?.LabelHeight_mm)||100};}
function styleKey(name){const {id,key}=splitField(name),style=key==='NetWeight'?(id?'ComponentName':'ProductName'):key.endsWith('_DV')?key.slice(0,-3):key;return id?componentField(id,style):style;}
function styles(name=$('style-target').value){try{const value=fieldRecord(name)?.TextStyles||'{}';return typeof value==='string'?JSON.parse(value):value;}catch{return {};}}
function readablePrint(row=products[current]){return isCombo(row)&&row.ComboPrintMode==='readable';}
function saveStyles(map,name=$('style-target').value){
 const {id}=splitField(name),row=products[current];
 if(id)updateComponent(row,id,{TextStyles:JSON.stringify(map)});else row.TextStyles=JSON.stringify(map);
}
function workspacePatch(){
 const componentSelection={...workspaceDraftExtra.componentSelection};
 for(const row of products){const id=selectedComponents.get(row);if(id)componentSelection[row._savedId||row.SKU]=id;}
 return {draft:{...workspaceDraftExtra,products,current:products.length?Math.max(0,Math.min(current,products.length-1)):0,selectionKeys:Array.from(selectedKeys),componentSelection},trash:draftTrash,preferences:workspacePreferences};
}
function setWorkspaceDraftStatus(text,error=false){
 const status=$('workspace-draft');if(!status)return;
 status.textContent=text;status.classList.toggle('error',error);status.dataset.state=error?'error':workspacePending!==workspaceAcknowledged?'pending':'saved';
 status.title=workspaceConflict?'当前窗口的草稿已单独保存在桌面文件夹；请刷新后核对其他窗口的新资料。':error?'页面中的修改仍保留着。点击此处重试；保存完成前请保持页面打开。':'编辑草稿、回收站和界面设置保存在桌面软件文件夹；产品正式保存仍请点击“保存产品”。';
 status.tabIndex=error&&!workspaceConflict?0:-1;
 if(error&&!workspaceConflict)status.setAttribute('role','button');else status.setAttribute('role','status');
}
function saveDraft(){
 if(!workspaceReady)return;
 const next=JSON.stringify(workspacePatch());
 if(next===workspacePending)return;
 workspacePending=next;clearTimeout(workspaceWriteTimer);
 if(next===workspaceAcknowledged&&!workspaceConflict){setWorkspaceDraftStatus('工作草稿已存入文件夹');return;}
 setWorkspaceDraftStatus(workspaceConflict?'冲突草稿正在留档…':'工作草稿待保存…');
 workspaceWriteTimer=setTimeout(()=>flushWorkspace(),500);
}
async function flushWorkspace({keepalive=false}={}){
 clearTimeout(workspaceWriteTimer);
 if(!workspaceReady)return false;
 if(workspaceWrite)return workspaceWrite;
 if(!workspaceConflict&&workspacePending===workspaceAcknowledged)return true;
 if(workspaceConflict&&workspacePending===workspaceConflictArchived)return false;
 workspaceWrite=(async()=>{
  while(workspaceConflict?workspacePending!==workspaceConflictArchived:workspacePending!==workspaceAcknowledged){
   const submitted=workspacePending,body={patch:JSON.parse(submitted),revision:workspaceStateRevision};
   const canKeepalive=keepalive&&new TextEncoder().encode(JSON.stringify(body)).byteLength<60000;
   setWorkspaceDraftStatus(workspaceConflict?'冲突草稿正在留档…':'工作草稿保存中…');
   try{
    const state=await(await request('/api/workspace/state',body,false,{},canKeepalive?{keepalive:true}:{})).json();
    workspaceStateRevision=state.revision;workspaceAcknowledged=submitted;queueWorkspaceRefresh();
   }catch(error){
    if(error.status===409&&error.conflict&&error.savedConflictTo){
     workspaceConflict=true;workspaceConflictArchived=submitted;
     setWorkspaceDraftStatus('版本冲突：草稿已留档，请刷新核对',true);
     message('其他窗口已更新工作资料。当前窗口的修改已单独留档：'+error.savedConflictTo+'。请刷新后核对，避免覆盖新资料。',true);
     queueWorkspaceRefresh();continue;
    }
    setWorkspaceDraftStatus('工作草稿保存失败，点击重试',true);
    message('工作草稿尚未保存：'+error.message+'。请保持页面打开，顶部可点击重试。',true);return false;
   }
  }
  if(workspaceConflict){setWorkspaceDraftStatus('版本冲突：草稿已留档，请刷新核对',true);return false;}
  setWorkspaceDraftStatus('工作草稿已存入文件夹');return true;
 })();
 try{return await workspaceWrite;}finally{workspaceWrite=null;}
}
function formatDiskBytes(value){
 let bytes=Math.max(0,Number(value)||0);const units=['B','KB','MB','GB','TB'];let unit=0;
 while(bytes>=1024&&unit<units.length-1){bytes/=1024;unit++;}
 return (unit?bytes.toFixed(bytes<10?2:1):String(Math.ceil(bytes)))+' '+units[unit];
}
function backupStatus(backup){
 const status=$('workspace-backup');if(!status)return;
 const failed=backup.healthy===false||Boolean(backup.error);status.classList.toggle('error',failed);
 if(failed){status.textContent='自动备份异常';status.title=backup.error||'无法完成自动备份，请检查文件夹权限和硬盘空间';return;}
 const date=backup.latestAt?new Date(backup.latestAt):null;
 const label=date&&!Number.isNaN(date.getTime())?new Intl.DateTimeFormat('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false,timeZone:'Asia/Shanghai'}).format(date):'';
 status.textContent=backup.enabled===false?'自动备份未启用':label?'自动备份 · '+label:'自动备份准备中';
 status.title='自动备份保留最近 '+(backup.retentionDays||30)+' 天；手动备份单独保留。位置：桌面软件文件夹 / 备份'+(backup.count!=null?'；现有 '+backup.count+' 份':'');
}
async function refreshWorkspace(){
 if(!schema||document.hidden)return;
 try{
  const response=await fetch('/api/workspace');if(!response.ok)throw Error('无法读取占用空间和备份状态');
  const info=await response.json(),usage=info.usage||{};
  if($('workspace-usage')){$('workspace-usage').textContent='占用空间 · '+formatDiskBytes(usage.diskBytes??usage.bytes);$('workspace-usage').title=info.workspaceRoot||'桌面 / KCG食品英文标签生成器';}
  backupStatus(info.backup||{});
 }catch(error){if($('workspace-usage')){$('workspace-usage').textContent='占用空间暂不可用';$('workspace-usage').title=error.message;}if($('workspace-backup')){$('workspace-backup').textContent='备份状态暂不可用';$('workspace-backup').classList.add('error');}}
}
function queueWorkspaceRefresh(){clearTimeout(workspaceRefreshTimer);workspaceRefreshTimer=setTimeout(refreshWorkspace,800);}
async function initializeWorkspaceState(){
 const response=await fetch('/api/workspace/state');if(!response.ok)throw Error('无法读取桌面工作草稿和界面设置');let state=await response.json();
 const legacy={},legacyRaw=new Map(),keys=[['food-label-draft-v2','draft'],['food-label-trash-v1','trash'],['food-label-workspace-widths-v1','preferences']];
 for(const [key,kind] of keys){
  let raw;try{raw=localStorage.getItem(key);}catch{continue;}
  if(raw==null)continue;legacyRaw.set(key,raw);let parsed;try{parsed=JSON.parse(raw);}catch{parsed=raw;}
  legacy[kind]=kind==='preferences'?{workspaceWidths:parsed}:parsed;
 }
 if(legacyRaw.size){
  const migrated=await(await request('/api/workspace/migrate',{legacy})).json();
  if(!migrated.state||!migrated.legacyArchive)throw Error('旧浏览器资料的留档尚未确认，已停止迁移以保护资料');state=migrated.state;
  for(const [key,raw] of legacyRaw){try{if(localStorage.getItem(key)===raw)localStorage.removeItem(key);}catch{}}
  if(migrated.warning){const notice=document.createElement('p');notice.id='workspace-migration-notice';notice.className='muted workspace-migration-notice';notice.setAttribute('role','status');notice.textContent=migrated.warning+'；旧资料留档：'+migrated.legacyArchive;document.querySelector('header').after(notice);}
 }
 workspaceStateRevision=state.revision||0;workspacePreferences=state.preferences&&typeof state.preferences==='object'?state.preferences:{};
 draftTrash=Array.isArray(state.trash)?state.trash:[];workspaceDraftExtra=state.draft&&typeof state.draft==='object'?state.draft:{};
 workspaceAcknowledged=JSON.stringify({draft:state.draft??null,trash:draftTrash,preferences:workspacePreferences});applyWorkspacePreferences(workspacePreferences);return state;
}
function setupWorkspaceControls(){
 const status=$('workspace-draft');
 if(status){status.onclick=()=>{if(!workspaceConflict&&workspacePending!==workspaceAcknowledged)flushWorkspace();};status.onkeydown=event=>{if(['Enter',' '].includes(event.key)&&!workspaceConflict&&workspacePending!==workspaceAcknowledged){event.preventDefault();flushWorkspace();}};}
 if($('backup-now'))$('backup-now').onclick=async()=>{
  const button=$('backup-now');button.disabled=true;button.textContent='正在备份…';
  try{if(!await flushWorkspace())throw Error('请先处理顶部工作草稿的保存提示，再备份最新修改');const result=await(await request('/api/workspace/backup',{})).json();backupStatus(result.backup||{});if(result.backup?.healthy===false||result.backup?.error)throw Error(result.backup.error||'备份未完成');message('备份已保存到桌面软件文件夹 / 备份');await refreshWorkspace();}
  catch(error){message('备份失败：'+error.message,true);}finally{button.disabled=false;button.textContent='立即备份';}
 };
 if($('open-workspace'))$('open-workspace').onclick=async()=>{try{const result=await(await request('/api/workspace/open',{})).json();message(result.message||'已打开桌面软件文件夹');}catch(error){message(error.message,true);}};
 if($('restore-backup'))$('restore-backup').onclick=openBackupRecovery;
 clearInterval(workspacePollTimer);workspacePollTimer=setInterval(()=>{if(!document.hidden)refreshWorkspace();},15000);refreshWorkspace();
}
async function openBackupRecovery(){
 if(!await flushWorkspace()){message('请先处理工作草稿保存提示，再恢复备份。',true);return;}
 const dialog=document.createElement('dialog');dialog.className='backup-dialog';
 const title=document.createElement('h2');title.textContent='恢复备份';
 const help=document.createElement('p');help.textContent='自动备份保留最近 30 天，手动备份单独保留。选择备份时间，再选择要恢复的产品。恢复会生成新的历史版本，并先备份当前资料。';
 const label=document.createElement('label');label.textContent='备份时间';
 const select=document.createElement('select');select.setAttribute('aria-label','选择备份时间');
 const feedback=document.createElement('p');feedback.className='backup-feedback';feedback.setAttribute('role','status');
 const list=document.createElement('div');list.className='backup-products';
 const confirmation=document.createElement('div');confirmation.className='backup-confirm';confirmation.hidden=true;
 const drafts=document.createElement('button');drafts.textContent='恢复编辑草稿与设置';drafts.disabled=true;
 const close=document.createElement('button');close.textContent='关闭';close.onclick=()=>dialog.close();
 const actions=document.createElement('div');actions.className='actions';actions.append(drafts,close);
 dialog.append(title,help,label,select,feedback,list,confirmation,actions);
 dialog.addEventListener('close',()=>dialog.remove());document.body.append(dialog);dialog.showModal();
 let detail,loading=0,operation=false;
 const show=(text,error=false)=>{feedback.textContent=text;feedback.classList.toggle('error',error);};
 function confirm(messageText,run){
  confirmation.replaceChildren();confirmation.hidden=false;
  const explanation=document.createElement('p');explanation.textContent=messageText;
  const accept=document.createElement('button');accept.className='primary';accept.textContent='确认恢复';
  const cancel=document.createElement('button');cancel.textContent='取消';cancel.onclick=()=>{confirmation.hidden=true;};
  accept.onclick=async()=>{
   if(operation)return;operation=true;accept.disabled=true;cancel.disabled=true;close.disabled=true;select.disabled=true;drafts.disabled=true;show('正在备份当前资料并恢复…');
   try{await run();confirmation.hidden=true;}
   catch(error){show(error.message,true);}
   finally{operation=false;accept.disabled=false;cancel.disabled=false;close.disabled=false;select.disabled=false;drafts.disabled=!detail?.workspaceState;}
  };
  confirmation.append(explanation,accept,cancel);accept.focus();
 }
 function adoptWorkspace(state){
  workspaceStateRevision=state.revision;workspacePreferences=state.preferences||{};draftTrash=state.trash||[];workspaceDraftExtra=state.draft||{};
  const incoming=state.draft?.products||[],merged=new Map(products.map(row=>[row._savedId?'id:'+row._savedId:'sku:'+row.SKU,row]));
  for(const row of incoming)merged.set(row._savedId?'id:'+row._savedId:'sku:'+row.SKU,row);
  products=Array.from(merged.values());const selected=incoming[state.draft?.current||0];current=Math.max(0,products.findIndex(row=>row.SKU===selected?.SKU));
  selectedKeys.clear();for(const key of state.draft?.selectionKeys||[])selectedKeys.add(key);
  for(const row of products){const id=state.draft?.componentSelection?.[row._savedId||row.SKU];if(id)selectedComponents.set(row,id);}
  applyWorkspacePreferences(workspacePreferences);
  workspaceAcknowledged=JSON.stringify({draft:state.draft??null,trash:draftTrash,preferences:workspacePreferences});workspacePending=workspaceAcknowledged;
  render();saveDraft();
 }
 async function load(){
  const serial=++loading;confirmation.hidden=true;list.replaceChildren();drafts.disabled=true;show('正在读取备份…');
  try{
   const response=await fetch('/api/workspace/backup-detail?id='+encodeURIComponent(select.value));const result=await response.json();if(!response.ok)throw Error(result.error||'无法读取备份');if(serial!==loading)return;detail=result;
   for(const row of detail.products){
    const card=document.createElement('div');card.className='backup-product';
    const name=document.createElement('div'),strong=document.createElement('strong'),sku=document.createElement('small');strong.textContent=row.ChineseName||row.ProductName||'未命名产品';sku.textContent=(row.SKU||'')+' · 历史版本 '+row._savedRevision;name.append(strong,sku);
    const restore=document.createElement('button');restore.textContent='恢复此产品';restore.setAttribute('aria-label','恢复 '+(row.ChineseName||row.ProductName||row.SKU)+' '+row.SKU);
    restore.onclick=()=>{if(operation)return;confirm('将「'+strong.textContent+'」恢复到所选备份中的资料。同一产品当前资料将更新，其他产品保留。',async()=>{
      if(!await flushWorkspace())throw Error('当前工作草稿尚未保存，请重试');
      const result=await(await request('/api/workspace/restore-product',{id:detail.id,productId:row._savedId,revision:row._currentRevision??null})).json();
      const saved=result.product,index=products.findIndex(item=>item._savedId===saved._savedId||(!item._savedId&&item.SKU===saved.SKU));
      if(index>=0){products[index]=saved;current=index;}else{products.push(saved);current=products.length-1;}
      savedSignatures.set(saved._savedId,signature(saved));row._currentRevision=saved._savedRevision;saveDraft();render();await flushWorkspace();backupStatus(result.backup);queueWorkspaceRefresh();show(result.message);if(result.backup?.healthy===false)show('产品已恢复，但后续备份失败：'+result.backup.error,true);
    });};
    card.append(name,restore);list.append(card);
   }
   drafts.disabled=!detail.workspaceState;show(detail.products.length?'备份包含 '+detail.products.length+' 款保存产品。':'此备份没有保存产品。');
  }catch(error){if(serial===loading){detail=null;show(error.message,true);}}
 }
 drafts.onclick=()=>{if(operation||!detail?.workspaceState)return;confirm('恢复所选时间的编辑草稿与设置。相同产品的现有草稿以备份为准，新增加的草稿保留；正式保存的产品资料库保留。',async()=>{
   if(!await flushWorkspace())throw Error('当前工作草稿尚未保存，请重试');
   const result=await(await request('/api/workspace/restore-draft',{id:detail.id,revision:workspaceStateRevision})).json();
   adoptWorkspace(result.state);await flushWorkspace();backupStatus(result.backup);queueWorkspaceRefresh();show(result.message);if(result.backup?.healthy===false)show('草稿已恢复，但后续备份失败：'+result.backup.error,true);
 });};
 select.onchange=load;
 try{
  const response=await fetch('/api/workspace/backups');const result=await response.json();if(!response.ok)throw Error(result.error||'无法读取备份列表');
  for(const entry of result.backups){const option=document.createElement('option');option.value=entry.id;option.textContent=new Intl.DateTimeFormat('zh-CN',{dateStyle:'short',timeStyle:'medium',timeZone:'Asia/Shanghai',hour12:false}).format(new Date(entry.createdAt))+' · '+(entry.reason==='manual'?'手动备份':'自动备份')+' · '+entry.productCount+' 款产品';select.append(option);}
  if(select.options.length)await load();else{select.disabled=true;show('目前没有可恢复的备份。');}
 }catch(error){show(error.message,true);select.disabled=true;}
}
async function openArchivedExport(path){const result=await(await request('/api/workspace/open-export',{path})).json();return result.message||'已打开文件';}
document.addEventListener('visibilitychange',()=>{if(document.hidden){if(workspaceReady)flushWorkspace({keepalive:true});}else{refreshWorkspace();if(workspacePending!==workspaceAcknowledged&&!workspaceConflict)flushWorkspace();}});
window.addEventListener('beforeunload',event=>{
 if(!workspaceReady)return;const unresolved=workspaceConflict?workspacePending!==workspaceConflictArchived:workspacePending!==workspaceAcknowledged;
 if(unresolved||workspaceWrite){flushWorkspace({keepalive:true});event.preventDefault();event.returnValue='';}
});
function syncTextControls(){
 const item=styles()[splitField($('style-target').value).key]||{},readable=readablePrint();$('text-font').value=item.font||'';$('text-font-default').textContent=readable?'自动默认 · 英文窄体':'自动 / 默认';$('text-size').min=readable?'6':'1';$('text-size').value=item.size==null?'':readable?Math.max(6,item.size):item.size;$('text-bold').value=item.bold===undefined?'':item.bold?'yes':'no';$('text-mode').value=item.mode||'multi';
 $('text-format-note').textContent=readable?'每个子食品保留独立营养表，英文默认窄体，文字至少6pt，各表文字格式分别设置。选择单行时文字保持一行。':'点击预览中的文字即可编辑。空间不足时自动缩小，标题净含量与品名共用格式。';$('text-feedback').textContent=readable?'未设置字号时沿用单页清晰打印模板；字号下限6pt。':'未设置字号时沿用模板；字号过大时自动缩小。';
}
function syncStyleTargets(){
 const select=$('style-target'),previous=select.value;select.replaceChildren();
 const common=['ProductName','ChineseName','Contains','MayContain','AllergenCustomText','Manufacturer','Address','ProductionDateText','ShelfLife','CountryOfOrigin','Storage'];
 const nutrition=['NutritionTitle','ServingsPerContainer','ServingSize','Calories','DailyValueHeader',...schema.nutrients.map(n=>n[0]).filter(k=>k!=='Calories'),'NutritionFootnote'];
 const extra={ProductName:'英文品名与净含量',ComponentName:'子食品名称与净含量',ComponentChineseName:'子食品中文名称',NutritionTitle:'Nutrition Facts 标题',DailyValueHeader:'% Daily Value 标题',NutritionFootnote:'营养栏脚注'};
 function addKeys(parent,keys,prefix=''){for(const key of keys){const option=document.createElement('option');option.value=prefix+key;option.textContent=extra[key]||fieldLabels[key]||schema.nutrients.find(n=>n[0]===key)?.[1]||key;parent.append(option);}}
 addKeys(select,isCombo()?common:[...common.slice(0,2),'Ingredients',...common.slice(2),...nutrition]);
 if(isCombo())for(const component of componentRows()){const group=document.createElement('optgroup');group.label=component.ComponentChineseName||component.ComponentName||'未命名子食品';addKeys(group,['ComponentName','ComponentChineseName','Ingredients',...nutrition],`Components.${component.id}.`);select.append(group);}
 if(Array.from(select.options).some(o=>o.value===previous))select.value=previous;
 else if(isCombo()&&currentComponent())select.value=componentField(currentComponent().id,'ComponentName');
}
function syncDesign(){
 const dim=dimensions();$('label-width').value=dim.w;$('label-height').value=dim.h;$('label-preset').value=dim.w===dim.h&&[80,100].includes(dim.w)?String(dim.w):'custom';$('label-dimensions').textContent=`${dim.w} × ${dim.h} mm`;$('label').style.aspectRatio=`${dim.w} / ${dim.h}`;
 const design=products[current]?.SKU+'|'+dim.w+'|'+dim.h+'|'+(products[current]?.LabelMode||'single')+'|'+(products[current]?.ComboPrintMode||'panels');if(design!==previewDesign){previewDesign=design;previewZoom=1;previewPan={x:0,y:0};previewPages=[];previewPageIndex=0;updatePageControls();}
 requestAnimationFrame(fitPreview);
 syncStyleTargets();syncTextControls();for(const [key,max] of Object.entries({Prop65X_mm:dim.w,Prop65Y_mm:dim.h,Prop65Width_mm:Math.min(dim.w,dim.h/schema.prop65Aspect)})){const input=document.querySelector(`[name="${key}"]`);if(input)input.max=String(max);}
}
$('style-target').onchange=()=>selectPreviewField($('style-target').value);
for(const id of ['text-font','text-size','text-bold','text-mode'])$(id).addEventListener('input',()=>{
 const value=$('text-size').value,minimum=readablePrint()?6:1;if(value!==''&&(!Number.isFinite(Number(value))||Number(value)<minimum||Number(value)>72)){message('字号请输入 '+minimum+'–72 pt',true);return;}
 const map=styles(),item={mode:$('text-mode').value};if($('text-font').value)item.font=$('text-font').value;if(value!=='')item.size=Number(value);if($('text-bold').value!=='')item.bold=$('text-bold').value==='yes';map[splitField($('style-target').value).key]=item;saveStyles(map);schedulePreview();
});
$('text-reset').onclick=()=>{const map=styles();delete map[splitField($('style-target').value).key];saveStyles(map);syncTextControls();schedulePreview();};
function applySize(w,h){
 if(!Number.isFinite(w)||!Number.isFinite(h)||w<20||h<20||w>300||h>300){message('标签宽高请输入 20–300 mm',true);return;}
 const old=dimensions(),g=placement(),oldSide=Math.min(old.w,old.h),side=Math.min(w,h),ratio=side/oldSide;
 function resizeGeometry(value){const geometry={...value};geometry.w=Math.min(geometry.w*ratio,w,h/schema.prop65Aspect);geometry.x=clamped((geometry.x-(old.w-oldSide)/2)*ratio+(w-side)/2,0,w-geometry.w);geometry.y=clamped((geometry.y-(old.h-oldSide)/2)*ratio+(h-side)/2,0,h-geometry.w*schema.prop65Aspect);return geometry;}
 for(const key of ['SingleProp65Placement','ComboProp65Placement'])if(products[current][key]){try{const stored=JSON.parse(products[current][key]);products[current][key]=JSON.stringify(resizeGeometry(stored));}catch{}}
 products[current].LabelWidth_mm=w;products[current].LabelHeight_mm=h;setPlacement(resizeGeometry(g));syncDesign();schedulePreview();
}
$('label-preset').onchange=e=>{if(e.target.value!=='custom')applySize(Number(e.target.value),Number(e.target.value));else $('label-width').focus();};
$('apply-size').onclick=()=>applySize(Number($('label-width').value),Number($('label-height').value));
function selectPreviewField(key){
 const {id}=splitField(key);
 if(id&&isCombo()&&currentComponent()?.id!==id){selectedComponents.set(products[current],id);renderComponentEditor();syncComponentTabs();syncConversionLocks();saveDraft();}
 $('style-target').value=styleKey(key);syncTextControls();showFormat(true,{scroll:false});
 const input=fieldInput(key);if(input)for(let section=input.closest('details');section;section=section.parentElement.closest('details'))section.open=true;
 cancelAnimationFrame(navigationFrame);
 navigationFrame=requestAnimationFrame(()=>{
  formatPanel.scrollTop=0;
  document.querySelectorAll('.field-highlight').forEach(node=>node.classList.remove('field-highlight'));
  if(input){
   const editor=document.querySelector('.editor-body'),field=input.closest('.field')||input;
   const top=field.getBoundingClientRect().top-editor.getBoundingClientRect().top+editor.scrollTop-12;
   editor.scrollTo({top:Math.max(0,top),behavior:'auto'});input.focus({preventScroll:true});
   field.classList.add('field-highlight');
  }else $('style-target').focus({preventScroll:true});
 });
}
$('label').addEventListener('click',e=>{
 const key=e.target.closest('text[data-field]')?.dataset.field;if(key)selectPreviewField(key);
});
function defaultPlacement(){const dim=dimensions(),side=Math.min(dim.w,dim.h);if(isCombo()){const w=side*.22;return{x:side*.04+(dim.w-side)/2,y:dim.h-side*.04-w*schema.prop65Aspect,w};}const defaults=schema.placementDefaults;return{x:defaults.Prop65X_mm*side/100+(dim.w-side)/2,y:defaults.Prop65Y_mm*side/100+(dim.h-side)/2,w:defaults.Prop65Width_mm*side/100};}
function placement(){const p=products[current],defaults=defaultPlacement();const read=(key,fallback)=>p[key]===''||p[key]==null?fallback:Number(p[key]);return{x:read('Prop65X_mm',defaults.x),y:read('Prop65Y_mm',defaults.y),w:read('Prop65Width_mm',defaults.w)};}
function syncPlacementControls(){
 const g=placement(),readable=readablePrint();$('prop-width').min='2';$('prop-width').max=Math.min(dimensions().w,dimensions().h/schema.prop65Aspect);$('prop-width').value=g.w;$('prop-title').textContent=readable?'Prop 65 警示':'Prop 65 图片';$('prop-size').textContent=readable?'自动排版':`${g.w.toFixed(2)} × ${(g.w*schema.prop65Aspect).toFixed(2)} mm`;$('prop-coordinates').textContent=`X ${g.x.toFixed(2)} / Y ${g.y.toFixed(2)} mm`;
 $('prop-help').textContent=readable?'清晰打印版按内容自动排版完整警示文字。原版仍可拖动图片调整位置与大小。原版图片坐标保留，Prop 65 显示开关仍可在资料区修改。':'拖动图片调整位置；拖动右下角方块等比例缩放。绿色操作框不会打印。';$('prop-manual-controls').hidden=readable;$('prop-width').disabled=readable;$('prop-reset').disabled=readable;
 for(const key of ['Prop65X_mm','Prop65Y_mm','Prop65Width_mm']){const input=fieldInput(key);if(input){input.disabled=readable;input.closest('.field').hidden=readable;}}
}
function setPlacement(g){
  const p=products[current];for(const[k,value]of Object.entries({Prop65X_mm:g.x,Prop65Y_mm:g.y,Prop65Width_mm:g.w})){p[k]=value;const input=document.querySelector(`[name="${k}"]`);if(input)input.value=value;}syncPlacementControls();
}
function clamped(value,min,max){return Math.min(Math.max(Math.round(value*100)/100,min),Math.floor(max*100)/100);}
function paintPlacement(g){
  const s=72/25.4, x=g.x*s,y=g.y*s,w=g.w*s,h=w*schema.prop65Aspect;
  for(const id of ['prop65-image','prop65-outline']){const node=$(id);if(node)for(const[k,v]of Object.entries({x,y,width:w,height:h}))node.setAttribute(k,v);}
  const handle=$('prop65-resize');if(handle){handle.setAttribute('x',x+w-3);handle.setAttribute('y',y+h-3);}
}
function point(e){const r=$('label').getBoundingClientRect();return{x:(e.clientX-r.left)/r.width*dimensions().w,y:(e.clientY-r.top)/r.height*dimensions().h};}
$('label').addEventListener('pointerdown',e=>{
  if(readablePrint())return;
  if(!['prop65-image','prop65-resize'].includes(e.target.id)||$('label').classList.contains('stale'))return;
  e.preventDefault();clearTimeout(timer);revision++;drag={pointer:e.pointerId,resize:e.target.id==='prop65-resize',start:point(e),geometry:placement()};$('label').setPointerCapture(e.pointerId);updatePageControls();$('pdf').disabled=true;$('print').disabled=true;
});
$('label').addEventListener('pointermove',e=>{
  if(!drag||e.pointerId!==drag.pointer)return;const p=point(e),g={...drag.geometry};
  if(drag.resize){const r=schema.prop65Aspect;const delta=((p.x-drag.start.x)+r*(p.y-drag.start.y))/(1+r*r);g.w=clamped(g.w+delta,2,Math.min(dimensions().w-g.x,(dimensions().h-g.y)/r));}
  else{g.x=clamped(g.x+p.x-drag.start.x,0,dimensions().w-g.w);g.y=clamped(g.y+p.y-drag.start.y,0,dimensions().h-g.w*schema.prop65Aspect);}
  setPlacement(g);paintPlacement(g);
});
function finishDrag(e){if(!drag||e.pointerId!==drag.pointer)return;drag=null;schedulePreview();}
$('label').addEventListener('pointerup',finishDrag);$('label').addEventListener('pointercancel',finishDrag);
$('prop-width').addEventListener('input',e=>{if(readablePrint())return;const g=placement(),r=schema.prop65Aspect;g.w=clamped(Number(e.target.value),2,Math.min(dimensions().w,dimensions().h/r));g.x=clamped(g.x,0,dimensions().w-g.w);g.y=clamped(g.y,0,dimensions().h-g.w*r);setPlacement(g);schedulePreview();});
$('prop-reset').onclick=()=>{if(readablePrint())return;setPlacement(defaultPlacement());schedulePreview();};
function showExportLocation(result){
 const panel=$('export-location'),path=result.savedTo,name=path.split(/[\\/]/).pop(),pdf=name.toLowerCase().endsWith('.pdf');
 panel.hidden=false;panel.open=true;$('export-caption').textContent=pdf?'PDF 导出完成':'文件导出完成';
 $('export-filename').textContent=name;$('export-path').textContent=path;
 $('export-open-status').textContent='';$('export-open-status').classList.remove('error');
 const open=$('open-export-file'),reveal=$('reveal-export-file');open.textContent=pdf?'打开 PDF':'打开文件';open.disabled=false;reveal.disabled=false;
 async function action(button,endpoint){
  button.disabled=true;
  try{const response=await(await request(endpoint,{path})).json();$('export-open-status').textContent=response.message||'已打开';$('export-open-status').classList.remove('error');}
  catch(error){$('export-open-status').textContent=error.message;$('export-open-status').classList.add('error');}
  finally{button.disabled=false;}
 }
 open.onclick=()=>action(open,'/api/workspace/open-export');reveal.onclick=()=>action(reveal,'/api/workspace/reveal-export');
}
async function download(path,rows,filename){
  if(busy)return;busy=true;
  try{const result=await(await request('/api/prepare',{format:path==='/api/pdf'?'pdf':'excel',rows})).json();if(!result.savedTo)throw Error('本地导出留档尚未确认');showExportLocation(result);message('导出完成，文件位置见下方。');queueWorkspaceRefresh();}
  catch(e){message(e.message,true);}finally{busy=false;}
}
$('file').onchange=async e=>{const file=e.target.files[0];if(!file)return;
  try{const kind=file.name.toLowerCase().endsWith('.csv')?'csv':'xlsx';const data=await (await request('/api/import/'+kind,await file.arrayBuffer(),true,{'X-Import-FileName':encodeURIComponent(file.name)})).json();mergeIncoming(data.products);render();queueWorkspaceRefresh();}
  catch(err){message(err.message,true);}finally{e.target.value='';}
};
$('download-template').onclick=async event=>{event.preventDefault();if(busy)return;busy=true;try{const result=await(await request('/api/workspace/export-template',{})).json();if(!result.savedTo)throw Error('模板保存尚未确认');showExportLocation(result);message('导入模板已保存，文件位置见下方。');queueWorkspaceRefresh();}catch(error){message(error.message,true);}finally{busy=false;}};
$('search').oninput=productList;
$('search-clear').onclick=()=>{$('search').value='';productList();$('search').focus();};
$('select-visible').onchange=()=>{for(const i of searchProducts(products,$('search').value).indices){const key=selectionKey(products[i]);if($('select-visible').checked)selectedKeys.add(key);else selectedKeys.delete(key);}productList();saveDraft();};
$('clear-selected').onclick=()=>{selectedKeys.clear();productList();saveDraft();};
$('export-selected').onclick=()=>{const rows=selectedProducts();if(rows.length)download('/api/pdf',rows,'selected-labels.pdf');};
$('add').onclick=()=>{const p=Object.fromEntries(schema.fields.map(k=>[k,'']));p.SKU='NEW-'+(products.length+1);p.ProductionDateText='See package';p.ChineseNameEnabled='YES';p.Prop65='YES';p.IsDemo='NO';p.LabelMode='single';p.ComboColumns='auto';p.ComboPrintMode='panels';Object.assign(p,schema.placementDefaults);products.push(p);current=products.length-1;render();};
$('save').onclick=()=>download('/api/excel',selectedKeys.size?selectedProducts():products,selectedKeys.size?'products-selected.xlsx':'products-edited.xlsx');
$('pdf').onclick=()=>download('/api/pdf',[products[current]]);
$('batch').onclick=()=>download('/api/pdf',selectedKeys.size?selectedProducts():products,selectedKeys.size?'selected-labels.pdf':'all-labels.pdf');
$('print').onclick=async()=>{
  if(busy)return;busy=true;
  message('正在准备打印预览…');
  try{
    const row=structuredClone(products[current]),dim=dimensions();
    const [previewData,ticket]=await Promise.all([
      request('/api/preview',row).then(r=>r.json()),
      request('/api/prepare',{format:'pdf',rows:[row]}).then(r=>r.json())
    ]);
    const sources=previewPageSources(previewData);if(!sources.length)throw Error('没有可打印的标签页面');
    if(ticket.savedTo)showExportLocation(ticket);
    const printedPages=sources.map(source=>{const svg=new DOMParser().parseFromString(source,'image/svg+xml');svg.querySelectorAll('#prop65-outline,#prop65-resize').forEach(node=>node.remove());return '<section class="print-label">'+new XMLSerializer().serializeToString(svg.documentElement)+'</section>';});
    const dialog=document.createElement('dialog');dialog.className='print-dialog';
    const title=document.createElement('h2');title.textContent=`打印当前标签 · ${dim.w} × ${dim.h} mm`;
    const help=document.createElement('p');help.textContent='请选择“实际大小 / 100%”，关闭“适合页面”和页眉页脚。若没有出现系统打印窗口，请打开已保存的 PDF，用 Mac“预览”或 PDF 阅读器打印。';
    const frame=document.createElement('iframe');frame.title='标签打印预览';
    const actions=document.createElement('div');actions.className='actions';
    const printButton=document.createElement('button');printButton.className='primary';printButton.textContent='打开系统打印窗口';printButton.disabled=true;
    const pdfLink=document.createElement('button');pdfLink.textContent='打开已保存 PDF 打印';
    pdfLink.onclick=async()=>{pdfLink.disabled=true;try{if(!ticket.savedTo)throw Error('PDF 留档路径不可用');help.textContent=await openArchivedExport(ticket.savedTo)+'；PDF 保存于：'+ticket.savedTo;}catch(error){help.textContent='无法打开 PDF：'+error.message;}finally{pdfLink.disabled=false;}};
    queueWorkspaceRefresh();
    const close=document.createElement('button');close.textContent='关闭预览';close.onclick=()=>dialog.close();
    actions.append(printButton,pdfLink,close);dialog.append(title,help,frame,actions);document.body.append(dialog);
    dialog.addEventListener('close',()=>dialog.remove());
    printButton.onclick=()=>{try{frame.contentWindow.focus();frame.contentWindow.print();}catch(e){help.textContent='当前浏览器无法打开系统打印窗口，请点击“打开已保存 PDF 打印”。';}};
    frame.onload=async()=>{
      try{
        await frame.contentDocument.fonts.ready;
        await Promise.all(Array.from(frame.contentDocument.images).map(img=>img.decode()));
        // SVG images are loaded separately from HTML images.
        const imageSources=new Set(Array.from(frame.contentDocument.querySelectorAll('svg image')).map(source=>source.getAttribute('href')||source.getAttributeNS('http://www.w3.org/1999/xlink','href')).filter(Boolean));
        await Promise.all(Array.from(imageSources).map(async source=>{const img=new Image();img.src=source;await img.decode();}));
        if(!dialog.isConnected)return;
        printButton.disabled=false;
        message('打印预览已打开。如果没有出现打印窗口，请使用预览中的“打开已保存 PDF 打印”按钮。');
      }catch(e){help.textContent='打印预览资源未加载完成，请使用“打开已保存 PDF 打印”。';}
    };
    frame.srcdoc='<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>标签打印</title><link rel="stylesheet" href="/assets/fonts.css"><style>@page{size:'+dim.w+'mm '+dim.h+'mm;margin:0}html,body{margin:0;padding:0;width:'+dim.w+'mm;background:white}.print-label{display:block;width:'+dim.w+'mm;height:'+dim.h+'mm;margin:0;padding:0;break-inside:avoid;page-break-inside:avoid;break-after:page;page-break-after:always}.print-label:last-child{break-after:auto;page-break-after:auto}svg{display:block;width:100%;height:100%}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}</style></head><body>'+printedPages.join('')+'</body></html>';
    dialog.showModal();
  }catch(e){message('无法准备打印：'+e.message,true);}finally{busy=false;}
};
function startupError(text){
  message(text,true);
  document.querySelectorAll('button,input,select,textarea').forEach(control=>control.disabled=true);
  const link=document.createElement('a');link.href='http://127.0.0.1:8765/';link.textContent='打开本地软件';link.style.display='block';link.style.marginTop='12px';$('messages').append(link);
}
if(location.protocol==='file:'){
  startupError('请双击桌面「KCG食品英文标签生成器 / 启动软件.command」启动软件。此 HTML 文件不能单独运行。服务启动后，点击下面的链接进入。');
}else{
  initialize().catch(e=>startupError('无法加载产品资料：'+e.message+'。请检查本地服务后刷新页面；已保存的资料不会被清空。'));
}

function signature(row){return JSON.stringify(schema.fields.map(k=>row[k]??''));}
function savedStatus(row){if(!row._savedId)return '尚未保存';return savedSignatures.get(row._savedId)===signature(row)?'已保存':'有未保存修改';}
function mergeIncoming(rows){
 const merged=new Map(products.map(p=>[p.SKU,p]));
 for(const row of rows){const previous=merged.get(row.SKU);merged.set(row.SKU,previous?{...row,_savedId:previous._savedId,_savedRevision:previous._savedRevision,_savedAt:previous._savedAt}:row);}
 products=Array.from(merged.values());current=Math.max(0,products.findIndex(p=>p.SKU===rows[0].SKU));
}
async function initialize(){
 const s=await fetch('/api/schema');if(!s.ok)throw Error('本地服务未就绪');schema=await s.json();
 const workspace=await initializeWorkspaceState();
 const response=await fetch('/api/products');if(!response.ok)throw Error('已保存产品读取失败');
 const library=(await response.json()).products;products=library;
 const trashResponse=await fetch('/api/products/trash');if(!trashResponse.ok)throw Error('回收站读取失败');
 const deleted=(await trashResponse.json()).products,deletedIds=new Set(deleted.map(p=>p._savedId)),deletedSkus=new Set(deleted.map(p=>p.SKU));
 for(const row of library)savedSignatures.set(row._savedId,signature(row));
 const draft=workspace.draft;
 if(draft&&Array.isArray(draft.products)){
  const selected=draft.products[draft.current||0];
  for(const row of draft.products){
   if(deletedIds.has(row._savedId)||(!row._savedId&&deletedSkus.has(row.SKU)))continue;
   const index=products.findIndex(p=>row._savedId?p._savedId===row._savedId:p.SKU===row.SKU);
   if(index<0)products.push(row);
   else if(row._savedId&&row._savedRevision===products[index]._savedRevision)products[index]=row;
  }
  current=Math.max(0,products.findIndex(p=>p.SKU===selected?.SKU));
 }
 if(!products.length&&!draft&&!deleted.length)products=[structuredClone(schema.sample)];
 for(const key of Array.isArray(draft?.selectionKeys)?draft.selectionKeys:[])if(typeof key==='string')selectedKeys.add(key);
 for(const row of products){const component=draft?.componentSelection?.[row._savedId||row.SKU];if(component)selectedComponents.set(row,component);}
 workspaceReady=true;setupWorkspaceControls();render();
}
$('save-product').onclick=async()=>{
 const row=products[current],submitted=structuredClone(row),before=signature(row);
 $('save-product').disabled=true;$('save-product').textContent='保存中…';
 try{
  const result=await(await request('/api/products/save',{row:submitted,id:submitted._savedId||null,revision:submitted._savedRevision??null})).json();
  const saved=result.product;savedSignatures.set(saved._savedId,signature(saved));
  const index=products.indexOf(row);
  if(index>=0){
   const previousKey=selectionKey(row),checked=selectedKeys.delete(previousKey);
   if(signature(row)===before){const selected=selectedComponents.get(row);if(selected)selectedComponents.set(saved,selected);products[index]=saved;if(index===current){refreshInputs(saved);syncDesign();syncComponentTabs();syncPlacementControls();}}
   else Object.assign(row,{_savedId:saved._savedId,_savedRevision:saved._savedRevision,_savedAt:saved._savedAt});
   if(checked)selectedKeys.add(selectionKey(products[index]));
  }
  saveDraft();productList();queueWorkspaceRefresh();backupStatus(result.backup||{});
  $('save-notice').hidden=false;$('save-notice').textContent=`${saved.SKU} 已保存到本地资料库`+(index>=0&&savedStatus(products[index])!=='已保存'?'；新修改请再点保存':'');$('save-notice').classList.remove('error');
  if(result.backup?.healthy===false){$('save-notice').textContent+='；自动备份失败：'+result.backup.error;$('save-notice').classList.add('error');}
 }catch(e){$('save-notice').hidden=false;$('save-notice').textContent='保存失败：'+e.message;$('save-notice').classList.add('error');}
 finally{$('save-product').disabled=false;$('save-product').textContent='保存产品';}
};

function confirmProductDeletion(rows){
 return new Promise(resolve=>{
  const dialog=document.createElement('dialog');dialog.className='trash-dialog';
  const title=document.createElement('h2');title.textContent=`删除 ${rows.length} 款产品？`;
  const help=document.createElement('p');help.textContent='产品会移至回收站。已保存产品可恢复已保存版本，未保存修改不会恢复。';
  const list=document.createElement('ul');for(const row of rows){const item=document.createElement('li');item.textContent=row.SKU+' · '+(row.ChineseName||row.ProductName||'未命名');list.append(item);}
  const actions=document.createElement('div');actions.className='actions';
  const cancel=document.createElement('button');cancel.textContent='取消';cancel.onclick=()=>dialog.close();
  const confirmButton=document.createElement('button');confirmButton.textContent='移至回收站';confirmButton.className='danger';
  let confirmed=false;confirmButton.onclick=()=>{confirmed=true;dialog.close();};
  actions.append(cancel,confirmButton);dialog.append(title,help,list,actions);
  dialog.addEventListener('close',()=>{dialog.remove();resolve(confirmed);});document.body.append(dialog);dialog.showModal();
 });
}
async function deleteProducts(rows){
 if(deletingProducts||!rows.length)return;
 deletingProducts=true;productList();
 try{
  if(!await confirmProductDeletion(rows))return;
  const focus=products[current],errors=[];let deleted=0;
  for(const row of rows){
   try{
    if(row._savedId)await request('/api/products/delete',{id:row._savedId,revision:row._savedRevision});
    else{draftTrash=[...draftTrash,structuredClone(row)];}
    const index=products.findIndex(p=>p===row||(row._savedId&&p._savedId===row._savedId));
    if(index>=0)products.splice(index,1);selectedKeys.delete(selectionKey(row));deleted++;
   }catch(e){errors.push(row.SKU+'：'+e.message);}
  }
  current=products.includes(focus)?products.indexOf(focus):Math.max(0,Math.min(current,products.length-1));
  saveDraft();render();queueWorkspaceRefresh();message(`已移至回收站 ${deleted} 款产品`+(errors.length?'；删除失败的产品已保留并勾选。\n'+errors.join('\n'):''),errors.length>0);
 }catch(e){message('删除失败：'+e.message,true);}finally{deletingProducts=false;productList();}
}
$('delete-product').onclick=()=>deleteProducts(products[current]?[products[current]]:[]);
$('delete-selected').onclick=()=>deleteProducts(selectedProducts());
$('trash-products').onclick=async()=>{
 try{
  const response=await fetch('/api/products/trash');if(!response.ok)throw Error('无法读取回收站');
  const rows=(await response.json()).products;
  const dialog=document.createElement('dialog');dialog.className='trash-dialog';
  const title=document.createElement('h2');title.textContent='产品回收站';dialog.append(title);
  if(!rows.length&&!draftTrash.length){const p=document.createElement('p');p.textContent='回收站为空';dialog.append(p);}
  for(const row of [...rows,...draftTrash]){
   const line=document.createElement('div');line.className='trash-row';const text=document.createElement('span');text.textContent=row.SKU+' · '+(row.ChineseName||row.ProductName||'未命名');
   const restore=document.createElement('button');restore.textContent='恢复';restore.onclick=async()=>{
    restore.disabled=true;
    try{
     if(products.some(p=>p.SKU===row.SKU))throw Error('列表已有相同 SKU，请先修改其 SKU 后恢复');
     let restored=row;
     if(row._savedId){restored=(await(await request('/api/products/restore',{id:row._savedId})).json()).product;savedSignatures.set(restored._savedId,signature(restored));}
     else{draftTrash=draftTrash.filter(p=>p!==row);}
     products.push(restored);current=products.length-1;$('search').value='';saveDraft();render();queueWorkspaceRefresh();dialog.close();message('产品已恢复');
    }catch(e){notice.textContent=e.message;restore.disabled=false;}
   };line.append(text,restore);dialog.append(line);
  }
  const notice=document.createElement('p');notice.setAttribute('role','status');dialog.append(notice);
  const close=document.createElement('button');close.textContent='关闭';close.onclick=()=>dialog.close();dialog.append(close);dialog.addEventListener('close',()=>dialog.remove());document.body.append(dialog);dialog.showModal();
 }catch(e){message(e.message,true);}
};

/* Workspace preferences are independent of saved product records. */
(() => {
 'use strict';
 const main=document.querySelector('main'),library=document.querySelector('.library'),editor=document.querySelector('.editor'),preview=document.querySelector('.preview');
 const dividers=[document.getElementById('library-divider'),document.getElementById('editor-divider')];
 let preferences={},activeDrag=null,layoutFrame;
 applyWorkspacePreferences=stored=>{
  const widths=stored.workspaceWidths||{};preferences={};
  for(const [key,count] of [['wide',3],['compact',2]]){const shares=widths[key];if(Array.isArray(shares)&&shares.length===count&&shares.every(n=>Number.isFinite(n)&&n>0))preferences[key]=shares;}
  scheduleLayout();
 };
 function mode(){return innerWidth>1100?'wide':innerWidth>760?'compact':'stack';}
 function panels(){return mode()==='wide'?[library,editor,preview]:[editor,preview];}
 function minimums(){return mode()==='wide'?[180,280,320]:[280,320];}
 function availableWidth(){const css=getComputedStyle(main);return main.clientWidth-parseFloat(css.paddingLeft)-parseFloat(css.paddingRight)-parseFloat(css.columnGap)*(panels().length-1);}
 function constrain(shares,total){
  const mins=minimums(),widths=new Array(shares.length),remaining=new Set(shares.map((_,i)=>i));
  let free=total;
  while(remaining.size){
   const sum=[...remaining].reduce((n,i)=>n+shares[i],0);
   const fixed=[...remaining].filter(i=>free*shares[i]/sum<mins[i]);
   if(!fixed.length){for(const i of remaining)widths[i]=free*shares[i]/sum;break;}
   for(const i of fixed){widths[i]=mins[i];free-=mins[i];remaining.delete(i);}
  }
  return widths;
 }
 function setWidths(widths){main.style.gridTemplateColumns=widths.map(n=>n.toFixed(2)+'px').join(' ');positionDividers();}
 function positionDividers(){
  const currentMode=mode(),mainRect=main.getBoundingClientRect(),editorRect=editor.getBoundingClientRect();
  dividers.forEach((divider,i)=>{
   divider.hidden=currentMode==='stack'||(currentMode==='compact'&&i===0);
   if(divider.hidden)return;
   const before=i===0?library:editor,after=i===0?editor:preview,a=before.getBoundingClientRect(),b=after.getBoundingClientRect();
   divider.style.left=((a.right+b.left)/2-mainRect.left)+'px';
   divider.style.top=(editorRect.top-mainRect.top)+'px';divider.style.height=editorRect.height+'px';
   divider.setAttribute('aria-valuemin',i===0?180:280);divider.setAttribute('aria-valuemax',Math.floor(a.width+b.width-(i===0?280:320)));divider.setAttribute('aria-valuenow',Math.round(a.width));
  });
 }
 function layout(){
  const key=mode();
  if(key==='stack'||!preferences[key])main.style.removeProperty('grid-template-columns');
  else setWidths(constrain(preferences[key],availableWidth()));
  positionDividers();
 }
 function scheduleLayout(){cancelAnimationFrame(layoutFrame);layoutFrame=requestAnimationFrame(layout);}
 function persist(){workspacePreferences={...workspacePreferences,workspaceWidths:{...workspacePreferences.workspaceWidths,...preferences}};for(const key of ['wide','compact'])if(!preferences[key])delete workspacePreferences.workspaceWidths[key];saveDraft();}
 function saveWidths(){const widths=panels().map(p=>p.getBoundingClientRect().width),total=widths.reduce((a,b)=>a+b,0);preferences[mode()]=widths.map(w=>w/total);persist();}
 function reset(){delete preferences[mode()];persist();layout();}
 function moveBoundary(index,delta,widths){
  const pair=mode()==='wide'?index:0,mins=minimums(),next=[...widths];
  const movement=Math.max(mins[pair]-widths[pair],Math.min(widths[pair+1]-mins[pair+1],delta));
  next[pair]+=movement;next[pair+1]-=movement;setWidths(next);
 }
 function finishDrag(){
  if(!activeDrag)return;
  const {divider,id,startMode}=activeDrag;activeDrag=null;document.body.classList.remove('resizing-panels');divider.classList.remove('dragging');
  if(divider.hasPointerCapture(id))divider.releasePointerCapture(id);
  if(startMode===mode()&&mode()!=='stack')saveWidths();
 }
 dividers.forEach((divider,index)=>{
  divider.addEventListener('pointerdown',event=>{
   if(event.button!==0)return;
   event.preventDefault();activeDrag={divider,id:event.pointerId,startMode:mode(),start:event.clientX,widths:panels().map(p=>p.getBoundingClientRect().width)};
   divider.setPointerCapture(event.pointerId);divider.classList.add('dragging');document.body.classList.add('resizing-panels');
  });
  divider.addEventListener('pointermove',event=>{
   if(!activeDrag||activeDrag.divider!==divider||event.pointerId!==activeDrag.id)return;
   event.preventDefault();moveBoundary(index,event.clientX-activeDrag.start,activeDrag.widths);
  });
  for(const type of ['pointerup','pointercancel','lostpointercapture'])divider.addEventListener(type,finishDrag);
  divider.addEventListener('dblclick',reset);
  divider.addEventListener('keydown',event=>{
   if(event.key==='Home'){event.preventDefault();reset();return;}
   if(!['ArrowLeft','ArrowRight'].includes(event.key))return;
   event.preventDefault();moveBoundary(index,(event.key==='ArrowRight'?1:-1)*(event.shiftKey?30:10),panels().map(p=>p.getBoundingClientRect().width));saveWidths();
  });
 });
 window.addEventListener('resize',()=>{finishDrag();scheduleLayout();});
 document.getElementById('library-panel').addEventListener('toggle',scheduleLayout);
 new ResizeObserver(scheduleLayout).observe(main);
 layout();
})();
