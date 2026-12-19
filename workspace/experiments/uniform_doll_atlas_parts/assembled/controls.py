from dress import *
from measure import neck
C=D/'control'
C.mkdir(exist_ok=True)
def free(p):
 q=shell()
 q.pop('garmentConfig');q.update(baseRotation=[pi,0,0],alignBottomToY=True,baseOffset=[0,0,0])
 for name,k in [('before',coat(0)),('after',q)]:
  k['baseRotation']=[pi,pi,0]
  m=solve(p,name,project([k]))
  views(p,name,[0,4.1,0],16.5,'fsblut')
  save(C/(name+'.cro3d'),proj(name))
def baseline(p):
 for name,exact in [('radius',False),('paired',True)]:
  f=project(body(-68,exact=exact))
  # Preserve the earlier control's face setting and metadata, before the final fitting.
  f['faceLandmarks']['eye_size_mm']=14.4
  for key in ('tags','updatedAt'):f['meta'][key]=source['meta'][key]
  m=solve(p,name,f)
  print(name,neck(m))
  views(p,name,[0,22.8,.1],7,'fs')
  save(C/(name+'.cro3d'),proj(name))
if __name__=='__main__':
 with browser() as p:
  if 'free' in sys.argv:free(p)
  else:baseline(p)
