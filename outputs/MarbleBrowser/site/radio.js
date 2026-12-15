import {metricFactor} from './scale.js'
import {prepare,createScene} from './radio-scene.js'

const $=id=>document.getElementById(id)
const wait=ms=>new Promise(done=>setTimeout(done,ms))
function shuffle(rows,last){
 const list=rows.slice()
 for(let i=list.length-1;i>0;i--){
  const j=Math.floor(Math.random()*(i+1))
  ;[list[i],list[j]]=[list[j],list[i]]
 }
 if(list.length>1&&list[0]===last)[list[0],list[1]]=[list[1],list[0]]
 return list
}

export function radio({playlist,media,like,fav,icon,openWorld,exit}){
 const dialog=$('radio'),stage=$('radioScene'),info=$('radioInfo')
 const ctl=new AbortController(),signal=ctl.signal
 const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches
 const fade=reduced?160:640
 let order=shuffle(playlist),index=-1,current=null,player,pending=null,changing=false,paused=false
 let elapsed=0,stamp=0,hiddenTimer,musicURL,notice='',noticeUntil=0,explore=false
 let duration=Number(localStorage.radioSeconds)||12
 let motion=localStorage.radioMotion==null?!reduced:localStorage.radioMotion==='true'
 const failed=new Set()
 let enteredFullscreen=false,waitingForData=false
 const audio=new Audio()
 audio.loop=true;audio.volume=.45
 const on=(node,event,fn)=>node.addEventListener(event,fn,{signal})
 const button=(id,fn)=>on($(id),'click',fn)
 const message=txt=>{$('rstatus').textContent=txt}
 const notify=txt=>{notice=txt;noticeUntil=performance.now()+3000}
 const active=()=>!paused&&info.hidden&&(player?.vr.active()?!player.vr.hidden:!document.hidden)
 function syncMusic(){
  if(!musicURL)return
  if(active())audio.play().catch(()=>{if(!signal.aborted&&!audio.error)notify('Press the music button to resume audio')})
  else audio.pause()
 }
 function wake(){
  dialog.classList.remove('quiet');clearTimeout(hiddenTimer)
  if(active()&&current)hiddenTimer=setTimeout(()=>{if(active())dialog.classList.add('quiet')},3500)
 }
 function toggleInfo(show){
  info.hidden=!show
  $('rinfo').classList.toggle('accent',show)
  if(show&&current){
   const id=current[0]
   info.textContent='Loading world information…'
   fetch('data/'+id+'.json',{signal}).then(r=>r.json()).then(r=>{
    if(!signal.aborted&&current?.[0]===id)info.textContent=[current[1],current[5],current[6],r.text_prompt||r.marble_detail?.generation_input?.prompt?.text_prompt||'No prompt recorded.'].filter(Boolean).join('\n\n')
   }).catch(()=>{if(!signal.aborted)info.textContent='Metadata unavailable.'})
  }
  syncMusic();wake()
 }
 function updateControls(){
  const label=paused?'Play':'Pause'
  $('rplay').replaceChildren(icon(paused?'play':'pause'))
  $('rplay').title=label+' (Space)';$('rplay').setAttribute('aria-label',label)
  $('rmotion').classList.toggle('accent',motion)
  $('rmotion').setAttribute('aria-pressed',motion)
  $('rprev').disabled=changing||index<=0||playlist.length<=1
  $('radioVR').disabled=changing||!current
  $('rnext').disabled=changing||playlist.length<=1
  for(const key of ['rfav','rexplore','rinfo'])$(key).disabled=changing||!current
  $('rfav').classList.toggle('liked',!!current&&fav.has(current[0]))
  $('rsize').textContent=playlist.length.toLocaleString()+(playlist.length===1?' world':' worlds')
  $('rduration').value=String(duration)
 }
 function togglePlay(){
  if(!info.hidden)toggleInfo(false)
  else paused=!paused
  stamp=performance.now();updateControls();syncMusic();wake()
 }
 function prefetch(i){
  if(pending?.i===i)return pending
  pending?.controller.abort()
  if(i===order.length){
   const more=shuffle(playlist,order.at(-1))
   order=order.concat(more)
  }
  const row=order[i],controller=new AbortController()
  const job={i,row,controller,ready:false}
  const timeout=setTimeout(()=>controller.abort(),90000)
  const metadata=fetch('data/'+row[0]+'.json',{signal:AbortSignal.any([controller.signal,AbortSignal.timeout(5000)])})
   .then(r=>r.ok?r.json():null).then(metricFactor).catch(()=>null)
  job.promise=Promise.all([prepare(media(row,0),controller.signal),metadata])
   .then(([data,factor])=>({data,factor})).catch(error=>({error})).finally(()=>{job.ready=true;clearTimeout(timeout)})
  pending=job
  return job
 }
 async function advance(direction){
  if(changing||signal.aborted||!playlist.length||index+direction<0)return
  changing=true;toggleInfo(false);updateControls()
  let i=index+direction
  while(!signal.aborted){
   const job=prefetch(i)
   if(!current)message('Loading world…')
   else if(!job.ready){
    waitingForData=true
    $('rtime').textContent='Preparing next world…'
   }
   const result=await job.promise
   if(signal.aborted)return
   waitingForData=false;pending=null
   if(!result.error){
    if(current&&stage.classList.contains('show')){
     message('');stage.classList.remove('show')
     await player.fadeTo(1,fade)
     if(signal.aborted)return
    }
    try{
     player.install(result.data,result.factor??1)
     current=job.row;index=i;failed.clear()
     $('rtitle').dataset.world=current[0]
     $('rtitle').textContent=current[1]
     $('rby').textContent=[current[2]?'@'+current[2]:'',current[6],current[7]?(current[7]/1e6).toFixed(1)+' MB':''].filter(Boolean).join('  ·  ')
     $('rbar').style.transform='scaleX(0)'
     elapsed=0
     // Give the renderer time to sort before fading the new scene in.
     await wait(220)
     if(signal.aborted)return
     stage.classList.add('show');message('')
     if(player.vr.active())await player.fadeTo(0,fade)
     if(signal.aborted)return
     stamp=performance.now();changing=false;updateControls();wake()
     if(playlist.length>1)prefetch(index+1)
     return
    }catch(error){result.error=error}
   }
   console.warn('Radio could not load',job.row[0],result.error)
   failed.add(job.row[0])
   order.splice(i,1)
   playlist=playlist.filter(row=>row!==job.row)
   if(i<index)index--
   if(!playlist.length||failed.size>=5){
    paused=true;changing=false;syncMusic();updateControls();wake()
    message('Cannot load more worlds. Check the archive or return to the gallery.')
    return
   }
   notify('Skipped an unavailable world')
   if(playlist.length===1&&playlist[0]===current&&stage.classList.contains('show')){
    changing=false;elapsed=0;updateControls();wake();message('');return
   }
   if(direction<0&&i>0)i--
   else if(direction<0){i=index+1;direction=1}
  }
 }
 function frame(){
  const now=performance.now()
  if(changing||!current){stamp=now;return waitingForData&&current&&active()&&motion?{duration}:null}
  if(active())elapsed+=(now-stamp)/1000
  stamp=now
  if(playlist.length===1)elapsed%=duration
  $('rbar').style.transform='scaleX('+Math.min(1,elapsed/duration)+')'
  const text=noticeUntil>now?notice:(!info.hidden?'Info · playback on hold':paused?'Paused':playlist.length===1?'Single world':Math.ceil(Math.max(0,duration-elapsed))+' s')
  if($('rtime').textContent!==text)$('rtime').textContent=text
  if(active()&&elapsed>=duration)advance(1)
  return active()&&motion?{duration}:null
 }
 function finish(){
  if(signal.aborted)return
  ctl.abort();clearTimeout(hiddenTimer)
  if(enteredFullscreen&&document.fullscreenElement===document.documentElement)document.exitFullscreen().catch(()=>{})
  pending?.controller.abort();pending=null
  audio.pause();audio.removeAttribute('src');audio.load()
  if(musicURL)URL.revokeObjectURL(musicURL)
  player?.destroy();stage.classList.remove('show');dialog.classList.remove('quiet')
  $('rfile').value='';$('rmusic').classList.remove('accent');$('rmusic').title='Choose music from this device'
  $('rtime').textContent='';$('rtitle').textContent='';$('rby').textContent=''
  if(dialog.open)dialog.close()
  exit()
  if(explore&&current)openWorld(current)
 }
 on(dialog,'cancel',e=>{e.preventDefault();finish()})
 on(dialog,'close',finish)
 on(document,'visibilitychange',()=>{stamp=performance.now();wake();syncMusic()})
 for(const type of ['pointermove','pointerdown','focusin','wheel'])on(dialog,type,wake)
 button('rclose',finish)
 button('rexplore',()=>{explore=true;finish()})
 button('rinfo',()=>toggleInfo(info.hidden))
 button('rfav',()=>{like(current);updateControls();notify(fav.has(current[0])?'Saved':'Removed from saved')})
 button('rmotion',()=>{motion=!motion;localStorage.radioMotion=motion;updateControls();notify(motion?'Camera movement on':'Camera movement off')})
 button('rprev',()=>advance(-1))
 button('rnext',()=>advance(1))
 button('rplay',togglePlay)
 button('rfull',async()=>{
  try{if(document.fullscreenElement)await document.exitFullscreen();else {await document.documentElement.requestFullscreen();enteredFullscreen=true}}
  catch{notify('Full screen unavailable')}
 })
 on(audio,'error',()=>{
  if(!musicURL)return
  URL.revokeObjectURL(musicURL);musicURL=null;$('rfile').value=''
  $('rmusic').classList.remove('accent');$('rmusic').title='Choose music from this device'
  notify('Audio format unavailable. Choose a different file.')
 })
 button('rmusic',()=>{
  if(!musicURL){$('rfile').click();return}
  if(audio.paused&&active()){syncMusic();return}
  audio.pause();audio.removeAttribute('src');URL.revokeObjectURL(musicURL);musicURL=null
  $('rfile').value='';$('rmusic').classList.remove('accent');$('rmusic').title='Choose music from this device'
 })
 on($('rfile'),'change',()=>{
  const file=$('rfile').files[0];if(!file)return
  musicURL=URL.createObjectURL(file);audio.src=musicURL
  $('rmusic').classList.add('accent');$('rmusic').title='Remove music · '+file.name
  notify(file.name);syncMusic()
 })
 on($('rduration'),'change',()=>{
  const next=Number($('rduration').value)
  elapsed*=next/duration;duration=next;localStorage.radioSeconds=duration
  $('rduration').blur();wake()
 })
 on(window,'keydown',e=>{
  if(e.target.tagName==='SELECT'||e.altKey||e.ctrlKey||e.metaKey||e.repeat)return
  const k={Space:'rplay',ArrowLeft:'rprev',ArrowRight:'rnext',KeyI:'rinfo',KeyF:'rfav',KeyM:'rmotion'}[e.code]
  if(k){e.preventDefault();$(k).click()}
  wake()
 })
 dialog.showModal()
 $('rclose').blur()
 try{
  player=createScene(stage,signal,frame,{
   select:togglePlay,
   step:direction=>{if(playlist.length>1)advance(direction)},
   changed:immersive=>{
    stamp=performance.now()
    if(immersive)toggleInfo(false)
    syncMusic();wake()
   }
  })
  advance(1)
 }catch(e){finish();throw e}
}
