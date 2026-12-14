import * as pc from './playcanvas.min.mjs'

// Render a short label in the headset because the DOM controls disappear in VR.
function makeLabel(app,camera){
 const canvas=document.createElement('canvas')
 canvas.width=512;canvas.height=96
 const ctx=canvas.getContext('2d')
 const texture=new pc.Texture(app.graphicsDevice,{width:512,height:96,mipmaps:false})
 const layer=new pc.Layer({name:'SOG budget label'})
 app.scene.layers.push(layer)
 camera.camera.layers=[...camera.camera.layers,layer.id]
 const material=new pc.StandardMaterial()
 material.useLighting=false
 material.emissive.set(1,1,1)
 material.emissiveMap=texture
 material.diffuse.set(0,0,0)
 material.depthTest=false;material.depthWrite=false
 material.cull=pc.CULLFACE_NONE
 material.update()
 const panel=new pc.Entity('Budget')
 panel.addComponent('render',{type:'plane',layers:[layer.id],material})
 panel.setLocalScale(.65,1,.122)
 panel.setLocalPosition(0,-.32,-1.5)
 panel.setLocalEulerAngles(90,0,0)
 camera.addChild(panel)
 return {
  show(text){
   ctx.fillStyle='#0c2728';ctx.fillRect(0,0,512,96)
   ctx.font='600 46px system-ui';ctx.textAlign='center'
   ctx.fillStyle='#ceffed';ctx.fillText(text,256,64)
   texture.setSource(canvas)
   panel.enabled=true
  },
  hide(){panel.enabled=false},
  destroy(){panel.destroy();material.destroy();texture.destroy()}
 }
}

export function sogControls(app,camera,signal){
 const get=id=>document.getElementById(id)
 const budget=get('sogBudget'),angle=get('sogAngle'),behind=get('sogBehind')
 const params=app.scene.gsplat
 function apply(){
  params.splatBudget=Number(budget.value)
  params.lodUpdateAngle=parseFloat(angle.value)
  params.lodBehindPenalty=parseFloat(behind.value)
  params.dirty=true
 }
 for(const control of [budget,angle,behind])control.addEventListener('change',apply,{signal})
 apply()
 let label,until=0,held=false
 const update=app.on('update',()=>{
  const session=app.xr.session
  if(!session||session.visibilityState!=='visible'){
   if(until){label.hide();until=0}
   held=false
   return
  }
  let pressed=false
  for(const source of session.inputSources){
   if(source.handedness==='right'&&source.gamepad?.mapping==='xr-standard')
    pressed=!!source.gamepad.buttons[4]?.pressed
  }
  if(pressed&&!held){
   budget.selectedIndex=(budget.selectedIndex+1)%budget.options.length
   apply()
   label??=makeLabel(app,camera)
   label.show('SOG budget · '+budget.selectedOptions[0].text)
   until=performance.now()+1600
  }
  held=pressed
  if(until&&performance.now()>until){label.hide();until=0}
 })
 signal.addEventListener('abort',()=>{update.off();label?.destroy()},{once:true})
}
