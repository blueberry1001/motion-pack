import React,{useState,useRef,useEffect} from 'react'
import {createRoot} from 'react-dom/client'
import {Folder,FileText,Plus,Search,RefreshCw,X} from 'lucide-react'
import Preview from './Preview'
import './style.css'

async function api(action,data,duration=1000){
  const response=await fetch('/'+action,{method:'POST',headers:{'X-MotionPack':'1','X-Duration':duration},body:data instanceof File?data:JSON.stringify(data)})
  if(!response.ok) throw Error(await response.text())
  return action==='export'?response.blob():response.json()
}

function Import({add,close}){
  const [catalog,set]=useState(null)
  const [error,report]=useState('')
  const [busy,wait]=useState(false)
  const dialog=useRef()
  useEffect(()=>{dialog.current.showModal()},[])
  async function submit(e){
    e.preventDefault()
    const form=new FormData(e.currentTarget)
    report('')
    wait(true)
    try{
      const duration=Number(form.get('duration'))
      if(catalog){
        add(await api('import',{token:catalog.token,ids:form.getAll('ids')}))
      }else if(e.nativeEvent.submitter.value==='local'){
        const file=form.get('file')
        if(!file.name) throw Error('ファイルを選択してください')
        add(await api(file.name.split('.').pop().toLowerCase(),file,duration))
      }else{
        set(await api('catalog',{url:form.get('url').trim(),authorized:form.has('authorized'),duration}))
      }
    }catch(err){report(err.message)}
    finally{wait(false)}
  }
  return <dialog ref={dialog} onCancel={close}>
    <form onSubmit={submit}>
      <div className="bar"><h2>モーションを追加</h2><button type="button" title="閉じる" onClick={close}><X/></button></div>
      <fieldset disabled={busy}>
        {catalog?<>
          {catalog.entries.map(({id,name})=><label key={id}><input type="checkbox" name="ids" value={id}/>{name} · {id}</label>)}
          <button type="button" onClick={()=>{set(null);report('')}}>戻る</button>
          <button className="primary">選択分を追加</button>
        </>:<>
          <label>CSS の長さ (ms) <input type="number" required name="duration" min="1" max="3600000" defaultValue="1000"/></label>
          <input aria-label="URL" name="url" defaultValue="https://motion-reference.takayustudio.jp/"/>
          <label><input type="checkbox" name="authorized"/>取得・変換の許諾を確認しました</label>
          <button className="primary">候補を取得</button>
          <hr/>
          <input type="file" name="file" accept=".json,.css,.zip"/>
          <button value="local">ファイルを追加</button>
        </>}
      </fieldset>
      {busy&&'処理中…'}{error&&<p role="alert">{error}</p>}
    </form>
  </dialog>
}

function App(){
  const [items,list]=useState([])
  const [current,select]=useState(null)
  const [query,search]=useState('')
  const [open,show]=useState(false)
  const [error,report]=useState('')
  useEffect(()=>{api('demo').then(data=>{list(data);select(data[0])}).catch(e=>report(e.message))},[])
  function add(batch){
    const merged=new Map(items.map(m=>[m.id,m]))
    batch.forEach(m=>merged.set(m.id,m))
    list([...merged.values()])
    select(batch[0])
    search('')
    show(false)
    report('')
  }
  async function save(){
    try{
      const blob=await api('export',current.original)
      const link=document.createElement('a')
      link.href=URL.createObjectURL(blob)
      link.download=current.id+'.anm2'
      link.click()
      setTimeout(()=>URL.revokeObjectURL(link.href),30000)
      report('')
    }catch(e){report(e.message)}
  }
  return <>
    <header><strong><em>///</em> MotionPack</strong>
      <button onClick={()=>show(true)}><Folder/>ファイル・URL</button>
      <button disabled={!current} className="primary" onClick={save}><FileText/>.anm2 を保存</button>
    </header>
    <aside>
      <div className="bar"><h2>モーション</h2><button title="追加" onClick={()=>show(true)}><Plus/></button></div>
      <label className="search"><Search/><input type="search" aria-label="検索" value={query} onChange={e=>search(e.target.value)}/></label>
      {items.filter(m=>(m.id+' '+m.name).toLowerCase().includes(query.toLowerCase())).map(item=>
        <button key={item.id} title={item.id} className={item===current?'row primary':'row'} onClick={()=>select(item)}>
          <RefreshCw/><span>{item.name}</span><small>{(item.durationMs/1000).toFixed(2)} s</small>
        </button>)}
      {error&&<p role="alert">{error}</p>}
    </aside>
    {current&&<Preview key={current.original} item={current}/>}
    {open&&<Import close={()=>show(false)} add={add}/>}
  </>
}
createRoot(document.getElementById('root')).render(<App/>)
