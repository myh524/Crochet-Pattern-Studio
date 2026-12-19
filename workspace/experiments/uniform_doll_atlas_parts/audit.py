from make import *
from urllib.request import urlopen
path=D/'atlas.cro3d'
original=load('atlas.cro3d')
data=load('report.json')['items']
def request():
    with urlopen(url+'/atlas.cro3d') as res:
        raw=res.read()
        cd=res.headers.get('Content-Disposition','')
        assert res.status==200 and 'attachment' in cd and path.read_bytes()==raw
        return dict(http=res.status,disposition=cd,bytes=len(raw),sha256=digest(raw))
def validate(p,f):
    results=inspect(p,str(path),f['parts'])
    assert all('attachTo' not in x and 'wearOnPart' not in x.get('garmentConfig',{}) for x in f['parts'])
    assert len(results)==f['stats']['partCount']==45
    assert f['stats']['totalStitches']==sum(r['st'] for r in results)
    gaps=[]
    for a,b in itertools.combinations(results,2):
        ax,ay,_=a['box']
        bx,by,_=b['box']
        gaps.append(max(ax[0]-bx[1],bx[0]-ax[1],ay[0]-by[1],by[0]-ay[1]))
    print('Minimum XY gap',min(gaps),flush=True)
    assert min(gaps)>.60
    check={}
    for r in results:
        key=r['id']
        assert r['edges']==data[key]['edges']
        assert [q['out'] for q in r['rows']]==data[key]['counts']
        assert all(prev['out']==cur['in'] for prev,cur in zip(r['rows'],r['rows'][1:]))
        assert all(abs(a-b)<.001 for a,b in zip(r['size'],data[key]['size']))
        check[key]=dict(boundarySizes=r['edges'],box=r['box'],rows=len(r['rows']),stitches=r['st'])
        if key.startswith('at_leg'):
            assert all(q['colors']==[pine if i<22 else skin] for i,q in enumerate(r['rows']))
            check[key]['switchCm']=sum(q['y'] for q in r['rows'][21:23])/2
            assert abs(check[key]['switchCm']-6.3)<.12
    return results,check,min(gaps)
with sync_playwright() as pw:
    b,p=launch(pw)
    print('Reading draft',request(),flush=True)
    check1=validate(p,original)
    exported=p.evaluate('window.__crochetStudio.buildCro3dDocument()')
    assert exported['parts']==original['parts']
    assert exported['stats']['totalStitches']==original['stats']['totalStitches']
    assert exported['version']=='1.0.0'
    exported['viewport']['showFaceDecor']=False
    exported['meta'].update(original['meta'])
    exported['yarnPalette']=original['yarnPalette']
    write('atlas.cro3d',exported)
    print('Reading canonical file',request(),flush=True)
    results,check,gap=validate(p,exported)
    assert p.evaluate('window.__crochetStudio.buildCro3dDocument().parts')==exported['parts']
    p.evaluate("document.querySelector('#viewportCanvas').removeAttribute('style')")
    p.set_viewport_size({'width':1800,'height':1120})
    p.wait_for_timeout(1500)
    p.screenshot(path=str(S/'workshop.png'),timeout=90000)
    p.locator('#viewportCanvas canvas').first.screenshot(path=str(S/'overview.png'),timeout=90000)
    print('Captured scenes',flush=True)
    p.evaluate("document.querySelector('#viewportCanvas').style.cssText='position:fixed;left:0;top:0;width:550px;height:550px;z-index:1000'")
    p.wait_for_timeout(600)
    for r in results:
        key=r['id']
        shoot(p,r)
        assert p.locator('#patternTextarea').input_value()==data[key]['pattern']
        check[key]['solo']=True
        check[key]['views']=[digest((S/(key+'_'+str(i)+'.webp')).read_bytes()) for i in range(5)]
        assert len(set(check[key]['views']))==5
        print('Solo OK',key,flush=True)
    centers=p.evaluate("""()=>{
      const m=window.__crochetStudio.lastResult.partResults[0].mesh
      const mid=(Math.max(...m.positions.filter((a,i)=>i%3==0))+Math.min(...m.positions.filter((a,i)=>i%3==0)))/2
      return Array.from({length:11},(_,k)=>{
        const row=Array.from(m.vertexLogicalRound.keys()).filter(i=>m.vertexLogicalRound[i]===k+14)
        const best=row.filter(i=>m.positions[i*3+2]>0).sort((a,b)=>Math.abs(m.positions[a*3]-mid)-Math.abs(m.positions[b*3]-mid))[0]
        return [14+k,1+m.vertexStitchIndex[best]]
      })
    }""")
    print('Face',centers)
    report=dict(face=centers,**request(),browser=b.version,imported=len(results),exported=len(exported['parts']),solo=len(check),errors=sum(r['errors'] for r in results),warnings=sum(r['warnings'] for r in results),stitches=exported['stats']['totalStitches'],rounds=sum(len(r['rows']) for r in results),minGapXY=gap,parts=check)
    write('verify.json',report)
    print({k:v for k,v in report.items() if k!='parts'},flush=True)
    b.close()
