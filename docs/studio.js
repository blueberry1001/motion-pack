const $=id=>document.getElementById(id)
const ctx=$('view').getContext('2d')
let catalog=[],item,frames=[],raf
function draw(){
  const t=Number($('time').value)
  $('clock').textContent=t+' / '+item.ms+' ms'
  paintFrame(ctx,frames[Math.round(t/item.ms*(frames.length-1))],sampleCard)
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
let group='',sampleCard=defaultCard
let favorites=new Set()
try{favorites=new Set(JSON.parse(localStorage.getItem('motion-stars')||'[]'))}catch{}
const reduced=matchMedia('(prefers-reduced-motion: reduce)')
const previews=new Map()
function previewData(m){
  if(previews.has(m.id))return previews.get(m.id)
  const request=fetch('./preview/'+m.id+'.bin').then(r=>{
    if(!r.ok)throw Error()
    return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).json()
  }).catch(e=>{previews.delete(m.id);throw e})
  previews.set(m.id,request)
  if(previews.size>24)previews.delete(previews.keys().next().value)
  return request
}
function normalize(value){
  return value.normalize('NFKC').toLowerCase().replace(/[ァ-ヶ]/g,c=>String.fromCharCode(c.charCodeAt(0)-96))
}
function matchesMotion(m,value){
  const q=normalize(value.trim()).split('#motion=').pop()
  if(!q)return true
  if(!m.searchText)m.searchText=normalize([m.name,m.id+'.anm2',m.category,m.group,...m.tags,...m.params].join(' '))
  return q.split(/\s+/).every(term=>m.searchText.includes(term))
}
let hoverFrame
function animateCard(el,active){
  const canvas=el.querySelector('canvas')
  cancelAnimationFrame(hoverFrame)
  if(!canvas.samples)return
  const frames=canvas.samples
  const start=performance.now()
  function tick(now){
    const time=active?Math.min(1,((now-start)%(canvas.ms+300))/canvas.ms):canvas.poster
    paintFrame(canvas.getContext('2d'),frames[Math.round(time*(frames.length-1))],canvas.art)
    if(active&&el.isConnected&&canvas.samples)hoverFrame=requestAnimationFrame(tick)
  }
  tick(start)
}
const visible=new IntersectionObserver(entries=>{
  for(const {target:canvas,isIntersecting} of entries){
    canvas.inView=isIntersecting
    if(!isIntersecting){canvas.samples=null;continue}
    const m=canvas.motion
    previewData(m).then(frames=>{
      if(!canvas.inView||!canvas.isConnected)return
      canvas.samples=frames
      canvas.ms=Math.max(700,Math.min(m.ms,2500))
      canvas.art=m.tags.includes('文字')?lyricCard:defaultCard
      canvas.poster=posterIndex(frames,canvas.art)/19
      paintFrame(canvas.getContext('2d'),frames[Math.round(canvas.poster*(frames.length-1))],canvas.art)
      if(!reduced.matches&&canvas.parentNode.matches(':hover'))animateCard(canvas.parentNode,true)
    }).catch(()=>{canvas.hidden=true})
  }
},{root:$('rows')})
function markCurrent(scroll){
  const old=$('rows').querySelector('[aria-current]')
  if(old)old.removeAttribute('aria-current')
  const current=$('card-'+item.id)
  if(current){
    current.setAttribute('aria-current','true')
    if(scroll)current.scrollIntoView({block:'nearest'})
  }
  const selected=favorites.has(item.id)
  $('favorite').textContent=selected?'★':'☆'
  $('favorite').setAttribute('aria-pressed',selected)
  $('favorite').setAttribute('aria-label',selected?'お気に入りから削除':'お気に入りに追加')
}
function list(){
  const rows=catalog.filter(m=>(!$('category').value||m.category===$('category').value)&&
    (!group||(group==='★'?favorites.has(m.id):m.tags.includes(group)))&&matchesMotion(m,$('search').value))
  $('count').textContent=rows.length+' 件'
  visible.disconnect()
  cancelAnimationFrame(hoverFrame)
  $('rows').replaceChildren(...rows.map(m=>{
    const a=document.createElement('a')
    a.id='card-'+m.id
    a.href='#motion='+m.id
    a.title=m.name+' · '+m.id+'.anm2'
    const canvas=document.createElement('canvas')
    canvas.width=320
    canvas.height=160
    canvas.motion=m
    const name=document.createElement('span')
    name.textContent=m.name
    const code=document.createElement('code')
    code.textContent=m.id+'.anm2'
    a.append(canvas,name,code)
    if(!reduced.matches){
      a.onmouseenter=a.onfocus=()=>animateCard(a,true)
      a.onmouseleave=a.onblur=()=>animateCard(a,false)
    }
    visible.observe(canvas)
    return a
  }))
  $('rows').scrollTop=0
  if(!rows.length){
    const p=document.createElement('div')
    p.className='empty'
    p.textContent=group==='★'&&!favorites.size?'☆ でお気に入りに追加できます':'条件に合うモーションがありません'
    $('rows').append(p)
  }
  if(item)markCurrent(false)
  return rows
}
function switchGroup(key){
  group=key
  for(const button of $('quick').children)button.setAttribute('aria-pressed',button.dataset.group===group)
}
$('quick').onclick=e=>{
  if(e.target.dataset.group===undefined)return
  switchGroup(e.target.dataset.group)
  $('category').value=''
  list()
}
$('favorite').onclick=()=>{
  if(!item)return
  if(favorites.has(item.id))favorites.delete(item.id)
  else favorites.add(item.id)
  try{localStorage.setItem('motion-stars',JSON.stringify([...favorites]))}catch{}
  if(group==='★')list()
  markCurrent(false)
}
function search(){
  const query=$('search').value.trim().toLowerCase()
  if(query.includes('#motion=')||query.endsWith('.anm2')){
    $('category').value=''
    switchGroup('')
  }
  const rows=list()
  const match=rows.find(m=>m.id===query.split('#motion=').pop().replace(/\.anm2$/,''))
  if(match||rows.length===1)location.hash='motion='+(match||rows[0]).id
}
$('search').oninput=search
$('category').onchange=()=>{switchGroup('');list()}
function updateCard(){
  if(!item)return
  sampleCard=$('words').value?makeCard($('words').value):item.tags.includes('文字')?lyricCard:defaultCard
  draw()
}
$('words').oninput=updateCard
$('resetText').onclick=()=>{$('words').value='';updateCard()}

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
  $('path').textContent='MotionPack / '+m.group
  updateCard()
  markCurrent(true)
  try{
    const data=await previewData(m)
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
fetch('./catalog.json?v=3').then(r=>r.json()).then(data=>{
  catalog=data
  for(const cat of [...new Set(data.map(m=>m.category))].sort())$('category').add(new Option(data.find(m=>m.category===cat).group,cat))
  list()
  window.onhashchange=select
  select()
}).catch(()=>$('status').textContent='一覧の読み込みに失敗しました')
