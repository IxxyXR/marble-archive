// PlayCanvas unified splats. Widen the projected splats briefly, compensating
// for the extra overlap, with distant detail settling slightly after the foreground.
const focusShader=`
uniform vec2 uReveal;
void modifySplatCenter(inout vec3 center) {}
void modifySplatRotationScale(vec3 original, vec3 center, inout vec4 rotation, inout vec3 scale) {
 if (uReveal.x > 0.0) {
  float depth = dot(center, center);
  float delay = 0.38 * depth / (4.0 + depth);
  float blur = smoothstep(0.0, 0.62, uReveal.x - 0.38 + delay);
  scale *= 1.0 + blur * uReveal.y;
 }
}
void modifySplatColor(vec3 center, inout vec4 color) {
 color.a *= 1.0 - uReveal.x * uReveal.y * 0.36;
}`

export function createReveal(app){
 const reduced=matchMedia('(prefers-reduced-motion: reduce)')
 const params=new Float32Array(2)
 const material=app.scene.gsplat.material
 material.shaderChunks.glsl.set('gsplatModifyVS',focusShader)
 material.setParameter('uReveal',params)
 material.update()
 let pending,start
 app.systems.gsplat.on('frame:ready',(camera,layer,ready)=>{
  if(!pending||!ready)return
  const show=pending
  pending=null
  app.once('postrender',()=>{
   if(params[0])start=performance.now()
   show()
  })
 })
 app.on('update',()=>{
  if(start===undefined)return
  const remaining=Math.max(0,1-(performance.now()-start)/420)
  params[0]=remaining
  if(!remaining)start=undefined
 })
 return show=>{
  pending=show
  start=undefined
  params[0]=reduced.matches?0:1
  params[1]=app.xr.active ? .28 : .85
 }
}
