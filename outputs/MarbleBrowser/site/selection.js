// Public Marble viewer release rel-69348a0, device-detection-DazeX8Gy
// and splat-files-TSYSujWs. Predict URL selection only, never fetch those URLs.
export function predict(output,touch,ua){
 // The additional X11 fallback in Marble requires Android, already matched here.
 const mobileUA=/android|webos|iphone|ipad|tablet/i.test(ua)
 const mobile=touch&&mobileUA
 const urls=output?.spz_urls||{}
 const first=keys=>keys.find(key=>urls[key])||'none'
 let preview='none',target='unknown'
 if(urls.rad)target='rad'
 else if(Object.keys(urls).length){
  preview=first(['150k','100k'])
  target=first(mobile?['500k','full_res','3m']:['full_res','3m','500k'])
 }else if(output?.ply_url)target='ply'
 return {touch,mobileUA,mobile,preview,target}
}

export function reportSelection(data,dl,local,diagnose){
 const touch='ontouchstart' in window||navigator.maxTouchPoints>0
 const result=predict(data.marble_detail?.generation_output,touch,navigator.userAgent)
 const {mobile,mobileUA,preview,target}=result
 const row=(name,value)=>{
  const dt=document.createElement('dt'),dd=document.createElement('dd')
  dt.textContent=name;dd.textContent=value;dl.append(dt,dd)
  return dd
 }
 const labels={none:'None',unknown:'Unavailable',full_res:'Full SPZ',rad:'RAD',ply:'PLY'}
 const path=[preview,target].filter((v,i)=>i||v!=='none').map(v=>labels[v]||v).join(' → ')
 row('Marble prediction',(mobile?'Mobile':'Desktop')+' · '+path)
 if(!diagnose)return
 console.info('[Marble selection]',result)
 row('Touch support',touch?'Yes':'No')
 row('Mobile identifier',mobileUA?'Yes':'No')
 if(!local)return
 const note=row('Diagnostic','Sending…')
 const fields=[touch?'touch':'no-touch',mobileUA?'mobile-UA':'other-UA',mobile?'mobile':'desktop',preview,target]
 fetch('diagnostics',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(fields)})
  .then(response=>{note.textContent=response.status===204?'Logged on PC':'Browser console only'})
  .catch(()=>{note.textContent='Browser console only'})
}
