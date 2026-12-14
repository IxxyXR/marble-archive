// Count application frames. The compositor may present a different rate.
export function meter(){
 const output=document.getElementById('rates')
 let start=0,count=0,vr=false,lastVR='',entered=0,total=0
 output.textContent=''
 return (immersive,splats)=>{
  const now=performance.now()
  if(!start||vr!==immersive||document.hidden&&!immersive){
   start=now;count=0;vr=immersive
   if(vr){entered=now;total=0;lastVR=''}
   else if(lastVR)output.textContent='Last '+lastVR
   return
  }
  count++
  if(vr)total++
  const ms=now-start
  if(ms<1000)return
  const active=splats>0?' · '+Math.round(splats/1000)+'k active':''
  if(vr)lastVR='VR avg '+Math.round(total*1000/(now-entered))+' fps'+active
  output.textContent=vr?lastVR:Math.round(count*1000/ms)+' fps'+(lastVR?' · Last '+lastVR:active)
  start=now;count=0
 }
}
