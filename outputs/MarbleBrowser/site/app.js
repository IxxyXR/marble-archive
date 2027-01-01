import {scaleControl} from './scale.js'
import {appendDescription} from './description.js'
import {preview} from './preview.js'
import {artwork} from './art.js'
import {reportSelection} from './selection.js'
const diagnose=new URLSearchParams(location.search).get('diagnose')==='1'
const $=id=>document.getElementById(id), el=(tag,txt,cls)=>{const d=document.createElement(tag);if(txt!=null)d.textContent=txt;if(cls)d.className=cls;return d}
const paths={
 vr:'M2 7q0-2 2-2h16q2 0 2 2v9q0 2-2 2h-4l-3-4h-2l-3 4H4q-2 0-2-2ZM6 11h2m8 0h2',
 radio:'M9 9a4.3 4.3 0 0 0 0 6m6-6a4.3 4.3 0 0 1 0 6M6 6a8.5 8.5 0 0 0 0 12M18 6a8.5 8.5 0 0 1 0 12M3 3a13 13 0 0 0 0 18M21 3a13 13 0 0 1 0 18M12 11a1 1 0 1 1 0 2 1 1 0 0 1 0-2',
 previous:'M5 5v14M19 5 8 12l11 7z',next:'M19 5v14M5 5l11 7-11 7z',play:'M6 4l13 8-13 8z',pause:'M6 5h3v14H6zM15 5h3v14h-3z',
 info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v6M12 7v.4',motion:'M4 10c-7-6 6-9 14-6M20 14c7 6-6 9-14 6M4 6v4h4m12 8v-4h-4M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0',music:'M8 17V5l12-2v12M8 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0M20 15a3 3 0 1 1-6 0 3 3 0 1 1 6 0',

 grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',heart:'M12 21C5 16 2 13 2 8a5.5 5.5 0 0 1 10-3 5.5 5.5 0 0 1 10 3c0 5-3 8-10 13Z',search:'M17 17l5 5M19 11a8 8 0 1 1-16 0 8 8 0 1 1 16 0',shuffle:'M3 6h3c5 0 6 12 12 12h3m-3-3 3 3-3 3M3 18h3q2 0 4-3M14 9q2-3 4-3h3m-3-3 3 3-3 3',box:'M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5m-9 5v10M8 4.5l9 5',image:'M3 4h18v16H3zM3 16l5-5 6 6 3-3 4 4M16 8h.1v.1H16z',pano:'M2 5q10 5 20 0v14q-10-5-20 0zM5 13l4-3 6 4',video:'M2 5h13v14H2zM15 10l7-4v12l-7-4',text:'M5 5V3h14v2M12 3v18M8 21h8','multi-image':'M6 3h15v14H6zM3 7v14h14M6 14l5-5 5 5',tune:'M3 7h4m4 0h10M3 17h10m4 0h4M7 7a2 2 0 1 1 4 0 2 2 0 1 1-4 0M13 17a2 2 0 1 1 4 0 2 2 0 1 1-4 0',sort:'M3 5h13M3 11h9M3 17h5M18 10v11m-4-4 4 4 4-4',list:'M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12',reset:'M3 10a9 9 0 1 1 1 7M3 4v6h6',full:'M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6',link:'M9 15l6-6m-4-2 2-2a5 5 0 0 1 7 7l-3 3m-4 2-2 2a5 5 0 0 1-7-7l3-3',x:'M5 5l14 14M19 5L5 19'}
function icon(k){const i=el('i');i.innerHTML='<svg viewBox="0 0 24 24"><path d="'+(paths[k]||paths.box)+'"/></svg>';return i}
document.querySelectorAll('[data-i]').forEach(i=>i.replaceWith(icon(i.dataset.i)))
const fields=['available','type','model','from','to','author','query','order','liked']
const names={image:'Single image',pano:'Panorama','multi-image':'Multi-image',video:'Video',text:'Text only',unknown:'Unknown'}
let texts=new Map()
let rows=[],filtered=[],saved=false,page=1,limit=24,current,local=true,dispose,epoch=0,readied=false
let paged=true,matchCount=0,hasPlayable=false,pageRequest,worldOffset=-1
const fav=new Set(JSON.parse(localStorage.marbleSaved||'[]'))
const fmt=n=>n.toLocaleString('en-GB'),bytes=n=>n?(n/1e6).toFixed(1)+' MB':'',kind=r=>r[4]?'pano':r[3]
const media=(r,k)=>local?'media/'+r[0]+(k?'.webp':'.spz'):r[10][k]
const ready=r=>local?!!r[7]:!!r[10][0]
const paint=new IntersectionObserver(entries=>entries.forEach(({target, isIntersecting})=>{
 if(isIntersecting){if(!target.dataset.painted){artwork(target,target.dataset.id);target.dataset.painted=1}}else if(target.dataset.painted){target.width=1;target.height=1;delete target.dataset.painted}
}),{rootMargin:'200px'})
function like(r){
 fav.has(r[0])?fav.delete(r[0]):fav.add(r[0])
 localStorage.marbleSaved=JSON.stringify([...fav])
 $('favcount').textContent=fav.size||''
 $('save').classList.toggle('liked',fav.has(r[0]))
 const btn=$('like-'+r[0])
 if(btn)btn.classList.toggle('liked',fav.has(r[0]))
 if(saved&&!$('world').open&&!$('radio').open)filter(true)
}
function card(r){
 const c=el('article'),p=el('div',null,'pic'),cap=el('div',null,'caption')
 c.tabIndex=0;c.setAttribute('aria-label','Open '+r[1])
 function placeholder(){
  const canvas=el('canvas');canvas.dataset.id=r[0];p.prepend(canvas);paint.observe(canvas)
  const tag=el('span','Placeholder','pending');p.append(tag)
 }
 if(r[8]){const im=el('img');im.loading='lazy';im.alt='';im.onerror=()=>{im.remove();placeholder()};im.src=media(r,1);p.append(im)}else placeholder()
 const tag=el('span',names[kind(r)]||r[3],'tag');tag.prepend(icon(kind(r)))
 const btn=el('button',null,'like');btn.append(icon('heart'));btn.id='like-'+r[0];btn.title='Toggle saved';btn.classList.toggle('liked',fav.has(r[0]));btn.onclick=e=>{e.stopPropagation();like(r)}
 p.append(tag,btn)
 if(r[14]>0){
  const count=el('span',fmt(r[14]),'public-likes')
  count.prepend(icon('heart'))
  count.title=r[14]===1?'1 like on Marble':fmt(r[14])+' likes on Marble'
  count.setAttribute('aria-label',count.title)
  p.append(count)
 }
 const line=el('div',null,'line');line.append(el('span',r[2]?'@'+r[2]:'Unknown creator'),el('span',ready(r)?bytes(r[7])||'Available':'Metadata only'))
 const title=el('h3',r[1]);title.title=r[1];cap.append(title,line);c.append(p,cap)
 c.onclick=()=>openWorld(r)
 c.onkeydown=e=>{if(e.target===c&&e.key==='Enter')openWorld(r)}
 return c
}
const resultCount=()=>paged?matchCount:filtered.length
const pageCount=()=>Math.max(1,Math.ceil(resultCount()/limit))
function catalogueParams(){
 const params=new URLSearchParams({page,size:limit})
 for(const id of fields)params.set(id==='author'?'creator':id,$(id).value)
 if($('prompts').checked)params.set('prompts','1')
 return params
}
async function catalogue(params, {signal, favourites=false}={}){
 const response=await fetch('catalogue.json?'+params,favourites?{
  method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify([...fav]),signal
 }:{signal,cache:'no-cache'})
 if(!response.ok)throw Object.assign(Error('Catalogue unavailable'),{status:response.status})
 if(!response.headers.get('Content-Type')?.includes('application/json'))throw Object.assign(Error('Static archive'),{status:404})
 return response.json()
}
async function worldById(id){
 if(!id)return
 if(!paged)return rows.find(row=>row[0]===id)
 return (await catalogue(new URLSearchParams({mode:'world',id}))).row
}
function syncURL(push=false){
 const q=new URLSearchParams()
 if(diagnose)q.set('diagnose','1')
 if(preferred)q.set('renderer',preferred)
 for(const id of fields){
  const value=$(id).value
  const def=id==='available'?(local&&!$('author').value.trim()?'yes':''):id==='order'?'new':''
  if(value!==def)q.set(id==='author'?'creator':id,value)
 }
 if(saved)q.set('saved','1')
 if($('prompts').checked)q.set('prompts','1')
 if(page>1)q.set('page',page)
 if(limit!==24)q.set('size',limit)
 const url=location.pathname+(q.size?'?'+q:'')+location.hash
 if(url!==location.pathname+location.search+location.hash)history[push?'pushState':'replaceState'](null,'',url)
}
function turn(n){
 if(n===page||n<1||n>pageCount())return
 clearTimeout(timer)
 page=n
 if(paged)filter(true,true)
 else render(true)
 window.scrollTo(0,0)
}
function pager(node,first,last){
 node.replaceChildren()
 node.hidden=!resultCount()
 if(node.hidden)return
 const range=el('span',fmt(first+1)+'–'+fmt(last)+' of '+fmt(resultCount()))
 range.setAttribute('aria-live','polite')
 const select=el('select')
 select.setAttribute('aria-label','Worlds per page')
 for(const n of [24,48,96,192])select.add(new Option(n+' per page',n,false,n===limit))
 select.onchange=()=>{
  limit=+select.value;page=1+Math.floor(first/limit)
  if(paged)filter(true,true)
  else render(true)
  window.scrollTo(0,0)
 }
 const controls=el('div',null,'numbers')
 const total=pageCount()
 function button(label,n,title){
  const btn=el('button',label)
  btn.title=title;btn.setAttribute('aria-label',title);btn.disabled=n<1||n>total
  if(n===page){btn.setAttribute('aria-current','page');btn.className='primary'}
  btn.onclick=()=>turn(n);controls.append(btn)
 }
 button('‹',page-1,'Previous page')
 const start=Math.max(2,Math.min(page-1,total-3))
 const numbers=[...new Set([1,...[start,start+1,start+2].filter(n=>n<total),total])]
 for(const [index,n] of numbers.entries()){
  if(index&&n-numbers[index-1]>1)controls.append(el('span','…'))
  button(fmt(n),n,'Page '+n)
 }
 button('›',page+1,'Next page')
 const jump=el('form'),input=el('input')
 input.type='number';input.min=1;input.max=total;input.required=true;input.value=page
 input.setAttribute('aria-label','Go to page')
 const go=el('button','Go')
 jump.append(input,go);jump.onsubmit=e=>{e.preventDefault();turn(+input.value)}
 const summary=el('div',null,'pageInfo');summary.append(range,select)
 node.append(summary,controls,jump)
}
function render(push=false){
 page=Math.min(pageCount(),Math.max(1,page))
 const first=(page-1)*limit,last=Math.min(first+limit,resultCount())
 paint.disconnect()
 $('cards').replaceChildren(...(paged?filtered:filtered.slice(first,last)).map(card))
 $('tail').hidden=!!resultCount()
 $('tail').textContent=saved&&!fav.size?'Save worlds with the heart button to find them here.':'No matching worlds. Try adjusting the filters.'
 for(const key of ['pagesTop','pagesBottom'])pager($(key),first,last)
 syncURL(push)
}
async function restore(initial=false){
 clearTimeout(timer)
 const q=new URLSearchParams(location.search)
 for(const k of fields){
  const value=q.get(k==='author'?'creator':k)
  const def=k==='available'?(local&&!q.get('creator')?.trim()?'yes':''):k==='order'?'new':''
  if(paged&&k==='model'&&value&&!Array.from($(k).options).some(option=>option.value===value))$(k).add(new Option(value,value))
  $(k).value=value??def
  if($(k).selectedIndex===-1)$(k).value=def
 }
 saved=q.has('saved')
 $('all').classList.toggle('active',!saved);$('saved').classList.toggle('active',saved)
 $('extra').hidden=!['creator','model','from','to','prompts','liked'].some(k=>q.has(k))
 $('prompts').checked=q.has('prompts')
 page=Math.max(1,parseInt(q.get('page'),10)||1)
 limit=[24,48,96,192].includes(+q.get('size'))?+q.get('size'):24
 await loadPrompts()
 return filter(true,false,initial)
}
window.addEventListener('popstate',async()=>{
 if($('radio').open)$('radio').close()
 if($('world').open)$('world').close()
 await restore()
 if(location.hash)openWorld(await worldById(location.hash.slice(1)).catch(()=>null))
})
$('prompts').onchange=async()=>{await loadPrompts();filter()}
async function loadPrompts(){

 if(!paged&&$('prompts').checked&&texts.size<rows.length){
  $('scope').textContent='Loading descriptions…'
  try{
   const result=await fetch('prompts.json')
   texts=new Map(await result.json())
   $('scope').textContent='Include descriptions in search'
  }catch{$('prompts').checked=false;$('scope').textContent='Could not load descriptions · Retry'}
 }
 $('query').placeholder=$('prompts').checked?'Title, creator or description':'Search by title or creator'
}
function updateResults(){
 const [a,t,m,f,to,creator,q,o,liked]=fields.map(k=>$(k).value.trim().toLowerCase())
 $('total').textContent=fmt(resultCount())
 $('clear').hidden=!(a!==(local?'yes':'')||t||m||f||to||creator||liked||q||$('prompts').checked||o!=='new')
 $('more').classList.toggle('on',!!(m||f||to||liked||creator||$('prompts').checked))
 $('shuffle').disabled=!resultCount()
 $('radioOpen').disabled=!(paged?hasPlayable:filtered.some(ready))
 $('radioOpen').title=$('radioOpen').disabled?'No playable worlds in these results':'Play shuffled worlds from these results'
}
async function filter(keep=false,push=false,initial=false){
 if(!keep)page=1
 if(paged){
  pageRequest?.abort()
  const request=new AbortController()
  pageRequest=request
  $('cards').setAttribute('aria-busy','true')
  try{
   const data=await catalogue(catalogueParams(),{signal:request.signal,favourites:saved})
   if(request.signal.aborted)return
   filtered=data.rows;matchCount=data.count;hasPlayable=data.playable;page=data.page
   const models=new Set(Array.from($('model').options,option=>option.value))
   for(const model of data.models)if(!models.has(model))$('model').add(new Option(model,model))
   $('stats').textContent=fmt(data.downloaded)+' downloaded  ·  '+fmt(data.total)+' catalogued'
   $('source').lastChild.textContent='Local archive'
  }catch(error){
   if(request.signal.aborted)return
   if(initial)throw error
   $('stats').textContent='Could not load this page. Try again.'
   return
  }finally{
   if(pageRequest===request)$('cards').removeAttribute('aria-busy')
  }
  updateResults()
  render(push)
  return
 }
 const [a,t,m,f,to,creator,q,o,liked]=fields.map(k=>$(k).value.trim().toLowerCase())
 filtered=rows.filter(r=>(!liked||r[14]>0)&&(!saved||fav.has(r[0]))&&(!a||ready(r)===(a==='yes'))&&(!t||kind(r)===t)&&(!m||r[5].toLowerCase()===m)&&(!f||r[6]>=f)&&(!to||r[6]<=to)&&(!creator||r[2].toLowerCase()===creator)&&(!q||[r[1],r[2],r[0],$('prompts').checked?texts.get(r[0]):''].join(' ').toLowerCase().includes(q.replace(/^@/,''))))
 filtered.sort(({likes:(a,b)=>(b[14]||0)-(a[14]||0),new:(a,b)=>b[6].localeCompare(a[6]),old:(a,b)=>a[6].localeCompare(b[6]),large:(a,b)=>b[7]-a[7],small:(a,b)=>(a[7]||Infinity)-(b[7]||Infinity),az:(a,b)=>a[1].localeCompare(b[1])})[o])
 updateResults()
 render(push)
}
let timer
fields.forEach(k=>$(k).oninput=()=>{clearTimeout(timer);timer=setTimeout(filter,100)})
function clear(){if(location.search)history.replaceState(null,'',location.pathname+location.hash);$('prompts').checked=false;$('query').placeholder='Search by title or creator';fields.forEach(id=>$(id).selectedIndex!==undefined?$(id).selectedIndex=0:$(id).value='');if(!local)$('available').value='';filter()}
$('clear').onclick=clear
$('more').onclick=()=>{$('extra').hidden=!$('extra').hidden;$('more').setAttribute('aria-expanded',!$('extra').hidden)}
for(const k of ['all','saved'])$(k).onclick=()=>{saved=k==='saved';$('all').classList.toggle('active',!saved);$('saved').classList.toggle('active',saved);clear();if(saved){$('available').value='';filter()}}
for(const k of ['grid','list'])$(k).onclick=()=>{$('cards').classList.toggle('rows',k==='list');$('list').classList.toggle('on',k==='list');$('grid').classList.toggle('on',k==='grid')}
$('shuffle').onclick=async()=>{
 if(!paged)return openWorld(filtered[Math.floor(Math.random()*filtered.length)])
 const params=catalogueParams()
 params.set('mode','random')
 try{
  const {row,offset}=await catalogue(params,{favourites:saved})
  openWorld(row,offset)
 }
 catch{$('stats').textContent='Could not load a random world. Try again.'}
}
$('close').onclick=()=>$('world').close()
$('world').onclose=()=>{epoch++;dispose?.();dispose=null;current=null;history.replaceState(null,'',location.pathname+location.search);if(saved)filter(true)}
$('save').onclick=()=>like(current)
$('share').onclick=async()=>{try{await navigator.clipboard.writeText(location.href);$('share').textContent='✓';setTimeout(()=>$('share').replaceChildren(icon('link')),1200)}catch{prompt('World URL',location.href)}}
$('full').onclick=()=>document.fullscreenElement?document.exitFullscreen():$('stage').requestFullscreen()
async function step(n){
 if(!paged){const i=filtered.indexOf(current);if(filtered[i+n])openWorld(filtered[i+n]);return}
 const offset=worldOffset+n
 if(worldOffset<0||offset<0||offset>=matchCount)return
 const params=catalogueParams()
 params.set('mode','position');params.set('offset',offset)
 const ticket=epoch
 try{
  const {row}=await catalogue(params,{favourites:saved})
  if(ticket===epoch)openWorld(row,offset)
 }catch{if(ticket===epoch)$('state').textContent='Could not load the next world. Try again.'}
}
$('prev').onclick=()=>step(-1);$('next').onclick=()=>step(1)
window.addEventListener('keydown',e=>{
 if($('radio').open)return
 if($('world').open){if(e.key==='ArrowLeft')step(-1);if(e.key==='ArrowRight')step(1)}
 else if(['ArrowLeft','ArrowRight'].includes(e.key)&&!e.altKey&&!e.ctrlKey&&!e.metaKey&&!['INPUT','SELECT'].includes(e.target.tagName)){e.preventDefault();turn(page+(e.key==='ArrowRight'?1:-1))}
 else if(e.key==='/'&&!['INPUT','SELECT'].includes(e.target.tagName)){e.preventDefault();$('query').focus()}
})
const engine=$('engine')
const mobile=/android|iphone|ipad|ipod|quest|oculusbrowser|tablet/i.test(navigator.userAgent)||
 (navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1)
const pcNative=new Option('PlayCanvas · Native 500k','pc500')
engine.add(pcNative,1)
const radOption=new Option('Spark · Streamed RAD','rad')
engine.add(radOption)
const sogOption=new Option('PlayCanvas · Streamed SOG','sog')
engine.add(sogOption)
const fineOption=new Option('PlayCanvas · Fine SOG','fine')
engine.add(fineOption)
const nativeOption=new Option('Spark · Native 500k SPZ','500k')
engine.add(nativeOption)
const requested=new URLSearchParams(location.search).get('renderer')
let preferred=Array.from(engine.options).some(o=>o.value===requested)?requested:null
engine.onchange=()=>{preferred=engine.value;syncURL(false);if(current)openWorld(current)}
async function showComparison(){
 const world=local&&await worldById('c5b843eb-23f7-4bd6-8a11-30f8fca7fefd').catch(()=>null)
 const scene=world?.[10]&&world?.[11]&&world
 $('lodTest').hidden=!scene
 if(!scene)return
 $('lodTitle').textContent=scene[1]
 $('tryFine').hidden=!scene[12]
 $('tryNative').hidden=!scene[13]
 for(const [id,option] of [['trySog',sogOption],['tryFine',fineOption],['tryRad',radOption],['tryNative',nativeOption]]){
  $(id).onclick=()=>{
   option.disabled=option.hidden=false
   preferred=option.value
   syncURL(false)
   openWorld(scene)
  }
 }
}
function creatorLink(name,label){
 const link=el('a',label)
 link.href='?'+new URLSearchParams({creator:name})
 return link
}
async function appendRelated(info,r,ticket){
 const name=r[2]?.trim()
 if(!name)return
 let count,examples
 if(paged){
  try{
   const data=await catalogue(new URLSearchParams({mode:'related',creator:name,id:r[0]}))
   count=data.count;examples=data.rows
  }catch{return}
 }else{
  const worlds=rows.filter(row=>row[2]?.toLowerCase()===name.toLowerCase())
  count=worlds.length
  const others=worlds.filter(row=>row[0]!==r[0])
  examples=others.filter(ready).concat(others.filter(row=>!ready(row))).slice(0,3)
 }
 if(ticket!==epoch||count<2)return
 info.append(el('h4','More from this creator'))
 for(const row of examples){
  const b=el('button',null,'related')
  const preview=el('span',null,'relatedPreview')
  preview.append(icon('image'))
  if(row[8]){
   const image=el('img')
   image.alt='';image.loading='lazy'
   image.onerror=()=>image.replaceWith(icon('image'))
   image.src=media(row,1)
   preview.replaceChildren(image)
  }
  b.append(preview,el('span',row[1]))
  b.onclick=()=>openWorld(row)
  info.append(b)
 }
 info.append(creatorLink(name,'View all '+fmt(count)+' worlds by '+name+' →'))
}
function openWorld(r,offset){
 if(!r)return
 dispose?.();dispose=null
 current=r;const ticket=++epoch,info=$('info'),stage=$('scene')
 radOption.hidden=radOption.disabled=!(local&&r[10])
 sogOption.hidden=sogOption.disabled=!(local&&r[11])
 fineOption.hidden=fineOption.disabled=!(local&&r[12])
 nativeOption.hidden=nativeOption.disabled=!(local&&r[13])
 pcNative.hidden=pcNative.disabled=nativeOption.disabled
 const defaultMode=mobile&&!pcNative.disabled?'pc500':'pc'
 engine.value=preferred??defaultMode
 if(engine.selectedOptions[0]?.disabled){
  preferred=null
  engine.value=defaultMode
  syncURL(false)
 }
 const mode=engine.value
 const native=mode==='pc500'||mode==='500k'
 const streamed=mode==='sog'||mode==='fine'
 $('sogControls').hidden=!streamed
 if(!$('world').open)$('world').showModal()
 history.replaceState(null,'','#'+r[0])
 const i=filtered.findIndex(row=>row[0]===r[0])
 worldOffset=paged?(offset??(i<0?-1:(page-1)*limit+i)):i
 function navigation(){
  $('prev').disabled=worldOffset<=0
  $('next').disabled=worldOffset<0||worldOffset===resultCount()-1
 }
 navigation()
 if(paged&&worldOffset<0){
  const params=catalogueParams()
  params.set('mode','locate');params.set('id',r[0])
  catalogue(params,{favourites:saved}).then(({offset})=>{
   if(ticket===epoch){worldOffset=offset;navigation()}
  }).catch(()=>{})
 }
 $('save').classList.toggle('liked',fav.has(r[0]))
 info.replaceChildren(el('h2',r[1]));stage.replaceChildren()
 if(r[2])info.append(creatorLink(r[2],'@'+r[2]+' ↗'))
 const dl=el('dl')
 for(const [k,v] of [['Input',names[kind(r)]||r[3]],['Model',r[5]],['Created',r[6]],[r[13]?'Full SPZ splats':'Splats',r[9]?fmt(r[9]):''],[r[13]?'Full SPZ size':'File size',bytes(r[7])]])if(v)dl.append(el('dt',k),el('dd',v))
 info.append(dl)
 function link(name,url,ext){const a=el('a',name+' ↓');a.href=url;a.download=r[0]+'.'+ext;info.append(a)}
 if(ready(r))link(r[13]?'Full SPZ':'SPZ',media(r,0),'spz')
 if(local&&r[13])link('500k SPZ','media/'+r[0]+'.500k.spz','500k.spz')
 link('JSON','data/'+r[0]+'.json','json')
 if(r[8])link('WebP',media(r,1),'webp')
 const scale=scaleControl($('worldScale'))
 fetch('data/'+r[0]+'.json').then(x=>x.json()).then(d=>{
  if(ticket!==epoch)return
  scale.setMetadata(d)
  if(ready(r)){
   const sourceLabel=streamed?'SOG bundle · '+bytes(r[mode==='fine'?12:11]):mode==='rad'?'RAD file · '+bytes(r[10]):'Full SPZ'
   dl.append(el('dt','Viewer source'),el('dd',native?'Native 500k SPZ · '+bytes(r[13]):sourceLabel))
   reportSelection(d,dl,local,diagnose)
  }
  appendDescription(info,d)
  const details=el('details');details.append(el('summary','View metadata'))
  details.ontoggle=()=>{if(details.open&&!details.querySelector('pre'))details.append(el('pre',JSON.stringify(d,null,2)))}
  info.append(details)
 }).catch(()=>{if(ticket===epoch)info.append(el('p','Could not load metadata.'))})
 .finally(()=>appendRelated(info,r,ticket))
 $('compare').hidden=!ready(r);$('rates').textContent=''
 $('playbar').hidden=true
 info.parentNode.scrollTop=0
 $('state').textContent=ready(r)?'Loading 3D world…':'Metadata only · No SPZ available'
 if(!ready(r)){if(r[8]){const im=el('img');im.src=media(r,1);stage.append(im)}return}
 const uncover=preview(stage,r[8]&&media(r,1))
 dispose=()=>uncover(true)
 const suffix=mode==='fine'?'.fine.sog':'.sog'
 const source=native?'media/'+r[0]+'.500k.spz':streamed?'media/'+r[0]+suffix+'/lod-meta.json':mode==='rad'?'media/'+r[0]+'.rad':media(r,0)
 if(streamed)$('state').textContent='Loading Streamed SOG…'
 if(mode==='rad')$('state').textContent='Streaming RAD…'
 import(mode==='pc'||mode==='pc500'||streamed?'./view.js':'./spark-view.js').then(({mount})=>{
  if(ticket===epoch){
   const unmount=mount(stage,source,$('reset'),msg=>{
    if(ticket!==epoch)return
    $('state').textContent=msg
    $('playbar').hidden=!!msg
    if(!msg)uncover()
   },mode,scale)
   dispose=()=>{uncover(true);$('worldScale').onclick=null;unmount()}
  }
 }).catch(e=>{if(ticket===epoch)$('state').textContent='Viewer unavailable · '+e.message})
}
async function load(){
 try{
  if(paged){
   try{
    await restore(true)
    $('favcount').textContent=fav.size||''
    readied=true
    if(diagnose)showComparison()
    if(location.hash)openWorld(await worldById(location.hash.slice(1)).catch(()=>null))
    return
   }catch(error){
    if(![404,405,501].includes(error.status))throw error
    paged=false
   }
  }
  const response=await fetch('index.json',{cache:'no-cache'})
  if(!response.ok)throw Error('Catalogue unavailable')
  const data=await response.json()
  if(readied&&($('radio').open||$('world').open||scrollY>100||$('prompts').checked))return
  rows=data.rows;local=data.local
  if(diagnose)showComparison()
  if(!readied&&!local){$('available').value='';$('available').options[0].text='Viewable'}
  $('source').lastChild.textContent=local?'Local archive':'Web archive'
  $('stats').textContent=fmt(rows.filter(ready).length)+(local?' downloaded':' viewable')+'  ·  '+fmt(rows.length)+' catalogued'
  $('favcount').textContent=fav.size||''
  const models=new Set(Array.from($('model').options,x=>x.value))
  for(const m of [...new Set(rows.map(r=>r[5]))].sort())if(m&&!models.has(m))$('model').add(new Option(m,m))
  if(!readied)await restore()
  else filter(true)
  if(!readied&&location.hash)openWorld(rows.find(r=>r[0]===location.hash.slice(1)))
  readied=true
 }catch(e){$('source').lastChild.textContent='Reconnecting…';if(!readied)$('stats').textContent='Waiting for the catalogue…';setTimeout(load,5000)}
}
load()
setInterval(()=>{
 if(local&&readied&&!$('radio').open&&!document.hidden&&!$('world').open&&scrollY<100){
  if(paged)filter(true)
  else load()
 }
},120000)

$('radioOpen').onclick=async()=>{
 clearTimeout(timer)
 $('radioOpen').disabled=true
 try{
  let playlist
  if(paged){
   const params=catalogueParams()
   params.set('mode','radio')
   playlist=(await catalogue(params,{favourites:saved})).rows
  }else{
   await filter(true)
   playlist=filtered.filter(ready)
  }
  if(!playlist.length)return
  const {radio}=await import('./radio.js')
  radio({playlist,media,like,fav,icon,openWorld,exit:()=>{if(saved)filter(true)}})
 }catch(error){$('stats').textContent='Radio unavailable · '+error.message}
 finally{$('radioOpen').disabled=!(paged?hasPlayable:filtered.some(ready))}
}
