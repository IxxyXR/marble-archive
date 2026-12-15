// Inverse yaw of the headset's forward vector projected onto the floor.
export function entryYaw(q){
 const x=-2*(q.x*q.z+q.w*q.y),z=2*(q.x*q.x+q.y*q.y)-1
 return Math.hypot(x,z)>.05?Math.atan2(x,-z):0
}

// Translate the camera's parent so the headset still owns the local pose.
export function createWalk(move,turn,next){
 let forwardX=0,forwardZ=-1,turned=false,held=false
 return (session,q,dt)=>{
  if(!session||session.visibilityState!=='visible')return
  let left,stick=0,pressed=false
  for(const input of session.inputSources){
   if(input.gamepad?.mapping!=='xr-standard')continue
   if(input.handedness==='right'){
    stick=input.gamepad.axes[2]??0
    pressed=!!input.gamepad.buttons[4]?.pressed
   }else if(input.handedness==='left')left=input.gamepad.axes
  }
  if(pressed&&!held)next?.()
  held=pressed
  // Require a return to centre between turns, even when the stick is held.
  if(Math.abs(stick)<.3)turned=false
  if(!turned&&Math.abs(stick)>.7){
   turn(stick>0?-45:45)
   turned=true
  }
  if(left?.length>=4){
   // WebXR reserves axes 0 and 1 for the touchpad.
   const axes=left
   const right=axes[2],forward=-axes[3]
   const length=Math.hypot(right,forward)
   if(!(length>.15))return
   // Project local -Z onto the floor. Retain heading when looking straight up or down.
   const x=-2*(q.x*q.z+q.w*q.y),z=2*(q.x*q.x+q.y*q.y)-1
   const horizontal=Math.hypot(x,z)
   if(horizontal>.05){forwardX=x/horizontal;forwardZ=z/horizontal}
   const speed=1.1*(Math.min(length,1)-.15)/.85
   const distance=speed*Math.min(.08,Math.max(0,dt))/length
   move((forwardX*forward-forwardZ*right)*distance,(forwardZ*forward+forwardX*right)*distance)
   return
  }
 }
}
