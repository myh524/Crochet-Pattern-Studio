"""Uniform-specific project source; not needed by independent trials."""
from workshop import *
source=read(A/'atlas.cro3d')
assert sha((A/'atlas.cro3d').read_bytes())==read(A/'verify.json')['sha256']
original={p['id'][3:]:p for p in source['parts']}
def part(k):
 p=copy.deepcopy(original[k])
 for tag in ('baseRotation','baseOffset','alignBottomToY'):p.pop(tag,None)
 return p
def project(parts):
 f=copy.deepcopy(source)
 f['meta'].update(id='atlas56sewn',name='校服娃娃 · 整装试样',description='由原 45 件组装，首锁及圈末引拔不计针，详见各片 notes。')
 f['meta'].update(tags=['校服','整装','实导'],updatedAt='2026-12-20T00:00:00+08:00')
 f['parts']=list(parts);f.pop('stats',None)
 f['viewport'].update(showFaceDecor=True,showRuler=False,showAnchors=False,camera=dict(position=[0,15,47],target=[0,15,0]))
 f['faceLandmarks']=dict(eye_size_mm=15.7,eye_hex='#411930',blush_hex='#f27e80',eye_round_range=[17,21],eye_spacing_stitches=10)
 return f
def at(k,xyz,rot=(0,0,0)):
 q=part(k);q.update(baseOffset=list(xyz),baseRotation=list(rot),alignBottomToY=True)
 return q
def garment(plate,config=None):
 plate.update(role='garment',garmentConfig=config or dict(topDown=False));return plate
def join(k,parent,r,child=1,flip=False,amount=0,shift=(0,0,0)):
 q=part(k)
 q.update(attachTo=dict(anchorMode='ring_to_ring',targetPart='at_'+parent,targetRound=r,attachRound=child,flipChild=flip,offsetX=shift[0],offsetCm=shift[1],offsetZ=shift[2],conformStrength=amount))
 return q
def surface(k,parent,r,s,tilt=0,roll=0,gap=.12,end='first',down=False):
 q=part(k)
 q.update(attachTo=dict(anchorMode='ring_to_surface',targetPart='at_'+parent,roundRange=[r,r],stitchRange=list(s),attachEnd=end,offsetCm=gap,alignWorldDown=down,tiltDeg=tilt,rollDeg=roll))
 return q
