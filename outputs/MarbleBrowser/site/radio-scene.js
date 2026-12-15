import {connectVR} from './xr.js'
import * as pc from './playcanvas.min.mjs'
import {GSplatSpzResource,parseGzipPayload} from './spz.mjs'

// Prepare CPU data only. Stream the gzip payload rather than retaining a second compressed copy.
export async function prepare(url,signal){
 const response=await fetch(url,{signal})
 if(!response.ok)throw Error('SPZ request failed ('+response.status+')')
 const decoded=response.body.pipeThrough(new DecompressionStream('gzip'),{signal})
 const data=parseGzipPayload(await new Response(decoded).arrayBuffer())
 if(!data.numSplats)throw Error('Empty scene')
 return data
}

// After the archive's X flip, positive local Z is straight ahead. Sample the
// central cone, avoiding a long move through nearby foreground geometry.
function pathLength(data){
 const {positions:p,numSplats:n}=data,scale=1/(1<<data.fractionalBits)
 const val=i=>((p[i]|p[i+1]<<8|p[i+2]<<16)<<8>>8)*scale
 const depths=[]
 for(let j=0;j<n;j+=Math.max(1,Math.floor(n/12000))){
  const i=9*j,z=val(i+6)
  if(z>.04&&Math.abs(val(i))<.32*z+.08&&Math.abs(val(i+3))<.28*z+.08)depths.push(z)
 }
 depths.sort((a,b)=>a-b)
 return depths.length < 16 ? .18 : Math.min(1.15,depths[Math.floor(depths.length*.08)]*.5)
}

export function createScene(container,signal,frame,controls){
 const canvas=document.createElement('canvas')
 container.replaceChildren(canvas)
 const app=new pc.Application(canvas,{graphicsDeviceOptions:{alpha:false,antialias:false}})
 app.graphicsDevice.maxPixelRatio=Math.min(1.5,devicePixelRatio)
 const camera=new pc.Entity('Radio camera')
 camera.addComponent('camera',{nearClip:.015,farClip:1000,fov:72,clearColor:new pc.Color(.014,.022,.03)})
 app.root.addChild(camera)
 const resize=()=>{if(!app.xr.active&&container.clientWidth)app.graphicsDevice.resizeCanvas(container.clientWidth,container.clientHeight)}
 const observer=new ResizeObserver(resize)
 observer.observe(container);resize()
 const keys=new Set()
 let entity,resource,distance=0,yaw=0,pitch=0,drag,lastMove=-Infinity,phase=0,offset=0
 const vr=connectVR(app,camera,document.getElementById('radioVR'),{
  ...controls,resize,
  changed(immersive){phase=0;controls.changed(immersive)},
  reset(){keys.clear();drag=null;dim=phase=offset=yaw=pitch=0;lastMove=-Infinity}
 })
 let dim=0
 function fadeTo(target,ms){
  if(!app.xr.active){dim=target;return new Promise(resolve=>setTimeout(resolve,ms))}
  // Keep stereo transitions short while drawing full-resolution splats in both eyes.
  ms=Math.min(ms,160)
  const start=performance.now(),from=dim
  return new Promise(resolve=>{
   function finish(){
    app.off('update',tick)
    signal.removeEventListener('abort',finish)
    resolve()
   }
   function tick(){
    const t=Math.min(1,(performance.now()-start)/ms)
    if(signal.aborted||!app.xr.active){finish();return}
    dim=from+(target-from)*t
    vr.fade(dim)
    if(t===1)finish()
   }
   app.on('update',tick)
   signal.addEventListener('abort',finish,{once:true})
  })
 }
 function release(){
  entity?.destroy();entity=null
  resource?.destroy();resource=null
 }
 let worldScale=1
 function install(data,factor){
  vr.resetWalk()
  release()
  distance=pathLength(data)
  worldScale=factor
  resource=new GSplatSpzResource(app.graphicsDevice,data,{prepareCenters:true})
  resource.antiAlias=data.antialiased
  entity=new pc.Entity('Radio world')
  entity.setLocalEulerAngles(180,0,0)
  entity.setLocalScale(factor,factor,factor)
  entity.addComponent('gsplat',{unified:true})
  entity.gsplat.resource=resource
  app.root.addChild(entity)
  if(!vr.active()){camera.setPosition(0,0,0);camera.setEulerAngles(0,0,0)}
  yaw=pitch=phase=offset=0;drag=null;lastMove=-Infinity
  keys.clear()
 }
 function manual(){
  lastMove=performance.now()
  const a=camera.getLocalEulerAngles()
  pitch=a.x;yaw=a.y
 }
 function on(node,event,fn){node.addEventListener(event,fn,{signal})}
 on(canvas,'pointerdown',e=>{canvas.setPointerCapture(e.pointerId);manual();drag=e})
 on(canvas,'pointermove',e=>{
  if(vr.active()||!drag||drag.pointerId!==e.pointerId)return
  lastMove=performance.now()
  yaw-=(e.clientX-drag.clientX)*.18
  pitch=Math.max(-88,Math.min(88,pitch-(e.clientY-drag.clientY)*.18))
  camera.setEulerAngles(pitch,yaw,0);drag=e
 })
 on(canvas,'lostpointercapture',()=>{drag=null;lastMove=performance.now()})
 on(canvas,'wheel',e=>{e.preventDefault();if(vr.active())return;manual();camera.translateLocal(0,0,Math.sign(e.deltaY)*.14)})
 on(window,'keydown',e=>{
  if(!e.metaKey&&!e.ctrlKey&&/^(Key[WASDQE]|ShiftLeft)$/.test(e.code))keys.add(e.code)
 })
 on(window,'keyup',e=>keys.delete(e.code))
 on(window,'blur',()=>{keys.clear();drag=null})
 const axis=(a,b)=>Number(keys.has(a))-Number(keys.has(b))
 const target=new pc.Vec3(),rotation=new pc.Quat()
 app.on('update',dt=>{
  const state=frame()
  if(!entity)return
  const speed=Math.min(dt,.08)
  if(vr.active()){
   if(!state||!app.xr.active)return
   // Ease along a shallow horizontal arc. Leave eye height and rotation to tracking.
   phase=(phase+speed/state.duration)%2
   const progress=.5-.5*Math.cos(phase*Math.PI)
   const length=Math.min(.6,distance*worldScale)
   vr.glide(.12*length*Math.sin(Math.PI*progress),-length*progress)
   return
  }
  if(keys.size){
   manual()
   const v=speed*(keys.has('ShiftLeft')?3:1.1)
   camera.translateLocal(axis('KeyD','KeyA')*v,0,axis('KeyS','KeyW')*v)
   camera.translate(0,axis('KeyE','KeyQ')*v,0)
  }
  if(!state||drag||performance.now()-lastMove<5000)return
  // A triangular phase reverses smoothly if the next download is late.
  phase=(phase+speed/state.duration)%2
  offset+=speed
  const travel=distance*(.5-.5*Math.cos(phase*Math.PI))
  const scale=Math.min(1,distance*1.6)
  target.set(scale*.065*Math.sin(offset*.32),scale*.032*Math.sin(offset*.45),-travel).mulScalar(worldScale)
  rotation.setFromEulerAngles(1.1*Math.sin(offset*.29),4.6*Math.sin(offset*.24),0)
  const blend=1-Math.exp(-speed*1.6)
  camera.setPosition(target.lerp(camera.getPosition(),target,blend))
  camera.setRotation(rotation.slerp(camera.getRotation(),rotation,blend))
 })
 app.start()
 return {install,vr,fadeTo,destroy(){vr.close();observer.disconnect();release();app.destroy();canvas.remove()}}
}
