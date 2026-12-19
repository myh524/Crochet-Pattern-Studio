from measure import *
import itertools
def armholes(m):
 q=m['parts']['coat'];a=np.array(q['p']).reshape(-1,3)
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
 out=[]
 for ids in sorted(components,key=len):
  p=a[ids];center=p.mean(0)
  info=dict(edges=len(p),center=np.round(center,3).tolist(),spanXYZ=np.round(np.ptp(p,axis=0),3).tolist())
  if len(ids)<50 and 'sleeve_l' in m['parts']:
   key='sleeve_l' if center[0]>0 else 'sleeve_r'
   c=points(m,key,26)
   info.update(sleeve=key,closestToRim=span(dist(p,c).min(1)))
  out.append(info)
 return out
def measure(name):
 m=cache(name);f=read(D/'uniform.cro3d');s=seams(m);r=read(A/'report.json')
 assert not any(v['warn'] or v['err'] for v in m['parts'].values())
 assert set(original)<=set(m['parts'])
 changes=[]
 for q in f['parts']:
  k=q['id'][3:];v=m['parts'][k]
  old=r['items'].get(q['id'],{}).get('counts',[])
  rows=v['rows']
  for i in range(1,len(rows)):
   assert rows[i][0]==(53 if k=='torso' and i==24 else rows[i-1][1]),(k,i,rows[i])
  assert sum(z[1] for z in rows)==v['st']
  changes.append(dict(id=q['id'],name=q['name'],before=sum(old),now=v['st'],oldRows=old,newRows=[x[1] for x in rows],routing=('新增' if not old else '原针表' if q['pattern']==original[k]['pattern'] else '调整'),mount=q.get('attachTo') or q.get('branchJoin') or q.get('garmentConfig') or q.get('baseOffset') or '支路',notes=q['notes']))
 assert sum(v['before'] for v in changes)==source['stats']['totalStitches']
 assert sum(v['now'] for v in changes)==m['n']
 save(D/'changes.json',changes)
 body=['torso','arm_l','arm_r','leg_l','leg_r','head']
 def size(keys=None):
  a,b=bounds(m,keys);return np.round(b-a,4).tolist()
 result=dict(unit='cm',count=len(changes),stitches=m['n'],errors=0,warnings=0,ms=m['ms'],bodyXYZ=size(body),cladXYZ=size(),seams=s,ordinaryRingControl=neck(cache('radius')),armholes=armholes(m),freeArmholes=armholes(cache('after')),oldArmholes=armholes(cache('before')),stretch=stretch(m),intersections=checks(m),side={})
 # Combinatorial check only. Leave both original position buffers untouched.
 torso=m['parts']['torso'];head=m['parts']['head']
 offset=len(torso['p'])//3
 idx=np.arange(len(head['p'])//3)+offset
 for a,b in zip(torso['ids'][-1],s['neck']['pairs']):idx[head['ids'][-1][b-1]]=a
 faces=np.vstack([np.array(torso['t']).reshape(-1,3),idx[np.array(head['t']).reshape(-1,3)]])
 result['pairedBoundaryIncidence']=dict(Counter(edges(faces).values()))
 result['selfCrossings']={}
 for k in ['torso','head','coat','sleeve_l','sleeve_r','skirt']:
  t=tri(m['parts'][k]);ij=pairs(t,t)
  result['selfCrossings'][k]=int((ij[:,0]<ij[:,1]).sum())
 assert s['neck']['distinct']==16 and s['neck']['cyclic'] and max(s['neck']['nearest'])<.0001
 assert result['seams']['torso']['edgeIncidence'][1]==16
 assert all(not v['over'] for v in result['stretch'].values())
 for side in 'lr':
  k='leg_'+side;y=points(m,k)[:,1].min()
  sock=np.r_[points(m,k,22)[:,1],points(m,k,23)[:,1]]-y
  lock=points(m,'lock_'+side);head=points(m,'head')
  chin=head[head[:,1]<25.3]
  sole=points(m,'shoe_'+side)[:,1]
  result['side'][side]=dict(soleMinY=round(float(sole.min()),8),footMinY=round(float(y),4),sock22_23=span(sock),chinMin=round(float(dist(lock,chin).min()),4),lockHeadMin=round(float(dist(lock,head).min()),4),cuffCenter=np.round(piv(m,'sleeve_'+side,1),4).tolist())
 result['soleDelta']=abs(round(result['side']['l']['soleMinY']-result['side']['r']['soleMinY'],8))
 result['allCrossings']={}
 meshes={k:tri(q) for k,q in m['parts'].items() if 't' in q}
 for x,y in itertools.combinations(meshes,2):
  a,b=meshes[x],meshes[y]
  if ((a.max((0,1))<b.min((0,1)))|(b.max((0,1))<a.min((0,1)))).any():continue
  ij=pairs(a,b)
  if len(ij):result['allCrossings'][x+' / '+y]=dict(n=len(ij),bandY=span(a[ij[:,0],:,1]))
 save(D/'metrics.json',result)
 print({k:v for k,v in result.items() if k not in ['seams','stretch','intersections','allCrossings']})
 print({k:v['n'] for k,v in result['allCrossings'].items()})
 reg=read(D/'regression.json');mel=read(T/'melinda.json')
 reg['dressTriangleCrossings']={k:len(pairs(tri(mel['dress']),tri(mel[k]))) for k in ['head','body']}
 assert not any(reg['dressTriangleCrossings'].values())
 save(D/'regression.json',reg)
if __name__=='__main__':measure('final')
