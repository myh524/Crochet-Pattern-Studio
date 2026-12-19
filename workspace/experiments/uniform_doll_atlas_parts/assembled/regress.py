"""Exercise the actual Studio example in an isolated local database, never as a source for the atlas."""
from bench import *
import urllib.request as http
port=int(os.getenv('STUDIO_TEST_PORT','21958'))
base=f'http://127.0.0.1:{port}/'
def test():
 with browser(0) as p:
  result=dict(legacyButtons=p.evaluate("""Array.from(document.querySelectorAll('button,a,[role=button]'),el=>el.innerText+' '+el.title).filter(t=>/穿上|脱下|穿脱|试穿|衣橱/.test(t))"""))
  p.screenshot(path=S/'workshop.png')
  p.goto(base)
  p.on('response',lambda res:print(res.url,res.status) if 'melinda' in res.url or res.status>=400 else None)
  p.locator('[data-example-id="melinda-repro"]').evaluate('el=>el.click()')
  p.wait_for_function("()=>{window.ctrl=document.querySelector('#preview3d-container')._yarn3dController;return ctrl?.lastResult?.ok}",timeout=600000)
  p.wait_for_timeout(1800)
  v=p.locator('#preview3d-container')
  v.scroll_into_view_if_needed()
  v.screenshot(path=S/'melinda.png')
  result.update(p.evaluate("""()=>({ok:ctrl.lastResult.ok,n:ctrl.lastResult.totalStitches,parts:ctrl.lastResult.partResults.map(q=>[q.id,q.parsed?.errorCount,!!q.mesh,q.materialCheck?.ok]),title:document.querySelector('#preview3d-meta').textContent})"""))
  assert not result['legacyButtons'] and result['n']==2925 and all(row[1]==0 for row in result['parts'])
  print(result)
  save(D/'regression.json',result)
  save(T/'melinda.json',p.evaluate("""()=>Object.fromEntries(ctrl.lastResult.partResults.filter(q=>q.mesh).map(q=>[q.id,{p:Array.from(q.mesh.positions),t:Array.from(q.mesh.triangles)}]))"""))
if __name__=='__main__':
 exe=os.environ['STUDIO_PYTHON']
 cmd="""import sys
from pathlib import Path
import backend.app.config as cfg
cfg.ORDERS_DIR=Path(sys.argv[1])/'orders'
cfg.DB_PATH=cfg.ORDERS_DIR.parent/'test.db'
cfg.ORDERS_DIR.mkdir(exist_ok=True)
from backend.app.main import app
import uvicorn
uvicorn.run(app,port=int(sys.argv[2]),host='127.0.0.1',log_level='error')"""
 srv=subprocess.Popen([exe,'-c',cmd,str(T),str(port)],cwd=D.parents[3])
 try:
  for _ in range(50):
   assert srv.poll() is None
   try:
    with http.urlopen(base) as f:break
   except OSError:time.sleep(.3)
  else:raise TimeoutError(base)
  assert srv.poll() is None
  test()
 finally:srv.terminate();srv.wait()
