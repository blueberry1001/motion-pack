// Same compiled curve representation as gui_preview.py.
function ease(t, curve) {
  if (curve === 0) return t
  if (curve === 1) return Number(t >= 1)
  const [a,b,c,d] = curve
  if (curve.length === 2) {
    const next = a.findIndex(x => x > t)
    if (next < 0) return b.at(-1)
    const i = next - 1
    return b[i] + (b[next]-b[i]) * (t-a[i]) / (a[next]-a[i])
  }
  if (curve.length === 3) return Math.min(Math.floor(t*a)+b,c)/c
  if (t <= 0 || t >= 1) return t
  const cubic = (u,x,y) => 3*u*(1-u)**2*x + 3*u*u*(1-u)*y + u**3
  let low=0, high=1
  for(let i=0;i<28;i++){
    const mid=(low+high)/2
    if(cubic(mid,a,c)<t) low=mid
    else high=mid
  }
  return cubic((low+high)/2,b,d)
}

export function sample(tracks,t){
  const pose={}
  for(const [name,points] of Object.entries(tracks)){
    const j=points.findIndex(([x])=>x>t)
    if(j<0) pose[name]=points.at(-1)[1]
    else {
      const [x,v,curve]=points[j-1], [end,target]=points[j]
      pose[name]=v+(target-v)*ease((t-x)/(end-x),curve)
    }
  }
  return pose
}
