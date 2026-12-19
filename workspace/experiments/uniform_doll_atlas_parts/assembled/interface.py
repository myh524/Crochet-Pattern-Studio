"""A small control retaining only the body, fitted yoke and sleeve tubes."""
from controls import *
from measure import *
from audit_final import armholes
def check(p):
 f=project([q for q in allparts() if q['id'][3:] in bodykeys+['coat','sleeve_l','sleeve_r']])
 f['meta']['name']='肩袖接口对照（仅身、衣、袖）'
 file=C/'yoke.cro3d';save(file,f)
 m=solve(p,'yoke',file);q=m['parts']['coat']
 yoke=points(m,'coat',18)
 report=dict(holes=armholes(m),backEdges=yoke[[0,-1]].tolist(),triangles=checks(m),crossingRows={})
 for other in ('sleeve_l','sleeve_r'):
  hits=pairs(tri(q),tri(m['parts'][other]))
  report['crossingRows'][other]={}
  for key,ids in [('coat',hits[:,0]),(other,hits[:,1])]:
   z=m['parts'][key];ix=np.array(z['t']).reshape(-1,3)[ids]
   report['crossingRows'][other][key]=np.unique(np.array(z['r'])[ix]).tolist()
 print(report)
 save(C/'yoke.json',report)
 views(p,'yoke',[0,18.5,0],20,'fb')
 visible(p,['coat']);views(p,'slot',[0,18.5,0],16.5,'sb')
if __name__=='__main__':
 with browser(720,830) as p:check(p)
