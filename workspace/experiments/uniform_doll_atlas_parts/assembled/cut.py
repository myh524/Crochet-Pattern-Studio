from bench import *
skin='#F3BA92';oat='#DBAD7D';ivory='#FFF8E9';coffee='#4F2B23';jade='#318058'
bodykeys=['torso','arm_l','arm_r','leg_r','leg_l','head']
def body(tilt=-63,wrap=4,round=24,exact=True,angle=90):
 body=part('torso');body.pop('foundationChains')
 body.update(branchJoin={'kind':'crotch_chain','branches':['at_leg_r','at_leg_l'],'bridgeChains':4,'branchYawDeg':angle,'bridgeColor':skin})
 lines=body['pattern'].splitlines()
 count=41+2*(14-2*wrap)
 for n,m in enumerate(([50,45,39,33,26,20] if wrap else [62,55,45,36,28,21])+[16],round+1):
  lines[n-1]='R%d: '%n+delta(count,m);count=m
 body['pattern']='\n'.join(lines)
 body['notes']='R1 绕右腿 18、裆桥 4 锁、左腿 18、裆桥背面 4 针，共 44。R24 两侧各并腋下 %d 针，R25 沿剩余胸背及外臂钩。R35 留 16 针对头末圈。'%wrap
 parts=[body,part('leg_r'),part('leg_l')]
 for side in ['r','l']:
  q=part('arm_'+side)
  q.update(attachTo=dict(anchorMode='crochet_in',targetPart='at_torso',semanticZone='shoulder_'+('left' if side=='l' else 'right'),joinStyle='sleeve_wrap' if wrap else 'full_rim',joinStitches=wrap or 14,targetRound=round+(0 if wrap else 1),tiltDeg=tilt,attachEnd='last'))
  q['notes']='手向肩，末圈 14 针。依身片 R24–25 记号扣并接，留出腋下。'
  parts.append(q)
 head=join('head','torso',35,34,True,1.)
 head['notes']='头顶至下颌，R34 留 16 针，对齐颈部 R35，顺周每针一对回缝。'
 if exact:head['attachTo']['legSlot']='right'
 parts.append(head)
 return parts
def coat(ver=1):
 q=part('coat')
 if ver:
  if ver==1:
   cnt=[26,32,38,44,50,56,60,48,48,48,48,48,46,44,42,41,40,40,41,42,43,45,47,49,51,53,55]
   spec={8:'9X, K12, 6CH, 18X, K12, 6CH, 9X'}
  if ver==2:
   cnt=[28,34,40,46,52,56,60,52,51,50,49,48,46,44,43,42,41,41,42,43,44,46,48,50,52,54,56]
   spec={8:'10X, K10, 6CH, 20X, K10, 6CH, 10X'}
  q.update(foundationChains=cnt[0],openBackRows=len(cnt),pattern=pattern(cnt,spec))
 q.update(baseRotation=[pi,0,0],alignBottomToY=True,baseOffset=[0,0,0])
 return q
def worn(ver=1,static=False):
 q=coat(ver)
 for key in ('baseRotation','alignBottomToY','baseOffset'):q.pop(key)
 q['garmentConfig']=dict(topDown=True,wearOnPart='at_torso',wearOffsetY=-.5,maxStretchFactor=1.35)
 if static:q['garmentConfig']['fitMode']='static'
 return q
def fitting(p,name,parts,only=None):
 m=solve(p,name,project(parts))
 summary(m)
 if 'head' in m['parts']:
  views(p,name,[0,15,0],44,'fs')
  if 'coat' in m['parts']:
   views(p,name+'wear',[0,18,0],15,'fsb')
   visible(p,['coat'])
   views(p,name+'seated',[0,18,0],15,'fsb')
 else:views(p,name,[0,3.85,0],12.8,'fsbu')
 return m
if __name__=='__main__':
 with browser() as p:
  for v in [0,1,2]:fitting(p,'free%d'%v,[coat(v)])
  fitting(p,'joined',body())
  fitting(p,'put1',body()+[worn(1)])
  fitting(p,'put2',body(wrap=0)+[worn(2,True)])
