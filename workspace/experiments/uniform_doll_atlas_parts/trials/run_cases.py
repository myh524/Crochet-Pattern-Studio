from pathlib import Path
import sys,os,threading,itertools
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT.parent/'assembled'),str(ROOT.parent)]
from serve import server
import workshop as w
from measure import *
from designs import project
w.T=ROOT/'tmp';w.S=ROOT/'shots'
for d in (w.S,w.T):d.mkdir(exist_ok=True)
def check(m,loose):
 for k,q in m['parts'].items():
  assert not q['err'] and not q['warn']
  assert sum(b for a,b in q['rows'])==q['st']
  for j,(a,b) in enumerate(q['rows']):
   if j==0:continue
   expected=q['rows'][j-1][1]
   if not loose and k=='torso' and j==(14 if 'scarf' in m['parts'] else 18):
    expected+=8 if 'scarf' in m['parts'] else 12
   assert a==expected,(k,j,a,expected)
 if loose:
  for a,b in itertools.combinations(m['parts'],2):
   u,v=bounds(m,[a]);x,y=bounds(m,[b])
   assert max(*(u-y)[:2],*(x-v)[:2])>0,(a,b)
def report(m):
 info={}
 for k,q in m['parts'].items():
  lo,hi=bounds(m,[k])
  info[k]=dict(low=lo.round(3).tolist(),high=hi.round(3).tolist(),n=q['st'])
 return info
def capture(p,m,name,animal,loose):
 if loose:
  views(p,name,[0,30,0],140,'f')
  return
 rabbit=animal=='rabbit'
 views(p,name,[0,10 if rabbit else 11.5,0],34 if rabbit else 41,'fsbq')
 views(p,name+'-face',[0,15.5 if rabbit else 16.5,0],21 if rabbit else 27,'fs')
 views(p,name+'-neck',[0,8.2 if rabbit else 10,1],15 if rabbit else 22,'fq')
 views(p,name+'-foot',[0,2,0],15 if rabbit else 19,'su')
 if rabbit:
  views(p,name+'-tail',[0,5,-2],14,'s')
 else:
  visible(p,[k for k in m['parts'] if k.startswith(('ear_','root_')) or k=='hood'])
  views(p,name+'-roots',[3.65,19,0],12,'q')
  visible(p,['cape']);views(p,name+'-cape',[0,8,0],25,'ft')
  visible(p,['hood']);views(p,name+'-hood',[0,16.5,0],27,'ft')
  visible(p)
def run(animal,rev,mode='both'):
 with browser(610,700) as p:
  for loose in ([True,False] if mode=='both' else [mode=='flat']):
   name=animal+str(rev)+('-flat' if loose else '')
   f=project(animal,rev,loose)
   m=solve(p,name,f)
   check(m,loose)
   f['stats']=m['raw']['stats'];save(ROOT/(name+'.cro3d'),f)
   print(name,f['stats'],flush=True)
   if not loose:
    print('neck',neck(m))
    print({k:v['peak'] for k,v in stretch(m).items()})
    print({k:v for k,v in checks(m).items() if v})
   save(ROOT/(name+'.json'),report(m))
   capture(p,m,name,animal,loose)
if __name__=='__main__':
 with server(True) as srv:
  threading.Thread(target=srv.serve_forever,daemon=True).start()
  for animal in sys.argv[1].split(','):run(animal,int(sys.argv[2]),sys.argv[3] if len(sys.argv)>3 else 'both')
  srv.shutdown()
