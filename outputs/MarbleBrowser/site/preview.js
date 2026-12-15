// The preview sits above the canvas but below the controls. Never wait for it.
export function preview(stage,url){
 if(!url)return ()=>{}
 const image=new Image()
 image.className='worldPreview'
 image.alt=''
 image.decoding='async'
 image.onerror=()=>image.remove()
 stage.after(image)
 image.src=url
 return (immediate=false)=>{
  if(immediate||!image.complete||!image.naturalWidth||matchMedia('(prefers-reduced-motion: reduce)').matches){
   image.remove()
   return
  }
  const fade=image.animate([{opacity:1},{opacity:0}],{duration:260,easing:'ease-out',fill:'forwards'})
  fade.onfinish=()=>image.remove()
 }
}
