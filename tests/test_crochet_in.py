import pytest
from backend.app.schemas.dsl import PartPattern, PartProfile, GaugeConfig
from backend.app.engines.stitch_math import generate_part_rounds, compute_operations_io
from backend.app.engines.linter import validate_part_rounds

@pytest.mark.parametrize('flatten', [True, False, {'enabled':True,'seamClosed':True,'transitionRounds':2,'foldAxis':'z','thicknessRatio':0.4}])
def test_flatten_contract(flatten):
    p=PartPattern(part_id='arm',name='手臂',category='limb',flattenTop=flatten,profile=PartProfile(shape='cylinder',target_height_cm=4,max_diameter_cm=2,closed_end=False))
    assert p.flatten_top is not None


def test_fold_math():
    from backend.app.schemas.dsl import StitchOperation
    assert compute_operations_io([StitchOperation(op='FOLD',count=4)],1)==(8,4)
from backend.app.schemas.dsl import AssemblyStep, PatternSpec, DesignBrief, RoundSpec, StitchOperation
from backend.app.engines.exporter import export_cro3d, export_markdown, export_html
from backend.app.engines.linter import validate_pattern
from backend.app.engines.stitch_math import parse_stitch_expression


def fixture(style='flat_double', folded=False):
    def part(pid, n):
        p=PartPattern(part_id=pid,name=pid,category='body' if pid=='body' else 'limb',profile=PartProfile(shape='cylinder',target_height_cm=4,max_diameter_cm=2,closed_end=False))
        p.rounds=[RoundSpec(round_num=i,operations=[StitchOperation(op='X',count=n)],stitches_in_consumed=0 if i==1 else n,stitches_out=n) for i in range(1,5)]
        return p
    arm=part('arm',8)
    if folded:
        arm.rounds.append(RoundSpec(round_num=5,is_row=True,operations=[StitchOperation(op='FOLD',count=4)],stitches_in_consumed=8,stitches_out=4))
    else:
        arm.flatten_top=True if style=='flat_double' else None
    step=AssemblyStep(step_num=1,source_part_id='arm',target_part_id='body',source_anchor='R4',target_anchor='R3',method='crochet_in',anchor_mode='crochet_in',instruction='join',join_style=style,target_round=3,join_stitches=4,stitch_range=(0,3),semantic_zone='shoulder_left',tilt_deg=0,roll_deg=0,offset_cm=0,clearance_cm=0,conform_strength=0)
    return PatternSpec(order_id='test',brief=DesignBrief(title='test',raw_description='test'),parts=[part('body',24),arm],assembly=[step])

@pytest.mark.parametrize('style,folded',[('flat_double',False),('flat_double',True),('sleeve_wrap',False)])
def test_export_contract(style,folded):
    spec=fixture(style,folded)
    project=export_cro3d(spec)
    arm=next(p for p in project['parts'] if p['id']=='arm')
    assert arm['attachTo']==dict(targetPart='body',anchorMode='crochet_in',joinStyle=style,attachEnd='last',targetRound=3,joinStitches=4,stitchRange=[0,3],semanticZone='shoulder_left',tiltDeg=0,rollDeg=0,offsetCm=0,clearanceCm=0,conformStrength=0)
    if folded: assert 'FOLD 4X' in arm['pattern']
    elif style=='flat_double': assert arm['flattenTop'] is True
    else: assert 'flattenTop' not in arm
    assert validate_pattern(spec).error_count==0
    for edition in ['trial','delivery']:
        for output in [export_markdown(spec,edition),export_html(spec,edition)]:
            assert 'R3' in output and 'shoulder_left' in output
            assert '免缝合织入手臂' in output
            assert ('绕臂连体袖笼' if style == 'sleeve_wrap' else '对折压扁并钩') in output


def test_join_invalid_target():
    spec=fixture();spec.assembly[0].target_round=100
    assert any(i.code=='CROCHET_IN_TARGET' for i in validate_pattern(spec).issues)


def test_join_mismatch_warning():
    spec=fixture();spec.assembly[0].join_stitches=3
    assert any(i.code=='CROCHET_IN_SPAN' for i in validate_pattern(spec).issues)

@pytest.mark.parametrize('expr',['FOLD 4X','FLAT 4X'])
def test_parse_fold(expr):
    result=parse_stitch_expression(expr,8)
    assert result['stitches_in_consumed']==8 and result['stitches_out']==4


@pytest.mark.parametrize('style', ['flat_double', 'sleeve_wrap'])
def test_deterministic_join_plan(style):
    from backend.app.engines.stitch_math import crochet_in_round_plan
    spec = fixture(style)
    plan = crochet_in_round_plan(spec)
    assert plan == crochet_in_round_plan(spec)
    assert plan[0]['target_round'] == 3
    assert plan[0]['next_round_delta'] == 0
    assert plan[0]['outer_arm_stitches'] == (4 if style == 'sleeve_wrap' else 0)


@pytest.mark.parametrize('flatten,fold', [(True,False), ({'seamClosed':False},False), ({'seamClosed':True},True)])
def test_generate_flat_top(flatten, fold):
    p=fixture().parts[1]
    p.flatten_top=PartPattern.model_validate({**p.model_dump(), 'flatten_top':flatten}).flatten_top
    generated=generate_part_rounds(p,GaugeConfig())
    assert (generated.rounds[-1].operations[0].op=='FOLD') == fold
    assert not [i for i in validate_part_rounds(generated) if i.severity.value=='ERROR']


def test_flatten_config_roundtrip():
    p=fixture().parts[1]
    data={**p.model_dump(), 'flatten_top': {'enabled':True,'transitionRounds':2,'foldAxis':'z','thicknessRatio':0.4,'seamClosed':False}}
    p=PartPattern.model_validate(data)
    spec=fixture();spec.parts[1]=p
    value=next(p for p in export_cro3d(spec)['parts'] if p['id']=='arm')['flattenTop']
    assert value==data['flatten_top']


def test_adapter_crochet_contract():
    from pathlib import Path
    text=Path('frontend/js/studioAdapter.js').read_text(encoding='utf-8')
    for field in ['flattenTop', 'joinStyle', 'targetRound','stitchRange','semanticZone','joinStitches','tiltDeg','rollDeg','conformStrength','clearanceCm','offsetCm','attachEnd']:
        assert field in text
    assert "anchorMode: 'crochet_in'" in text
    assert 'FOLD ${r.stitches_out}X' in text


@pytest.mark.parametrize('changes', [{'join_style':'other'},{'join_stitches':0},{'join_stitches':25},{'target_round':0},{'conform_strength':1.1},{'clearance_cm':2.1}])
def test_invalid_join_dsl(changes):
    from pydantic import ValidationError
    data=fixture().assembly[0].model_dump()
    with pytest.raises(ValidationError):
        AssemblyStep.model_validate({**data, **changes})


def test_sleeve_count_delta():
    from backend.app.engines.stitch_math import crochet_in_round_plan
    spec=fixture('sleeve_wrap')
    for row in spec.parts[1].rounds:
        row.operations[0].count=10
        row.stitches_out=10
        if row.round_num>1: row.stitches_in_consumed=10
    spec.assembly[0].join_stitches=3
    spec.assembly[0].stitch_range=(0,2)
    assert crochet_in_round_plan(spec)[0]['outer_arm_stitches']==7
    assert crochet_in_round_plan(spec)[0]['next_round_delta']==4
    assert validate_pattern(spec).error_count==0
