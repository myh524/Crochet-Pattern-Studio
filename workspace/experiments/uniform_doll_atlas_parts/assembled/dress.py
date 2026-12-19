"""Assembly, with only native anchor, panel, yarn and collision data."""
from cut import *
def shell():
 q=worn(1)
 cnt=[27,33,39,45,51,57,62,66,54,51,48,45,44,46,50,54,58,61,64,66,68,70,72]
 q.update(openBackRows=len(cnt),foundationChains=cnt[0],pattern=pattern(cnt,{9:'10F, K14, 8CH, 18F, K14, 8CH, 10F'}))
 lines=q['pattern'].splitlines()
 for i in (5,6,7,9,10,11,12):
  st='E' if i==7 else ('F' if i in (6,9,10,11,12) else 'T')
  lines[i]=lines[i].replace('X',st).replace('V',st+'V').replace('A',st+'A')
 q['pattern']='\n'.join(lines)
 q['notes']='领口往返，R8 两侧各留 14 针，R9 补 8 锁，各 22 针与袖山对齐。'
 return q
def sleeve(side):
 q=surface('sleeve_'+side,'arm_'+side,31,(4,10),tilt=-101 if side=='l' else -102.1,roll=90 if side=='l' else 88,gap=-.3 if side=='l' else -.60,end='last')
 q.update(foundationChains=22,pattern=pattern([22]*4+[20]*5+[19]*6+[20]*5+[21]*3+[22]*3,{4:'[#FFF8E9] 22X',5:'[#DBAD7D] BLO 4X, A, 9X, A, 5X'}))
 q['garmentConfig']=dict(topDown=False,maxStretchFactor=1.35)
 q['notes']='起 22 锁合圈，四圈袖口，R4 白，R5 留前半针翻痕，之后钩向 22 针袖山。'
 return q
def skirt():
 q=part('skirt')
 q.update(foundationChains=46,pattern=pattern([46,46,46,48],{4:'BLO '+delta(46,48)})+'\n'+'\n'.join(q['pattern'].splitlines()[4:]))
 q['garmentConfig']=dict(wearOnPart='at_torso',wearOffsetY=-7.05,maxStretchFactor=1.35)
 return q
def cap():
 q=join('cap','head',1,1,True,0,(0,.39,0));q.update(wrapOverParent=True,sphericalWrap=True,pattern='\n'.join(q['pattern'].splitlines()[:20]))
 return q
def place(k,x,y,z,rot=(0,0,0)):
 return at(k,(x,y,z),rot)
def hair():
 yield cap()
 for i,x in enumerate([-2.1,-1.05,0,1.05,2.1]):
  q=join('bang'+str(i),'cap',9,1,True,0,(x,.03,2.93-.2*x*x));q['pattern']=pattern([3]*11);yield q
 for s,t in [('l',1),('r',-1)]:
  yield join('ear_'+s,'head',20,3,False,0,(3.91*t,0,.28))
  yield join('lock_'+s,'cap',13,1,True,0,(3.56*t,-.1,2.59))
  yield join('clip_'+s,'cap',14,1,True,0,(3.5*t,.1,3.12))
 for i,x in enumerate([-3.48,-1.8,0,1.8,3.48]):
  q=join('wave'+str(i),'head',12,1,True,0,(x,-.09,-4.3+.125*x*x));q.update(pattern=q['pattern'].replace('5X','6X').replace('2X','3X'),foundationChains=6);yield q
 for j,x in enumerate([-2.66,-.91,.91,2.66]):
  q=join('wave2','cap',15,1,True,0,(x,-.05,-4.43+.135*x*x))
  q.update(id='at_under'+str(j),name='后发 · 补束 '+str(j+1),pattern='\n'.join(q['pattern'].splitlines()[:31]))
  yield q
def trims():
 # Flat ribbon folds into two halves. Pinch the centres before wrapping.
 for s,t in [('l',1),('r',-1)]:
  yield place('collar_'+s,t*1.14,20.95,2.99,(0,t*.17,t*1.18))
  q=place('lapel_'+s,t*1.23,19.14,3.12,(-.18,t*.3,-t*.55));q.update(pattern=pattern([2,2,3,3,3,4,4,4,3,2]));yield q
  yield place('pocket_'+s,t*1.78,14.62,3.01,(-t*.60,-.40,-pi/2))
  yield place('tail_'+s,t*.85,19.99,3.32,(0,0,pi+t*.48))
 q=place('bib',0,19.34,3.13,(.1,0,pi));q.update(foundationChains=7,pattern=pattern([7,7,7,7,7,7,6,5,4,3,2]));yield q
 q=join('lapel_band','torso',34,1,True,0,(0,-.31,0));q.update(foundationChains=24,pattern=pattern([24,28,32,36]),openArcSpanRad=1.4*pi,garmentConfig={'wearOnPart':'at_coat'});yield q
 q=place('bow',0,20.96,3.45,(0,0,pi/2))
 q.update(pattern=pattern([5]*4+[4,3,3,3,4]+[5]*4),foundationChains=5,notes='结翼正面起 5 锁，往返收腰，两端折回，背缝处束紧。')
 yield q
 q=place('knot',0,21.05,3.86);q.update(pattern=pattern([2]*5));yield q
 q=place('lapel_l',.1,14.4,2.82,(-.16,0,0))
 q.update(id='at_placket',name='外套 · 前扣襟',pattern=pattern([2]*15),garmentConfig=dict(wearOnPart='at_coat'),notes='两针宽短针带，沿前中从下摆往上暗缝，三扣穿过襟带。')
 yield q
 for i,(y,z) in enumerate([(18.56,3.21),(17.24,2.99),(15.86,3.38)]):
  yield dict(id='at_button'+str(i),name='外套棕扣 '+str(i+1),role='accessory',color=coffee,stuffing=0,mode='joined',visible=True,pattern='R1: MR 6X\nR2: 6X',notes='环起 6 针，平钩一圈，穿线收紧，缝门襟。',baseOffset=[0,y,z],alignBottomToY=True,baseRotation=[-pi/2,0,0])
def shoes():
 for s,t in [('l',1),('r',-1)]:
  q=surface('shoe_'+s,'leg_'+s,7,(0,23),0,90,.09355 if s=='l' else .06,'last',True)
  q.update(wrapOverParent=True)
  yield q
  q=place('vamp_'+s,1.74*t,1.52,1.38,(-1.39,0,0))
  q.update(garmentConfig={'wearOnPart':'at_leg_'+s});yield q
  q=place('strap_'+s,1.74*t,2.05,1.02,(0,pi/2,pi/2))
  q.update(pattern=pattern([2]*8),garmentConfig={'wearOnPart':'at_leg_'+s});yield q
def allparts():
 items=body(-68)+[shell(),sleeve('l'),sleeve('r'),skirt()]+list(hair())+list(trims())+list(shoes())
 for q in items:
  k=q['id'][3:]
  if k=='skirt':q['notes']=q['notes'].replace('37 锁','46 锁')
  if k=='head':q['notes']+=part('head')['notes']
  if k=='lapel_band':q['notes']='后领挑 24 锁，逐行加至 36。首尾向前翻至两侧驳领上缘，中心固定颈后。'
  if k.startswith('wave'):q['notes']=q['notes'].replace('5 锁','6 锁').replace('宽 5','宽 6')
  if k.startswith('under'):q['notes']='起 5 锁往返 31 行，补缝在相邻两后卷之间，交错藏住后脑。'
  if k.startswith('lapel_') and k!='lapel_band':q['notes']='2 锁起，10 行。窄端对第一扣上方，侧缘缝到白领下，保留内侧翻边。'
  if k=='bib':q['notes']='7 锁起往返，领下收尖，领片左右各接 3 针，中间留 1 针定位领结。'
  if k=='coat':q['notes']+='后中起 27 锁。R6 中长针，R7、9–13 长针，R8 长长针。起立分别 2、3、4 锁，均不另计。后中上段穿好暗缝，下 4 行留衩，前中心另钉扣襟。'
 return items
def fit(p,parts,name,cam=[0,15.2,0]):
 f=project(parts);m=solve(p,name,f);summary(m)
 views(p,name,cam,46,'fsbq')
 views(p,name+'coat',[0,18,0],16,'fsb')
 views(p,name+'hair',[0,26,0],16,'fsb')
 views(p,name+'feet',[0,1.55,0],12,'fs')
 return m
if __name__=='__main__':
 with browser(660,840) as p:fit(p,allparts(),'fit7')
