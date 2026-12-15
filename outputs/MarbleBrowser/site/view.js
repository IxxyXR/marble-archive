import {connectVR} from './xr.js'
import * as pc from './playcanvas.min.mjs'
import {SpzParser} from './spz.mjs'

import {meter} from './meter.js'
import {sogControls} from './sog-controls.js'

import {createReveal} from './reveal.js'
export function mount(container,url,reset,status,mode,scale){
 const streamed=mode==='sog'||mode==='fine'
 const canvas=document.createElement('canvas')
 container.append(canvas)
 const app=new pc.Application(canvas,{graphicsDeviceOptions:{antialias:false,alpha:false}})
 const reveal=createReveal(app)
 app.graphicsDevice.maxPixelRatio=Math.min(devicePixelRatio,1.5)
 const camera=new pc.Entity('Camera')
 camera.addComponent('camera',{clearColor:new pc.Color(.042,.068,.084),nearClip:.015,farClip:1000,fov:72})
 app.root.addChild(camera)
 const size=()=>{if(!app.xr.active&&container.clientWidth)app.graphicsDevice.resizeCanvas(container.clientWidth,container.clientHeight)}
 const observer=new ResizeObserver(size);observer.observe(container);size()
 const keys=new Set(),controller=new AbortController()
 let yaw=0,pitch=0,drag,dead=false
 function start(){camera.setPosition(0,0,0);yaw=pitch=0;camera.setEulerAngles(0,0,0);keys.clear()}
 const vr=connectVR(app,camera,document.getElementById('worldVR'),{resize:size,reset:start})
 if(streamed)sogControls(app,camera,controller.signal)
 start();reset.onclick=()=>{if(!vr.active())start()}
 function on(node,key,fn){node.addEventListener(key,fn,{signal:controller.signal})}
 on(window,'keydown',e=>{if(!e.metaKey&&!e.ctrlKey)keys.add(e.code)})
 on(window,'keyup',e=>keys.delete(e.code))
 on(window,'blur',()=>keys.clear())
 on(canvas,'pointerdown',e=>{canvas.setPointerCapture(e.pointerId);drag=e})
 on(canvas,'pointerup',()=>drag=null)
 on(canvas,'pointercancel',()=>drag=null)
 on(canvas,'pointermove',e=>{
  if(vr.active()||!drag)return
  yaw-=(e.clientX-drag.clientX)*.18
  pitch=Math.max(-89,Math.min(89,pitch-(e.clientY-drag.clientY)*.18))
  camera.setEulerAngles(pitch,yaw,0);drag=e
 })
 on(canvas,'wheel',e=>{e.preventDefault();if(!vr.active())camera.translateLocal(0,0,Math.sign(e.deltaY)*.15)})
 const axis=(plus,minus)=>Number(keys.has(plus))-Number(keys.has(minus))
 const tick=meter()
 app.on('update',dt=>{
  scale.update(app.xr.session)
  if(asset.loaded)tick(app.xr.active,0,streamed?app.scene.gsplat.splatBudget:0)
  if(vr.active()||!keys.size)return
  const v=Math.min(dt,.08)*(keys.has('ShiftLeft')?4:1.1)
  camera.translateLocal(axis('KeyD','KeyA')*v,0,axis('KeyS','KeyW')*v)
  camera.translate(0,axis('KeyE','KeyQ')*v,0)
 })
 app.loader.getHandler('gsplat').addParser(new SpzParser(app))
 const asset=new pc.Asset('world','gsplat',{url,filename:streamed?'lod-meta.json':'world.spz'})
 app.assets.add(asset)
 asset.on('error',err=>{if(!dead)status('Could not open scene · '+String(err).slice(0,160))})
 asset.ready(()=>{
  if(dead)return
  const entity=new pc.Entity('Marble')
  entity.addComponent('gsplat',{asset,unified:true})
  entity.setLocalEulerAngles(180,0,0)
  scale.bind(f=>entity.setLocalScale(f,f,f))
  app.root.addChild(entity)
  reveal(()=>{if(!dead)status('')})
 })
 app.start()
 app.assets.load(asset)
 return ()=>{dead=true;vr.close();controller.abort();observer.disconnect();reset.onclick=null;asset.unload();app.destroy();canvas.remove()}
}

