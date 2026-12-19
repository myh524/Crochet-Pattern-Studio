"""Two independent row plans. No input project, presets or anatomical generator."""
from math import pi
from workshop import delta,pattern
import re

cream='#FFE8C9'
peach='#F3A47A'
teal='#176473'
cinnamon='#B86632'
moss='#556729'
oat='#FFDCA1'
ochre='#D48B29'
cocoa='#42231A'
sides=(('l','左',1),('r','右',-1))

def make(key,name,color,counts,note,*,special=None,start='mr',role='accessory',fill=0,**kwargs):
    spec=dict(special or {})
    if start=='mr':spec[1]=f'MR {counts[0]}X'
    elif start=='oval':spec[1]=f'{counts[0]}CH'
    else:
        kwargs['foundationChains']=counts[0]
        if start=='arc':
            kwargs.setdefault('openArcSpanRad',.9*pi)
            kwargs.update(openArcStartRound=0)
    return dict(id='at_'+key,name=name,role=role,color=color,mode='joined',stuffing=fill,visible=True,
                pattern=pattern(counts,spec),notes=note,**kwargs)

def at(q,x,y,z,rot=(0,0,0)):
    q.update(baseOffset=[x,y,z],baseRotation=list(rot),alignBottomToY=True)
    return q

def ring(q,parent,r,end=1,flip=False,offset=(0,0,0),exact=False):
    a=dict(anchorMode='ring_to_ring',targetPart='at_'+parent,targetRound=r,attachRound=end,
           flipChild=flip,offsetX=offset[0],offsetCm=offset[1],offsetZ=offset[2],conformStrength=int(exact))
    if exact:a['legSlot']='right'
    q['attachTo']=a
    return q

def patch(q,parent,r,start,stop,tilt=0,roll=0,offset=0):
    q['attachTo']=dict(anchorMode='ring_to_surface',targetPart='at_'+parent,roundRange=[r,r],stitchRange=[start,stop],
                       attachEnd='last',offsetCm=offset,tiltDeg=tilt,rollDeg=roll)
    return q

def core(animal,rev,loose):
    rabbit=animal=='rabbit'
    if rabbit:
        color=cream
        head=[6,12,18,24,30,36,42,46,49,51]+[52]*5+[50,46,40,34,27,20,14]
        legs=[14,18,20,20,18,16,15,15]
        arm=[6,10,12,12,12,11,11,10,10,10]
        body=[34,38,42,44,44,44,43,41,39,37,35,33,31,30,27,22,17,14]
        joint=14
        tilt=-58
    else:
        color=cinnamon
        head=[6,12,18,24,30,36,42,48,54,59,63,66,68]+[68]*6+[66,62,57,51,45,38,31,24,18]
        legs=[16,22,26,26,25,22,20,19,19,19,19]
        arm=[6,12,15,16,16,16,16,16,16,15,15,14,14,14,14]
        body=[44,49,54,58,60,60,60,59,57,55,53,51,49,47,45,43,41,40,36,31,26,21,18]
        joint=18
        tilt=-65
    foot={3:f'[{cream}] '+delta(18,20)} if rabbit else {}
    if rev:
        if rabbit:
            head.insert(12,52)
            legs=[14,19,22,22,18,15,14,14]
            foot={4:f'[{cream}] 22X',5:'2A, 14X, 2A',6:'A, 12X, 2A',7:'A, 13X'}
            body=[30,32,35,38,40,40,40,39,38,36,34,32,30,29,26,22,17,14]
            tilt=-84
        else:
            head=[6,12,18,24,30,36,42,48,53,57,60,62]+[63]*8+[61,57,52,46,39,32,25,18,18]
            legs=[16,22,26,26,24,20,18,17,17,17,17]
            foot={5:'A, 22X, A',6:'2A, 16X, 2A',7:'A, 16X, A',8:'A, 16X'}
            body=[38,42,46,49,51,52,52,51,50,49,48,47,46,45,44,42,40,38,34,28,23,18,18]
            arm=[6,11,14,15,15,15,14,14,14,14,14,14,14,14,14,14,14]
            tilt=-84
    if rev>=2:
        if rabbit:
            legs[-1]=13
            body[13]=30
        else:
            legs[-3:]=[16]*3
            arm[3:3]=[15,15]
            body[16:19]=[38,36,33]
    if rev>=3:
        if rabbit:
            foot={2:'4X, 5V, 5X',4:f'[{cream}] 22X',5:'7X, 4A, 7X',6:'6X, 3A, 6X',7:'6X, A, 7X'}
        else:
            foot={5:'11X, 2A, 11X',6:'8X, 4A, 8X',7:'8X, 2A, 8X',8:'8X, A, 8X'}
            arm=[6,11,14,15,15,15,14,14,13,13,12,12,12,12,12,12,12,12]
            tilt=-66 if rev>=4 else -79
    bridge=(body[0]-legs[-1]*2)//2
    wrap=3 if rabbit or rev>=3 else 4
    active=body[joint-1]+2*(arm[-1]-2*wrap)
    note=f'裆底绕双腿各 {legs[-1]} 针，桥两面各 {bridge}。R{joint} 两侧腋各并 {wrap}，下圈起前活口 {active}。最后填棉留颈。'
    t=make('torso','梨形身片' if rabbit else '熊身',color,body,note,start='tube',role='body',fill=.68,
        special={} if loose else {joint+1:delta(active,body[joint])})
    if not loose:
        del t['foundationChains']
        t['branchJoin']=dict(kind='crotch_chain',branches=['at_leg_r','at_leg_l'],bridgeChains=bridge,
                             bridgeColor=color,branchYawDeg=-90 if rev>=3 else 90)
    yield t
    for side,label,sign in sides:
        n=legs[0]//2-1
        q=make('leg_'+side,label+'短腿连脚',peach if rabbit else color,legs,
            f'中心起 {n} 锁，两端各 3X，中段两面各 {n-2}X，R1 表示整周。轻填，末圈留活口。',start='oval',
            ovalBase=dict(chainCount=n,aspectRatio=1.72),role='limb',fill=.71,
            special=foot)
        yield q
        q=make('arm_'+side,label+'臂连爪',color,arm,'从掌端向上，少量填棉，腋下留标记。',role='limb',fill=.63)
        if not loose:q['attachTo']=dict(anchorMode='crochet_in',targetPart='at_torso',targetRound=joint,
            semanticZone='shoulder_'+('left' if side=='l' else 'right'),joinStyle='sleeve_wrap',joinStitches=wrap,tiltDeg=tilt,attachEnd='last')
        yield q
    q=make('head','圆头',color,head,'顶心环起，向下收颈，先定五官再填棉，逆向逐针对合。',role='body',fill=.86)
    yield q if loose else ring(q,'torso',len(body),len(head),True,exact=True)

def stripe(n,m,bg,ink,ear=False):
    ops=[op for qty,op in re.findall(r'(\d*)([XVA])',delta(n,m)) for _ in range(int(qty or 1))]
    a,b=(round(len(ops)*.59),round(len(ops)*.91)) if ear else (1,len(ops)-1)
    def run(color,ops):
        return f'[{color}] '+', '.join(ops)
    return ', '.join([run(bg,ops[:a]),run(ink,ops[a:b]),run(bg,ops[b:])])

def rabbit(rev):
    if rev:
        for s,label,sign in sides:
            counts=[6,9,12,15,17,18,18,18,17,16,15,13,11,9]
            if rev>=2:counts=[6,9,13,16,18,18,17,16,15,13,11,9]
            q=make('ear_'+s,label+'长耳含耳心',cream,counts,'从尖端起圈，前弧局部换桃色。根部短针压合，藏针固定。',fill=.05,
               special={i+1:stripe(counts[i-1],counts[i],cream,peach,True) for i in range(2,len(counts)-2)})
            yield at(q,(2.32 if rev>=2 else 2.14)*sign,14.76 if rev>=2 else 14.58,.12,(pi,0,-sign*.43))
        q=make('tail','球尾',cream,[6,12,14,14,12,8],'末圈贴身后，填棉后沿边回缝。',fill=.8)
        yield at(q,0,3.96,-3.35 if rev>=3 else -3.47 if rev>=2 else -3.15,(pi/2,0,0))
        q=make('scarf','青色围圈',teal,[30 if rev>=5 else 32 if rev>=4 else 30]*3,'套入颈部，末圈藏线。',start='tube',role='garment',garmentConfig=dict(topDown=False,maxStretchFactor=1.35))
        yield ring(q,'torso',16,offset=(0,.12 if rev>=5 else 0,0))
        for i in range(2):
            q=make('tie'+str(i),'围巾穗 '+str(i+1),teal,[3]*(9-i),'短边起锁往返，斜向固定于围圈下。',start='arc',
                   wrapOverParent=True,garmentConfig=dict(wearOnPart='at_torso'))
            if rev>=3:yield at(q,1.12+i*.94,(5.32 if rev>=4 else 5.50)+i*.48,2.39-i*.49,(-.26,0,.24+i*.44))
            else:yield at(q,1.12+i*.94,5.85+i*(.48 if rev>=2 else .60),2.14-i*.42,(-.26,0,.24+i*.44))
        return
    for s,label,sign in sides:
        counts=[6,9,12,15,17,18,18,18,17,16,15,13,11,10,9]
        q=make('ear_'+s,label+'长耳',cream,counts,'尖端环起，无填棉，压扁，沿耳根小弧回缝。',fill=.05)
        yield at(q,2.22*sign,13.65,0,(pi,0,-sign*.41))
        q=make('inside_'+s,label+'桃色耳心',peach,[2,3,4,5,6,6,6,6,5,5,4,3,2],'往返钩，沿长耳正面藏线贴缝。',start='arc')
        yield at(q,2.22*sign,14,.92,(pi,0,-sign*.41))
    q=make('tail','球尾',cream,[6,12,14,14,12,8],'填棉后末圈沿身后缝合。',fill=.8)
    yield ring(q,'torso',5,3,False,(0,0,-3.61))
    q=make('scarf','青色围圈',teal,[30,30,30],'起锁一圈，先套入颈再缝头。',start='tube',role='garment',
           garmentConfig=dict(topDown=False,maxStretchFactor=1.35))
    yield ring(q,'torso',16)
    for i in range(2):
        q=make('tie'+str(i),'围巾穗 '+str(i+1),teal,[3]*(7-i),'短边起锁往返，斜向固定于围圈下。',start='arc')
        yield at(q,1.68+i*.81,5.7+i*.55,2.55,(-.25,0,.24+i*.52))

def bear(rev):
    if rev:
        for s,label,sign in sides:
            q=make('ear_'+s,label+'圆耳',cinnamon,[6,12,17,20,20,19,16,12],'穿过帽孔再收根。',fill=.27)
            if rev>=2:
                q=make('ear_'+s,label+'圆耳片',cinnamon,[4,6,7,7,6,5,4],'从耳尖开始，往返，穿孔后短边贴头回缝。',start='arc',openArcSpanRad=.45*pi)
                if rev>=4:
                    disk=make('ear_'+s,label+'圆耳',cinnamon,[6,12,17],'圆耳外片环钩，沿下弧缝到耳根片。')
                    yield at(disk,4.96*sign,19.52,-.28 if rev>=6 else .08,(-pi/2,0,0))
                    tab=make('root_'+s,label+'耳根穿片',cinnamon,[2]*3 if rev>=5 else [3]*4,'底边贴头，穿过帽孔，顶边接圆耳。',start='arc')
                    if rev>=6:
                        xyz=(4.01,18.66,-.36) if sign>0 else (-3.775,19.015,-.33)
                        yield at(tab,*xyz,(0,0,-sign*.79))
                        continue
                    yield at(tab,3.73*sign,18.97 if rev>=5 else 18.62,.04 if rev>=5 else .08,(0,0,-sign*.79))
                    continue
                if rev>=3:
                    q['mode']='flat'
                    yield at(q,4.39*sign,18.33,.08,(pi,0,-sign*.79))
                    continue
                yield at(q,4.42*sign,18.60,.08,(pi,0,-sign*.79))
                continue
            yield at(q,4.21*sign,18.42,.03,(pi,0,-sign*.79))
        q=make('muzzle','象牙口鼻',cream,[6,12,18,22,23,21],'浅填，沿缘贴缝在头前。',fill=.49,
               wrapOverParent=True,garmentConfig=dict(wearOnPart='at_head'))
        if rev>=3:
            q['pattern']=pattern([6,12,17,20,20],{1:'MR 6X'})
        yield at(q,0,13.55 if rev>=3 else 13.45,5.12,(-pi/2,0,0))
        q=make('nose','鼻尖',cocoa,[5,8,7],'绣纵线和嘴角。',fill=.3)
        yield at(q,0,15.02,6.29 if rev>=2 else 6.06,(-pi/2,0,0))
        counts=[6,12,18,24,30,36,42,48,54,60,65,69,71,72]+[72]*10+[71,70,69,68,66,64]
        q=make('hood','苔绿兜帽',moss,counts,'后脑向面口环钩，两处跳针补锁留耳孔。末圈燕麦色。先夹耳再固定。',
            special={18:'38X, K10, 10CH, 10X, K10, 10CH, 4X',30:f'[{oat}] '+delta(66,64)},
            wrapOverParent=True,sphericalWrap=True,garmentConfig=dict(wearOnPart='at_head'))
        if rev>=2:
            counts=[6,12,18,24,30,36,42,48,54,60,64,66]+[56]*12+[55,54,53,51,49,47]
            q=make('hood','开颈兜帽',moss,counts,'从后脑向前，R13 起留颈口往返，末圈燕麦色。',
                special={13:'K5, 56X, K5',22:'14X, K9, 9CH, 10X, K9, 9CH, 14X',30:f'[{oat}] '+delta(49,47)},
                openArcStartRound=12,openArcSpanRad=1.65*pi,wrapOverParent=True,sphericalWrap=True,garmentConfig=dict(wearOnPart='at_head'))
            if rev==5:
                counts=[6,12,18,24,30,36,42,48,54,60,50,53,55]+[56]*11+[55,54,53,51,49,47]
                q['pattern']=pattern(counts,{1:'MR 6X',11:'K5, 50X, K5',22:'14X, K9, 9CH, 10X, K9, 9CH, 14X',30:f'[{oat}] '+delta(49,47)})
                q['openArcStartRound']=10
                q['notes']='从后脑环钩，R11 起留颈口往返。末行燕麦色，R22 跳针补锁留耳孔。'
            if rev>=6:yield at(q,0,12.17,-.62,(pi/2,0,pi))
            else:yield at(q,0,12.20 if rev>=4 else 12.40 if rev>=3 else 11.95,-.26,(pi/2,0,pi))
        else:yield at(q,0,10.65,-.35,(pi/2,0,0))
        counts=[31,39,47,54,61,68,74,79,83,87,90,93,95,97,99,101]
        if rev>=2:counts=[31,40,49,58,66,73,78,82,85,88,90,92,94,96]
        if rev>=3:counts=[32,40,48,56,64,71,76,80,83,86,88,90,92,94,96,98]
        spec={i+1:stripe(counts[i-1],counts[i],oat,moss) for i in range(1,len(counts)-1)}
        if rev>=2:
            for i in range(8,len(counts),2):
                spec[i+1]=f'K, '+stripe(counts[i-1]-2,counts[i],oat,moss)+', K'
        spec[len(counts)]=f'[{oat}] '+delta(counts[-2],counts[-1])
        q=make('cape','开边短斗篷',moss,counts,'颈口起锁，逐行翻面，两端不引拔。下摆和两侧燕麦色。',start='arc',
           openArcSpanRad=(1.82 if rev>=4 else 1.85 if rev>=3 else 1.74 if rev>=2 else 1.85)*pi,role='garment',special=spec,
           garmentConfig=dict(topDown=True,wearOnPart='at_torso',wearOffsetY=.12 if rev>=3 else .15,maxStretchFactor=1.35))
        yield q
        yield at(make('stem','蘑菇柄',oat,[5,6,6,6],'底起，固定在菌盖内。',fill=.4),0,10.32 if rev>=2 else 10.55,4.08 if rev>=4 else 3.94 if rev>=2 else 3.15)
        yield at(make('button','蘑菇盖扣',ochre,[6,12,14,14],'顶心起，浅色小点另绣。',fill=.35),0,11.40 if rev>=2 else 11.36,4.34 if rev>=4 else 3.98 if rev>=3 else 3.74 if rev>=2 else 3.14,(pi,0,0))
        return
    for s,label,sign in sides:
        q=make('ear_'+s,label+'圆耳',cinnamon,[6,12,17,20,20,19,16,14],'外缘起圈，压成弧，穿过帽孔再收根。',fill=.25)
        yield at(q,4.53*sign,18.88,.06,(pi,0,-sign*.79))
    q=make('muzzle','象牙口鼻',cream,[6,12,18,22,23,21],'环起向外，微填，沿口鼻外缘固定。',fill=.49)
    yield at(q,0,14.22,4.8,(-pi/2,0,0))
    q=make('nose','鼻尖',cocoa,[5,8,7],'短针鼻头，另绣纵线和嘴角。',fill=.3)
    yield at(q,0,16.1,5.95,(-pi/2,0,0))
    counts=[6,12,18,24,30,36,42,48,54,60,66,71,74,76,77,78,78,78,78,78,78,77,76,75,74,73]
    q=make('hood','苔绿兜帽',moss,counts,'后脑向面口环钩，同圈两处跳针补锁留耳孔。最后一圈燕麦色。先夹耳再固定。',fill=0,
           special={16:'5X, K9, 9CH, 13X, K9, 9CH, 40X, V',26:f'[{oat}] '+delta(74,73)},
           wrapOverParent=True,sphericalWrap=True,garmentConfig=dict(wearOnPart='at_head'))
    yield at(q,0,11.5,-1,(pi/2,0,0))
    counts=[40,44,48,52,56,60,64,68,72,76,80,84,88,92,96,100,104]
    q=make('cape','开边短斗篷',moss,counts,'颈口起锁，逐行翻面，两端不引拔。下摆燕麦色，前中留空。',start='arc',
       openArcSpanRad=1.8*pi,role='garment',special={17:f'[{oat}] '+delta(100,104)},
       garmentConfig=dict(topDown=True,wearOnPart='at_torso',wearOffsetY=.12 if rev>=3 else .15,maxStretchFactor=1.35))
    yield q
    yield at(make('stem','蘑菇柄',oat,[5,6,6,6],'底起，固定在菌盖内。',fill=.4),0,9.45,3.67)
    yield at(make('button','蘑菇盖扣',ochre,[6,12,14,14],'顶心起，浅色小点另绣。',fill=.35),0,10.44,3.7,(pi,0,0))

def project(animal,rev=0,loose=False):
    parts=list(core(animal,rev,loose))+list((rabbit if animal=='rabbit' else bear)(rev))
    label='长耳兔' if animal=='rabbit' else '斗篷熊'
    if loose:
        for i,q in enumerate(parts):
            for key in ['attachTo','garmentConfig','wrapOverParent','sphericalWrap','baseRotation']:
                q.pop(key,None)
            at(q,(i%4-1.5)*19,(i//4)*17,0)
    colors=sorted(set([p['color'] for p in parts]+([oat] if animal=='bear' else [])))
    return {'$format':'crochet3d','version':'1.0.0','meta':dict(name=label+(' · 拆件' if loose else ' · 整装')+' '+str(rev),
         id=animal+str(rev)+str(int(loose)),description='按针表翻面或齐平引拔，起立和接头引拔不计。'),
         'gauge':dict(stitchesPerCm=2.15,rowsPerCm=2.37,stretchFactor=1.05),
         'simulation':dict(spiralMode=False,spiralShift=0,globalInflation=1,bendingStiffness=.43,iterations=150),
         'viewport':dict(renderMode='yarn3d',studioTheme='light',flipVertical=False,showRuler=False,showAnchors=False,
            showFaceDecor=not loose,camera=dict(position=[0,31,110] if loose else [0,11,35],target=[0,31 if loose else 11,0])),
         'faceLandmarks':dict(eye_size_mm=10 if animal=='rabbit' else 11,eye_hex='#281B16',blush_hex='#F6A398'),
         'yarnPalette':[dict(key='c'+str(i),name=c,hex=c) for i,c in enumerate(colors)],'parts':parts}
