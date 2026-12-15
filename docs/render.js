// Draw numeric samples exported from the same Lua used by the scripts.
function makeCard(words=''){
const card=document.createElement('canvas')
card.width=900
card.height=300
const c=card.getContext('2d')
c.scale(3,3)
if(words){
  c.fillStyle='#45248b'
  c.font='bold 54px "Yu Gothic UI",sans-serif'
  c.textAlign='center'
  c.textBaseline='middle'
  c.fillText(words,150,50,290)
  return card
}
const gradient=c.createLinearGradient(0,0,300,100)
gradient.addColorStop(0,'#332274')
gradient.addColorStop(1,'#7f44e8')
c.fillStyle=gradient
c.beginPath()
c.roundRect(0,0,300,100,24)
c.fill()
c.fillStyle='#ebff99'
for(let i=0;i<3;i++){
  c.save()
  c.translate(34+i*15,29)
  c.transform(1,0,-.32,1,0,0)
  c.fillRect(0,0,10,42)
  c.restore()
}
c.fillStyle='white'
c.font='bold 55px Arial'
c.fillText('Motion',94,69)
return card
}
const defaultCard=makeCard()
const lyricCard=makeCard('君の声')
const rad=Math.PI/180
function paintFrame(ctx,frame,card=defaultCard){
  const scale=ctx.canvas.width/1440
  ctx.save()
  ctx.scale(scale,scale)
  ctx.clearRect(0,0,1440,720)
  if(!frame){ctx.restore();return}
  const [[x,y,sx,sy,rx,ry,rz,a],...commands]=frame
  ctx.save()
  ctx.translate(720,360)
  const zoom=ctx.canvas.width>320?2:card===lyricCard?3.9:3
  ctx.scale(zoom,zoom)
  ctx.translate(x,y)
  ctx.rotate(rz*rad)
  ctx.scale(sx*Math.cos(ry*rad),sy*Math.cos(rx*rad))
  ctx.globalAlpha=a
  let rendered=false,number,block=0
  function image(dx=0,dy=0,z=1,alpha=1,angle=0){
    ctx.save()
    ctx.translate(dx,dy)
    ctx.scale(z,z)
    ctx.rotate(angle*rad)
    ctx.globalAlpha*=alpha
    if(number!==undefined){
      ctx.font='bold 44px Arial'
      ctx.textAlign='center'
      ctx.fillStyle='#fff'
      ctx.fillText(number,0,14)
    }else if(block>1){
      const tmp=document.createElement('canvas')
      tmp.width=Math.ceil(300/block)
      tmp.height=Math.ceil(100/block)
      tmp.getContext('2d').drawImage(card,0,0,tmp.width,tmp.height)
      ctx.imageSmoothingEnabled=false
      ctx.drawImage(tmp,-150,-50,300,100)
    }else ctx.drawImage(card,-150,-50,300,100)
    ctx.restore()
  }
  for(const [kind,...args] of commands){
    if(kind===0){
      const [op,v]=args
      if(op===1)ctx.filter='blur('+v*2*scale+'px)'
      if(op===2)ctx.filter='brightness('+v+'%)'
      if(op===3)ctx.filter='hue-rotate('+v+'deg)'
      if(op===4||op===5)ctx.filter='drop-shadow(0 0 '+v*scale+'px #8032ff)'
      if(op===6)block=v
      if(op===7){ctx.beginPath();ctx.arc(0,0,v/2,0,2*Math.PI);ctx.clip()}
      if(op===8)ctx.filter=v?'hue-rotate('+(v>65535?100:-100)+'deg)':'none'
    }else if(kind===1){image(...args);rendered=true}
    else if(kind===3)number=args[0]
    else if(kind===2){
      const [l,b,w,h,x0,y0,xx,xy,yx,yy,opacity]=args
      if(!w||!h)continue
      ctx.save()
      ctx.globalAlpha*=opacity
      ctx.transform(xx/w,xy/w,yx/h,yy/h,x0,y0)
      ctx.drawImage(card,l*3,b*3,w*3,h*3,0,0,w+.15,h+.15)
      ctx.restore()
      rendered=true
    }
  }
  if(!rendered)image()
  ctx.restore()
  ctx.restore()
}

// Use the same readable still for the grid and for the native 20-frame strip.
const probe=document.createElement('canvas')
probe.width=144
probe.height=72
const probeCtx=probe.getContext('2d',{willReadFrequently:true})
function posterIndex(frames,card){
  let best=-1,choice=10
  const limit=card===lyricCard?145:1050
  for(const index of [10,7,13,4,16,2,18,0,19]){
    paintFrame(probeCtx,frames[Math.round((frames.length-1)*index/19)],card)
    const pixels=probeCtx.getImageData(0,0,144,72).data
    let ink=0
    for(let i=3;i<pixels.length;i+=4)ink+=pixels[i]/255
    if(ink>best){best=ink;choice=index}
    if(ink>=limit)break
  }
  return choice
}
