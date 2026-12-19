"""Strict interior segment/triangle crossing count, in unmodified workshop output."""
from workshop import *
from collections import Counter
def tri(q):
 return np.array(q['p']).reshape(-1,3)[np.array(q['t'],int).reshape(-1,3)]
def crosses(a,b):
 def dot(x,y):return np.einsum('ij,ij->i',x,y)
 o,u,v=b[:,0],b[:,1]-b[:,0],b[:,2]-b[:,0]
 hit=np.zeros(len(a),bool)
 for n in range(3):
  r=a[:,n]-o;d=a[:,(n+1)%3]-a[:,n]
  h=np.cross(d,v);j=np.cross(r,u);det=dot(u,h);ok=np.abs(det)>1e-10
  det[~ok]=1
  s=dot(r,h)/det;t=dot(d,j)/det;k=dot(v,j)/det
  hit|=ok&(s>1e-6)&(t>1e-6)&(s+t<1-1e-6)&(k>1e-6)&(k<1-1e-6)
 return hit
def pairs(a,b):
 if not len(a) or not len(b):return np.empty((0,2),int)
 lo,hi=b.min(1),b.max(1);x,y=a.min(1),a.max(1)
 idx=np.flatnonzero(((y>=lo.min(0))&(x<=hi.max(0))).all(1))
 if not len(idx):return np.empty((0,2),int)
 jdx=np.flatnonzero(((hi>=x[idx].min(0))&(lo<=y[idx].max(0))).all(1))
 u,v=lo[jdx].T,hi[jdx].T;items=[]
 for start in range(0,len(idx),128):
  ix=idx[start:start+128]
  sel=(y[ix,1,None]>=u[1])&(x[ix,1,None]<=v[1])
  for c in [0,2]:sel&=(y[ix,c,None]>=u[c])&(x[ix,c,None]<=v[c])
  i,j=np.where(sel)
  if len(i):items.append(np.stack([ix[i],jdx[j]],1))
 if not items:return np.empty((0,2),int)
 ij=np.concatenate(items);x,y=a[ij[:,0]],b[ij[:,1]]
 return ij[crosses(x,y)|crosses(y,x)]
def span(a):
 return np.round([np.min(a),np.mean(a),np.max(a)],5).tolist()
def dist(a,b):return np.linalg.norm(a[:,None]-b[None,:],axis=2)
def edges(face):
 return Counter(tuple(sorted(e)) for j in range(3) for e in face[:,[j,(j+1)%3]].tolist())
def boundaries(q):
 e=edges(np.array(q['t']).reshape(-1,3))
 graph={}
 for (i,j),count in e.items():
  if count==1:
   graph.setdefault(i,set()).add(j);graph.setdefault(j,set()).add(i)
 components=[]
 while graph:
  stack=[next(iter(graph))];ids=set()
  while stack:
   v=stack.pop()
   if v not in ids:
    ids.add(v);stack.extend(graph.pop(v))
  components.append(list(ids))
 return components
def neck(m):
 a,b=[points(m,k,len(m['parts'][k]['rows'])) for k in ('torso','head')]
 d=dist(a,b);j=d.argmin(1)
 return dict(nearest=span(d.min(1)),pairs=(j+1).tolist(),distinct=len(set(j)),cyclic=bool(np.all((np.roll(j,-1)-j)%len(b)==len(b)-1) or np.all((np.roll(j,-1)-j)%len(b)==1)))
def seams(m):
 results={'neck':neck(m)}
 for k in ['torso','head']:
  q=m['parts'][k];a=np.array(q['p']).reshape(-1,3)
  f=np.array(q['t']).reshape(-1,3);e=edges(f);s=np.array(q['s'])
  results[k]=dict(edgeIncidence=dict(Counter(e.values())))
  for side in q['names']:
   ids=m['parts'][side]['ids'][-1]
   result=dict(lastRow=len(ids),edgeIncidence=dict(Counter(e[tuple(sorted(x))] for x in zip(ids,ids[1:]+ids[:1]))))
   if k!=side:
    for mode in ['post','ring']:
     g=np.array(q[mode]).reshape(-1,2)
     idx=q['names'].index(side)
     links=g[(s[g]==idx).any(1)&(s[g]==0).any(1)]
     result[mode]=dict(count=len(links),length=span(np.linalg.norm(a[links[:,0]]-a[links[:,1]],axis=1)),ids=links.tolist())
    result['rimCenter']=np.round(a[ids].mean(0),4).tolist()
   results[k][side]=result
 return results
def checks(m):
 t={k:tri(q) for k,q in m['parts'].items() if 'p' in q};out={}
 for k in t:
  if k in ['head','torso']:continue
  for j in ['torso','head','coat','skirt','cap','sleeve_l','sleeve_r','shoe_l','shoe_r']:
   if k==j or j+' / '+k in out or j not in t:continue
   a,b=t[k],t[j]
   if ((a.max((0,1))<b.min((0,1)))|(b.max((0,1))<a.min((0,1)))).any():continue
   out[k+' / '+j]=len(pairs(a,b))
 out['head / torso']=len(pairs(t['head'],t['torso']))
 return out
def all_crossings(m):
 import itertools
 result={}
 meshes={k:tri(q) for k,q in m['parts'].items() if 't' in q}
 for x,y in itertools.combinations(meshes,2):
  a,b=meshes[x],meshes[y]
  if ((a.max((0,1))<b.min((0,1)))|(b.max((0,1))<a.min((0,1)))).any():continue
  ij=pairs(a,b)
  if len(ij):result[x+' / '+y]=dict(n=len(ij),bandY=span(a[ij[:,0],:,1]))
 return result
def stretch(m):
 return {k:dict(peak=round(max(max(r['vertical'],r['ring'],r['foundationChain']) for r in q['mat']['rows']),4),over=sum(r['over'] for r in q['mat']['rows']),rows=q['mat']['rows']) for k,q in m['parts'].items() if q.get('mat')}
if __name__=='__main__':
 m=cache(sys.argv[1]);print({k:v for k,v in checks(m).items() if v})
 print({k:(v['peak'],v['over']) for k,v in stretch(m).items()})
 save(T/'seam.json',seams(m))
 print(seams(m)['neck'])
