from pathlib import Path
import pytest
from scripts.generate_crochet_mesh_cases import OPEN_CASES, build_open_obj
from backend.app.engines import mesh_slicer, exporter
from backend.app.schemas.dsl import PatternSpec, DesignBrief, GaugeConfig
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.db import OrderRepository


@pytest.mark.parametrize('name,ends',[
    ('open_cup_beanie',(True,False)),('open_tube_skirt',(False,False)),
    ('open_oval_basket',(True,False)),('open_back_vest',(False,False)),
])
def test_legal_open_mesh_preserves_its_boundaries(name,ends):
    data=build_open_obj(**OPEN_CASES[name])
    preflight=mesh_slicer.preflight_mesh(data,name+'.obj',target_height_cm=10)
    assert preflight['status'] != 'FAIL'
    result=mesh_slicer.slice_mesh_to_crochet_part(data,name+'.obj',target_height_cm=10)
    part=result['part']
    assert (part.profile.closed_start,part.profile.closed_end)==ends
    assert part.rounds[-1].stitches_out>10
    assert result['lint_errors']==0
    assert result['fit_report']['effective_stuffing_inflate']==1.0
    assert '不塞棉' in part.stuffing_note
    spec=PatternSpec(order_id='open',brief=DesignBrief(title=name,raw_description=name),gauge=GaugeConfig(),parts=[part])
    entry=exporter.export_cro3d(spec)['parts'][0]
    assert entry['stuffing'] < .2
    if name=='open_back_vest':
        assert entry['openArcStartRound']==0
        assert 4.6<entry['openArcSpanRad']<4.8
        assert all(r.is_row for r in part.rounds)
        assert 'TURN' in entry['pattern']
    if name=='open_oval_basket':
        assert entry['ovalBase']['chainCount']>=2
        assert any(r.loop_mode=='BLO' for r in part.rounds)
    if not ends[0]:
        assert part.profile.start_method=='CH'
        assert part.rounds[0].stitches_out>10
        assert not any(r.loop_mode=='BLO' for r in part.rounds)


def test_random_side_hole_is_not_a_legal_opening():
    data=build_open_obj(**OPEN_CASES['broken_open_shell_fail'])
    report=mesh_slicer.preflight_mesh(data,'broken.obj',target_height_cm=10)
    assert report['status']=='FAIL'
    assert report['checks'][0]['status']=='FAIL'
    assert report['checks'][0]['value']['boundary_class']=='broken'


def test_missing_cap_triangle_is_not_an_intentional_rim():
    lines=build_open_obj(rings=[(0,2,2,0),(8,2,2,0)],bottom=True,top=True).decode().splitlines()
    lines.pop()
    report=mesh_slicer.preflight_mesh('\n'.join(lines).encode(),'missing_cap.obj',target_height_cm=10)
    assert report['checks'][0]['value']['boundary_class']=='broken'
    assert report['status']=='FAIL'


def test_slice_api_auto_detects_top_open_when_flags_omitted(tmp_path):
    client=TestClient(create_app(repo=OrderRepository(db_path=tmp_path/'open.db'),orders_dir=tmp_path/'orders'))
    response=client.post('/api/mesh/slice-fit',files={'file':('cup.obj',build_open_obj(**OPEN_CASES['open_cup_beanie']))},data={'target_height_cm':'10'})
    assert response.status_code==200
    profile=response.json()['part']['profile']
    assert profile['closed_start'] is True and profile['closed_end'] is False


def test_bottom_only_open_shell_keeps_its_closed_top():
    data=build_open_obj(rings=[(0,2,2,0),(4,2,2,0),(8,2,2,0)],top=True)
    part=mesh_slicer.slice_mesh_to_crochet_part(data,'bottom_open.obj',target_height_cm=10)['part']
    spec=PatternSpec(order_id='open_bottom',brief=DesignBrief(title='open',raw_description='open'),gauge=GaugeConfig(),parts=[part])
    entry=exporter.export_cro3d(spec)['parts'][0]
    assert part.profile.closed_start is False and part.profile.closed_end is True
    assert part.profile.start_method=='CH' and entry['role']=='body'
    assert part.rounds[-1].stitches_out==6


def test_unfilled_flat_cup_does_not_reserve_stuffing_expansion_rows():
    result=mesh_slicer.slice_mesh_to_crochet_part(build_open_obj(**OPEN_CASES['open_cup_beanie']),'cup.obj',target_height_cm=10)
    assert len(result['part'].rounds)>=30
    assert result['fit_report']['axial_budget_removed_rows']<=3


def test_open_assets_are_byte_reproducible():
    for name,params in OPEN_CASES.items():
        assert Path('workspace/mesh_cases',name+'.obj').read_bytes()==build_open_obj(**params)
