from make import *
from urllib.request import urlopen
from concurrent.futures import ThreadPoolExecutor
v=load('verify.json')
def check(pair):
    path,expected=pair
    with urlopen(url+'/'+path) as f:
        data=f.read()
        assert f.status==200 and digest(data)==expected,path
        if path=='atlas.cro3d':assert 'attachment' in f.headers['Content-Disposition']
checks=[('atlas.cro3d',v['sha256'])]
checks+=[('shots/'+key+'_'+str(i)+'.webp',sha) for key,p in v['parts'].items() for i,sha in enumerate(p['views'])]
with ThreadPoolExecutor(4) as t:list(t.map(check,checks))
print('HTTP 200 and byte identity',len(checks),flush=True)
with sync_playwright() as pw:
    b=pw.chromium.launch(channel=os.getenv('BROWSER_CHANNEL','chrome') or None,headless=True,args=['--enable-unsafe-swiftshader'])
    p=b.new_page(viewport={'width':1440,'height':980})
    errors=[]
    p.on('pageerror',lambda e:errors.append(str(e)))
    p.goto(url)
    p.wait_for_selector('#menu a.active')
    assert p.locator('#menu a').count()==45
    p.screenshot(path=str(S/'index.png'))
    for i,part in enumerate(load('atlas.cro3d')['parts']):
        key=part['id']
        p.evaluate('id=>{location.hash=id}',key)
        p.wait_for_function("id=>document.querySelector('#solo').href.endsWith('='+id)",arg=key)
        assert p.locator('#rows tr').count()==v['parts'][key]['rows']
        assert p.locator('#views a').count()==5
    print('Index 45 OK',flush=True)
    p.locator('#search').fill('腿')
    assert p.locator('#menu a').count()==2
    p.locator('#menu a').first.click()
    p.wait_for_function("document.querySelector('#solo').href.endsWith('=at_leg_l')")
    with p.expect_download() as downloaded:p.locator('a.main').click()
    assert digest(downloaded.value.path().read_bytes())==v['sha256']
    print('Browser download OK',flush=True)
    p.goto(url+'/workshop?part=at_leg_l')
    p.wait_for_function('window.__crochetStudio?.soloPartId==="at_leg_l"',timeout=600000)
    p.wait_for_timeout(1200)
    assert p.evaluate("window.__crochetStudio.project.parts.length")==45
    p.screenshot(path=str(S/'selected.png'),timeout=90000)
    assert p.locator('#patternTextarea').is_visible()
    p.evaluate("document.querySelectorAll('#partList .btn-solo')[5].click()")
    assert p.evaluate("window.__crochetStudio.selectedPartId==='at_leg_r' && window.__crochetStudio.soloPartId==='at_leg_r'")
    p.evaluate("document.querySelectorAll('#partList .btn-solo')[5].click()")
    assert p.evaluate("window.__crochetStudio.soloPartId===null && window.__crochetStudio.project.parts.every(p=>p.visible)")
    p.wait_for_timeout(2500)
    p.screenshot(path=str(S/'restored.png'),timeout=90000)
    assert not errors,errors
    print('Actual deep link OK',flush=True)
    b.close()
