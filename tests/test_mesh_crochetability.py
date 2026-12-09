from pathlib import Path
import pytest
from backend.app.engines import mesh_slicer
from scripts.generate_crochet_mesh_cases import CASES, OPEN_CASES, build_obj
from backend.app.engines import exporter, linter
from backend.app.engines.mesh_examples import EXAMPLES, example_path
from backend.app.schemas.dsl import PatternSpec, DesignBrief, GaugeConfig
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.db import OrderRepository
import json


@pytest.mark.parametrize('name',CASES)
def test_scorecard(name):
    result=mesh_slicer.preflight_mesh(build_obj(CASES[name]),name+'.obj',target_height_cm=10)
    assert len(result['checks']) == 6
    assert result['status'] == ('FAIL' if name.endswith('_fail') else 'WARN' if name in ('oval_bag','waist','snout') else 'PASS')
    assert all(c['suggestion'] for c in result['checks'] if c['status'] != 'PASS')


def test_oval_foundation_and_fold():
    result=mesh_slicer.slice_mesh_to_crochet_part(build_obj(CASES['oval_bag']),'oval.obj',target_height_cm=8,closed_end=False)
    assert result['part'].profile.start_method == 'CH'
    assert 'CH' in result['part'].rounds[0].instruction_cn
    assert any(r.loop_mode == 'BLO' for r in result['part'].rounds)
    assert result['lint_errors'] == 0


@pytest.mark.parametrize('name',['oval_bag','waist'])
def test_flat_caps_do_not_force_wall_to_six_stitches(name):
    result=mesh_slicer.slice_mesh_to_crochet_part(build_obj(CASES[name]),name+'.obj',target_height_cm=10)
    assert result['fit_report']['max_radius_error_mm'] < 8


@pytest.mark.parametrize('path',[example_path(name) for name,_,_ in EXAMPLES])
def test_mesh_corpus_pipeline(path):
    result=mesh_slicer.slice_mesh_to_crochet_part(path.read_bytes(),path.name,target_height_cm=10)
    part=result['part']
    spec=PatternSpec(order_id='mesh_regression',brief=DesignBrief(title='回归',raw_description='模型回归'),gauge=GaugeConfig(),parts=[part])
    assert linter.validate_pattern(spec).error_count == 0
    project=json.loads(json.dumps(exporter.export_cro3d(spec)))
    assert len(project['parts']) == 1
    assert project['parts'][0]['pattern'].count('\n')+1 == len(part.rounds)
    assert ('BLO' in project['parts'][0]['pattern']) == any(r.loop_mode=='BLO' for r in part.rounds)
    if not path.stem.endswith('_fail'):
        assert result['fit_report']['mean_radius_error_mm'] < 4
        assert result['fit_report']['max_radius_error_mm'] < 9
    if part.profile.oval_chain:
        assert f'起{part.profile.oval_chain}CH' in project['parts'][0]['notes']


def test_preflight_api(tmp_path):
    client=TestClient(create_app(repo=OrderRepository(db_path=tmp_path/'test.db'),orders_dir=tmp_path/'orders'))
    for name in ('gourd','needle_fail'):
        response=client.post('/api/mesh/preflight',files={'file':(name+'.obj',build_obj(CASES[name]))},data={'target_height_cm':'10'})
        assert response.status_code == 200
        assert response.json()['status'] == ('PASS' if name=='gourd' else 'FAIL')
    assert client.post('/api/mesh/preflight',files={'file':('bad.obj',b'bad')}).status_code == 400


def test_open_mesh_is_rejected_by_topology():
    data=build_obj(CASES['gourd']).decode().splitlines()
    data.pop()
    result=mesh_slicer.preflight_mesh('\n'.join(data).encode(),'open.obj',target_height_cm=10)
    assert result['status']=='FAIL'
    assert result['checks'][0]['value']['boundary_or_nonmanifold_edges']==3


def test_generated_corpus_is_reproducible():
    root=Path(__file__).resolve().parents[1]/'workspace/mesh_cases'
    assert {p.stem for p in root.glob('*.obj')} == set(CASES) | set(OPEN_CASES)
    for name,rings in CASES.items():
        assert (root/(name+'.obj')).read_bytes()==build_obj(rings)
