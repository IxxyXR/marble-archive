export function metricFactor(metadata){
 for(const world of [metadata?.marble_detail,metadata?.marble,metadata]){
  const value=world?.generation_output?.semantics_metadata?.metric_scale_factor
  if(Number.isFinite(value)&&value>0)return value
 }
 return null
}

// Scale only the world around the source camera. XR tracking stays in metres.
export function scaleControl(button){
 let factor=null,metric=true,held=false,apply
 button.hidden=true
 function sync(){
  const enabled=metric!==held
  apply?.(enabled?factor??1:1)
  button.hidden=factor===null||factor===1
  if(button.hidden)return
  button.textContent=(enabled?'Metric ×'+Number(factor.toPrecision(4)):'Original ×1')
  button.setAttribute('aria-pressed',String(enabled))
 }
 button.onclick=()=>{metric=!metric;sync()}
 return {
  setMetadata(data){factor=metricFactor(data);sync()},
  bind(fn){apply=fn;sync()},
  update(session){
   let pressed=false
   if(factor&&session?.visibilityState==='visible'){
    for(const source of session.inputSources){
     if(source.handedness==='right'&&source.gamepad?.mapping==='xr-standard'){
      pressed=!!source.gamepad.buttons[5]?.pressed
      break
     }
    }
   }
   if(held!==pressed){held=pressed;sync()}
  }
 }
}
