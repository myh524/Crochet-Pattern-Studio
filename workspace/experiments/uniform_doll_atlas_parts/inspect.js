// Only use the workshop file input, selection/solo buttons and camera.
const studio=window.__crochetStudio
const range=a=>[Math.min(...a),Math.max(...a)]
function measure(r) {
  const m=r.mesh,axes=[0,1,2].map(k=>Array.from(m.positions.filter((_,i)=>i%3===k)))
  const box=axes.map(range), size=box.map(([a,b])=>b-a)
  const rows=r.parsed.rounds.map((q,k)=>{
    let idx=axes[0].map((_,i)=>i).filter(i=>m.vertexRounds[i]===k&&!m.foundationVertices[i])
    return {in:q.totalConsumed,out:q.totalProduced,colors:[...new Set(q.ops.map(o=>o.color))], y:idx.reduce((s,i)=>s+axes[1][i],0)/idx.length-box[1][0],
      width:range(idx.map(i=>axes[0][i])).reduce((a,b)=>b-a),depth:range(idx.map(i=>axes[2][i])).reduce((a,b)=>b-a)}
  })
  const edges=new Map()
  for(let i=0;i<m.triangles.length;i+=3)for(let j=0;j<3;j++) {
    const a=m.triangles[i+j],b=m.triangles[i+(j+1)%3],key=Math.min(a,b)+'_'+Math.max(a,b)
    edges.set(key,(edges.get(key)||0)+1)
  }
  let groups=[]
  for(let [key,n] of edges)if(n===1){
    let [a,b]=key.split('_').map(Number),g=new Set([a,b])
    groups=groups.filter(s=>{if(s.has(a)||s.has(b)){s.forEach(i=>g.add(i));return false}return true})
    groups.push(g)
  }
  return {id:r.id,box,size,rows,edges:groups.map(s=>s.size),finite:m.positions.every(Number.isFinite),diagnostics:r.parsed.diagnostics,errors:r.parsed.errorCount,warnings:r.parsed.warnCount,st:r.parsed.totalStitches}
}
function select(id) {
  const i=studio.project.parts.findIndex(p=>p.id===id)
  if(i<0)throw Error('Unknown part '+id)
  document.querySelectorAll('#partList .part-item')[i].click()
  if(studio.soloPartId!==id)document.querySelectorAll('#partList .btn-solo')[i].click()
  return studio.selectedPartId===id&&studio.soloPartId===id&&studio.project.parts.filter(p=>p.visible).length===1
}
function frame(box,dir=[0,.1,1],pad=.63){
  const v=studio.viewport,c=box.map(([a,b])=>(a+b)/2),s=box.map(([a,b])=>b-a)
  const d=Math.max(s[0]/v.camera.aspect,s[1],s[2],s[0])+pad
  const dist=d*1.74/Math.hypot(...dir)
  v.setCameraPose({target:c,position:c.map((x,i)=>x+dir[i]*dist)})
}
window.atlas={measure,select,frame}
const id=new URLSearchParams(location.search).get('part')
if(id){
  const blob=await (await fetch('/atlas.cro3d')).blob()
  const f=new File([blob],'atlas.cro3d')
  const original=JSON.parse(await blob.text())
  const reset=()=>{
    const pose=original.viewport.camera
    const z=Math.max(pose.position[2],72/studio.viewport.camera.aspect)
    studio.viewport.setCameraPose({position:[0,pose.position[1],z],target:pose.target})
  }
  const input=document.querySelector('#fileImportInput'),dt=new DataTransfer()
  dt.items.add(f);input.files=dt.files;input.dispatchEvent(new Event('change'))
  const timer=setInterval(()=>{
    if(studio.lastResult?.partResults[0]?.id!=='at_head')return
    clearInterval(timer)
    document.querySelector('[data-tab="pattern"]').click()
    document.querySelector('#partList').addEventListener('click',event=>{
      if(!event.target.closest('.btn-solo'))return
      const key=studio.soloPartId
      if(!key)return reset()
      const idx=studio.project.parts.findIndex(p=>p.id===key)
      if(idx<0)return
      document.querySelectorAll('#partList .part-item')[idx].click()
      const r=studio.lastResult.partResults.find(p=>p.id===key)
      if(r?.mesh)frame(measure(r).box,[.18,.18,1])
      document.querySelector('#partList .btn-solo.active')?.scrollIntoView({block:'nearest'})
    })
    if(id==='all')return reset()
    const r=studio.lastResult.partResults.find(r=>r.id===id)
    if(!r)return
    select(id)
    frame(measure(r).box,[.18,.18,1])
    document.querySelector('#partList .btn-solo.active')?.scrollIntoView({block:'nearest'})
  },180)
}
