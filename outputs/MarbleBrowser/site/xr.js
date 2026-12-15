import * as pc from './playcanvas.min.mjs'
import {createWalk,entryYaw} from './walk.js'

// Each viewer owns its own button and session. Never request immersion until a user click.
export function connectVR(app,camera,button,{resize,select,step,reset,changed}={}){
 const xr=app.xr,vr=pc.XRTYPE_VR
 const listeners=new AbortController()
 let starting=false,immersive=false,closed=false,overlay,material
 const hint='Left stick: move and strafe. Right stick: turn 45°.'+(step?' Trigger: pause or play. Left grip: previous. A or right grip: next.':'')
 const rig=new pc.Entity('VR movement')
 app.root.addChild(rig)
 camera.reparent(rig)
 let walked=false,glideZ=0,origin=null
 function resetWalk(){
  walked=false;glideZ=0
  rig.setLocalPosition(0,0,0)
  rig.setLocalEulerAngles(0,origin?.yaw??0,0)
  if(origin)rig.translateLocal(-origin.x,-origin.y,-origin.z)
 }
 function align(){
  if(!immersive||origin||xr.session.visibilityState!=='visible')return
  const {x,y,z}=camera.getLocalPosition()
  origin={x,y,z,yaw:entryYaw(camera.getLocalRotation())*180/Math.PI}
  resetWalk()
 }
 function turn(degrees){
  // Pivot around the tracked head even after physically walking away from centre.
  const {x,z}=camera.getLocalPosition()
  rig.translateLocal(x,0,z)
  rig.rotateLocal(0,degrees,0)
  rig.translateLocal(-x,0,-z)
 }
 const walk=createWalk((x,z)=>{walked=true;rig.translateLocal(x,0,z)},turn,step?()=>step(1):null)
 // Manual movement starts at the current glide position and takes over until reset.
 function glide(z){
  if(!immersive||!origin||walked)return
  // Keep the original world-space path and preserve the snap-turn pivot offset.
  rig.translate(0,0,z-glideZ)
  glideZ=z
 }
 const label=button.querySelector('span')
 const error=button.parentElement.querySelector('.xrError')
 const clearError=()=>{error.hidden=true;error.textContent=''}
 const available=()=>{
  button.hidden=closed||!window.isSecureContext||!xr?.isAvailable(vr)
  button.disabled=starting
  button.title=hint
  button.setAttribute('aria-label',immersive?'Exit VR':'Enter VR')
  label.textContent=starting?'Starting…':immersive?'Exit VR':'Enter VR'
 }
 const active=()=>starting||immersive
 function entered(){
  if(closed){xr.end();return}
  starting=false;immersive=true;available()
  app.scene.gsplat.radialSorting=true
  const layer=xr.session.renderState.baseLayer
  if(layer?.fixedFoveation!=null){
   try{layer.fixedFoveation=.3}catch{}
  }
  changed?.(true)
 }
 function ended(){
  starting=false;immersive=false
  if(closed)return
  app.scene.gsplat.radialSorting=false
  origin=null
  resetWalk()
  camera.setLocalPosition(0,0,0);camera.setLocalEulerAngles(0,0,0)
  reset?.()
  if(overlay)overlay.enabled=false
  available()
  changed?.(false)
  requestAnimationFrame(()=>{if(!closed)resize()})
 }
 function failed(reason){
  if(!reason||closed)return
  ended()
  error.textContent='Could not start VR. '+reason.message
  error.hidden=false
 }
 function click(){
  clearError()
  if(immersive){xr.end();return}
  if(starting)return
  starting=true;available()
  try{
   xr.start(camera.camera,vr,pc.XRSPACE_LOCAL,{
    framebufferScaleFactor:.8,callback:failed
   })
  }catch(reason){failed(reason)}
 }
 function fade(opacity){
  if(!immersive)return
  // DOM opacity cannot darken an immersive framebuffer. Draw after the scene in both eyes.
  if(!overlay){
   const layer=new pc.Layer({name:'Radio blackout'})
   app.scene.layers.push(layer)
   camera.camera.layers=[...camera.camera.layers,layer.id]
   overlay=new pc.Entity('Radio blackout')
   material=new pc.StandardMaterial()
   material.useLighting=false
   material.diffuse.set(0,0,0)
   material.emissive.set(0,0,0)
   material.cull=pc.CULLFACE_NONE
   material.depthTest=false;material.depthWrite=false
   material.blendType=pc.BLEND_NORMAL
   material.update()
   overlay.addComponent('render',{type:'plane',layers:[layer.id],material})
   overlay.setLocalPosition(0,0,-.12);overlay.setLocalEulerAngles(90,0,0)
   overlay.setLocalScale(2,2,2);camera.addChild(overlay)
  }
  overlay.enabled=opacity>0
  material.opacity=opacity
  material.update()
 }
 available();clearError()
 button.addEventListener('click',click,{signal:listeners.signal})
 const subscriptions=[
  xr.on('update',align),
  app.on('update',dt=>{if(immersive&&origin)walk(xr.session,camera.getLocalRotation(),dt)}),
  xr.on('available:'+vr,available),xr.on('start',entered),xr.on('end',ended),
  xr.input.on('select',()=>{if(immersive)select?.()}),
  xr.input.on('squeeze',source=>{if(immersive)step?.(source.handedness==='left'?-1:1)})
 ]
 function close(){
  closed=true
  listeners.abort()
  subscriptions.forEach(s=>s.off())
  clearError();button.hidden=true
  if(xr.active)xr.end()
  overlay?.destroy();material?.destroy()
 }
 return {active,close,fade,resetWalk,glide,get hidden(){return immersive&&xr.session?.visibilityState!=='visible'}}
}
