// Encode the selected files as a ZIP with stored entries, without a third-party CDN.
function motionZip(files){
  const chunks=[],directory=[]
  const table=Uint32Array.from({length:256},(_,i)=>{
    for(let j=0;j<8;j++)i=i&1?(i>>>1)^0xedb88320:i>>>1
    return i
  })
  let offset=0,centralSize=0
  const encoder=new TextEncoder()
  for(const [name,bytes] of files){
    const filename=encoder.encode('MotionPack-ANM2/'+name)
    let crc=0xffffffff
    for(const b of bytes)crc=(crc>>>8)^table[(crc^b)&255]
    const entry=new DataView(new ArrayBuffer(30))
    entry.setUint32(0,0x04034b50,true)
    entry.setUint16(4,20,true)
    entry.setUint16(6,0x800,true)
    entry.setUint16(12,0x21,true)
    entry.setUint32(14,~crc,true)
    entry.setUint32(18,bytes.length,true)
    entry.setUint32(22,bytes.length,true)
    entry.setUint16(26,filename.length,true)
    const central=new DataView(new ArrayBuffer(46))
    central.setUint32(0,0x02014b50,true)
    central.setUint16(4,20,true)
    new Uint8Array(central.buffer,6,26).set(new Uint8Array(entry.buffer,4))
    central.setUint32(42,offset,true)
    chunks.push(entry,filename,bytes)
    directory.push(central,filename)
    centralSize+=46+filename.length
    offset+=30+filename.length+bytes.length
  }
  const end=new DataView(new ArrayBuffer(22))
  end.setUint32(0,0x06054b50,true)
  end.setUint16(8,files.length,true)
  end.setUint16(10,files.length,true)
  end.setUint32(12,centralSize,true)
  end.setUint32(16,offset,true)
  return new Blob([...chunks,...directory,end],{type:'application/zip'})
}

{
  const modal=$('downloadDialog')
  const chosen=new Set()
  let multiple=false,pack=true,current,shown=[],busy=false,scripts
  const category=$('group'),filter=$('filter'),only=$('only')
  function update(){
    const n=pack?catalog.length:multiple?chosen.size:1
    const zip=multiple&&modal.querySelector('input[value=zip]').checked
    $('picked').textContent=!$('trial').hidden?'42 MB · .au2pkg.zip':multiple?n+' / '+catalog.length+' 件 選択中':pack?'統合版 · 1 ファイル':'.anm2'
    $('save').disabled=busy||!n
    $('save').textContent=busy?'準備中…':zip?'ZIP を保存':pack||multiple?'統合版を保存':'.anm2 を保存'
    $('clear').disabled=!chosen.size
    $('all').disabled=chosen.size===catalog.length
    $('scope').disabled=!shown.length||shown.every(m=>chosen.has(m.id))
  }
  function render(reset=true){
    const query=filter.value
    shown=catalog.filter(m=>(!category.value||m.category===category.value)&&
      (!only.checked||chosen.has(m.id))&&matchesMotion(m,query))
    const scoped=!!(query||category.value||only.checked)
    $('all').hidden=!scoped
    $('all').textContent='全'+catalog.length+'件を選択'
    $('scope').hidden=only.checked
    $('scope').textContent=(query?'検索結果を全選択':category.value?'カテゴリ全選択':'全選択')+' ('+shown.length+')'
    const list=$('choices')
    const prev=list.scrollTop
    list.replaceChildren(...shown.map(m=>{
      const row=document.createElement('label')
      const input=document.createElement('input')
      input.type='checkbox'
      input.value=m.id
      input.checked=chosen.has(m.id)
      const text=document.createElement('span')
      text.textContent=m.name
      const code=document.createElement('code')
      code.textContent=m.id+'.anm2'
      text.append(code)
      const tag=document.createElement('small')
      tag.textContent=m.group
      row.append(input,text,tag)
      return row
    }))
    if(!shown.length){
      const empty=document.createElement('p')
      empty.textContent=only.checked&&!chosen.size?'選択中のスクリプトはありません':'条件に合うスクリプトがありません'
      list.append(empty)
    }
    list.scrollTop=reset?0:prev
    update()
  }
  function mode(key){
    const trial=key==='plugin'
    $('trial').hidden=!trial
    $('plugin').setAttribute('aria-pressed',trial)
    $('save').hidden=trial
    $('pluginDownload').hidden=!trial
    multiple=key==='many'
    pack=key==='pack'
    $('complete').hidden=!pack
    $('pack').setAttribute('aria-pressed',pack)
    $('packName').textContent='全'+catalog.length+'件を1ファイルに統合'
    $('one').setAttribute('aria-pressed',key==='one')
    $('many').setAttribute('aria-pressed',multiple)
    $('multiple').hidden=!multiple
    $('single').hidden=key!=='one'
    $('dlError').textContent=''
    if(multiple)render()
    else update()
  }
  $('downloads').onclick=()=>{
    current=item
    $('motionName').textContent=current.name
    $('motionFile').textContent=current.id+'.anm2'
    if(category.options.length===1){
      for(const cat of [...new Set(catalog.map(m=>m.category))].sort()){
        category.add(new Option(catalog.find(m=>m.category===cat).group,cat))
      }
    }
    category.value=$('category').value
    filter.value=''
    only.checked=false
    mode('pack')
    modal.showModal()
  }
  $('dismiss').onclick=()=>modal.close()
  modal.onclick=e=>{
    if(e.target!==modal)return
    const box=modal.getBoundingClientRect()
    if(e.clientX<box.left||e.clientX>box.right||e.clientY<box.top||e.clientY>box.bottom)modal.close()
  }
  for(const key of ['one','many','pack','plugin'])$(key).onclick=()=>mode(key)
  for(const radio of modal.querySelectorAll('[name=format]'))radio.onchange=update
  filter.oninput=category.onchange=()=>render()
  only.onchange=()=>{
    if(only.checked){category.value='';filter.value=''}
    render()
  }
  $('choices').onchange=e=>{
    const input=e.target
    if(input.checked)chosen.add(input.value)
    else chosen.delete(input.value)
    if(only.checked)render(false)
    else update()
  }
  $('scope').onclick=()=>{for(const m of shown)chosen.add(m.id);render(false)}
  $('all').onclick=()=>{for(const m of catalog)chosen.add(m.id);render(false)}
  $('clear').onclick=()=>{chosen.clear();only.checked=false;render(false)}
  $('save').onclick=async()=>{
    const zip=multiple&&modal.querySelector('input[value=zip]').checked
    const bundled=!zip&&(pack||multiple)
    const selected=pack?catalog:multiple?catalog.filter(m=>chosen.has(m.id)):[current]
    if(!selected.length||busy)return
    busy=true
    update()
    $('dlError').textContent=''
    try{
      if(!scripts){
        const r=await fetch('./scripts.bin?v=3')
        if(!r.ok)throw Error()
        const payload=await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).json()
        if(!catalog.every(m=>payload[m.id]?.startsWith('--script:lua')))throw Error()
        scripts=payload
      }
      const encoder=new TextEncoder()
      const files=bundled?[['@MotionPack.anm2',encoder.encode(selected.map(m=>
        '@'+m.id+'\r\n'+scripts[m.id].trimEnd()+'\r\n\r\n').join(''))]]:
        selected.map(m=>[m.id+'.anm2',encoder.encode(scripts[m.id])])
      const blob=zip?motionZip(files):new Blob([files[0][1]],{type:'application/octet-stream'})
      const link=document.createElement('a')
      link.href=URL.createObjectURL(blob)
      link.download=zip?'MotionPack-ANM2-'+files.length+'.zip':files[0][0]
      document.body.append(link)
      link.click()
      link.remove()
      setTimeout(()=>URL.revokeObjectURL(link.href),60000)
    }catch{
      $('dlError').textContent='ファイルを準備できませんでした。通信環境を確認して再度お試しください。'
    }finally{
      busy=false
      update()
    }
  }
}
