"""Compare all five projects, HTTP downloads, real native import, interfaces and local links."""
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

D = Path(__file__).resolve().parent
A = D / "assembled"
base = "http://127.0.0.1:" + os.getenv("UNIFORM_PORT","21957")
atlas = "http://127.0.0.1:" + os.getenv("ATLAS_PORT","21956")

def load(f):
    return json.loads(f.read_text("utf8"))

def sha(buf):
    return hashlib.sha256(buf).hexdigest()

def get(url, path):
    with urlopen(url, timeout=30) as res:
        assert res.status == 200 and res.read() == path.read_bytes(), url
        if path.suffix == ".cro3d":
            assert "attachment" in res.headers.get("Content-Disposition",""), url

def compare(path, url):
    expected = load(D/"baseline"/path.name)
    actual = load(path)
    assert expected == actual, (path.name, [k for k in expected if expected[k]!=actual.get(k)])
    assert actual["version"]=="1.0.0"
    get(url,path)
    return dict(parts=len(actual["parts"]),sha256=sha(path.read_bytes()),http=200,attachment=True,match=True)

def main():
    checked={}
    for file,url in [(D/"atlas.cro3d",atlas+"/atlas.cro3d"),(A/"uniform.cro3d",base+"/uniform.cro3d")]:
        checked[file.name]=compare(file,url)
    for stem in ("yoke","paired","radius"):
        file=A/"control"/(stem+".cro3d")
        checked[file.name]=compare(file,base+"/control/"+file.name)
    assert (A/"tmp/downloaded.cro3d").read_bytes()==(A/"uniform.cro3d").read_bytes()
    assert load(A/"tmp/export.cro3d")["parts"]==load(A/"uniform.cro3d")["parts"]
    v=load(D/"verify.json")
    m=load(A/"metrics.json")
    r=load(A/"regression.json")
    y=load(A/"control/yoke.json")
    assert (v["solo"],v["imported"],v["exported"],v["stitches"],v["errors"],v["warnings"])==(45,45,45,12294,0,0)
    assert v["sha256"]==checked["atlas.cro3d"]["sha256"]
    assert (m["count"],m["stitches"],m["errors"],m["warnings"])==(53,13032,0,0)
    assert m["pairedBoundaryIncidence"]=={"2":15381}
    assert m["selfCrossings"]["torso"]==m["selfCrossings"]["head"]==0
    assert m["soleDelta"]<.001 and m["ordinaryRingControl"]["nearest"][0]>.1
    assert not r["legacyButtons"] and r["dressTriangleCrossings"]=={"body":0,"head":0}
    for side,n in (("l",18),("r",25)):
        key="coat / sleeve_"+side
        assert y["triangles"][key]==m["intersections"][key]==n
        assert m["side"][side]["chinMin"]>.2
        for k,size,count in [("arm_",14,10),("leg_",18,18)]:
            seam=m["seams"]["torso"][k+side]
            assert seam["post"]["count"]==count and seam["edgeIncidence"]=={"2":size}
    for pair in m["allCrossings"]:
        assert not {"head","torso"} & set(pair.split(" / ")),pair
    assert not m["intersections"].get("coat / skirt",0)
    with sync_playwright() as pw:
        b=pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL","chrome") or None,headless=True,args=["--enable-unsafe-swiftshader"])
        p=b.new_page(viewport={"width":1540,"height":1000})
        problems=[]
        p.on("pageerror",lambda e:problems.append(str(e)))
        p.on("response",lambda res:problems.append(res.url) if res.status>=400 else None)
        assert p.goto(base).status==200
        shots=p.locator("article img").evaluate_all("els=>els.map(e=>e.getAttribute('src'))")
        assert len(shots)>=30
        for path in shots+["metrics.json","changes.json","regression.json"]:
            get(base+"/"+path,A/path)
        with p.expect_download() as dl:
            p.locator("a[download]").click()
        assert dl.value.path().read_bytes()==(A/"uniform.cro3d").read_bytes()
        p.locator("a[href='workshop?load']").click()
        p.wait_for_function("window.__crochetStudio?.lastResult?.partResults?.length===53",timeout=600000)
        repeat=p.evaluate("""()=>{const s=window.__crochetStudio,r=s.lastResult
            return {ok:r.ok,n:r.totalStitches,parts:s.buildCro3dDocument().parts,ms:r.elapsedMs,
              errors:r.partResults.reduce((a,q)=>a+q.parsed.errorCount+q.parsed.warnCount,0),
              legacy:Array.from(document.querySelectorAll('button,a,[role=button]'),e=>e.innerText+' '+e.title).filter(t=>/穿上|脱下|穿脱|试穿|衣橱/.test(t))}}""")
        assert repeat.pop("parts")==load(A/"uniform.cro3d")["parts"]
        assert repeat["ok"] and repeat["n"]==13032 and not repeat["errors"] and not repeat["legacy"]
        p.screenshot(path=A/"shots/workshop-loaded.png")
        assert not problems,problems
        b.close()
    links=re.findall(r"\]\(([^)]+)\)",(D/"README.md").read_text("utf8"))
    assert links
    for path in links:
        assert (D/path).is_file(),path
    result=dict(projects=checked,shots=len(shots),docLinks=len(links),reimport=repeat,regression=r["dressTriangleCrossings"])
    (D/"result.json").write_text(json.dumps(result,indent=2),"utf8")
    print(result)

if __name__=="__main__":
    main()
