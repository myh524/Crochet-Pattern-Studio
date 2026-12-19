"""Loopback trial review and real attachment re-import. Start in a Studio Git checkout."""
import os,sys,threading,subprocess
from pathlib import Path
from urllib.parse import urlsplit
from http.server import ThreadingHTTPServer
import mimetypes
os.environ['UNIFORM_PORT']=os.getenv('TRIAL_PORT','21959')
from metrics import *
from serve import Handler,SDK
from pipeline import PIN

B=ROOT/'baseline'
FINAL={'rabbit':5,'bear':6}

def cases():
    for animal,final in FINAL.items():
        for rev in (0,final):
            for loose in (True,False):
                yield animal,rev,loose,animal+str(rev)+('-flat' if loose else '')

class Trial(Handler):
    def do_GET(self):
        path=urlsplit(self.path).path
        if path.startswith(('/src/','/vendor/')) or path in ('/workshop','/review.js','/favicon.svg'):
            return super().do_GET()
        file=(ROOT/('index.html' if path=='/' else path[1:])).resolve()
        if path=='/verification.json' and not file.is_file():
            self.send_response(204)
            self.end_headers()
            return
        if not file.is_relative_to(ROOT) or not file.is_file():
            return self.send_error(404)
        if not ((file.parent==ROOT and file.name in ('index.html','README.md','verification.json')) or
            (file.parent==B and file.suffix=='.cro3d') or (file.parent==ROOT/'targets' and file.suffix in ('.png','.md')) or
            (file.parent==w.S and file.suffix in ('.webp','.png'))):
            return self.send_error(404)
        data=file.read_bytes()
        self.send_response(200)
        if file.suffix=='.cro3d':
            self.send_header('Content-Disposition','attachment; filename="'+file.name+'"')
        self.send_header('Content-Type','text/plain; charset=utf-8' if file.suffix=='.md' else mimetypes.guess_type(file)[0] or 'application/octet-stream')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(data)


def audit():
    evidence={'sdk':PIN,'studio':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),'files':{}}
    for animal,rev,loose,name in cases():
        path=B/(name+'.cro3d')
        f=read(path)
        assert {k:v for k,v in f.items() if k!='stats'}==project(animal,rev,loose),name
        with browser(0) as p:
            page=p.context.browser.new_page()
            assert page.goto(url).status==200
            link=page.locator('a[download][href="baseline/'+path.name+'"]')
            with page.expect_download() as dl:
                link.click()
            download=w.T/path.name
            dl.value.save_as(download)
            res=p.request.get(url+'/baseline/'+path.name)
            assert res.status==200 and 'attachment' in res.headers['content-disposition']
            assert path.read_bytes()==download.read_bytes()==res.body()
            page.close()
            m=solve(p,name,download)
            check(m,loose)
            assert m['raw']['parts']==f['parts'] and m['n']==f['stats']['totalStitches']
            assert len(m['parts'])==f['stats']['partCount'] and m['raw']['version']=='1.0.0'
            info=dict(file=path.name,status=res.status,attachment=True,sha256=sha(download.read_bytes()),
                      ms=m['ms'],stitches=m['n'],count=len(m['parts']),errors=0,warnings=0,
                      rows={k:[r[1] for r in q['rows']] for k,q in m['parts'].items()})
            if not loose:
                p.wait_for_timeout(300)
                p.screenshot(path=w.S/(name+'-ui.png'))
            resize(p,610,700)
            capture(p,m,name,animal,loose)
        if not loose:
            info.update(evaluate(m))
            s=info['seams']
            for limb in ('arm_l','arm_r','leg_l','leg_r'):
                joint=s['torso'][limb]
                assert joint['post']['count']>0 and joint['edgeIncidence']=={2:joint['lastRow']}
            if rev:
                assert s['neck']['cyclic'] and s['neck']['distinct']==len(s['neck']['pairs'])
                assert max(s['neck']['nearest'])<.02
                assert not any(r['over'] for r in info['stretch'].values())
                assert not info['intersections'] and not any(info['selfCrossings'].values())
                assert info['metrics']['两脚最低点差']<.04
                assert all(info['metrics'][side+'脚 R3 比末圈前移']>0 for side in '左右')
                assert abs(info['metrics']['针心总高']-(19 if animal=='rabbit' else 22))<.25
                for s in '左右':
                    assert info['metrics'][s+'耳根与头最近']<.4
                if animal=='bear':
                    assert len(info['holes'])==3
                    assert info['metrics']['双掌露出最少高度']>1
                    assert info['metrics']['下摆前襟横距']>info['metrics']['首行前襟横距']
        evidence['files'][name]=info
        save(w.T/'progress.json',evidence)
    save(ROOT/'verification.json',evidence)
    with browser(0) as p:
        assert p.goto(url).status==200
        p.wait_for_selector('tbody tr')
        files=p.locator('img').evaluate_all('xs=>xs.map(x=>x.getAttribute("src"))')
        for file in files:
            r=p.request.get(url+'/'+file)
            assert r.status==200 and r.body()==(ROOT/file).read_bytes(),file
        assert len(files)>=40 and p.locator('a[download]').count()==8
        print('Verified',len(files),'images and 8 native downloads.')

if __name__=='__main__':
    assert __debug__ and len(sys.argv)==2 and sys.argv[1] in ('audit','serve','live')
    assert subprocess.check_output(['git','-C',SDK,'rev-parse','HEAD'],text=True).strip()==PIN
    subprocess.run(['git','-C',SDK,'diff','--quiet','HEAD','--','src','index.html'],check=True)
    if sys.argv[1]=='live':
        audit()
    else:
        with ThreadingHTTPServer(('127.0.0.1',int(os.environ['UNIFORM_PORT'])),Trial) as srv:
            srv.root=ROOT.parent/'assembled'
            print(url+'/',flush=True)
            if sys.argv[1]=='serve':srv.serve_forever()
            else:
                threading.Thread(target=srv.serve_forever,daemon=True).start()
                try:audit()
                finally:srv.shutdown()
