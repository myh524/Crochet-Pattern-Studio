"""Literal p2–p5 Melinda transcription; no generated contour substitutions."""
import re
from backend.app.schemas.dsl import (BlueprintImportRequest, DesignBrief, GaugeConfig, PartPattern,
    PartProfile, RoundSpec, StitchOperation, AssemblyStep, ColorSwatch, ShapePrimitive)
from backend.app.engines.linter import STITCH_OP_MATH

SKIN = '奶油肤色'
BLUE = '孔雀蓝'
BROWN = '棕色'
YELLOW = '鹅黄'
CREAM = '奶白'
COLORS = {SKIN:'#FBE3CE', BLUE:'#368B91', BROWN:'#946B47', YELLOW:'#E2B857', CREAM:'#FAF7F2'}


def build_melinda_repro():
    def make(pid, category, expressions, color=SKIN, initial=0):
        rows=[]
        previous=initial
        for i, expression in enumerate(expressions,1):
            expression=re.sub(r'K(\d+)', r'\1K', expression)
            repeat=1
            if '*' in expression:
                expression, n=expression.split('*'); repeat=int(n); expression=expression.strip('()')
            ops=[StitchOperation(op=op,count=int(n or 1)) for n,op in re.findall(r'(\d*)(TA|TV|FV|CH|[XVATFK])',expression)]
            consumed=sum(STITCH_OP_MATH[o.op][0]*o.count for o in ops)*repeat
            produced=sum(STITCH_OP_MATH[o.op][1]*o.count for o in ops)*repeat
            if i==1 and not initial: consumed=0
            rows.append(RoundSpec(round_num=i,operations=ops,repeat_count=repeat,
                stitches_in_consumed=consumed,stitches_out=produced,color=color,
                joined_inputs=max(0,consumed-previous) if i>1 else 0,
                instruction_cn=expressions[i-1]))
            previous=produced
        return PartPattern(part_id=pid,name=pid,category=category,rounds=rows,
            profile=PartProfile(shape='cylinder',target_height_cm=len(rows)/3.5,
                max_diameter_cm=max(r.stitches_out for r in rows)/3.5/3.14159,
                primary_color=color,primary_hex=COLORS[color],closed_end=False))
    leg=['7X','7V','V,4X,4V,4X,V','20X','A,4X,A,2TA,A,4X,A','3X,A,2TA,A,3X']+['10X']*7+['9X,V']+['11X']*7
    parts=[make(side+'_leg','limb',leg) for side in ['left','right']]
    for p in parts:
        for row in p.rounds[:8]: row.color=BROWN
    body=['26X','V,5X,V,6X,V,5X,V,6X','30X','30X','(3X,A)*6','24X','(2X,A)*6']+['18X']*6+['5X,7X,10X,7X,3X','(6X,A)*4','(5X,A)*4','(2X,A)*6','(X,A)*6','(2X,A)*3','9X','9X']
    b=make('body','body',body); b.profile.branch_join={'kind':'crotch_chain','branches':['right_leg','left_leg'],'bridgeChains':2}
    for r in b.rounds[:5]: r.color=BLUE
    parts.append(b)
    head=['9V','(X,V)*9','(2X,V)*9','(5X,V)*6','(6X,V)*6','(7X,V)*6']+['54X']*13+['(7X,A)*6','(6X,A)*6','(5X,A)*6','(4X,A)*6','(3X,A)*6','(2X,A)*6','(X,A)*6','6A']
    parts.append(make('head','head',head,initial=9))
    parts += [make(side+'_arm','limb',['7X']*15) for side in ['left','right']]
    dress=make('dress','clothes',['(3X,V)*5','(4X,V)*5','3X,T,6F,T,8X,T,6F,T,3X','V,X,TV,K8,TV,6X,TV,K8,TV,X,V']+['20X']*4+['(T,TV)*10','(2T,TV)*10','(3T,TV)*10','50T','(4T,TV)*10','60T','60X','60X','60X'],BLUE,initial=20)
    dress.profile.open_back_rows=8; dress.profile.foundation_chains=21
    dress.profile.shape=ShapePrimitive.GARMENT_TUBE; dress.profile.closed_start=False
    dress.rounds[8].loop_mode='FLO'
    # V5 requested extension: blue 60T, yellow/blue/cream 60X; no added increases.
    dress.rounds[14].color=YELLOW
    dress.rounds[16].color=CREAM
    dress.rounds[13].note='本轮指定新增60T孔雀蓝延长圈；保持60针守恒。'
    dress.rounds[14].note='本轮指定60X鹅黄收边；p5的60X标50为笔误，按60核算。'
    dress.rounds[16].note='本轮指定60X奶白底边；不采用原图另织白色蕾丝底层。'
    for r in dress.rounds[:8]: r.is_row=True
    parts.append(dress)
    assembly=[]
    for i,pid in enumerate(['left_leg','right_leg','head','left_arm','right_arm','dress'],1):
        arm='arm' in pid; leg='leg' in pid; target=14 if arm else 1 if leg else 21
        assembly.append(AssemblyStep(step_num=i,source_part_id=pid,target_part_id='body',
            source_anchor=f'{pid}.R{1 if pid=="dress" or pid=="head" else len(next(p for p in parts if p.part_id==pid).rounds)}',
            target_anchor=f'body.R{target}',anchor_mode='ring_to_surface' if pid=='dress' else 'ring_to_ring' if leg else 'crochet_in' if arm else 'top_to_bottom',
            join_style='full_rim' if arm else 'flat_double', join_stitches=7 if arm else None,
            target_round=14 if arm else None, stitch_range=(5,11) if pid=='left_arm' else (22,28) if arm else None,
            leg_slot=pid.split('_')[0] if leg else None,attach_end='first' if pid in ['dress','head'] else 'last',
            # alignWorldDown uses world -Y: +0.88 raises the prior +1.12 placement by 0.24 cm.
            offset_cm=.88 if pid=='dress' else None,
            roll_deg=180 if pid=='dress' else None,conform_strength=0 if pid=='dress' else None,
            method='crochet_in' if arm else '原图解连续连钩',instruction='原身体R35：5X，左臂7X，10X，右臂7X，3X；头部由颈部继续织。' if arm else '按原针表连接。'))
    from backend.app.engines.stitch_math import estimate_inflated_dimensions_cm
    for part in parts:
        if part.category.value != 'clothes':
            part.profile.target_height_cm = max(.51, estimate_inflated_dimensions_cm(part, GaugeConfig(stitches_per_cm=3.5,rows_per_cm=3.5))['inflated_length_cm'])
    return BlueprintImportRequest(gauge=GaugeConfig(stitches_per_cm=3.5,rows_per_cm=3.5,target_height_cm=69/3.5),
        brief=DesignBrief(title='美琳达原版复现（素体+连衣裙）',raw_description='J356-10 p2–p5 原针表复现，不含花边背包发饰。',color_palette=[ColorSwatch(name=k,hex=v) for k,v in COLORS.items()]),
        parts=parts,assembly=assembly,regenerate_rounds=False,auto_fix_lint=False)

