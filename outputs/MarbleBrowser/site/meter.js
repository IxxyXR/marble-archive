// Count application frames. The compositor may present a different rate.
export function meter(){
 const output=document.getElementById('rates')
 let start=0,count=0,vr=false,lastVR='',entered=0,total=0,target=0
 output.textContent=''
 return (immersive,splats,budget=0)=>{
  const now=performance.now()
  if(!start||vr!==immersive||document.hidden&&!immersive||target!==budget){
   target=budget
   start=now;count=0;vr=immersive
   if(vr){entered=now;total=0;lastVR='';output.textContent=''}
   else if(lastVR)output.textContent='Last '+lastVR
   return
  }
  count++
  if(vr)total++
  const ms=now-start
  if(ms<1000)return
  const active=splats>0?' · '+Math.round(splats/1000)+'k active':''
  const label=budget>=1e6?budget/1e6+'M':budget/1000+'k'
  if(vr)lastVR='VR avg '+Math.round(total*1000/(now-entered))+' fps'+active+(budget?' · '+label+' target':'')
  output.textContent=vr?lastVR:Math.round(count*1000/ms)+' fps'+(lastVR?' · Last '+lastVR:active)
  start=now;count=0
 }
}
