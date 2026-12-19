"""Generate from the checked row plan, measuring each piece in the workshop."""
import sys,os,json,math,re,hashlib,base64,itertools,subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright
D=Path(__file__).resolve().parent
S=D/'shots'
S.mkdir(exist_ok=True)
url="http://127.0.0.1:"+os.getenv("ATLAS_PORT","21956")
from palette import skin,pine,colors

def write(file,obj):
    (D/file).write_text(json.dumps(obj,ensure_ascii=False,indent=1,allow_nan=False),'utf8')
def digest(d):return hashlib.sha256(d).hexdigest()
def load(file):return json.loads((D/file).read_text('utf8'))
def sha(folder):return subprocess.check_output(['git','-C',folder,'rev-parse','HEAD'],text=True).strip()
def launch(pw):
    b=pw.chromium.launch(channel=os.getenv('BROWSER_CHANNEL','chrome') or None,headless=True,args=['--enable-unsafe-swiftshader','--disable-background-timer-throttling'])
    p=b.new_page(viewport={'width':1470,'height':900})
    p.on('pageerror',lambda e:print('JS',e,flush=True))
    p.on('console',lambda m:print('ERR',m.text,flush=True) if m.type=='error' else None)
    p.goto(url+'/workshop')
    p.wait_for_function('!!window.atlas',timeout=15000)
    p.evaluate("document.querySelector('#viewportCanvas').style.cssText='position:fixed;left:0;top:0;width:540px;height:540px;z-index:1000'")
    return b,p
def inspect(p,file,parts):
    p.evaluate('window.__crochetStudio.lastResult=null')
    p.locator('#fileImportInput').set_input_files(file)
    p.wait_for_function('ids=>{const a=window.__crochetStudio,r=a.lastResult;return r?.ok&&r.jobId===a.jobCounter&&ids.join()==r.partResults.map(p=>p.id).join()}',arg=[x['id'] for x in parts],timeout=600000)
    results=p.evaluate('window.__crochetStudio.lastResult.partResults.map(atlas.measure)')
    loaded=p.evaluate('window.__crochetStudio.project.parts')
    for x,y,r in zip(parts,loaded,results,strict=True):
        for k in x:
            assert x[k]==y.get(k),(x['id'],k,x[k],y.get(k))
        assert r['finite'] and not r['errors'] and not r['warnings'],r['diagnostics']
        assert len(r['rows'])==len(x['pattern'].splitlines())
    return results
def shoot(p,r,stem='',dirs=None):
    assert p.evaluate('(id)=>atlas.select(id)',r['id'])
    dirs=dirs or [[0,.045,1],[1,.08,.03],[0,.045,-1],[.05,1,.27],[.05,-1,.27]]
    for i,direction in enumerate(dirs):
        data=p.evaluate("""([box,d])=>{
          const v=window.__crochetStudio.viewport
          atlas.frame(box,d)
          v.renderer.render(v.scene,v.camera)
          return v.renderer.domElement.toDataURL('image/webp',.94).split(',')[1]
        }""",[r['box'],direction])
        (S/(stem+r['id']+'_'+str(i)+'.webp')).write_bytes(base64.b64decode(data))
def doc(parts,total,camera=None):
    return {'$format':'crochet3d','version':'1.0.0','meta':dict(id='atlas56',name='校服娃娃 · 未装配零件',author='Astra · 56',description='约 30 cm 试钩稿。各件独立，起立与引拔不计针。位置仅供摊开查看。',tags=['校服','拆件'],createdAt='2026-12-18T06:00:00Z',updatedAt='2026-12-18T06:00:00Z',exportedBy='Atlas • Crochet3D 1.0.0'),
    'yarnPalette':[dict(key='c'+str(i),name=n,hex=c) for i,(c,n) in enumerate(colors.items())],
    'gauge':dict(stitchesPerCm=2.84,rowsPerCm=3.08,stretchFactor=1.05),
    'simulation':dict(spiralMode=False,spiralShift=0,globalInflation=1,bendingStiffness=.43,iterations=150),
    'viewport':dict(renderMode='yarn3d',studioTheme='light',flipVertical=False,showRuler=False,showAnchors=False,showFaceDecor=False,camera=camera),
    'parts':parts,'stats':dict(partCount=len(parts),totalStitches=total)}
def plan():
    return json.loads(subprocess.check_output([os.environ["STUDIO_PYTHON"],D/"design.py"]))
def build():
    cache=load('report.json') if (D/'report.json').exists() else {}
    info=cache.get('items',{}) if cache.get('sdk')==sha(os.environ['CROCHET_3D_PREVIEW_DIR']) else {}
    report=dict(studio=sha('.'),sdk=sha(os.environ['CROCHET_3D_PREVIEW_DIR']),items=info)
    out=[]
    with sync_playwright() as pw:
        b,p=launch(pw)
        for x,details in plan():
            key=x['id']
            stamp=digest(json.dumps(doc([x],0),sort_keys=True).encode())
            out.append(x)
            if info.get(key,{}).get('stamp')==stamp and all((S/(key+'_'+str(i)+'.webp')).exists() for i in range(5)):continue
            buf=json.dumps(doc([x],sum(details['counts'])),ensure_ascii=False).encode()
            r=inspect(p,dict(name='part.cro3d',mimeType='application/json',buffer=buf),[x])[0]
            assert [q['out'] for q in r['rows']]==details['counts']
            print(key,r['st'],*[round(u,2) for u in r['size']],r['edges'],flush=True)
            shoot(p,r)
            info[key]=dict(**details,**r,stamp=stamp,name=x['name'],notes=x['notes'],pattern=x['pattern'])
            write('report.json',report)
        b.close()
    assert len(out)==len(info)==45
    # row order from the lower edge. Work from the measured needle centres.
    rows=[[31,32,34,33,35,39,40,41,42,43,44],list(range(19,30)),[6,*range(7,19),38],[*range(6),30,36,37]]
    assert sorted(sum(rows,[]))==list(range(len(out)))
    y=0
    for row in rows:
        def extent(i):return info[out[i]['id']]['size']
        gap=1.42
        width=sum(extent(i)[0] for i in row)+gap*(len(row)-1)
        height=max(extent(i)[1] for i in row)
        x=-width/2
        for i in row:
            w,h,_=extent(i)
            bounds=info[out[i]['id']]['box']
            out[i]['baseOffset']=[round(x-bounds[0][0],4),round(y+(height-h)/2,4),round(-sum(bounds[2])/2,4)]
            x+=w+gap
        y+=height+1.55
    center=round((y-1.55)/2,2)
    draft=doc(out,sum(info[x['id']]['st'] for x in out),dict(position=[0,center,76],target=[0,center,0]))
    write('atlas.cro3d',draft)
    print('Draft',draft['stats'])
if __name__=='__main__':build()
