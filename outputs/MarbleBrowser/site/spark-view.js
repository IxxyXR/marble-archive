import {WebGLRenderer,Scene,Group,PerspectiveCamera,Color,SparkRenderer,SplatMesh} from './spark.min.mjs'
import {createWalk,entryYaw} from './walk.js'
import {meter} from './meter.js'

export function mount(container,url,reset,status,mode,scale){
 const renderer=new WebGLRenderer({antialias:false,alpha:false})
 const canvas=renderer.domElement,scene=new Scene(),camera=new PerspectiveCamera(72,1,.015,1000)
 scene.background=new Color(0x0b1115)
 const spark=new SparkRenderer({renderer})
 scene.add(spark)
 const rig=new Group()
 rig.add(camera);scene.add(rig)
 function translate(x,z){rig.translateX(x);rig.translateZ(z)}
 const walk=createWalk(translate,degrees=>{
  const [left,right]=xr.getCamera().cameras
  const {x,z}=left&&right?head.lerpVectors(left.position,right.position,.5):camera.position
  translate(x,z)
  rig.rotateY(degrees*Math.PI/180)
  translate(-x,-z)
 })
 const head=camera.position.clone()
 const controller=new AbortController(),{signal}=controller
 const on=(node,event,fn)=>node.addEventListener(event,fn,{signal})
 const tick=meter(),keys=new Set(),xr=renderer.xr,button=document.getElementById('worldVR')
 const label=button.querySelector('span'),error=button.parentElement.querySelector('.xrError')
 let mesh,drag,session,last=0,ready=false,aligned=false,shown=false
 function home(){
  aligned=false
  rig.position.set(0,0,0)
  rig.rotation.set(0,0,0)
  camera.position.set(0,0,0);camera.rotation.set(0,0,0,'YXZ')
  keys.clear();drag=null
 }
 home()
 reset.onclick=()=>{if(!session)home()}
 function resize(){
  if(session||signal.aborted||!container.clientHeight)return
  const w=container.clientWidth,h=container.clientHeight
  renderer.setSize(w,h,false)
  camera.aspect=w/h;camera.updateProjectionMatrix()
 }
 renderer.setPixelRatio(Math.min(devicePixelRatio,1.5))
 container.append(canvas)
 const observer=new ResizeObserver(resize)
 observer.observe(container);resize()
 xr.enabled=true
 xr.setReferenceSpaceType('local')
 xr.setFramebufferScaleFactor(.8*renderer.getPixelRatio()/devicePixelRatio)
 xr.setFoveation(.3)
 function showVR(){
  button.disabled=false
  label.textContent=session?'Exit VR':'Enter VR'
  button.setAttribute('aria-label',label.textContent)
  button.title='Left stick: move and strafe. Right stick: turn 45°.'
 }
 button.hidden=true;error.hidden=true;showVR()
 navigator.xr?.isSessionSupported('immersive-vr').then(ok=>{
  if(!signal.aborted)button.hidden=!ok
 }).catch(()=>{})
 on(button,'click',async()=>{
  if(session){await session.end();return}
  button.disabled=true;error.hidden=true
  try{
   const next=await navigator.xr.requestSession('immersive-vr')
   if(signal.aborted){await next.end();return}
   session=next;home()
   next.addEventListener('end',()=>{
    session=null
    if(!signal.aborted){home();showVR();requestAnimationFrame(resize)}
   },{once:true})
   await xr.setSession(next)
   if(!signal.aborted)showVR()
  }catch(e){
   session?.end().catch(()=>{})
   if(signal.aborted)return
   error.textContent='Could not enter VR · '+e.message;error.hidden=false;showVR()
  }
 })
 on(window,'keydown',e=>{if(!e.metaKey&&!e.ctrlKey)keys.add(e.code)})
 on(window,'keyup',e=>keys.delete(e.code))
 on(window,'blur',()=>keys.clear())
 on(canvas,'pointerdown',e=>{canvas.setPointerCapture(e.pointerId);drag=e})
 on(canvas,'pointerup',()=>drag=null)
 on(canvas,'pointercancel',()=>drag=null)
 on(canvas,'pointermove',e=>{
  if(session||!drag)return
  const r=Math.PI/180,rot=camera.rotation
  rot.y-=(e.clientX-drag.clientX)*.18*r
  rot.x=Math.max(-89*r,Math.min(89*r,rot.x-(e.clientY-drag.clientY)*.18*r))
  drag=e
 })
 on(canvas,'wheel',e=>{e.preventDefault();if(!session)camera.translateZ(Math.sign(e.deltaY)*.15)})
 const axis=(a,b)=>Number(keys.has(a))-Number(keys.has(b))
 renderer.setAnimationLoop((time,frame)=>{
  if(!ready||signal.aborted)return
  scale.update(session)
  const dt=Math.max(0,Math.min(.08,(time-last)/1000))
  if(xr.isPresenting){
   if(!aligned&&session?.visibilityState==='visible'){
    const pose=frame?.getViewerPose(xr.getReferenceSpace())
    if(!pose)return
    const {position,orientation}=pose.transform
    rig.rotation.y=entryYaw(orientation)
    translate(-position.x,-position.z)
    rig.position.y=-position.y
    aligned=true
   }
   if(aligned)walk(session,xr.getCamera().quaternion,dt)
  }
  const v=dt*(keys.has('ShiftLeft')?4:1.1)
  last=time
  if(!session&&keys.size){
   camera.translateX(axis('KeyD','KeyA')*v)
   camera.translateZ(axis('KeyS','KeyW')*v)
   camera.position.y+=axis('KeyE','KeyQ')*v
  }
  renderer.render(scene,camera)
  if(!shown&&spark.activeSplats){shown=true;status('')}
  if(spark.activeSplats)tick(xr.isPresenting,spark.activeSplats)
 })
 async function load(){
  if(mode==='rad'){
   mesh=new SplatMesh({url:new URL(url,document.baseURI).href,paged:true})
  }else{
   const response=await fetch(url,{signal})
   if(!response.ok)throw Error('HTTP '+response.status)
   const fileBytes=await response.arrayBuffer()
   if(signal.aborted)return
   status(mode==='lod'?'Building level of detail…':'Preparing splats…')
   mesh=new SplatMesh({fileBytes,fileName:'world.spz',lod:mode==='lod'})
  }
  await mesh.initialized
  if(signal.aborted){mesh.dispose();return}
  mesh.rotation.x=Math.PI
  scale.bind(f=>mesh.scale.setScalar(f))
  scene.add(mesh);ready=true
 }
 load().catch(e=>{if(!signal.aborted)status('Spark could not open scene · '+e.message)})
 return ()=>{
  controller.abort();observer.disconnect();renderer.setAnimationLoop(null)
  reset.onclick=null;button.hidden=true;error.hidden=true
  session?.end().catch(()=>{})
  if(ready)mesh.dispose()
  spark.dispose();renderer.dispose();canvas.remove()
 }
}
