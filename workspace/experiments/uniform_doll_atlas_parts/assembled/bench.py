"""Only the unmodified ordinary workshop solves and renders. Read out its mesh for tests."""
from pathlib import Path
import sys,os,base64,hashlib,json,math,re,time,copy,subprocess
from contextlib import contextmanager
import numpy as np
from playwright.sync_api import sync_playwright
D=Path(__file__).resolve().parent
A=D.parent
S=D/'shots'
T=D/'tmp'
S.mkdir(exist_ok=True)
T.mkdir(exist_ok=True)
url='http://127.0.0.1:'+os.getenv('UNIFORM_PORT','21957')
def read(f):return json.loads(f.read_text('utf8'))
def save(f,obj):f.write_text(json.dumps(obj,ensure_ascii=False,indent=1,allow_nan=False),'utf8')
def sha(buf):return hashlib.sha256(buf).hexdigest()
source=read(A/'atlas.cro3d')
assert sha((A/'atlas.cro3d').read_bytes())==read(A/'verify.json')['sha256']
original={p['id'][3:]:p for p in source['parts']}
def part(k):
 p=copy.deepcopy(original[k])
 for tag in ('baseRotation','baseOffset','alignBottomToY'):p.pop(tag,None)
 return p
def project(parts):
 f=copy.deepcopy(source)
 f['meta'].update(id='atlas56sewn',name='校服娃娃 · 整装试样',description='由原 45 件组装，首锁及圈末引拔不计针，详见各片 notes。')
 f['meta'].update(tags=['校服','整装','实导'],updatedAt='2026-12-20T00:00:00+08:00')
 f['parts']=list(parts);f.pop('stats',None)
 f['viewport'].update(showFaceDecor=True,showRuler=False,showAnchors=False,camera=dict(position=[0,15,47],target=[0,15,0]))
 f['faceLandmarks']=dict(eye_size_mm=15.7,eye_hex='#411930',blush_hex='#f27e80',eye_round_range=[17,21],eye_spacing_stitches=10)
 return f
@contextmanager
def browser(w=545,h=620):
 with sync_playwright() as pw:
  b=pw.chromium.launch(channel=os.getenv('BROWSER_CHANNEL','chrome') or None,headless=True,args=['--enable-unsafe-swiftshader','--disable-background-timer-throttling'])
  p=b.new_page(viewport={'width':1540,'height':1000})
  p.on('pageerror',lambda e:print('JS',e,flush=True))
  p.on('console',lambda m:print('ERR',m.text,flush=True) if m.type=='error' else None)
  p.goto(url+'/workshop')
  p.wait_for_function('!!window.__crochetStudio')
  p.evaluate("window.app=window.__crochetStudio;document.querySelector('[data-tab=pattern]').click()")
  if w:resize(p,w,h)
  yield p
  b.close()
def resize(p,w,h):
 p.evaluate("document.querySelector('#viewportCanvas').style.cssText='position:fixed;left:0;top:0;width:%dpx;height:%dpx;z-index:1000'"%(w,h))
 p.wait_for_timeout(250)
def solve(p,name,f):
 file=T/(name+'.cro3d')
 if isinstance(f,Path):file=f;f=read(file)
 else:save(file,f)
 p.evaluate("app.lastResult=null")
 p.locator('#fileImportInput').set_input_files(str(file))
 p.wait_for_function("ids=>app.lastResult?.ok && app.lastResult.jobId===app.jobCounter && ids.join()===app.lastResult.partResults.map(q=>q.id).join()",arg=[x['id'] for x in f['parts']],timeout=600000)
 data=p.evaluate("""()=>{
 const r=app.lastResult,parts={}
 for(const q of r.partResults){
  const m=q.mesh,z=parts[q.id.slice(3)]={st:q.parsed.totalStitches,err:q.parsed.errorCount,warn:q.parsed.warnCount,diag:q.parsed.diagnostics,rows:q.parsed.rounds.map(v=>[v.totalConsumed,v.totalProduced]),ids:q.logicalRoundVertexIds,mat:q.materialCheck}
  if(!m)continue
  for(let [a,b] of Object.entries({p:'positions',t:'triangles',s:'vertexSourceIdx',r:'vertexLogicalRound',i:'vertexStitchIndex',ring:'ringPairs',post:'postPairs',fc:'foundationVertices',nm:'normals'}))z[a]=Array.from(m[b])
  z.names=m.sourcePartList.map(n=>n.slice(3))
 }
 return {parts,ms:r.elapsedMs,n:r.totalStitches,anchors:r.anchorVisuals,raw:app.buildCro3dDocument()}
 }""")
 (T/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False),'utf8')
 print(name,'ms',data['ms'],'n',data['n'],'diag',[(k,q['diag']) for k,q in data['parts'].items() if q['err'] or q['warn']],flush=True)
 assert not any(q['err'] or q['warn'] for q in data['parts'].values())
 return data
def mesh(m,k):
 q=m['parts'][k]
 return q if 'p' in q else m['parts']['torso']
def points(m,k,row=0):
 q=mesh(m,k);pts=np.array(q['p']).reshape(-1,3)
 if row and m['parts'][k].get('ids'):return pts[m['parts'][k]['ids'][row-1]]
 sel=np.array(q['s'])==q['names'].index(k)
 if row:sel&=(np.array(q['r'])==row)&(np.array(q['i'])>=0)&(np.array(q['fc'])==0)
 return pts[sel]
def bounds(m,keys=None):
 a=np.concatenate([points(m,k) for k in (keys or m['parts'])]);return np.stack([a.min(0),a.max(0)])
def summary(m,keys=None):
 for k in keys or m['parts']:
  q=m['parts'][k];lo,hi=bounds(m,[k])
  print(k,np.round(lo,2),np.round(hi,2),'max',round(max([max(s['ring'],s['vertical']) for s in (q.get('mat') or {}).get('rows',[])] or [0]),2),flush=True)
def visible(p,keys=None):
 p.evaluate("""keys=>{app.project.parts.forEach(q=>q.visible=!keys||keys.includes(q.id.slice(3)));app._renderPartList();app._refreshVisibilityScene()}""",keys)
def snap(p,name,center,distance,direction=[0,0,1]):
 buf=p.evaluate("""([c,dist,dir])=>{
 const v=app.viewport;v.setCameraPose({target:c,position:c.map((q,i)=>q+dist*dir[i]/Math.hypot(...dir))})
 v.renderer.render(v.scene,v.camera)
 return v.renderer.domElement.toDataURL('image/webp',.965).split(',')[1]
 }""",[list(center),distance,direction])
 (S/(name+'.webp')).write_bytes(base64.b64decode(buf))
def views(p,stem,c,d,angles='fsb'):
 for l in angles:snap(p,stem+'_'+l,c,d,{'f':[0,0,1],'s':[1,.025,.02],'l':[-1,.025,.02],'b':[0,0,-1],'q':[.64,.08,1],'t':[0,1,.16],'u':[0,-1,.16]}[l])
def cache(name):return read(T/(name+'.json'))
def proj(name):return read(T/(name+'.cro3d'))
def piv(m,k,row):return points(m,k,row).mean(0)
def rows(m,k):
 print(k)
 for j in range(len(m['parts'][k]['rows'])):
  a=points(m,k,j+1)
  print(j+1,len(a),np.round(a.mean(0),2),np.round(np.ptp(a,axis=0),2))
def at(k,xyz,rot=(0,0,0)):
 q=part(k);q.update(baseOffset=list(xyz),baseRotation=list(rot),alignBottomToY=True)
 return q
pi=math.pi
def delta(n,m):
 out=['X']*min(n,m)
 for j in range(abs(n-m)):out[int((j+.5)*len(out)/abs(n-m))]='A' if m<n else 'V'
 import itertools
 return ', '.join(('' if size==1 else str(size))+op for op,g in itertools.groupby(out) for size in [len(list(g))])
def pattern(counts,spec={}):
 return '\n'.join('R%d: '%(i+1)+ (spec.get(i+1) or (str(n)+'X' if not i else delta(counts[i-1],n))) for i,n in enumerate(counts))
def garment(plate,config=None):
 plate.update(role='garment',garmentConfig=config or dict(topDown=False));return plate
def join(k,parent,r,child=1,flip=False,amount=0,shift=(0,0,0)):
 q=part(k)
 q.update(attachTo=dict(anchorMode='ring_to_ring',targetPart='at_'+parent,targetRound=r,attachRound=child,flipChild=flip,offsetX=shift[0],offsetCm=shift[1],offsetZ=shift[2],conformStrength=amount))
 return q
def surface(k,parent,r,s,tilt=0,roll=0,gap=.12,end='first',down=False):
 q=part(k)
 q.update(attachTo=dict(anchorMode='ring_to_surface',targetPart='at_'+parent,roundRange=[r,r],stitchRange=list(s),attachEnd=end,offsetCm=gap,alignWorldDown=down,tiltDeg=tilt,rollDeg=roll))
 return q
