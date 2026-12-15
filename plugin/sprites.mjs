// From the repo root run node plugin/sprites.mjs. No requests to other sites.
import fs from 'node:fs'
import zlib from 'node:zlib'
import {chromium} from 'playwright-core'

const dir='work/sprites'
fs.mkdirSync(dir,{recursive:true})
const catalog=JSON.parse(fs.readFileSync('docs/catalog.json','utf8'))
const browser=await chromium.launch({channel:'msedge',headless:true,args:['--disable-gpu']})
try {
  const page=await browser.newPage()
  await page.addScriptTag({path:'docs/render.js'})
  const posters={}
  let bytes=0
  for(const m of catalog){
    const raw=zlib.gunzipSync(fs.readFileSync('docs/preview/'+m.id+'.bin')).toString()
    const {encoded,poster}=await page.evaluate(({raw,lyric})=>{
      const frames=JSON.parse(raw),art=lyric?lyricCard:defaultCard
      const canvas=document.createElement('canvas'),strip=document.createElement('canvas')
      const w=144,h=72
      canvas.width=w
      canvas.height=h
      strip.width=w*5
      strip.height=h*4
      const dest=strip.getContext('2d')
      dest.fillStyle='#eee9fa'
      dest.fillRect(0,0,strip.width,strip.height)
      for(let n=0;n<20;n++){
        paintFrame(canvas.getContext('2d'),frames[Math.round((frames.length-1)*n/19)],art)
        dest.drawImage(canvas,(n%5)*w,Math.floor(n/5)*h)
      }
      return {encoded:strip.toDataURL().split(',')[1],poster:posterIndex(frames,art)}
    },{raw,lyric:m.tags.includes('文字')})
    posters[m.id]=poster
    const data=Buffer.from(encoded,'base64')
    fs.writeFileSync(dir+'/'+m.id+'.png',data)
    bytes+=data.length
  }
  fs.writeFileSync('work/posters.json',JSON.stringify(posters))
  console.log(catalog.length,bytes)
}finally{await browser.close()}
