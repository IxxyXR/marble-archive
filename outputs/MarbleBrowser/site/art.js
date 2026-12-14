// Decorative terrain, seeded by world ID. Never presented as a scene capture.
export function artwork(canvas,id){
 const c=canvas.getContext('2d'),w=canvas.width=600,h=canvas.height=340
 let seed=parseInt(id.slice(0,8),16),random=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296)
 const [sky,haze,a,b]=[
 ['#080f23','#304687','#7edefd','#8c75ff'],['#210f27','#90445e','#ffcd83','#fc5a85'],
 ['#041920','#07555a','#9dffe8','#19babc'],['#130d2d','#5b3c90','#dac8ff','#e884f7'],
 ['#1c1620','#783927','#ffcf82','#ff7e48'],['#07152f','#225378','#a0e9ff','#3e95ff'],
 ['#0e1b29','#315568','#ebffbb','#56cca8'],['#101132','#613c7f','#ffb7d1','#9586ff']
 ][seed%8]
 const fog=c.createRadialGradient(130+random()*360,185,10,300,180,365)
 fog.addColorStop(0,haze);fog.addColorStop(1,sky);c.fillStyle=fog;c.fillRect(0,0,w,h)
 c.fillStyle='#fff'
 for(let i=0;i<850;i++){c.globalAlpha=random()**3*.75;c.fillRect(random()*w,random()*h,1.5,1.5)}
 const t=random()*6,u=random()*6,z=random()*6,s=Math.sin
 for(let k=0;k<3;k++){
  const yy=Array.from({length:300},(_,j)=>140+61*k+(38+13*k)*s(j*.014+t+k*2)+25*s(j*.029+u+k)+10*s(j*.068+z+k)+5*s(j*.13+t))
  c.globalAlpha=.83;c.fillStyle=sky;c.beginPath();c.moveTo(0,h);yy.forEach((y,x)=>c.lineTo(x*2,y));c.lineTo(w,h);c.fill()
  for(let l=0;l<46;l++){
   c.globalAlpha=(1-l/47)*.86;c.fillStyle=l<8?a:b
   for(let j=0;j<300;j++){
    const x=j*2+random()*1.4,y=yy[j]+l*(2.6+1.6*s(j*.025+t+l*.012))+random()*3
    if(y>h)continue
    const size=.65+random()*1.25
    c.fillRect(x,y,size,size)
    if(l<5)c.fillRect(x+random()*4,y-random()**3*48,size*.88,size*.88)
   }
  }
 }
 c.globalAlpha=1
}
