const $=id=>document.getElementById(id)
const ctx=$('view').getContext('2d')
const card=document.createElement('canvas')
card.width=900
card.height=300
const c=card.getContext('2d')
c.scale(3,3)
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
let catalog=[],item,frames=[],raf
const rad=Math.PI/180
function draw(){
  const t=Number($('time').value)
  $('clock').textContent=t+' / '+item.ms+' ms'
  ctx.clearRect(0,0,1440,720)
  if(!frames.length)return
  const [[x,y,sx,sy,rx,ry,rz,a],...commands]=frames[Math.round(t/item.ms*(frames.length-1))]
  ctx.save()
  ctx.translate(720,360)
  ctx.scale(2,2)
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
      if(op===1)ctx.filter='blur('+v*2+'px)'
      if(op===2)ctx.filter='brightness('+v+'%)'
      if(op===3)ctx.filter='hue-rotate('+v+'deg)'
      if(op===4||op===5)ctx.filter='drop-shadow(0 0 '+v+'px #8032ff)'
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
}
function pause(){
  cancelAnimationFrame(raf)
  raf=0
  $('play').textContent='再生'
}
$('play').onclick=()=>{
  if(raf)return pause()
  const start=performance.now()
  const offset=+$('time').value===item.ms?0:+$('time').value
  function tick(now){
    $('time').value=Math.min(item.ms,(now-start+offset)%(item.ms+550))
    draw()
    raf=requestAnimationFrame(tick)
  }
  $('play').textContent='停止'
  raf=requestAnimationFrame(tick)
}
$('time').oninput=()=>{pause();draw()}
$('copy').onclick=async()=>{
  const filename=$('filename').textContent
  try{
    await navigator.clipboard.writeText(filename)
    $('copy').textContent='コピー済み'
    setTimeout(()=>$('copy').textContent='名前をコピー',1300)
  }catch{
    const range=document.createRange()
    range.selectNodeContents($('filename'))
    const selection=getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
    $('status').textContent='選択したファイル名をコピーしてください'
  }
}
function list(){
  const query=$('search').value.trim().toLowerCase().split('#motion=').pop()
  const rows=catalog.filter(m=>(!$('category').value||m.category===$('category').value)&&
     (m.name+' '+m.id+'.anm2').toLowerCase().includes(query))
  $('count').textContent=rows.length+' 件'
  $('rows').replaceChildren(...rows.map(m=>{
    const a=document.createElement('a')
    a.href='#motion='+m.id
    a.textContent=m.name
    const code=document.createElement('code')
    code.textContent=m.id+'.anm2'
    a.append(code)
    if(item===m)a.setAttribute('aria-current','true')
    return a
  }))
  if(!rows.length)$('rows').textContent='該当するスクリプトがありません'
  return rows
}
function search(){
  const query=$('search').value.trim().toLowerCase()
  if(query.includes('#motion='))$('category').value=''
  const rows=list()
  const match=rows.find(m=>m.id===query.split('#motion=').pop().replace(/\.anm2$/,''))
  if(match||rows.length===1)location.hash='motion='+(match||rows[0]).id
}
$('search').oninput=search
$('category').onchange=search
async function select(){
  const id=location.hash.slice(1).replace(/^motion=/,'').replace(/\.anm2$/,'')
  const m=catalog.find(o=>o.id===id)||catalog[0]
  item=m
  $('downloads').disabled=false
  pause()
  frames=[]
  $('copy').textContent='名前をコピー'
  $('title').textContent=m.name
  $('filename').textContent=m.id+'.anm2'
  $('source').href='https://motion-reference.takayustudio.jp/#motion='+m.id
  $('params').replaceChildren(...m.params.map(s=>{
    const node=document.createElement('span')
    node.textContent=s
    return node
  }))
  $('time').max=m.ms
  $('time').value=m.ms*.55
  $('play').disabled=true
  $('status').textContent=id&&m.id!==id?'指定された名前が見つからないため先頭を表示しています':''
  document.title=m.id+'.anm2 · MotionPack Studio'
  draw()
  list()
  const current=$('rows').querySelector('[aria-current]')
  if(current)current.scrollIntoView({block:'nearest'})
  try{
    const response=await fetch('./preview/'+m.id+'.bin')
    if(!response.ok)throw Error()
    const data=await new Response(response.body.pipeThrough(new DecompressionStream('gzip'))).json()
    if(item!==m)return
    frames=data
    $('play').disabled=false
    draw()
    if(!matchMedia('(prefers-reduced-motion: reduce)').matches){
      $('time').value=0
      $('play').click()
    }
  }catch{
    if(item===m)$('status').textContent='簡易プレビューを読み込めません。参照デモのリンクから確認できます。'
  }
}
fetch('./catalog.json').then(r=>r.json()).then(data=>{
  catalog=data
  for(const cat of [...new Set(data.map(m=>m.category))].sort())$('category').add(new Option(cat,cat))
  window.onhashchange=select
  select()
}).catch(()=>$('status').textContent='一覧の読み込みに失敗しました')
