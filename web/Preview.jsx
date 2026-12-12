import React, {useEffect, useState} from 'react'
import {Play,Pause,Repeat,RotateCw} from 'lucide-react'
import {sample} from './sample'

export default function Preview({item}){
  const {tracks,name,durationMs:duration}=item
  const [time,seek]=useState(0)
  const [playing,play]=useState(false)
  const [loop,repeat]=useState(false)
  useEffect(()=>{
    if(!playing) return
    const origin=performance.now()-time
    let frame
    function tick(now){
      const elapsed=Math.max(0,now-origin)
      if(elapsed>=duration && !loop){
        seek(duration)
        play(false)
        return
      }
      seek(elapsed%duration)
      frame=requestAnimationFrame(tick)
    }
    frame=requestAnimationFrame(tick)
    return ()=>cancelAnimationFrame(frame)
  },[playing,loop,duration])
  const t=time/duration
  const {x=0,y=0,rotation=0,opacity=1,scale=1,scaleX=1,scaleY=1}=sample(tracks,t)
  const zoom=Math.max(0,scale)
  const keys=new Set(Object.values(tracks).flatMap(points=>points.map(([p])=>p)))
  function scrub(v){
    play(false)
    seek(Math.min(duration,Math.max(0,v)))
  }
  return <main>
    <h1>{name}</h1>
    <section className="stage">
      <span style={{opacity,transform:'translate('+x+'px,'+y+'px) rotate('+rotation+'deg) scale('+zoom*Math.max(0,scaleX)+','+zoom*Math.max(0,scaleY)+')'}}>Motion</span>
    </section>
    <footer>
      <div className="bar">
        <button className="primary" title={playing?'一時停止':'再生'} onClick={()=>{if(time>=duration) seek(0);play(!playing)}}>
          {playing?<Pause fill="currentColor"/>:<Play fill="currentColor"/>}
        </button>
        <label><input type="number" aria-label="再生位置 (ms)" min="0" max={duration} value={Math.round(time)} onChange={e=>scrub(+e.target.value)}/> / {duration} ms</label>
        <button title="繰り返し" aria-pressed={loop} onClick={()=>repeat(!loop)}><Repeat/></button>
        <output><RotateCw/>{rotation.toFixed(1)}°</output>
      </div>
      <div className="line">
        {[...keys].map(p=><i key={p} style={{left:p*100+'%'}}/>)}
        <b style={{left:t*100+'%'}}/>
        <input aria-label="タイムライン" type="range" min="0" max={duration} step="any" value={time} onChange={e=>scrub(+e.target.value)}/>
      </div>
      <div className="ticks">{[0,1,2,3,4].map(i=><span key={i}>{(duration*i/4000).toFixed(2)} s</span>)}</div>
    </footer>
  </main>
}
