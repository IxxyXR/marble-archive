// Translate the camera's parent so the headset still owns the local pose.
export function createWalk(move){
 let forwardX=0,forwardZ=-1
 return (session,q,dt)=>{
  if(!session||session.visibilityState!=='visible')return
  for(const input of session.inputSources){
   if(input.handedness!=='left'||input.gamepad?.mapping!=='xr-standard')continue
   // WebXR reserves axes 0 and 1 for the touchpad.
   const axes=input.gamepad.axes
   if(axes.length<4)continue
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
