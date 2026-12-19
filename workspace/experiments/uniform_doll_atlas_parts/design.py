"""Hand-authored piece definitions. Run with Studio's interpreter."""
import re,math,itertools,json,sys
from backend.app.engines.stitch_math import parse_stitch_expression
from palette import skin,hair,pink,ivory,jade,oat,blue,wine,coffee,pine
pi=math.pi
flip=[pi,0,0]
def runops(ops):
    return ', '.join(('' if n==1 else str(n))+op for op,g in itertools.groupby(ops) for n in [len(list(g))])
def change(n,m,phase=.5):
    delta=abs(m-n)
    a=['X']*min(m,n)
    for i in range(delta):a[int((i+phase)*len(a)/delta)]='V' if m>n else 'A'
    return runops(a)
def design(key,name,plate,shade,counts,notes,diff,*,special=None,paint=None,mode='joined',fill=0,rot=None,role='accessory',**ext):
    n=0
    rows=[]
    for k,m in enumerate(counts,1):
        op=(special or {}).get(k)
        if not op:op=change(n,m,.32 if k%2 else .75) if n else str(m)+'X'
        studio_op=re.sub(r'\[#[0-9a-fA-F]+\] ', '',op).replace('MR ','').replace('K','SKIP')
        if 'BOTH' in op:studio_op=re.sub(r'(BLO|FLO|BOTH) (\d*[XV])',r'\2(\1)',studio_op)
        check=parse_stitch_expression(studio_op,n)
        assert check['stitches_out']==m and (k==1 or check['stitches_in_consumed']==n),(name,k,n,m,op,check)
        tag='['+paint[k]+'] ' if paint and k in paint else ''
        op=re.sub(r'(\d+)K',r'K\1',op)
        rows.append(f'R{k}: {tag}{op}')
        n=m
    if mode=='arc':ext.update(openArcStartRound=0,openArcSpanRad=pi*.9,foundationChains=counts[0])
    if mode in ('arc','flat'):notes='起 '+str(counts[0])+' 锁针，另起 1 针后回钩 R1，每行翻面。'+notes
    x=dict(id='at_'+key,name=name,role=role,color=shade,mode='joined' if mode=='arc' else mode,stuffing=fill,visible=True,pattern='\n'.join(rows),notes=notes,baseOffset=[0,0,0],alignBottomToY=True,**ext)
    if rot:x['baseRotation']=rot
    return x,dict(plate=plate,diff=diff,counts=counts)
def parts():
    yield design('head','头部 · 圆颊',0,skin,[6,12,18,24,30,36,42,48,53,57,60,62,64]+[65]*5+[67]*5+[66,64,61,57,52,47,42,36,30,23,16],
      '从头顶环起，R19–23 扩颊。R29 前定位绣眼，填棉后留 16 针颈孔。每圈以正脸中央为相对第 0 针，眼心 R19 左右各 5 针，眼宽 4 针高 5 圈。眉 R15，笑口 R23–24。','颊部为整圈加宽，原图眼眉与笑口按刺绣处理，预览保留素面。',role='body',special={1:'MR 6X'},fill=.88,rot=flip)

    yield design('torso','躯干与短颈',0,skin,[44]*6+[43,42,40,38,36,34,33]+[33]*4+[34,36,38,40,41,41,41,40,38,36,32,26,20]+[16]*5,
      '胯底起 44 锁成环，R1 回钩同数短针。上下开口，R14–17 为腰线，R31 起短颈。胯底夹扁后两侧预留腿顶各 18 针，余下前后各 4 针对缝，封口前填棉。','独立放置，胯口较图中圆，尚需横向捏扁。胸腰为环向收放。',role='body',foundationChains=44,fill=.54)
    for side,cn in [('l','左'),('r','右')]:
        yield design('arm_'+side,cn+'臂与手',0,skin,[6,12,15,16,16,15,13,12]+[12]*8+[13]*8+[14]*8,
          '指端环起，掌部略鼓，R8 收到细腕，向上缓放；轻填，肩口 14 针留线。','圆手连钩，未分指。需用掌围试过袖口。',role='limb',special={1:'MR 6X'},fill=.62)
    for side,cn in [('l','左'),('r','右')]:
        yield design('leg_'+side,cn+'腿脚 · 松绿换肤色',0,pine,[16,22,26,26,26,26,24,21,18,16]+[14]*5+[15]*4+[16]*8+[17]*7+[18]*6,
          '足底起 7 锁另起 1，在首尾各 3X、中段两面各 5X。R1 记整周 16 针，标记趾尖为圈首。R4 挑后半针松引拔一周立边（26 引拔计针），R7–11 趾端集中减。R22 末引拔带入肤色，R23 起连钩，R31 中长针补高度。全程同线径，边填边向上，留 18 针腿口。','足尖靠偏减形成，足背弯度和换色位置按针心检查，填棉会改变足宽。',role='limb',ovalBase={'chainCount':7,'aspectRatio':1.95},special={1:'16CH',2:'2V, 5X, 3V, 5X, V',3:'V, 8X, V, 2X, V, 8X, V',4:'BLO 26SL',7:'A, 22X, A',8:'2A, 18X, A',9:'A, 15X, 2A',10:'A, 14X, A',11:'A, 12X, A',31:'17T'},paint={23:skin},fill=.72,rot=[0,-pi/2,0])
    yield design('cap','发帽 · 开口圆顶',1,hair,[6,12,18,24,30,36,42,48,54,59,63,66,68,69]+[70]*9,
      '顶心环起，R14 后放平，留整圈 70 针帽口。前中预留 15 针排刘海，左右各 3 针接侧束，其余试排后卷。','无头部支撑，碗口收放需用实测头围校准。',special={1:'MR 6X'},rot=flip)
    for i,lab in enumerate(['左外','左内','中央','右内','右外']):
        yield design('bang'+str(i),lab+'刘海片',1,hair,[3]*13+[3,3],
        '从根边向下钩，五片根边共 15 针，收尾藏在线内。仅根边并缝，其余悬离。','单片未定型。底角收线时略向内折。',mode='arc',rot=[0,0,pi])
    for side,cn in [('l','左'),('r','右')]:
        yield design('lock_'+side,cn+'侧发束',1,hair,[3]*31,
         '从根起窄片。R23、25 同向偏移，R29 回弯；湿定型将下段按左右方向反向别弯。','末段反弯幅度小于图示，尾端弧度取决于定型。',mode='arc',special={k:('V, A' if (side=='l')==(k<29) else 'A, V') for k in (23,25,29)},rot=[0,0,pi])
    for i,lab in enumerate(['左外','左内','中央','右内','右外']):
        yield design('wave'+str(i),lab+'后发卷束',1,hair,[5]*38,
        '从发根向下每行宽 5 针，R19、23 向一侧偏移，R27、31 反向，R35 再回弯。末端 5 cm 湿定型作 S 弯，根边平排。','本次取五束。平钩状态无法保持参考图的深 S 弯。',mode='arc',special={19:'V, 2X, A',23:'V, 2X, A',27:'A, 2X, V',31:'A, 2X, V',35:'V, 2X, A'},rot=[0,0,pi])
    for side,cn in [('l','左'),('r','右')]:
        yield design('ear_'+side,cn+'耳 · 小扇片',2,skin,[4,6,6,4,2],
          '平根在下，从两端加宽再收圆。末针藏在弧边，初行四针作耳根，不塞棉。','根边平，边缘微卷。需压整。',mode='arc',special={2:'V, 2X, V',4:'A, 2X, A',5:'2A'})
    for side,cn in [('l','左'),('r','右')]:
        yield design('clip_'+side,cn+'粉色三角发饰',2,pink,[7,7,5,5,3,2],
        '从宽边向尖角，R3、5 两边各减 1，R6 再减 1，留宽边两端线尾各 8 cm。','实机角较圆钝，宽边需拉开定型。',mode='arc',special={3:'A, 3X, A',5:'A, X, A',6:'A, X'},rot=[0,0,pi])
    for side,cn in [('l','左'),('r','右')]:
        yield design('collar_'+side,cn+'白翻领',2,ivory,[3]*5+[4]*2+[5]*2,
        '后颈向前各做一半，靠外缘放宽形成领尖。各 9 行，内缘总长约 5.8 cm。背中留活口，前端贴前襟。','未绕颈翻折。两个前角待压。',mode='arc',special={6:'V, 2X' if side=='l' else '2X, V',8:'V, 3X' if side=='l' else '3X, V'},rot=[0,0,pi/2 if side=='l' else -pi/2])
    yield design('bib','白色尖前襟',2,ivory,[6,6,6,5,4,3,2],
      '领下向尖端收，顶边两侧各接 3 针白领。','白色小尖片，未压在领片下。',mode='arc',rot=[0,0,pi])
    yield design('bow','绿领结 · 双层结翼',2,jade,[3,4,4,5,5,5,5,5,5,5,4,4,3,3]*2,
      '短边起，R7 和 R21 向后折，首末两边在背中相缝。中心捏褶，外端撑开。','双层结翼仅展平，折后估宽 4.5 cm，未束扎。',mode='arc',rot=[0,0,pi/2])
    yield design('knot','绿领结 · 束带',2,jade,[2]*9,
      '沿两层结翼中心绕一圈，背面试量后对缝。','未缠绕，长度需随捏褶厚度微调。',mode='arc')
    for side,cn in [('l','左'),('r','右')]:
        yield design('tail_'+side,cn+'绿领结尾片',2,jade,[2,3,3,4,4],
          '从束带下缘向外放宽，末端斜边自短针过渡到中长针。','未叠至结翼下。',mode='arc',special={5:'2X, 2T' if side=='l' else '2T, 2X'},rot=[0,0,pi])
    yield design('coat','米色外套衣身 · 开襟双袖洞',3,oat,
      [22,28,34,40,46,48,48,48,48,44,44,44,44,44,44,42,40,38,38,38,40,42,44,46,48,50,52,54],
      '领口 22 锁另起 1，前中开襟全程往返。R10 用 R9 的 1–7、18–31、42–48 针，跳过 8–17、32–41，各补 8 锁；R11 每锁入 1X。R18–20 为腰线。门襟三处用深咖线绕结作扣，另一侧留线袢。','独立领片、驳头、袋盖未缝。无支撑时袖洞压扁、门襟贴合。后中下摆暂为连续边，未做图示小开衩。',role='garment',openBackRows=28,foundationChains=22,rot=flip,special={10:'7X, 10K, 8CH, 14X, 10K, 8CH, 7X'})
    yield design('lapel_band','米色外套 · 翻领带',3,oat,[3]*24,
      '短边起，长边对应领口 22 针，两端各余一行收边；后中对齐。','未绕颈翻下。',mode='arc',rot=[0,0,pi/2])
    for side,cn in [('l','左'),('r','右')]:
        yield design('lapel_'+side,cn+'外套驳头',3,oat,[2,3,4,5,5,4,3,2],
          '窄端向上，沿外缘单边加减，内缘缝门襟上段。','实机片边略卷，两个尖角需压整。',mode='arc',special={k:op if side=='l' else ', '.join(reversed(op.split(', '))) for k,op in [(2,'V, X'),(3,'2X, V'),(4,'V, 3X'),(6,'A, 3X'),(7,'2X, A'),(8,'A, X')]})
        yield design('pocket_'+side,cn+'外套袋盖 · 白边',3,oat,[4]*6,
          '从左右短边向内钩 6 行，针表按正面同侧列出，实钩第 1、3、5 行首针和第 2、4、6 行末针用乳白线短针，沿下缘成线。衣身腰下两侧对称定位。','图中为装饰袋盖，未加内袋。',mode='arc',special={k:f'[{ivory}] X, [{oat}] 3X' for k in range(1,7)},rot=[0,0,-pi/2])
    for side,cn in [('l','左'),('r','右')]:
        yield design('sleeve_'+side,cn+'袖 · 白线袖口',3,oat,[19,19,19,19,18]+[18]*10+[19]*7+[20]*5,
          '袖口 19 锁合圈，R1 挑锁针 19X。R4 白线，R5 挑后半针转回米色。向肩放到 20 针。腋下对 8 锁，余 12 针对 10 跳针及两角。','袖口白边一圈，未翻折。需试套 16 针掌围。',role='garment',garmentConfig={'topDown':False},foundationChains=19,paint={4:ivory,5:oat},special={5:'BLO 8X, A, 9X'})
    # Each sector records a ridge stitch, then a reverse crease at the inside.
    skirt=[37]*3+[48]*3+[60]*4+[72]*4+[84]*6
    ribs={4:'BLO '+change(37,48)}
    for k,m in enumerate(skirt,1):
        if k<5:continue
        w=skirt[k-2]//12
        seg='BLO X, BOTH '+str(w-3)+'X, FLO X, BOTH '+('V' if skirt[k-2]<m else 'X')
        ribs[k]=', '.join([seg]*12)
    yield design('skirt','蓝灰百褶裙 · 后开口',3,blue,skirt,
      '后中 37 锁另起 1。R1–12 翻面，R13 起合圈引拔。R4 外放，R5 起十二褶，每组内外半针对应山折和谷折；反面行按正面针位逆读并交换内外半针。R15 乳白细线，R17–19 宽白边，R20 蓝灰压边。后腰做线袢配白扣。','后中开口两边贴近，腰头有一处突针。半针只给出褶线，需按线折烫定型，实机不会自动压出锐褶。',role='garment',foundationChains=37,openBackRows=12,rot=[0,0,pi],special=ribs,paint={15:ivory,16:blue,17:ivory,20:blue})
    for side,cn in [('l','左'),('r','右')]:
        yield design('shoe_'+side,cn+'鞋 · 深咖底连酒红围帮',4,coffee,[18,24,30,30,28,26,24,24],
          '起 8 锁另起 1，首尾各 3X，长边各 6X。R1 记整周 18。趾尖标作圈首，R4 后半针立边，R5 换酒红。末圈共 24 针，趾尖左右各 6 针待缝鞋面，后半口保持开放。','楦宽优先给双色足留量，实机围帮上缘比原图宽圆。',ovalBase={'chainCount':8,'aspectRatio':2.2},special={1:'18CH',2:'2V, 6X, 3V, 6X, V',3:'V, X, V, 7X, V, X, V, X, V, 7X, V, X',4:'BLO 30X'},paint={5:wine},rot=[0,-pi/2,0])
        yield design('vamp_'+side,cn+'鞋 · 酒红鞋面',4,wine,[4,6,7,7,7,7,6,5],
          '从趾尖向脚背，先两边放针后收。前 4 针对趾尖，左右前六行行端各挑 4 点（R1、3、4、6）对应围帮，R7–8 悬空作鞋舌。','实机卷曲比原图深。需铺平前缘试夹，留后口穿脚，未试装。',mode='arc',special={2:'V, 2X, V',3:'3X, V, 2X'})
        yield design('strap_'+side,cn+'鞋 · 酒红搭带',4,wine,[2]*10,
          '短边起，横跨鞋舌近 R6 处。两端各 2 针固定在围帮与鞋面接缝附近。','平放，跨高留待试鞋。',mode='arc',rot=[0,0,pi/2])

if __name__ == '__main__':
    json.dump(list(parts()),sys.stdout,ensure_ascii=True,allow_nan=False)
